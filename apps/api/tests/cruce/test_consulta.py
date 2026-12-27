"""Lecturas del cruce por HTTP: avance, lista de días y detalle (D-08, D-09, D-14; ADR-038 §5 a §7).

Las mediciones se siembran directas en las tablas `cruce_*`: medir es de otro módulo. Todo corre en
`sesion_lucg`, que se revierte.
"""

import json
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from procrastinate.testing import InMemoryConnector
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.jobs import worker
from app.modules.cruce import consulta
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.fabricas import crear_actor, fijar_contexto

BASE = "/api/v1/cruce"
Cabeceras = Callable[..., dict[str, str]]
Llave = tuple[str, str, str]

#: Ayer; los avances se cuentan hasta aquí.
AYER = hoy_bogota() - timedelta(days=1)
RECONTEO: Llave = ("GUIA-R", "RECONTEO", "RECONTEO_NO_COINCIDE")
LLEGADA: Llave = ("GUIA-L", "LLEGADAS", "ARCHIVO_SIN_PLATAFORMA")


def hace(n: int) -> date:
    """`hace(0)` es ayer."""
    return AYER - timedelta(days=n)


def medicion(
    s: Session,
    cuenta: uuid.UUID,
    dia: date,
    resultado: str = "SIN_DIFERENCIAS",
    *,
    diferencias: list[Llave] | None = None,
    numero: int = 1,
    motivo: str = "PRIMERA",
    hubo_operacion: bool = True,
    contenido: dict[str, Any] | None = None,
) -> uuid.UUID:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    diferencias = diferencias or []
    id_ = s.execute(
        text(
            "insert into app.cruce_mediciones (cuenta_id, dia, numero, huella, motivo, resultado, contenido,"
            " diferencias) values (:c, :d, :n, repeat('a', 64), :m, :r, cast(:j as jsonb), :k) returning id"
        ),
        {
            "c": cuenta,
            "d": dia,
            "n": numero,
            "m": motivo,
            "r": resultado,
            "j": json.dumps({"hubo_operacion": hubo_operacion, **(contenido or {})}),
            "k": len(diferencias),
        },
    ).scalar_one()
    for guia, concepto, situacion in diferencias:
        s.execute(
            text(
                "insert into app.cruce_diferencias (cuenta_id, medicion_id, dia, guia, concepto, situacion)"
                " values (:c, :m, :d, :g, :k, :s)"
            ),
            {"c": cuenta, "m": id_, "d": dia, "g": guia, "k": concepto, "s": situacion},
        )
    return id_


def causa(
    s: Session,
    cuenta: uuid.UUID,
    dia: date,
    medicion_id: uuid.UUID,
    llave: Llave,
    codigo: str,
    *,
    reemplaza: uuid.UUID | None = None,
    lote: uuid.UUID | None = None,
    nota: str = "Nota de la prueba",
) -> uuid.UUID:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    return s.execute(
        text(
            "insert into app.cruce_causas (cuenta_id, dia, guia, concepto, situacion, causa, nota,"
            " motivo_correccion, reemplaza_id, medicion_id, lote_id, actor_id) values (:c, :d, :g, :k, :s,"
            " :causa, :nota, :mc, :r, :m, :l, :a) returning id"
        ),
        {
            "c": cuenta,
            "d": dia,
            "g": llave[0],
            "k": llave[1],
            "s": llave[2],
            "causa": codigo,
            "nota": nota,
            "mc": None if reemplaza is None else "Motivo de la corrección",
            "r": reemplaza,
            "m": medicion_id,
            "l": lote,
            "a": crear_actor(s, "coordinador"),
        },
    ).scalar_one()


def inicio(s: Session, cuenta: uuid.UUID, dia: date) -> None:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    s.execute(
        text("insert into app.cruce_inicios (cuenta_id, dia, actor_id) values (:c, :d, :a)"),
        {"c": cuenta, "d": dia, "a": crear_actor(s, "coordinador")},
    )


def corregir_error(s: Session, cuenta: uuid.UUID, dia: date) -> None:
    fijar_contexto(s, "lucg", None, ["superadministrador"])
    s.execute(
        text(
            "insert into app.cruce_errores_corregidos (cuenta_id, dia, nota, actor_id)"
            " values (:c, :d, 'Se arregló la derivación', :a)"
        ),
        {"c": cuenta, "d": dia, "a": crear_actor(s, "superadministrador")},
    )


def logro(s: Session, cuenta: uuid.UUID, completado: date, desde: date) -> None:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    s.execute(
        text("insert into app.cruce_logros (cuenta_id, completado_el, inicio) values (:c, :f, :i)"),
        {"c": cuenta, "f": completado, "i": desde},
    )


@pytest.fixture
def leer(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID
) -> Callable[..., Any]:
    def _leer(ruta: str, *, rol: str = "coordinador", estado: int = 200, **params: Any) -> Any:
        r = api_lectura.get(
            f"{BASE}{ruta}",
            params={"cuenta_id": str(cuenta_imile), **params},
            headers=cabeceras_lectura([rol]),
        )
        assert r.status_code == estado, r.text
        return r.json()

    return _leer


Leer = Callable[..., Any]


def por_dia(pagina: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["dia"]: i for i in pagina["items"]}


# --- avance ----------------------------------------------------------------------------------------------


def test_sin_inicio_no_hay_casillas_y_se_ofrece_registrarlo(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    medicion(sesion_lucg, cuenta_imile, hace(0))

    a = leer("/avance")

    assert (a["situacion"], a["numero"], a["casillas"], a["inicio"]) == ("SIN_INICIO", 0, [], None)
    assert (a["meta"], a["aviso"], a["reinicio"], a["completado_el"]) == (10, None, None, None)
    assert a["acciones_permitidas"] == ["REGISTRAR_INICIO"]
    item = leer("/dias")["items"][0]
    assert (item["efecto"], item["numero"]) == ("ANTES_DEL_INICIO", None)


def test_el_avance_trae_las_casillas_con_su_fecha(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    inicio(sesion_lucg, cuenta_imile, hace(2))
    for n in (2, 1, 0):
        medicion(sesion_lucg, cuenta_imile, hace(n))

    a = leer("/avance")

    assert (a["situacion"], a["numero"], a["inicio"]) == ("EN_CURSO", 3, hace(2).isoformat())
    assert a["casillas"] == [{"numero": i + 1, "dia": hace(2 - i).isoformat()} for i in range(3)]
    assert a["acciones_permitidas"] == ["CAMBIAR_INICIO"]


def test_un_error_corregido_trae_las_tres_fechas_del_reinicio(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    inicio(s, c, hace(2))
    m = medicion(s, c, hace(2), "POR_EXPLICAR", diferencias=[LLEGADA])
    causa(s, c, hace(2), m, LLEGADA, "ERROR_PLATAFORMA")
    corregir_error(s, c, hace(2))

    a = leer("/avance")

    hoy = hoy_bogota()
    assert a["reinicio"] == {
        "error": hace(2).isoformat(),
        "corregido_el": hoy.isoformat(),
        "vuelve_a_empezar": (hoy + timedelta(days=1)).isoformat(),
    }
    error = leer(f"/dias/{hace(2)}")["error_plataforma"]
    assert datetime.fromisoformat(error["corregido_en"]).tzinfo is not None


def test_el_logro_guardado_no_desaparece_con_un_error_posterior(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    inicio(s, c, hace(11))
    for n in range(11, 0, -1):
        medicion(s, c, hace(n))
    logro(s, c, hace(2), hace(11))
    # El día 2 cambió después: ya no quedan diez seguidos y además hay un error sin corregir.
    m = medicion(s, c, hace(10), "POR_EXPLICAR", diferencias=[LLEGADA], numero=2, motivo="ARCHIVO_LLEGADA")
    causa(s, c, hace(10), m, LLEGADA, "ERROR_PLATAFORMA")

    a = leer("/avance")

    assert (a["situacion"], a["completado_el"]) == ("COMPLETO", hace(2).isoformat())
    assert a["aviso"] == {
        "tipo": "ERROR_PLATAFORMA",
        "dia": hace(10).isoformat(),
        "cantidad": None,
        "falta_reconteo": False,
    }


# --- lista -----------------------------------------------------------------------------------------------


def test_un_domingo_quieto_con_el_reconteo_sin_cuadrar_frena(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    inicio(s, c, hace(1))
    medicion(s, c, hace(1))
    m = medicion(s, c, hace(0), "POR_EXPLICAR", diferencias=[RECONTEO], hubo_operacion=False)

    for pagina in (leer("/dias"), leer("/dias", resultado="POR_EXPLICAR")):
        item = por_dia(pagina)[hace(0).isoformat()]
        assert (item["resultado"], item["efecto"], item["numero"]) == ("POR_EXPLICAR", "DETIENE", None)
        assert (item["diferencias"], item["sin_causa"]) == (1, 1)

    causa(s, c, hace(0), m, RECONTEO, "ERROR_OPERACION")

    for pagina in (leer("/dias"), leer("/dias", resultado="EXPLICADO")):
        item = por_dia(pagina)[hace(0).isoformat()]
        assert (item["resultado"], item["efecto"], item["numero"]) == ("EXPLICADO", "NO_SUMA", None)
        assert item["sin_causa"] == 0
    assert leer("/dias", resultado="POR_EXPLICAR")["total"] == 0


def test_filtrar_y_paginar_no_cambian_ningun_numero(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    inicio(s, c, hace(3))
    for n in (3, 1, 0):
        medicion(s, c, hace(n))
    m = medicion(s, c, hace(2), "POR_EXPLICAR", diferencias=[LLEGADA])
    causa(s, c, hace(2), m, LLEGADA, "ERROR_IMILE")

    todos = leer("/dias")
    filtrados = leer("/dias", resultado="SIN_DIFERENCIAS")
    pagina = leer("/dias", posicion=1, limite=2)

    assert [i["dia"] for i in todos["items"]] == [hace(n).isoformat() for n in range(4)]
    assert [i["numero"] for i in todos["items"]] == [4, 3, 2, 1]
    assert (todos["total"], filtrados["total"], pagina["total"]) == (4, 3, 4)
    assert [i["numero"] for i in filtrados["items"]] == [4, 3, 1]
    assert pagina["items"] == todos["items"][1:3]


def test_en_espera_no_trae_cifras_y_marca_lo_que_cambio_despues(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    medicion(s, c, hace(2), "EN_ESPERA", contenido={"entregas_sin_hoja": 4})
    # Esperar y luego comparar no es haber cambiado.
    medicion(s, c, hace(1), "EN_ESPERA")
    medicion(s, c, hace(1), numero=2, motivo="ARCHIVO_ENTREGAS", contenido={"entregas_sin_hoja": 3})
    medicion(s, c, hace(0))
    medicion(s, c, hace(0), "POR_EXPLICAR", diferencias=[LLEGADA], numero=2, motivo="EVENTO_TARDIO")

    dias = por_dia(leer("/dias"))

    espera, comparado, cambiado = (dias[hace(n).isoformat()] for n in (2, 1, 0))
    assert [espera[k] for k in ("diferencias", "sin_causa", "entregas_sin_hoja")] == [None, None, None]
    assert (comparado["entregas_sin_hoja"], comparado["cambio_despues"]) == (3, False)
    assert (cambiado["cambio_despues"], cambiado["entregas_sin_hoja"]) == (True, None)


def test_las_consultas_no_crecen_con_el_numero_de_dias(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    inicio(s, c, hace(8))

    def consultas(ruta: str) -> int:
        sentencias: list[str] = []

        def contar(*args: Any) -> None:
            sentencias.append(args[2])

        conexion = s.connection()
        event.listen(conexion, "before_cursor_execute", contar)
        try:
            leer(ruta)
        finally:
            event.remove(conexion, "before_cursor_execute", contar)
        return len(sentencias)

    medicion(s, c, hace(0))
    antes = (consultas("/dias"), consultas("/avance"), consultas(f"/dias/{hace(0)}"))
    for n in range(1, 8):
        medicion(s, c, hace(n), "POR_EXPLICAR", diferencias=[LLEGADA])

    assert (consultas("/dias"), consultas("/avance"), consultas(f"/dias/{hace(0)}")) == antes


# --- detalle ---------------------------------------------------------------------------------------------


def test_un_dia_sin_medicion_es_404_y_una_fecha_mal_escrita_422(leer: Leer) -> None:
    assert leer(f"/dias/{hace(0)}", estado=404)["title"] == "CRUCE_DIA_NO_ENCONTRADO"
    leer("/dias/ayer", estado=422)
    leer("/dias/2026-13-01", estado=422)


def test_el_detalle_trae_archivos_comparacion_reconteo_y_lo_que_falta(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    importacion = s.execute(
        text(
            "insert into app.importaciones (cuenta_id, tipo, origen, sha256, nombre_archivo, ruta_storage,"
            " estado) values (:c, 'LLEGADA', 'CLI', :h, 'llegadas.xlsx', 'prueba/x', 'COMPLETADA')"
            " returning id"
        ),
        {"c": c, "h": uuid.uuid4().hex * 2},
    ).scalar_one()
    totales = {
        k: {"archivo": 3, "plataforma": 2, "propios": None if k == "PENDIENTES" else 1, "diferencias": 0}
        for k in ("PENDIENTES", "LLEGADAS", "ENTREGAS")
    }
    archivo = {
        "importacion_id": str(importacion),
        "tipo": "LLEGADA",
        "sha256": "b" * 64,
        "cargado_en": "2026-10-06T08:00:00-05:00",
    }
    m = medicion(
        s,
        c,
        hace(0),
        "POR_EXPLICAR",
        diferencias=[RECONTEO],
        contenido={
            "totales": totales,
            "archivos": [archivo],
            "cobertura": {"estado": "CUBIERTO", "faltan": []},
            "reconteo": "CON_DIFERENCIAS",
            "entregas_sin_hoja": 2,
        },
    )

    d = leer(f"/dias/{hace(0)}")

    assert (d["dia"], d["medicion_id"], d["resultado"]) == (hace(0).isoformat(), str(m), "POR_EXPLICAR")
    assert d["archivos"] == [
        {
            "importacion_id": str(importacion),
            "tipo": "LLEGADA",
            "nombre": "llegadas.xlsx",
            "cargado_en": "2026-10-06T13:00:00Z",
        }
    ]
    assert [f["concepto"] for f in d["comparacion"]] == ["LLEGADAS", "ENTREGAS", "PENDIENTES"]
    assert d["comparacion"][2] == {"concepto": "PENDIENTES", **totales["PENDIENTES"]}
    assert d["reconteo"] == {"estado": "CON_DIFERENCIAS", "diferencias": 1}
    assert (d["entregas_sin_hoja"], d["faltan"], d["midiendo"], d["error_plataforma"]) == (2, [], False, None)


def test_en_espera_dice_que_falta_y_si_se_esta_midiendo(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    medicion(
        s,
        c,
        hace(0),
        "EN_ESPERA",
        contenido={"cobertura": {"estado": "EN_ESPERA", "faltan": ["ENTREGAS"]}, "reconteo": None},
    )
    memoria = InMemoryConnector()
    with worker.app.replace_connector(memoria):
        assert worker.encolar_medicion(c, hace(0), "MANUAL")
    (job,) = memoria.jobs.values()
    assert leer(f"/dias/{hace(0)}")["midiendo"] is False
    s.execute(
        text(
            "insert into public.procrastinate_jobs (queue_name, task_name, lock, queueing_lock, args)"
            " values ('default', 'medir_cruce', :l, :q, '{}')"
        ),
        {"l": job["lock"], "q": job["queueing_lock"]},
    )
    medicion(s, c, hace(1), "EN_ESPERA")
    assert leer(f"/dias/{hace(1)}")["midiendo"] is False  # solo el día encolado

    d = leer(f"/dias/{hace(0)}")

    assert (d["faltan"], d["midiendo"], d["reconteo"], d["comparacion"]) == (["ENTREGAS"], True, None, [])
    assert (d["diferencias"], d["sin_causa"]) == (None, None)


def test_una_medicion_guardada_entre_las_dos_lecturas_no_rompe_la_lista(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    """El worker guarda la primera medición de un día y otra de uno ya medido mientras se arma la lista."""
    s, c = sesion_lucg, cuenta_imile
    medicion(s, c, hace(1), "SIN_DIFERENCIAS")
    leer_dias = consulta.dias_para_avance

    def leer_y_que_el_worker_guarde(*a: Any) -> Any:
        medicion(s, c, hace(0), "SIN_DIFERENCIAS")
        dias = leer_dias(*a)
        medicion(s, c, hace(1), "POR_EXPLICAR", diferencias=[LLEGADA], numero=2, motivo="MANUAL")
        return dias

    monkeypatch.setattr(consulta, "dias_para_avance", leer_y_que_el_worker_guarde)
    items = leer("/dias")["items"]

    assert [(i["dia"], i["resultado"], i["diferencias"]) for i in items] == [
        (hace(0).isoformat(), "SIN_DIFERENCIAS", 0),
        (hace(1).isoformat(), "SIN_DIFERENCIAS", 0),
    ]


@pytest.mark.parametrize(
    ("resultado", "cobertura", "esperado"),
    [
        ("EN_ESPERA", {"cobertura": {"estado": "CUBIERTO", "faltan": []}, "reconteo": "PENDIENTE"}, True),
        ("EN_ESPERA", {"cobertura": {"estado": "EN_ESPERA", "faltan": ["LLEGADA"]}, "reconteo": None}, False),
        ("EN_ESPERA", {}, False),
        ("SIN_DIFERENCIAS", {"cobertura": {"estado": "CUBIERTO", "faltan": []}}, False),
    ],
    ids=["solo-reconteo", "falta-archivo", "medicion-vieja", "comparado"],
)
def test_lista_detalle_y_avance_distinguen_la_espera_por_reconteo(
    leer: Leer,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    resultado: str,
    cobertura: dict[str, Any],
    esperado: bool,
) -> None:
    s, c = sesion_lucg, cuenta_imile
    inicio(s, c, hace(0))
    medicion(s, c, hace(0), resultado, contenido=cobertura)

    d = leer(f"/dias/{hace(0)}")
    assert d["falta_reconteo"] is esperado
    assert d["historial"][0]["falta_reconteo"] is esperado
    assert por_dia(leer("/dias"))[hace(0).isoformat()]["falta_reconteo"] is esperado
    aviso = leer("/avance")["aviso"]
    if resultado == "EN_ESPERA":
        assert (aviso["tipo"], aviso["falta_reconteo"]) == ("EN_ESPERA", esperado)
    else:
        assert aviso is None

    medicion(s, c, hace(0), numero=2)
    nueva = next(e for e in leer(f"/dias/{hace(0)}")["historial"] if e["resultado_anterior"])
    assert (nueva["falta_reconteo"], nueva["faltaba_reconteo"]) == (False, esperado)


def test_una_medicion_anterior_sin_las_claves_nuevas_se_lee(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    medicion(sesion_lucg, cuenta_imile, hace(0), contenido={})

    d = leer(f"/dias/{hace(0)}")

    assert (d["archivos"], d["comparacion"], d["faltan"], d["reconteo"]) == ([], [], [], None)
    assert d["entregas_sin_hoja"] is None


def test_el_historial_guarda_lo_anterior_con_su_resultado_motivo_y_autor(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    otra: Llave = ("GUIA-M", "LLEGADAS", "ARCHIVO_SIN_PLATAFORMA")
    medicion(s, c, hace(0), "EN_ESPERA")
    m = medicion(
        s, c, hace(0), "POR_EXPLICAR", diferencias=[LLEGADA, otra], numero=2, motivo="ARCHIVO_LLEGADA"
    )
    lote = uuid.uuid4()
    primera = causa(s, c, hace(0), m, LLEGADA, "ERROR_PLATAFORMA", lote=lote)
    causa(s, c, hace(0), m, otra, "ERROR_PLATAFORMA", lote=lote)
    causa(s, c, hace(0), m, LLEGADA, "ERROR_IMILE", reemplaza=primera)
    corregir_error(s, c, hace(0))

    h = leer(f"/dias/{hace(0)}")["historial"]

    assert [e["tipo"] for e in h] == [
        "ERROR_CORREGIDO",
        "CAUSA_CORREGIDA",
        "CAUSA_ANOTADA",
        "MEDICION",
        "MEDICION",
    ]
    corregido, correccion, anotada, nueva, vieja = h
    assert corregido["nota"] == "Se arregló la derivación" and corregido["autor"]
    assert (correccion["guia"], correccion["nota"]) == ("GUIA-L", "Motivo de la corrección")
    assert correccion["causa_anterior"]["codigo"] == "ERROR_PLATAFORMA"
    assert correccion["causa"] == {"codigo": "ERROR_IMILE", "nombre": "Error en el archivo de IMILE"}
    assert (anotada["cantidad"], anotada["causa"]["codigo"]) == (2, "ERROR_PLATAFORMA")
    assert (anotada["nota"], bool(anotada["autor"])) == ("Nota de la prueba", True)
    assert (nueva["resultado"], nueva["resultado_anterior"]) == ("POR_EXPLICAR", "EN_ESPERA")
    assert nueva["motivo_medicion"] == "ARCHIVO_LLEGADA"
    assert (vieja["resultado"], vieja["resultado_anterior"], vieja["autor"]) == ("EN_ESPERA", None, None)


@pytest.mark.parametrize(
    ("rol", "acciones"), [("coordinador", []), ("superadministrador", ["MARCAR_ERROR_CORREGIDO"])]
)
def test_marcar_el_error_corregido_solo_lo_ofrece_al_superadministrador(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID, rol: str, acciones: list[str]
) -> None:
    s, c = sesion_lucg, cuenta_imile
    m = medicion(s, c, hace(0), "POR_EXPLICAR", diferencias=[LLEGADA])
    causa(s, c, hace(0), m, LLEGADA, "ERROR_PLATAFORMA")

    d = leer(f"/dias/{hace(0)}", rol=rol)

    assert d["error_plataforma"] == {"corregido_en": None}
    assert d["acciones_permitidas"] == acciones
    corregir_error(s, c, hace(0))
    assert leer(f"/dias/{hace(0)}", rol=rol)["acciones_permitidas"] == []


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_sin_permiso_403(leer: Leer, rol: str) -> None:
    for ruta in ("/avance", "/dias", f"/dias/{hace(0)}"):
        leer(ruta, rol=rol, estado=403)
