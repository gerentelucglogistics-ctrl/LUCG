"""Proponer, decidir y cancelar una devolución por envío (fase 4.1; D-01..D-04, D-06; ADR-035 §1 y §2).

Por HTTP con las cabeceras por rol y la sesión que se revierte. Los envíos se arman con eventos reales; el
lote, con `tests/fabricas_devoluciones.py`.
"""

import json
import uuid
from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.devoluciones import decisiones
from app.modules.envios.devolucion import ADMITE_DEVOLVER
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.asignacion import leer_para_asignar
from tests.envios.conftest import UBICACION, Actores, de_usuario, hoja_de
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_devoluciones import sembrar_lote
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras, principal
from tests.novedades.ayudas_consola import cuenta, devuelto

E = EstadoOperativo
URL = "/api/v1/devoluciones/envios"
CANCELACION = {"motivo": "El destinatario volvió a pedir la entrega"}
SOLICITADO = {"motivo_codigo": "SOLICITADO_POR_CUENTA"}

Post = Callable[..., httpx.Response]


@pytest.fixture
def decidir(api: TestClient, cabeceras: Cabeceras) -> Post:
    def _decidir(
        envio: uuid.UUID, cuerpo: dict[str, str] | None = None, *, rol: str = "coordinador", clave: str = ""
    ) -> httpx.Response:
        r: httpx.Response = api.post(
            f"{URL}/{envio}",
            json=SOLICITADO if cuerpo is None else cuerpo,
            headers=cabeceras(rol, clave),
        )
        return r

    return _decidir


@pytest.fixture
def cancelar(api: TestClient, cabeceras: Cabeceras) -> Post:
    def _cancelar(envio: uuid.UUID, *, rol: str = "coordinador", clave: str = "") -> httpx.Response:
        r: httpx.Response = api.post(
            f"{URL}/{envio}/cancelacion", json=CANCELACION, headers=cabeceras(rol, clave)
        )
        return r

    return _cancelar


@pytest.fixture
def proponer(api: TestClient, cabeceras: Cabeceras) -> Post:
    def _proponer(envio: uuid.UUID, *, rol: str = "coordinador") -> httpx.Response:
        r: httpx.Response = api.get(f"{URL}/{envio}/propuesta", headers=cabeceras(rol, None))
        return r

    return _proponer


def _envio(
    s: Session,
    actores: Actores,
    *,
    n: int = 1,
    estado: E = E.RECIBIDO_BODEGA,
    cuenta_id: uuid.UUID | None = None,
) -> EnvioBultos:
    contexto_coordinador(s)
    return crear_envio_bultos(s, cuenta_id or cuenta(s), n=n, estado=estado, actores=actores)


def _corregir(s: Session, actores: Actores, e: EnvioBultos, bulto: uuid.UUID, estado: E) -> None:
    contexto_coordinador(s)
    payload = {
        "motivo": "Preparación de la prueba",
        "estado_destino": estado.value,
        "custodia": {"tipo": "BODEGA", "id": str(UBICACION)},
    }
    ev = de_usuario(actores, TipoEvento.CORRECCION, envio_id=e.envio_id, bulto_id=bulto, payload=payload)
    registrar_evento(s, ev)


def _eventos(s: Session) -> int:
    total: int = s.execute(text("select count(*) from app.eventos")).scalar_one()
    return total


def _decisiones(s: Session, envio: uuid.UUID) -> list[str]:
    contexto_coordinador(s)
    filas = s.execute(
        text("select estado from app.devoluciones where envio_id = :e order by decidido_en, estado"),
        {"e": envio},
    )
    return list(filas.scalars())


def _auditoria(s: Session, objeto_id: str) -> list[dict[str, object]]:
    s.execute(text("reset role"))
    try:
        filas = s.execute(
            text("select * from app.auditoria where objeto_id = :i order by accion desc"), {"i": objeto_id}
        ).mappings()
        return [dict(f) for f in filas]
    finally:
        s.execute(text("set local role lucg_api"))


def _titulo(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json()["title"]


# --- decidir ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("estado", sorted(ADMITE_DEVOLVER))
def test_decidir_desde_cada_estado_devolvible_sin_eventos(
    sesion_lucg: Session, actores: Actores, decidir: Post, estado: str
) -> None:
    """D-01, D-02: queda por devolver sin evento ni cambio de estado."""
    s = sesion_lucg
    e = _envio(s, actores, estado=E(estado))
    antes = _eventos(s)
    r = decidir(e.envio_id)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["envio_id"], cuerpo["estado"]) == (str(e.envio_id), "POR_DEVOLVER")
    assert (cuerpo["motivo"], cuerpo["motivo_crc"]) == ("Solicitado por la cuenta", "Otros")
    assert cuerpo["cancelado_en"] is None
    assert _eventos(s) == antes
    assert (
        s.execute(text("select estado::text from app.bultos where id = :b"), {"b": e.bultos[0]}).scalar_one()
        == estado
    )


def test_sin_bultos_devolvibles_409(sesion_lucg: Session, actores: Actores, decidir: Post) -> None:
    e = _envio(sesion_lucg, actores, estado=E.ENTREGADO)
    assert _titulo(decidir(e.envio_id)) == (409, "NO_DEVOLVIBLE")
    assert _decisiones(sesion_lucg, e.envio_id) == []


def test_segunda_decision_409(sesion_lucg: Session, actores: Actores, decidir: Post) -> None:
    e = _envio(sesion_lucg, actores)
    assert decidir(e.envio_id).status_code == 200
    assert _titulo(decidir(e.envio_id)) == (409, "YA_POR_DEVOLVER")
    # Ya decidido gana sobre lo que le falte al cuerpo.
    assert _titulo(decidir(e.envio_id, {})) == (409, "YA_POR_DEVOLVER")
    assert _decisiones(sesion_lucg, e.envio_id) == ["POR_DEVOLVER"]


def test_el_indice_unico_tambien_es_ya_por_devolver(
    sesion_lucg: Session, actores: Actores, decidir: Post, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T-4.1-10: si la lectura no la viera, `devoluciones_una_vigente` la rechaza igual."""
    e = _envio(sesion_lucg, actores)
    assert decidir(e.envio_id).status_code == 200
    monkeypatch.setattr(decisiones, "por_devolver", lambda s, envio: False)
    assert _titulo(decidir(e.envio_id)) == (409, "YA_POR_DEVOLVER")


def test_reenvio_con_la_misma_clave(sesion_lucg: Session, actores: Actores, decidir: Post) -> None:
    e = _envio(sesion_lucg, actores)
    clave = str(uuid.uuid4())
    primera = decidir(e.envio_id, clave=clave)
    segunda = decidir(e.envio_id, clave=clave)
    assert (segunda.status_code, segunda.json()) == (200, primera.json())
    otra = decidir(e.envio_id, {"motivo_codigo": "DANADO"}, clave=clave)
    assert _titulo(otra) == (422, "IDEMPOTENCY_KEY_REUTILIZADA")
    assert _decisiones(sesion_lucg, e.envio_id) == ["POR_DEVOLVER"]


@pytest.mark.parametrize(
    ("cuerpo", "codigo", "campo"),
    [
        ({}, "MOTIVO_REQUERIDO", "motivo_codigo"),
        ({"motivo_codigo": "NO_EXISTE"}, "MOTIVO_INVALIDO", "motivo_codigo"),
        ({"motivo_codigo": "OTRO"}, "OBSERVACION_REQUERIDA", "observacion"),
        ({"motivo_codigo": "OTRO", "observacion": "   "}, "OBSERVACION_REQUERIDA", "observacion"),
    ],
)
def test_motivo_sin_intento(
    sesion_lucg: Session, actores: Actores, decidir: Post, cuerpo: dict[str, str], codigo: str, campo: str
) -> None:
    """D-04: sin intento fallido se elige del catálogo y OTRO exige observación."""
    e = _envio(sesion_lucg, actores)
    r = decidir(e.envio_id, cuerpo)
    assert _titulo(r) == (422, codigo)
    assert r.json()["extra"] == {"campo": campo}
    assert _decisiones(sesion_lucg, e.envio_id) == []


def test_otro_con_observacion_no_la_audita_ni_la_devuelve(
    sesion_lucg: Session, actores: Actores, decidir: Post
) -> None:
    """T-4.1-11: la observación queda solo en la tabla de la decisión."""
    s = sesion_lucg
    e = _envio(s, actores)
    observacion = "Llamar a la vecina Rosa al 3001234567"
    r = decidir(e.envio_id, {"motivo_codigo": "OTRO", "observacion": observacion})
    assert r.status_code == 200, r.text
    assert (r.json()["motivo"], r.json()["motivo_crc"]) == ("Otro motivo", "Otros")
    assert observacion not in r.text
    [fila] = _auditoria(s, r.json()["id"])
    assert (fila["accion"], fila["actor_id"]) == ("DEVOLUCION_DECIDIDA", actores["coordinador"])
    assert fila["valor_nuevo"] == {
        "envio_id": str(e.envio_id),
        "motivo_origen": "CATALOGO",
        "motivo_codigo": "OTRO",
    }
    assert observacion not in json.dumps(fila, default=str)
    guardado = s.execute(
        text("select observacion from app.devoluciones where id = :d"), {"d": r.json()["id"]}
    ).scalar_one()
    assert guardado == observacion


def test_con_intento_el_motivo_es_la_causa(sesion_lucg: Session, actores: Actores, decidir: Post) -> None:
    """D-04: el motivo sale del último intento; otro motivo_codigo se rechaza, no se ignora."""
    s = sesion_lucg
    e = devuelto(s, actores, cuenta(s))
    assert _titulo(decidir(e.envio_id, SOLICITADO)) == (422, "MOTIVO_INVALIDO")
    assert _decisiones(s, e.envio_id) == []
    r = decidir(e.envio_id, {})
    assert r.status_code == 200, r.text
    assert (r.json()["motivo"], r.json()["motivo_crc"]) == ("Destinatario ausente", "No reclamado")
    fila = s.execute(
        text("select motivo_origen, causa_codigo, motivo_codigo from app.devoluciones where id = :d"),
        {"d": r.json()["id"]},
    ).one()
    assert tuple(fila) == ("INTENTO", "AUSENTE", None)


# --- proponer ---------------------------------------------------------------------------------------------


def test_propuesta_entran_los_de_bodega(sesion_lucg: Session, actores: Actores, proponer: Post) -> None:
    """D-03: con 2 entregados y 1 en bodega, entra 1 y no entran 2."""
    s = sesion_lucg
    e = _envio(s, actores, n=3)
    for bulto in e.bultos[:2]:
        _corregir(s, actores, e, bulto, E.ENTREGADO)
    r = proponer(e.envio_id)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["total_bultos"] == 3
    assert p["bultos_que_entran"] == [
        {
            "bulto_id": str(e.bultos[2]),
            "codigo_mostrado": e.codigos[2],
            "posicion": "3 de 3",
            "estado": "RECIBIDO_BODEGA",
        }
    ]
    assert [(b["bulto_id"], b["estado"]) for b in p["bultos_que_no"]] == [
        (str(b), "ENTREGADO") for b in e.bultos[:2]
    ]
    assert p["guia"] and p["cuenta"].startswith("Cuenta novedades")
    assert p["motivo_derivado"] is None and p["lote"] is None
    assert [(m["codigo"], m["exige_observacion"]) for m in p["motivos"]] == [
        ("DANADO", False),
        ("FUERA_COBERTURA", False),
        ("SOLICITADO_POR_CUENTA", False),
        ("OTRO", True),
    ]


def test_propuesta_con_intento_y_lote_abierto(sesion_lucg: Session, actores: Actores, proponer: Post) -> None:
    s = sesion_lucg
    cuenta_id = cuenta(s)
    e = devuelto(s, actores, cuenta_id)
    assert proponer(e.envio_id).json()["motivo_derivado"] == {
        "motivo": "Destinatario ausente",
        "motivo_crc": "No reclamado",
        "texto": "Destinatario ausente · CRC: No reclamado",
    }
    contexto_coordinador(s)
    lote = sembrar_lote(s, cuenta_id, e.bultos)
    numero = s.execute(
        text("select numero from app.lotes_devolucion where id = :l"), {"l": lote}
    ).scalar_one()
    assert proponer(e.envio_id).json()["lote"] == {"id": str(lote), "numero": numero}


# --- cancelar ---------------------------------------------------------------------------------------------


def test_cancelar_quita_del_lote_abierto_y_vuelve_a_su_situacion(
    sesion_lucg: Session, actores: Actores, decidir: Post, cancelar: Post
) -> None:
    """D-06: sale del lote abierto (los demás se quedan); después se asigna y se decide otra vez."""
    s = sesion_lucg
    cuenta_id = cuenta(s)
    e = _envio(s, actores, n=2, estado=E.DISPONIBLE_ASIGNACION, cuenta_id=cuenta_id)
    otro = _envio(s, actores, cuenta_id=cuenta_id)
    antes = _eventos(s)
    assert decidir(e.envio_id).status_code == 200
    contexto_coordinador(s)
    lote = sembrar_lote(s, cuenta_id, [e.bultos[0], *otro.bultos])

    clave = str(uuid.uuid4())
    r = cancelar(e.envio_id, clave=clave)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "CANCELADA" and r.json()["cancelado_en"]
    assert r.json()["motivo"] == "Solicitado por la cuenta"
    assert cancelar(e.envio_id, clave=clave).json() == r.json()
    assert _eventos(s) == antes

    contexto_coordinador(s)
    quedan = s.execute(
        text("select bulto_id from app.lote_devolucion_bultos where lote_id = :l"), {"l": lote}
    ).scalars()
    assert list(quedan) == otro.bultos
    assert (
        s.execute(
            text("select motivo_cancelacion from app.devoluciones where id = :d"), {"d": r.json()["id"]}
        ).scalar_one()
        == CANCELACION["motivo"]
    )
    [_, cancelada] = _auditoria(s, r.json()["id"])  # DECIDIDA y después CANCELADA
    assert cancelada["accion"] == "DEVOLUCION_CANCELADA"
    assert cancelada["valor_nuevo"] == {
        "envio_id": str(e.envio_id),
        "estado": "CANCELADA",
        "bultos_quitados": 1,
    }

    codigo = e.codigos[0]
    contexto_coordinador(s)
    hoja = hoja_de(s, actores["repartidor"]).id
    lectura = leer_para_asignar(s, principal(actores, "coordinador"), hoja, codigo=codigo)
    assert lectura.resultado == "ASIGNABLE"
    assert decidir(e.envio_id).status_code == 200
    assert sorted(_decisiones(s, e.envio_id)) == ["CANCELADA", "POR_DEVOLVER"]


def test_cancelar_aunque_la_decision_ya_no_rija(
    sesion_lucg: Session, actores: Actores, decidir: Post, cancelar: Post
) -> None:
    """Todos los bultos salieron por otra vía: la fila sigue POR_DEVOLVER y se puede cancelar."""
    s = sesion_lucg
    e = _envio(s, actores)
    assert decidir(e.envio_id).status_code == 200
    _corregir(s, actores, e, e.bultos[0], E.ENTREGADO)
    r = cancelar(e.envio_id)
    assert r.status_code == 200, r.text
    assert _decisiones(s, e.envio_id) == ["CANCELADA"]


def test_cancelar_sin_decision_409(sesion_lucg: Session, actores: Actores, cancelar: Post) -> None:
    e = _envio(sesion_lucg, actores)
    assert _titulo(cancelar(e.envio_id)) == (409, "NO_POR_DEVOLVER")


def test_cancelar_con_el_lote_cerrado_409(sesion_lucg: Session, actores: Actores, cancelar: Post) -> None:
    s = sesion_lucg
    cuenta_id = cuenta(s)
    e = _envio(s, actores, cuenta_id=cuenta_id)
    sembrar_lote(s, cuenta_id, e.bultos, "CERRADO")
    assert _titulo(cancelar(e.envio_id)) == (409, "NO_POR_DEVOLVER")


@pytest.mark.parametrize("motivo", ["corto", "   corto   ", "x" * 501])
def test_cancelar_exige_motivo_de_10_a_500(
    sesion_lucg: Session, actores: Actores, api: TestClient, cabeceras: Cabeceras, motivo: str
) -> None:
    e = _envio(sesion_lucg, actores)
    r = api.post(f"{URL}/{e.envio_id}/cancelacion", json={"motivo": motivo}, headers=cabeceras("coordinador"))
    assert r.status_code == 422


# --- permisos y envío inexistente -------------------------------------------------------------------------


def test_bodega_403_en_las_tres_rutas(
    sesion_lucg: Session, actores: Actores, proponer: Post, decidir: Post, cancelar: Post
) -> None:
    """T-4.1-09."""
    e = _envio(sesion_lucg, actores)
    respuestas = [
        proponer(e.envio_id, rol="bodega"),
        decidir(e.envio_id, rol="bodega"),
        cancelar(e.envio_id, rol="bodega"),
    ]
    assert [r.status_code for r in respuestas] == [403, 403, 403]


def test_envio_inexistente_404_en_las_tres_rutas(
    sesion_lucg: Session, proponer: Post, decidir: Post, cancelar: Post
) -> None:
    envio = uuid.uuid4()
    for r in (proponer(envio), decidir(envio), cancelar(envio)):
        assert _titulo(r) == (404, "ENVIO_NO_ENCONTRADO")
