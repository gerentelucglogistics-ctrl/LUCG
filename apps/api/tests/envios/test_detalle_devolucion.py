"""Devolución en `GET /envios/{envio_id}` (fase 4.1; D-05, C8; T-4.1-12, T-4.1-13).

Los datos se siembran en `sesion_lucg` y se leen por HTTP con cada rol: coordinación y bodega (con
`devoluciones.ver`) ven la tarjeta; el repartidor y la cuenta, no. Quién recibió y la observación, solo
coordinación (`devoluciones.confirmar`).
"""

import uuid
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.consulta import devolucion_de
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import Actores, nuevo_evento
from tests.fabricas import crear_cuenta
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_devoluciones import cancelar_por_devolver, sembrar_lote, sembrar_por_devolver
from tests.fabricas_rutas import crear_actores_rutas
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador, operacion_de
from tests.novedades.ayudas_consola import devuelto

#: Observación que siembra la fábrica con el motivo OTRO.
OBSERVACION = "Preparación de prueba"
RECIBIO = "Marta Receptora Ficticia"
FECHA = date(2026, 12, 20)

Cabeceras = Callable[..., dict[str, str]]
Leer = Callable[..., dict[str, Any]]


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def leer(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> Leer:
    def _leer(envio_id: uuid.UUID, rol: str = "coordinador", **kw: Any) -> dict[str, Any]:
        r = api_lectura.get(f"/api/v1/envios/{envio_id}", headers=cabeceras_lectura([rol], **kw))
        assert r.status_code == 200, r.text
        cuerpo: dict[str, Any] = r.json()
        return cuerpo

    return _leer


def _envio(s: Session, actores: Actores, n: int = 1) -> EnvioBultos:
    return crear_envio_bultos(s, crear_cuenta(s), n=n, actores=actores)


def _cuenta_de(s: Session, e: EnvioBultos) -> uuid.UUID:
    cuenta: uuid.UUID = s.execute(
        text("select cuenta_id from app.envios where id = :e"), {"e": e.envio_id}
    ).scalar_one()
    return cuenta


def _nombre(s: Session, usuario: uuid.UUID) -> str:
    nombre: str = s.execute(
        text("select nombre from app.usuarios where id = :u"), {"u": usuario}
    ).scalar_one()
    return nombre


def _lote(s: Session, lote: uuid.UUID) -> tuple[uuid.UUID, int]:
    numero = s.execute(
        text("select numero from app.lotes_devolucion where id = :l"), {"l": lote}
    ).scalar_one()
    return lote, numero


def _recibir(
    s: Session, actores: Actores, e: EnvioBultos, lote: uuid.UUID, bulto: uuid.UUID, nombre: str
) -> None:
    """Recibo del bulto con su DEVUELTO, como los dejará la ruta del recibo (ADR-035 §7)."""
    contexto_coordinador(s)
    _, numero = _lote(s, lote)
    recibo = s.execute(
        text(
            "insert into app.recibos_devolucion (cuenta_id, lote_id, recibio_nombre, fecha_recibo,"
            " archivo_ruta, archivo_sha256, archivo_mime, registrado_por, registrado_en)"
            " select cuenta_id, id, :n, :f, 'prueba/acta.pdf', repeat('0', 64), 'application/pdf', :u,"
            " clock_timestamp()"
            " from app.lotes_devolucion where id = :l returning id"
        ),
        {"l": lote, "n": nombre, "f": FECHA, "u": actores["coordinador"]},
    ).scalar_one()
    s.execute(
        text(
            "insert into app.recibo_devolucion_bultos (cuenta_id, recibo_id, lote_id, bulto_id)"
            " select cuenta_id, :r, :l, :b from app.lotes_devolucion where id = :l"
        ),
        {"r": recibo, "l": lote, "b": bulto},
    )
    registrar_evento(
        s,
        nuevo_evento(
            TipoEvento.DEVUELTO,
            ActorTipo.USUARIO,
            actor_id=actores["coordinador"],
            envio_id=e.envio_id,
            bulto_id=bulto,
            hora_dispositivo=None,
            payload={
                "lote_id": str(lote),
                "lote_numero": numero,
                "recibo_id": str(recibo),
                "fecha_recibo": FECHA.isoformat(),
            },
        ),
    )


def _eventos(cuerpo: dict[str, Any], tipo: str) -> list[dict[str, Any]]:
    return [ev for ev in cuerpo["eventos"] if ev["tipo"] == tipo]


def test_sin_decision(sesion_lucg: Session, actores: Actores, leer: Leer) -> None:
    e = _envio(sesion_lucg, actores)
    d = leer(e.envio_id)
    assert (d["por_devolver"], d["acciones_devolucion"], d["devolucion"]) == (False, ["DEVOLVER"], None)


@pytest.mark.parametrize("rol", ["coordinador", "bodega"])
def test_por_devolver(sesion_lucg: Session, actores: Actores, leer: Leer, rol: str) -> None:
    s = sesion_lucg
    e = _envio(s, actores)
    sembrar_por_devolver(s, e.envio_id, actores["coordinador"], "OTRO")

    d = leer(e.envio_id, rol)
    assert (d["por_devolver"], d["acciones_devolucion"]) == (True, ["CANCELAR"])
    tarjeta = d["devolucion"]
    assert tarjeta.pop("decidido_en")
    assert tarjeta == {
        "estado": "POR_DEVOLVER",
        "motivo": "Otro motivo",
        "motivo_crc": "Otros",
        "observacion": OBSERVACION if rol == "coordinador" else None,
        "decidido_por_nombre": _nombre(s, actores["coordinador"]),
        "lote_id": None,
        "lote_numero": None,
        "salida_en": None,
        "recibido_por": None,
        "fecha_recibo": None,
    }


def test_motivo_del_intento_con_su_motivo_crc(sesion_lucg: Session, leer: Leer) -> None:
    s = sesion_lucg
    operacion = operacion_de(crear_actores_rutas(s))
    e = devuelto(s, operacion, crear_cuenta(s))
    s.execute(
        text(
            "insert into app.devoluciones (cuenta_id, envio_id, motivo_origen, causa_codigo, decidido_por)"
            " select cuenta_id, id, 'INTENTO', 'RECHAZADO', :u from app.envios where id = :e"
        ),
        {"e": e.envio_id, "u": operacion["coordinador"]},
    )
    tarjeta = leer(e.envio_id)["devolucion"]
    assert (tarjeta["motivo"], tarjeta["motivo_crc"]) == ("Rechazado", "Rehusado")


def test_cancelada_no_sale(sesion_lucg: Session, actores: Actores, leer: Leer) -> None:
    s = sesion_lucg
    e = _envio(s, actores)
    decision = sembrar_por_devolver(s, e.envio_id, actores["coordinador"])
    cancelar_por_devolver(s, decision, actores["coordinador"])
    d = leer(e.envio_id)
    assert (d["por_devolver"], d["acciones_devolucion"], d["devolucion"]) == (False, ["DEVOLVER"], None)


def test_con_lote_salida_y_recibos_parciales(sesion_lucg: Session, actores: Actores, leer: Leer) -> None:
    s = sesion_lucg
    e = _envio(s, actores, n=2)
    lote = sembrar_lote(s, _cuenta_de(s, e), e.bultos, "CON_SALIDA", actor=actores["coordinador"])
    _, numero = _lote(s, lote)

    antes = leer(e.envio_id)
    assert (antes["por_devolver"], antes["acciones_devolucion"]) == (False, [])
    tarjeta = antes["devolucion"]
    assert (tarjeta["estado"], tarjeta["lote_id"], tarjeta["lote_numero"]) == ("EN_LOTE", str(lote), numero)
    assert tarjeta["salida_en"] and tarjeta["recibido_por"] is None and tarjeta["fecha_recibo"] is None

    _recibir(s, actores, e, lote, e.bultos[0], "Primer Receptor Ficticio")
    _recibir(s, actores, e, lote, e.bultos[1], RECIBIO)
    d = leer(e.envio_id)
    tarjeta = d["devolucion"]
    assert (tarjeta["recibido_por"], tarjeta["fecha_recibo"]) == (RECIBIO, FECHA.isoformat())
    devueltos = _eventos(d, "DEVUELTO")
    assert [ev["recibio_nombre"] for ev in devueltos] == ["Primer Receptor Ficticio", RECIBIO]
    assert all(RECIBIO not in str(ev["payload"]) for ev in devueltos)
    assert all(ev["recibio_nombre"] is None for ev in _eventos(d, "LOTE_DEVOLUCION"))


@pytest.mark.parametrize("rol", ["superadministrador", "coordinador", "bodega"])
def test_quien_recibio_y_la_observacion_solo_con_el_permiso_de_confirmar(
    sesion_lucg: Session, actores: Actores, leer: Leer, rol: str
) -> None:
    """ADR-035 §7, T-4.1-37: la misma regla que la ficha del lote. La fecha del recibo sí la ve bodega."""
    s = sesion_lucg
    e = _envio(s, actores)
    sembrar_por_devolver(s, e.envio_id, actores["coordinador"], "OTRO")
    lote = sembrar_lote(s, _cuenta_de(s, e), e.bultos, "CON_SALIDA", actor=actores["coordinador"])
    _recibir(s, actores, e, lote, e.bultos[0], RECIBIO)

    d = leer(e.envio_id, rol)
    ve = rol != "bodega"
    tarjeta, [devuelto_] = d["devolucion"], _eventos(d, "DEVUELTO")
    assert (tarjeta["recibido_por"], tarjeta["observacion"]) == (
        (RECIBIO, OBSERVACION) if ve else (None, None)
    )
    assert devuelto_["recibio_nombre"] == (RECIBIO if ve else None)
    assert (RECIBIO in str(d), OBSERVACION in str(d)) == (ve, ve)
    assert tarjeta["fecha_recibo"] == devuelto_["payload"]["fecha_recibo"] == FECHA.isoformat()


@pytest.mark.parametrize("rol", ["repartidor", "administrador"])
def test_sin_permiso_no_ve_la_devolucion(
    sesion_lucg: Session, actores: Actores, leer: Leer, rol: str
) -> None:
    """T-4.1-12: repartidor y cuenta no reciben la tarjeta, las acciones, la observación ni el receptor."""
    s = sesion_lucg
    e = _envio(s, actores, n=2)
    sembrar_por_devolver(s, e.envio_id, actores["coordinador"], "OTRO")
    cuenta = {"org_tipo": "cuenta", "org_id": _cuenta_de(s, e)} if rol == "administrador" else {}
    marcado = leer(e.envio_id, rol, **cuenta)
    assert (marcado["por_devolver"], marcado["acciones_devolucion"], marcado["devolucion"]) == (
        False,
        [],
        None,
    )

    contexto_coordinador(s)
    lote = sembrar_lote(s, _cuenta_de(s, e), e.bultos, "CON_SALIDA", actor=actores["coordinador"])
    _recibir(s, actores, e, lote, e.bultos[0], RECIBIO)
    d = leer(e.envio_id, rol, **cuenta)
    assert (d["por_devolver"], d["acciones_devolucion"], d["devolucion"]) == (False, [], None)
    assert all(ev["recibio_nombre"] is None for ev in d["eventos"])
    assert RECIBIO not in str(d) and OBSERVACION not in str(d)

    (en_lote, _), (devuelto_,) = _eventos(d, "LOTE_DEVOLUCION"), _eventos(d, "DEVUELTO")
    for ev in (en_lote, devuelto_):
        assert ev["payload"]["lote_numero"]
        # T-4.1-13: los ids del lote y del recibo son internos.
        internos = {"lote_id", "recibo_id"} & set(ev["payload"])
        assert bool(internos) == (rol == "repartidor")
    assert en_lote["payload"]["motivo"] == "Otro motivo"


def test_motivo_congelado_en_el_evento_manda_sobre_el_catalogo() -> None:
    """Regla 8: con el lote cerrado se muestra lo que quedó en LOTE_DEVOLUCION, aunque el catálogo cambie."""
    fila = {
        "motivo_origen": "CATALOGO",
        "codigo": "DANADO",
        "nombre": "Nombre editado después",
        "alias": [],
        "congelado": {"motivo": "Bulto dañado", "motivo_crc": "Otros"},
        "recibo": None,
    }
    assert devolucion_de(fila) == {"motivo": "Bulto dañado", "motivo_crc": "Otros"}
