"""Escrituras del cruce por HTTP: causas, corrección, error corregido e inicio (D-07, D-08, D-10; ADR-038 §6
y §7).

Las mediciones se siembran directas, como en las lecturas. Todo corre en `sesion_lucg`, que se revierte; la
cola es de memoria.
"""

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from procrastinate.testing import InMemoryConnector
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.jobs import worker
from app.modules.cruce.medicion import guardar_logro
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.cruce.test_consulta import (
    BASE,
    LLEGADA,
    Cabeceras,
    Leer,
    Llave,
    causa,
    hace,
    inicio,
    leer,
    medicion,
)

__all__ = ["leer"]  # fixture compartida con las lecturas

DIA = hace(0)
OTRA_LLEGADA: Llave = ("GUIA-M", "LLEGADAS", "ARCHIVO_SIN_PLATAFORMA")
ENTREGA: Llave = ("GUIA-E", "ENTREGAS", "FECHA_DISTINTA")
NOTA = "Nota secreta de la prueba"
MOTIVO = "Motivo de la corrección"


Escribir = Callable[..., Any]


@pytest.fixture
def escribir(api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID) -> Escribir:
    def _escribir(
        ruta: str,
        cuerpo: dict[str, Any],
        *,
        rol: str = "coordinador",
        estado: int = 200,
        clave: str | None = None,
        cuenta: uuid.UUID | None = None,
    ) -> Any:
        r = api_lectura.post(
            f"{BASE}{ruta}",
            params={"cuenta_id": str(cuenta or cuenta_imile)},
            json=cuerpo,
            headers={**cabeceras_lectura([rol]), "Idempotency-Key": clave or str(uuid.uuid4())},
        )
        assert r.status_code == estado, r.text
        return r.json()

    return _escribir


@pytest.fixture
def cola() -> Iterator[InMemoryConnector]:
    memoria = InMemoryConnector()
    with worker.app.replace_connector(memoria):
        yield memoria


def llave(k: Llave) -> dict[str, str]:
    return {"guia": k[0], "concepto": k[1], "situacion": k[2]}


def anotacion(medicion_id: uuid.UUID, k: Llave = LLEGADA, **cambios: Any) -> dict[str, Any]:
    cuerpo = {"medicion_id": str(medicion_id), "causa": "ERROR_IMILE", "nota": NOTA, "diferencia": llave(k)}
    return {**cuerpo, **cambios}


def en_lote(medicion_id: uuid.UUID, situacion: str | None = None, **cambios: Any) -> dict[str, Any]:
    cuerpo = anotacion(medicion_id, **cambios)
    del cuerpo["diferencia"]
    return {**cuerpo, "filtro": {"situacion": situacion}}


def causas(s: Session, cuenta: uuid.UUID) -> list[Any]:
    sql = text("select * from app.cruce_causas where cuenta_id = :c order by registrado_en, guia")
    return list(s.execute(sql, {"c": cuenta}))


def inicios(s: Session, cuenta: uuid.UUID) -> list[Any]:
    sql = text("select dia, motivo from app.cruce_inicios where cuenta_id = :c order by registrado_en")
    return [tuple(f) for f in s.execute(sql, {"c": cuenta})]


def logrado(s: Session, cuenta: uuid.UUID) -> Any:
    sql = text("select completado_el from app.cruce_logros where cuenta_id = :c")
    return s.execute(sql, {"c": cuenta}).scalar_one_or_none()


def auditoria(s: Session, cuenta: uuid.UUID) -> list[Any]:
    sql = text(
        "select accion, actor_id, valor_nuevo, motivo, valor_anterior from app.auditoria"
        " where valor_nuevo ->> 'cuenta_id' = :c order by accion"
    )
    return list(s.execute(sql, {"c": str(cuenta)}))


# --- anotar ----------------------------------------------------------------------------------------------


def test_anotar_una_diferencia_y_repetir_no_duplica(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA, ENTREGA])
    ruta, clave = f"/dias/{DIA}/causas", str(uuid.uuid4())

    primera = escribir(ruta, anotacion(m), clave=clave)
    repetida = escribir(ruta, anotacion(m), clave=clave)

    assert primera == repetida == {"medicion_id": str(m), "lote_id": None, "cantidad": 1}
    (fila,) = causas(s, c)
    assert (fila.guia, fila.causa, fila.nota, fila.medicion_id) == ("GUIA-L", "ERROR_IMILE", NOTA, m)
    assert fila.actor_id is not None and fila.lote_id is None
    otro = escribir(ruta, anotacion(m, causa="OTRA"), clave=clave, estado=422)
    assert otro["title"] == "IDEMPOTENCY_KEY_REUTILIZADA"


def test_600_diferencias_en_una_peticion(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    llaves: list[Llave] = [(f"G{i:04d}", "LLEGADAS", "ARCHIVO_SIN_PLATAFORMA") for i in range(600)]
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=llaves)
    ruta, clave = f"/dias/{DIA}/causas", str(uuid.uuid4())

    primera = escribir(ruta, en_lote(m), clave=clave)
    repetida = escribir(ruta, en_lote(m), clave=clave)

    assert primera == repetida and primera["cantidad"] == 600
    filas = causas(s, c)
    assert len(filas) == 600 and {str(f.lote_id) for f in filas} == {primera["lote_id"]}
    assert len({f.actor_id for f in filas}) == 1
    assert len(auditoria(s, c)) == 1


def test_el_lote_solo_toca_las_del_filtro_que_siguen_sin_causa(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA, OTRA_LLEGADA, ENTREGA])
    causa(s, c, DIA, m, LLEGADA, "OTRA")

    r = escribir(f"/dias/{DIA}/causas", en_lote(m, "ARCHIVO_SIN_PLATAFORMA"))

    assert r["cantidad"] == 1
    assert {(f.guia, f.causa) for f in causas(s, c)} == {("GUIA-L", "OTRA"), ("GUIA-M", "ERROR_IMILE")}
    nada = escribir(f"/dias/{DIA}/causas", en_lote(m, "ARCHIVO_SIN_PLATAFORMA"), estado=409)
    assert nada["title"] == "CAUSA_YA_ANOTADA"


def test_sobre_una_medicion_vieja_409_y_no_escribe_nada(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    vieja = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA])
    medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA], numero=2, motivo="ARCHIVO_LLEGADA")

    for cuerpo in (anotacion(vieja), en_lote(vieja), en_lote(uuid.uuid4())):
        r = escribir(f"/dias/{DIA}/causas", cuerpo, estado=409)
        assert r["title"] == "DIA_MEDIDO_DE_NUEVO"
    assert causas(s, c) == [] and auditoria(s, c) == []


def test_ya_anotada_409_y_diferencia_o_dia_que_no_estan_404(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA])
    ruta = f"/dias/{DIA}/causas"
    escribir(ruta, anotacion(m))

    assert escribir(ruta, anotacion(m), estado=409)["title"] == "CAUSA_YA_ANOTADA"
    assert escribir(ruta, anotacion(m, ENTREGA), estado=404)["title"] == "DIFERENCIA_NO_ENCONTRADA"
    sin_dia = escribir(f"/dias/{hace(3)}/causas", anotacion(m), estado=404)
    assert sin_dia["title"] == "CRUCE_DIA_NO_ENCONTRADO"
    assert len(causas(s, c)) == 1


@pytest.mark.parametrize(
    "cambios",
    [
        {"nota": "corta"},
        {"nota": "          "},
        {"nota": "x" * 1001},
        {"causa": "NO_EXISTE"},
        {"filtro": {"situacion": None}},
        {"diferencia": None},
        {"otra": 1},
    ],
    ids=["corta", "en-blanco", "larga", "causa", "las-dos", "ninguna", "campo-de-mas"],
)
def test_entrada_invalida_422(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID, cambios: dict[str, Any]
) -> None:
    m = medicion(sesion_lucg, cuenta_imile, DIA, "POR_EXPLICAR", diferencias=[LLEGADA])

    escribir(f"/dias/{DIA}/causas", anotacion(m, **cambios), estado=422)

    assert causas(sesion_lucg, cuenta_imile) == []


# --- corregir una causa ----------------------------------------------------------------------------------


def correccion(codigo: str = "OTRA") -> dict[str, str]:
    return {"causa": codigo, "nota": NOTA, "motivo": MOTIVO}


def test_corregir_deja_una_fila_nueva_y_la_ya_corregida_409(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA])
    vieja = causa(s, c, DIA, m, LLEGADA, "ERROR_IMILE")
    ruta, clave = f"/causas/{vieja}/correccion", str(uuid.uuid4())

    primera = escribir(ruta, correccion(), clave=clave)
    assert escribir(ruta, correccion(), clave=clave) == primera

    _, nueva = causas(s, c)
    assert (str(nueva.id), nueva.reemplaza_id, nueva.causa) == (primera["id"], vieja, "OTRA")
    assert (nueva.motivo_correccion, nueva.medicion_id) == (MOTIVO, m)
    assert escribir(ruta, correccion(), estado=409)["title"] == "CAUSA_YA_CORREGIDA"
    assert len(causas(s, c)) == 2


def test_se_corrige_con_el_id_que_entrega_la_lectura(
    escribir: Escribir, leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    m = medicion(sesion_lucg, cuenta_imile, DIA, "POR_EXPLICAR", diferencias=[LLEGADA])
    escribir(f"/dias/{DIA}/causas", anotacion(m))
    anotada = leer(f"/dias/{DIA}/diferencias")["items"][0]["causa"]

    escribir(f"/causas/{anotada['id']}/correccion", correccion())

    vigente = leer(f"/dias/{DIA}/diferencias")["items"][0]["causa"]
    assert vigente["codigo"] == "OTRA" and vigente["id"] != anotada["id"]


def test_corregir_exige_motivo_y_una_causa_de_la_cuenta(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA])
    vieja = causa(s, c, DIA, m, LLEGADA, "ERROR_IMILE")

    escribir(f"/causas/{vieja}/correccion", {"causa": "OTRA", "nota": NOTA}, estado=422)
    ajena = escribir(f"/causas/{uuid.uuid4()}/correccion", correccion(), estado=404)

    assert ajena["title"] == "CAUSA_NO_ENCONTRADA"
    assert len(causas(s, c)) == 1


def test_sacar_una_causa_de_error_de_la_plataforma_es_del_superadministrador(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA])
    error = causa(s, c, DIA, m, LLEGADA, "ERROR_PLATAFORMA")
    ruta = f"/causas/{error}/correccion"

    assert escribir(ruta, correccion(), estado=403)["title"] == "SIN_PERMISO_CORREGIR_ERROR"
    assert len(causas(s, c)) == 1
    escribir(ruta, correccion(), rol="superadministrador")
    assert [f.causa for f in causas(s, c)] == ["ERROR_PLATAFORMA", "OTRA"]


# --- error de la plataforma corregido --------------------------------------------------------------------


def test_un_error_anotado_de_nuevo_vuelve_a_pedir_correccion(
    escribir: Escribir, leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA, ENTREGA])
    anotar, marcar = f"/dias/{DIA}/causas", f"/dias/{DIA}/error-corregido"
    nota = {"nota": NOTA}
    nada = escribir(marcar, nota, rol="superadministrador", estado=409)
    assert nada["title"] == "SIN_ERROR_POR_CORREGIR"

    escribir(anotar, anotacion(m, causa="ERROR_PLATAFORMA"))
    escribir(marcar, nota, estado=403)
    clave = str(uuid.uuid4())
    marcada = escribir(marcar, nota, rol="superadministrador", clave=clave)
    assert escribir(marcar, nota, rol="superadministrador", clave=clave) == marcada
    assert leer(f"/dias/{DIA}")["error_plataforma"]["corregido_en"] is not None
    escribir(marcar, nota, rol="superadministrador", estado=409)

    escribir(anotar, anotacion(m, ENTREGA, causa="ERROR_PLATAFORMA"))
    assert leer(f"/dias/{DIA}")["error_plataforma"]["corregido_en"] is None
    escribir(marcar, nota, rol="superadministrador")
    assert leer(f"/dias/{DIA}")["error_plataforma"]["corregido_en"] is not None


def test_cambiar_solo_la_nota_de_un_error_corregido_no_lo_vuelve_a_abrir(
    escribir: Escribir, leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA])
    escribir(f"/dias/{DIA}/causas", anotacion(m, causa="ERROR_PLATAFORMA"))
    escribir(f"/dias/{DIA}/error-corregido", {"nota": NOTA}, rol="superadministrador")

    def cambiar(causa: str) -> Any:
        id_ = causas(s, c)[-1].id
        cuerpo = {"causa": causa, "nota": NOTA, "motivo": MOTIVO}
        escribir(f"/causas/{id_}/correccion", cuerpo, rol="superadministrador")
        return leer(f"/dias/{DIA}")["error_plataforma"]

    assert cambiar("ERROR_PLATAFORMA")["corregido_en"] is not None
    assert cambiar("ERROR_PLATAFORMA")["corregido_en"] is not None
    assert cambiar("OTRA") is None
    # Salir del error y volver a él sí es otro error.
    assert cambiar("ERROR_PLATAFORMA")["corregido_en"] is None


def test_se_marca_corregido_aunque_la_diferencia_ya_no_salga(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA])
    causa(s, c, DIA, m, LLEGADA, "ERROR_PLATAFORMA")
    medicion(s, c, DIA, numero=2, motivo="ARCHIVO_LLEGADA")

    r = escribir(f"/dias/{DIA}/error-corregido", {"nota": NOTA}, rol="superadministrador")

    assert r["dia"] == DIA.isoformat()
    escribir(f"/dias/{hace(5)}/error-corregido", {"nota": NOTA}, rol="superadministrador", estado=404)


# --- inicio ----------------------------------------------------------------------------------------------


def test_cambiar_el_inicio_exige_motivo_y_quedan_las_dos_filas(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID, cola: InMemoryConnector
) -> None:
    s, c = sesion_lucg, cuenta_imile
    clave = str(uuid.uuid4())

    primero = escribir("/inicio", {"dia": hace(3).isoformat()}, clave=clave)
    assert escribir("/inicio", {"dia": hace(3).isoformat()}, clave=clave) == primero
    falta = escribir("/inicio", {"dia": hace(2).isoformat()}, estado=422)
    assert (falta["title"], falta["extra"]) == ("MOTIVO_REQUERIDO", {"campo": "motivo"})
    escribir("/inicio", {"dia": hace(2).isoformat(), "motivo": MOTIVO})

    assert inicios(s, c) == [(hace(3), None), (hace(2), MOTIVO)]
    assert cola.jobs == {}


@pytest.mark.parametrize("rol", ["coordinador", "superadministrador"])
def test_cambiar_el_inicio_no_deja_atras_un_error_de_la_plataforma(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID, rol: str
) -> None:
    s, c = sesion_lucg, cuenta_imile
    inicio(s, c, hace(10))
    m = medicion(s, c, hace(10), "POR_EXPLICAR", diferencias=[LLEGADA])
    causa(s, c, hace(10), m, LLEGADA, "ERROR_PLATAFORMA")
    for n in range(9, -1, -1):
        medicion(s, c, hace(n))
    adelante = {"dia": hace(9).isoformat(), "motivo": MOTIVO}

    r = escribir("/inicio", adelante, rol=rol, estado=409)
    assert (r["title"], r["extra"]) == ("INICIO_SALTA_ERROR", {"campo": "dia"})
    # Tampoco en dos pasos, ni recién corregido: los días de en medio no suman (D-08).
    escribir("/inicio", {"dia": hace(11).isoformat(), "motivo": MOTIVO}, rol=rol)
    escribir("/inicio", adelante, rol=rol, estado=409)
    escribir(f"/dias/{hace(10)}/error-corregido", {"nota": NOTA}, rol="superadministrador")
    escribir("/inicio", adelante, rol=rol, estado=409)

    assert [d for d, _ in inicios(s, c)] == [hace(10), hace(11)]
    assert logrado(s, c) is None


def test_un_error_anotado_despues_de_mover_el_inicio_tambien_cuenta(
    escribir: Escribir, leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    inicio(s, c, hace(10))
    m = medicion(s, c, hace(10), "POR_EXPLICAR", diferencias=[LLEGADA])
    for n in range(9, 0, -1):
        medicion(s, c, hace(n))
    escribir("/inicio", {"dia": hace(9).isoformat(), "motivo": MOTIVO})
    assert leer("/avance")["numero"] == 9

    escribir(f"/dias/{hace(10)}/causas", anotacion(m, causa="ERROR_PLATAFORMA"))
    medicion(s, c, hace(0))
    guardar_logro(s, c, midiendo=True)

    a = leer("/avance")
    assert (a["situacion"], a["numero"], a["aviso"]["tipo"]) == ("EN_CURSO", 0, "ERROR_PLATAFORMA")
    assert logrado(s, c) is None


def test_un_inicio_mal_escrito_se_puede_devolver_aunque_el_piloto_tenga_un_error(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    piloto = medicion(s, c, hace(8), "POR_EXPLICAR", diferencias=[LLEGADA])
    causa(s, c, hace(8), piloto, LLEGADA, "ERROR_PLATAFORMA")

    escribir("/inicio", {"dia": hace(5).isoformat()})
    escribir("/inicio", {"dia": hace(9).isoformat(), "motivo": MOTIVO})
    escribir("/inicio", {"dia": hace(5).isoformat(), "motivo": MOTIVO})

    assert sorted(d for d, _ in inicios(s, c)) == [hace(9), hace(5), hace(5)]


def test_un_error_corregido_antes_o_del_piloto_deja_cambiar_el_inicio(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    piloto = medicion(s, c, hace(9), "POR_EXPLICAR", diferencias=[LLEGADA])
    causa(s, c, hace(9), piloto, LLEGADA, "ERROR_PLATAFORMA")
    inicio(s, c, hace(8))
    m = medicion(s, c, hace(7), "POR_EXPLICAR", diferencias=[LLEGADA])
    # El error y su corrección, con la hora de entonces: las dos tablas son de solo agregar.
    s.execute(
        text(
            "insert into app.cruce_causas (cuenta_id, dia, guia, concepto, situacion, causa, nota,"
            " medicion_id, actor_id, registrado_en) select cuenta_id, :d, guia, concepto, situacion, causa,"
            " nota, :m, actor_id, now() - interval '6 days' from app.cruce_causas where cuenta_id = :c"
        ),
        {"c": c, "d": hace(7), "m": m},
    )
    s.execute(
        text(
            "insert into app.cruce_errores_corregidos (cuenta_id, dia, nota, actor_id, corregido_en)"
            " select cuenta_id, :d, nota, actor_id, now() - interval '5 days' from app.cruce_causas"
            " where cuenta_id = :c and dia = :d"
        ),
        {"c": c, "d": hace(7)},
    )
    corregido = hoy_bogota() - timedelta(days=5)

    escribir("/inicio", {"dia": corregido.isoformat(), "motivo": MOTIVO}, estado=409)
    escribir("/inicio", {"dia": (corregido + timedelta(days=1)).isoformat(), "motivo": MOTIVO})

    assert [d for d, _ in inicios(s, c)] == [hace(8), corregido + timedelta(days=1)]


@pytest.mark.parametrize(
    ("dia", "codigo"),
    [(hoy_bogota() + timedelta(days=1), "FECHA_FUTURA"), ("0001-01-01", "FECHA_ANTERIOR")],
)
def test_inicio_con_fecha_fuera_de_rango_422(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID, dia: Any, codigo: str
) -> None:
    r = escribir("/inicio", {"dia": str(dia)}, estado=422)

    assert r["title"] == codigo
    assert inicios(sesion_lucg, cuenta_imile) == []


def test_inicio_de_hoy_vale_y_de_una_cuenta_que_no_existe_404(escribir: Escribir) -> None:
    escribir("/inicio", {"dia": hoy_bogota().isoformat()})
    r = escribir("/inicio", {"dia": hoy_bogota().isoformat()}, cuenta=uuid.uuid4(), estado=404)

    assert r["title"] == "CUENTA_NO_ENCONTRADA"


def test_el_inicio_vuelve_a_medir_los_reconteos_pendientes_y_no_da_el_logro_sin_ellos(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID, cola: InMemoryConnector
) -> None:
    s, c = sesion_lucg, cuenta_imile
    pendiente = {"reconteo": "PENDIENTE", "en_espera": False}
    medicion(s, c, hace(10), contenido=pendiente)  # antes del inicio y sin esperar: no se vuelve a medir
    for n in range(9, -1, -1):
        medicion(s, c, hace(n), contenido=pendiente if n == 9 else None)
    medicion(s, c, hace(11), "EN_ESPERA", contenido={"reconteo": "PENDIENTE", "en_espera": True})
    clave = str(uuid.uuid4())

    escribir("/inicio", {"dia": hace(9).isoformat()}, clave=clave)

    medidas = [j["args"] for j in cola.jobs.values()]
    assert medidas == [
        {"cuenta_id": str(c), "dia": d.isoformat(), "motivo": "MANUAL"} for d in (hace(11), hace(9))
    ]
    assert {j["lock"] for j in cola.jobs.values()} == {f"cruce:{c}"}
    assert logrado(s, c) is None
    # Reenviar repara un encolado perdido y no duplica lo que ya está en la cola.
    escribir("/inicio", {"dia": hace(9).isoformat()}, clave=clave)
    assert len(cola.jobs) == 2 and len(inicios(s, c)) == 1


def test_un_fallo_al_encolar_no_pierde_el_inicio(
    escribir: Escribir,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _sin_cola(**_: Any) -> None:
        raise RuntimeError("sin cola")

    monkeypatch.setattr(worker.medir_cruce, "configure", _sin_cola)
    medicion(sesion_lucg, cuenta_imile, hace(0), contenido={"reconteo": "PENDIENTE", "en_espera": False})

    escribir("/inicio", {"dia": DIA.isoformat()})

    assert len(inicios(sesion_lucg, cuenta_imile)) == 1


# --- logro, auditoría y permisos -------------------------------------------------------------------------


@pytest.mark.parametrize("escritura", ["causa", "inicio"])
def test_al_completar_los_diez_se_guarda_el_logro(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID, escritura: str
) -> None:
    s, c = sesion_lucg, cuenta_imile
    for n in range(9, 0, -1):
        medicion(s, c, hace(n))
    if escritura == "causa":
        inicio(s, c, hace(9))
        m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA])
        escribir(f"/dias/{DIA}/causas", anotacion(m))
    else:
        medicion(s, c, DIA)
        escribir("/inicio", {"dia": hace(9).isoformat()})

    assert logrado(s, c) == DIA


@pytest.mark.parametrize(
    ("en_cola", "estado", "guarda"),
    [(7, "todo", False), (7, "doing", False), (11, "todo", True), (7, "succeeded", True)],
)
def test_el_logro_espera_a_los_dias_que_faltan_por_volver_a_medir(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID, en_cola: int, estado: str, guarda: bool
) -> None:
    s, c = sesion_lucg, cuenta_imile
    for n in range(9, -1, -1):
        medicion(s, c, hace(n))
    dia = hace(en_cola)
    s.execute(
        text(
            "insert into public.procrastinate_jobs (queue_name, task_name, lock, queueing_lock, args, status)"
            " values ('default', 'medir_cruce', :l, :q, cast(:a as jsonb),"
            " cast(:e as public.procrastinate_job_status))"
        ),
        {"l": f"cruce:{c}", "q": f"cruce:{c}:{dia}", "a": json.dumps({"dia": dia.isoformat()}), "e": estado},
    )

    escribir("/inicio", {"dia": hace(9).isoformat()})
    assert (logrado(s, c) is not None) is guarda

    # El trabajo que está midiendo no se espera a sí mismo.
    guardar_logro(s, c, midiendo=True)
    assert (logrado(s, c) is not None) is (guarda or estado == "doing")


def test_cada_escritura_se_audita_sin_el_texto_de_las_notas(
    escribir: Escribir, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[LLEGADA])
    escribir("/inicio", {"dia": hace(3).isoformat()})
    escribir("/inicio", {"dia": hace(2).isoformat(), "motivo": MOTIVO})
    escribir(f"/dias/{DIA}/causas", anotacion(m, causa="ERROR_PLATAFORMA"))
    anotada = causas(s, c)[0].id
    escribir(f"/dias/{DIA}/error-corregido", {"nota": NOTA}, rol="superadministrador")
    escribir(f"/causas/{anotada}/correccion", correccion(), rol="superadministrador")

    filas = auditoria(s, c)

    assert [f.accion for f in filas] == [
        "CRUCE_CAUSA_ANOTADA",
        "CRUCE_CAUSA_CORREGIDA",
        "CRUCE_ERROR_CORREGIDO",
        "CRUCE_INICIO",
        "CRUCE_INICIO",
    ]
    assert all(f.actor_id is not None for f in filas)
    todo = json.dumps([[f.valor_nuevo, f.valor_anterior, f.motivo] for f in filas], ensure_ascii=False)
    assert "secreta" not in todo and MOTIVO not in todo


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_escribir_sin_permiso_403(escribir: Escribir, rol: str) -> None:
    for ruta, cuerpo in (
        ("/inicio", {"dia": DIA.isoformat()}),
        (f"/dias/{DIA}/causas", anotacion(uuid.uuid4())),
        (f"/causas/{uuid.uuid4()}/correccion", correccion()),
        (f"/dias/{DIA}/error-corregido", {"nota": NOTA}),
    ):
        escribir(ruta, cuerpo, rol=rol, estado=403)


def test_sin_clave_400(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID
) -> None:
    r = api_lectura.post(
        f"{BASE}/inicio",
        params={"cuenta_id": str(cuenta_imile)},
        json={"dia": DIA.isoformat()},
        headers=cabeceras_lectura(["coordinador"]),
    )

    assert r.status_code == 400, r.text
