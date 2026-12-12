"""Payloads de los eventos de ruta en registrar_evento (fase 3.1; ADR-029 §3, D-17; Pitfalls 5, 6 y 12).

Los valida `_validar_rutas` en el servicio (no la derivación), después de `_validar_bodega` y antes del
custodio, según el origen de cada bulto. Un rechazo no deja evento, ni cambia la proyección, ni escribe
auditoría, y su mensaje no lleva los uuids recibidos. Todo corre en la transacción de `sesion_lucg` y se
revierte.
"""

import re
import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.envios.errores import HojaCerrada, HojaInvalida, ZonaRequerida
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.envios.conftest import (
    UBICACION,
    Actores,
    HojaPrueba,
    bultos_detalle,
    comparar_con_derivacion,
    de_usuario,
    envio_dos_bultos,
    hoja_de,
    payload_bodega,
    payload_rutas,
    zona_de_catalogo,
)
from tests.fabricas import crear_cuenta
from tests.fabricas_rutas import crear_hoja, crear_repartidor_con_usuario, vehiculo_apto

E = EstadoOperativo
T = TipoEvento
MOTIVO = "Preparación de la prueba de rutas"
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

_HOJA = text(
    "select h.id, h.numero, h.fecha, r.nombre, v.placa, h.vehiculo_id, h.repartidor_id"
    " from app.hojas_ruta h join app.repartidores r on r.id = h.repartidor_id"
    " join app.vehiculos v on v.id = h.vehiculo_id where h.id = :h"
)


# --- ayudas --------------------------------------------------------------------------------------------


def _hoja_nueva(s: Session, estado: str = "ABIERTA", fecha_en: int = 0) -> HojaPrueba:
    """Hoja de un repartidor nuevo (usuario, ficha y vehículo apto), en el estado y la fecha pedidos."""
    rep = crear_repartidor_con_usuario(s)
    vehiculo = vehiculo_apto(s, conductores=[rep.repartidor_id])
    hoja = crear_hoja(
        s,
        repartidor_id=rep.repartidor_id,
        vehiculo_id=vehiculo,
        estado=estado,
        fecha=hoy_bogota() + timedelta(days=fecha_en),
    )
    return HojaPrueba(*s.execute(_HOJA, {"h": hoja}).one())


def _foto(s: Session, envio_id: uuid.UUID) -> tuple[Any, ...]:
    """Eventos del envío, fila del envío y de sus bultos y filas de auditoría: un rechazo no cambia nada."""
    return tuple(
        s.execute(
            text(
                "select (select count(*) from app.eventos where envio_id = :e),"
                " (select to_jsonb(e)::text from app.envios e where e.id = :e),"
                " (select jsonb_agg(to_jsonb(b) order by b.codigo, b.id)::text from app.bultos b"
                " where b.envio_id = :e),"
                " (select count(*) from app.auditoria)"
            ),
            {"e": envio_id},
        ).one()
    )


def _rechaza(s: Session, envio_id: uuid.UUID, ev: Any, error: type[ErrorDominio]) -> ErrorDominio:
    """El evento falla con `error`, sin rastro y con un mensaje sin uuids (T-3.1-25)."""
    antes = _foto(s, envio_id)
    with pytest.raises(error) as info:
        registrar_evento(s, ev)
    assert _foto(s, envio_id) == antes, "el rechazo cambió algo"
    assert not _UUID.search(info.value.detalle), "el mensaje lleva un uuid"
    for valor in ev.payload.values():
        assert str(valor) not in info.value.detalle
    return info.value


def _codigo(err: ErrorDominio) -> tuple[str, int]:
    return err.codigo, err.status


def _disponible(s: Session, actores: Actores) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """Envío de dos bultos clasificado (DISPONIBLE_ASIGNACION, con zona)."""
    envio, bultos = envio_dos_bultos(s, crear_cuenta(s))
    payload = payload_bodega(T.CLASIFICADO, zona_de_catalogo(s))
    registrar_evento(s, de_usuario(actores, T.CLASIFICADO, envio_id=envio, payload=payload))
    return envio, bultos


def _corregir(
    s: Session, actores: Actores, envio_id: uuid.UUID, estado: E, bulto_id: uuid.UUID | None = None
) -> None:
    """CORRECCION del coordinador al estado (con custodia BODEGA): no fija hoja (ADR-029 §2)."""
    payload = {
        "motivo": MOTIVO,
        "estado_destino": estado.value,
        "custodia": {"tipo": "BODEGA", "id": str(UBICACION)},
    }
    registrar_evento(
        s, de_usuario(actores, T.CORRECCION, envio_id=envio_id, bulto_id=bulto_id, payload=payload)
    )


def _asignar(
    s: Session, actores: Actores, envio_id: uuid.UUID, hoja: HojaPrueba, bulto_id: uuid.UUID | None = None
) -> None:
    payload = payload_rutas(T.ASIGNADO, hoja)
    registrar_evento(
        s, de_usuario(actores, T.ASIGNADO, envio_id=envio_id, bulto_id=bulto_id, payload=payload)
    )


def _hojas(s: Session, envio_id: uuid.UUID) -> list[tuple[str, uuid.UUID | None]]:
    return [(b["estado"], b["hoja_ruta_id"]) for b in bultos_detalle(s, envio_id)]


# --- ASIGNADO -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("caso", ["falta", "no_uuid", "inexistente"])
def test_asignado_sin_hoja_valida(sesion_lucg: Session, actores: Actores, caso: str) -> None:
    s = sesion_lucg
    envio, _ = _disponible(s, actores)
    hoja = hoja_de(s, actores["repartidor"])
    payload: dict[str, Any] = payload_rutas(T.ASIGNADO, hoja)
    if caso == "falta":
        del payload["hoja_ruta_id"]
    else:
        payload["hoja_ruta_id"] = "no-es-uuid" if caso == "no_uuid" else str(uuid.uuid4())
    err = _rechaza(s, envio, de_usuario(actores, T.ASIGNADO, envio_id=envio, payload=payload), HojaInvalida)
    assert _codigo(err) == ("HOJA_INVALIDA", 422)


@pytest.mark.parametrize(
    "caso", ["vehiculo_distinto", "repartidor_distinto", "sin_vehiculo", "sin_repartidor", "vehiculo_no_uuid"]
)
def test_asignado_con_datos_distintos_de_la_hoja(sesion_lucg: Session, actores: Actores, caso: str) -> None:
    s = sesion_lucg
    envio, _ = _disponible(s, actores)
    hoja = hoja_de(s, actores["repartidor"])
    otra = _hoja_nueva(s)
    payload: dict[str, Any] = payload_rutas(T.ASIGNADO, hoja)
    if caso == "vehiculo_distinto":
        payload["vehiculo_id"] = str(otra.vehiculo_id)
    elif caso == "repartidor_distinto":
        payload["repartidor_id"] = str(otra.repartidor_ficha_id)
    elif caso == "sin_vehiculo":
        del payload["vehiculo_id"]
    elif caso == "sin_repartidor":
        del payload["repartidor_id"]
    else:
        payload["vehiculo_id"] = "placa-no-uuid"
    err = _rechaza(s, envio, de_usuario(actores, T.ASIGNADO, envio_id=envio, payload=payload), HojaInvalida)
    assert _codigo(err) == ("HOJA_INVALIDA", 422)


def test_asignado_con_el_usuario_del_repartidor_en_lugar_de_la_ficha(
    sesion_lucg: Session, actores: Actores
) -> None:
    """Pitfall 12: `repartidor_id` de la hoja es `repartidores.id`, no el usuario."""
    s = sesion_lucg
    envio, _ = _disponible(s, actores)
    hoja = hoja_de(s, actores["repartidor"])
    payload = payload_rutas(T.ASIGNADO, hoja) | {"repartidor_id": str(actores["repartidor"])}
    _rechaza(s, envio, de_usuario(actores, T.ASIGNADO, envio_id=envio, payload=payload), HojaInvalida)


def test_asignado_a_hoja_cerrada(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, _ = _disponible(s, actores)
    hoja = _hoja_nueva(s, "CERRADA")
    ev = de_usuario(actores, T.ASIGNADO, envio_id=envio, payload=payload_rutas(T.ASIGNADO, hoja))
    err = _rechaza(s, envio, ev, HojaCerrada)
    assert _codigo(err) == ("HOJA_CERRADA", 409)


@pytest.mark.parametrize("estado", ["ABIERTA", "EN_CURSO"])
def test_asignado_a_hoja_abierta_o_en_curso(sesion_lucg: Session, actores: Actores, estado: str) -> None:
    s = sesion_lucg
    envio, bultos = _disponible(s, actores)
    hoja = _hoja_nueva(s, estado)
    _asignar(s, actores, envio, hoja, bultos[0])
    assert _hojas(s, envio) == [("ASIGNADO", hoja.id), ("DISPONIBLE_ASIGNACION", None)]
    comparar_con_derivacion(s, envio)


def test_asignado_desde_reprogramado(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, _ = _disponible(s, actores)
    _corregir(s, actores, envio, E.REPROGRAMADO)
    hoja = hoja_de(s, actores["repartidor"])
    _asignar(s, actores, envio, hoja)
    assert _hojas(s, envio) == [("ASIGNADO", hoja.id)] * 2
    comparar_con_derivacion(s, envio)


def test_asignado_desde_reprogramado_sin_hoja(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, _ = _disponible(s, actores)
    _corregir(s, actores, envio, E.REPROGRAMADO)
    _rechaza(s, envio, de_usuario(actores, T.ASIGNADO, envio_id=envio), HojaInvalida)


# --- DESASIGNADO --------------------------------------------------------------------------------------


def test_desasignado_con_la_hoja_vigente(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, bultos = _disponible(s, actores)
    hoja = hoja_de(s, actores["repartidor"])
    _asignar(s, actores, envio, hoja)
    payload = payload_rutas(T.DESASIGNADO, hoja)
    registrar_evento(
        s, de_usuario(actores, T.DESASIGNADO, envio_id=envio, bulto_id=bultos[0], payload=payload)
    )
    assert _hojas(s, envio) == [("DISPONIBLE_ASIGNACION", None), ("ASIGNADO", hoja.id)]
    comparar_con_derivacion(s, envio)


@pytest.mark.parametrize("caso", ["otra_hoja", "sin_hoja", "no_uuid"])
def test_desasignado_con_hoja_distinta_de_la_vigente(
    sesion_lucg: Session, actores: Actores, caso: str
) -> None:
    s = sesion_lucg
    envio, _ = _disponible(s, actores)
    _asignar(s, actores, envio, hoja_de(s, actores["repartidor"]))
    payload = {
        "otra_hoja": {"hoja_ruta_id": str(_hoja_nueva(s).id)},
        "sin_hoja": {},
        "no_uuid": {"hoja_ruta_id": "hoja-1"},
    }[caso]
    ev = de_usuario(actores, T.DESASIGNADO, envio_id=envio, payload=payload)
    err = _rechaza(s, envio, ev, HojaInvalida)
    assert _codigo(err) == ("HOJA_INVALIDA", 422)


def test_desasignado_de_asignado_sin_hoja_vigente_lo_libera(sesion_lucg: Session, actores: Actores) -> None:
    """ASIGNADO alcanzado por CORRECCION (sin hoja): se desasigna sin `hoja_ruta_id` (ADR-029 §3)."""
    s = sesion_lucg
    envio, _ = _disponible(s, actores)
    _corregir(s, actores, envio, E.ASIGNADO)
    assert _hojas(s, envio) == [("ASIGNADO", None)] * 2
    registrar_evento(s, de_usuario(actores, T.DESASIGNADO, envio_id=envio))
    assert _hojas(s, envio) == [("DISPONIBLE_ASIGNACION", None)] * 2
    comparar_con_derivacion(s, envio)


def test_desasignado_de_asignado_sin_hoja_vigente_con_hoja(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, _ = _disponible(s, actores)
    _corregir(s, actores, envio, E.ASIGNADO)
    payload = payload_rutas(T.DESASIGNADO, hoja_de(s, actores["repartidor"]))
    err = _rechaza(
        s, envio, de_usuario(actores, T.DESASIGNADO, envio_id=envio, payload=payload), HojaInvalida
    )
    assert _codigo(err) == ("HOJA_INVALIDA", 422)


def test_desasignado_de_envio_sin_zona_pide_zona_antes_que_hoja(
    sesion_lucg: Session, actores: Actores
) -> None:
    """Bodega antes que rutas (ADR-029 P1, invariante de 2.5): sin zona es ZONA_REQUERIDA aunque la hoja
    no sea la vigente."""
    s = sesion_lucg
    envio, _ = envio_dos_bultos(s, crear_cuenta(s))
    _corregir(s, actores, envio, E.ASIGNADO)
    payload = {"hoja_ruta_id": str(uuid.uuid4())}
    err = _rechaza(
        s, envio, de_usuario(actores, T.DESASIGNADO, envio_id=envio, payload=payload), ZonaRequerida
    )
    assert _codigo(err) == ("ZONA_REQUERIDA", 422)
