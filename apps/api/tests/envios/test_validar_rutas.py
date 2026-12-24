"""Payloads de los eventos de ruta en registrar_evento (fase 3.1; ADR-029 §3, D-17; Pitfalls 5, 6 y 12).

Los valida `_validar_rutas` en el servicio (no la derivación), después de `_validar_bodega` y antes del
custodio, según el origen de cada bulto. Un rechazo no deja evento, ni cambia la proyección, ni escribe
auditoría, y su mensaje no lleva los uuids recibidos. Todo corre en la transacción de `sesion_lucg` y se
revierte.
"""

import re
import uuid
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.envios.derivacion import derivar_envio
from app.modules.envios.errores import (
    EnPoderRepartidor,
    HojaCerrada,
    HojaDeOtroRepartidor,
    HojaInvalida,
    IntentosAgotados,
    PorDevolver,
    ZonaRequerida,
)
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.envios.conftest import (
    UBICACION,
    Actores,
    HojaPrueba,
    bultos_detalle,
    comparar_con_derivacion,
    datos_envio,
    de_usuario,
    envio_dos_bultos,
    eventos_aplicables,
    hoja_de,
    llevar_a_novedad,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    retornar_bulto,
    zona_de_catalogo,
)
from tests.fabricas import crear_actor, crear_contrato, crear_cuenta
from tests.fabricas_devoluciones import cancelar_por_devolver, sembrar_por_devolver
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


# --- ASIGNADO con intentos agotados (D-06, ADR-033 §6) -------------------------------------------------


def _agotado_reprogramado(s: Session, actores: Actores) -> tuple[uuid.UUID, HojaPrueba]:
    """Envío de una cuenta con `intentos_max = 1`: un INTENTO_FALLIDO hoy lo agota; el repartidor lo
    reprograma (CON_NOVEDAD → REPROGRAMADO) con su hoja vigente. Devuelve el envío y esa hoja."""
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta, {"intentos_max": 1})
    envio, _ = envio_dos_bultos(s, cuenta)
    llevar_a_novedad(s, actores, envio)
    hoja = hoja_de(s, actores["repartidor"])
    ev = nuevo_evento(
        T.REPROGRAMADO,
        ActorTipo.USUARIO,
        actor_id=actores["repartidor"],
        envio_id=envio,
        payload=payload_rutas(T.REPROGRAMADO, hoja),
    )
    registrar_evento(s, ev)
    return envio, hoja


def _decidir(s: Session, actores: Actores, envio_id: uuid.UUID, payload: dict[str, Any]) -> None:
    registrar_evento(s, de_usuario(actores, T.NOVEDAD_DECISION, envio_id=envio_id, payload=payload))


def test_asignado_reprogramado_con_el_repartidor_409(sesion_lucg: Session, actores: Actores) -> None:
    """CR-02 (revisión de 3.4): el REPROGRAMADO sigue con el repartidor (custodia REPARTIDOR); asignarlo a
    otra hoja sin RETORNO_BODEGA dejaría la hoja de origen cerrando sin resolverlo. 409 EN_PODER_REPARTIDOR,
    antes que la política (aunque esté agotado), y la proyección no cambia."""
    s = sesion_lucg
    envio, hoja = _agotado_reprogramado(s, actores)
    otra = _hoja_nueva(s, "EN_CURSO")
    for destino in (otra, hoja):  # ni a otra hoja ni de vuelta a la misma
        ev = de_usuario(actores, T.ASIGNADO, envio_id=envio, payload=payload_rutas(T.ASIGNADO, destino))
        assert _codigo(_rechaza(s, envio, ev, EnPoderRepartidor)) == ("EN_PODER_REPARTIDOR", 409)
    assert _hojas(s, envio) == [("REPROGRAMADO", hoja.id)] * 2


def test_asignado_reprogramado_no_agotado_tambien_409(sesion_lucg: Session, actores: Actores) -> None:
    """CR-02: no depende de la política; con intentos disponibles también vuelve primero a bodega."""
    s = sesion_lucg
    envio, _ = envio_dos_bultos(s, crear_cuenta(s))
    llevar_a_novedad(s, actores, envio)
    hoja = hoja_de(s, actores["repartidor"])
    reprogramado = nuevo_evento(
        T.REPROGRAMADO,
        ActorTipo.USUARIO,
        actor_id=actores["repartidor"],
        envio_id=envio,
        payload=payload_rutas(T.REPROGRAMADO, hoja),
    )
    registrar_evento(s, reprogramado)
    ev = de_usuario(actores, T.ASIGNADO, envio_id=envio, payload=payload_rutas(T.ASIGNADO, _hoja_nueva(s)))
    _rechaza(s, envio, ev, EnPoderRepartidor)
    retornar_bulto(s, actores, envio, None, hoja)
    _decidir(s, actores, envio, {"decision": "REINTENTAR"})
    otra = _hoja_nueva(s)
    _asignar(s, actores, envio, otra)  # retornado y reintentado, sí
    assert _hojas(s, envio) == [("ASIGNADO", otra.id)] * 2


def test_asignado_agotado_tras_reintentar_sigue_rechazado(sesion_lucg: Session, actores: Actores) -> None:
    """REINTENTAR no suma intentos: de vuelta en DISPONIBLE_ASIGNACION sigue agotado."""
    s = sesion_lucg
    envio, hoja = _agotado_reprogramado(s, actores)
    retornar_bulto(s, actores, envio, None, hoja)
    _decidir(s, actores, envio, {"decision": "REINTENTAR"})
    ev = de_usuario(actores, T.ASIGNADO, envio_id=envio, payload=payload_rutas(T.ASIGNADO, _hoja_nueva(s)))
    assert _codigo(_rechaza(s, envio, ev, IntentosAgotados)) == ("INTENTOS_AGOTADOS", 409)
    assert IntentosAgotados().detalle == "El envío agotó sus intentos de entrega; el coordinador debe decidir"


def test_asignado_agotado_con_intento_extra_se_asigna(sesion_lucg: Session, actores: Actores) -> None:
    """A5: retornado a bodega y con un INTENTO_EXTRA posterior al último fallido, se asigna a otra hoja."""
    s = sesion_lucg
    envio, hoja = _agotado_reprogramado(s, actores)
    retornar_bulto(s, actores, envio, None, hoja)
    assert [b["estado"] for b in bultos_detalle(s, envio)] == ["DEVUELTO_BODEGA"] * 2
    _decidir(s, actores, envio, {"decision": "INTENTO_EXTRA", "motivo": "La cuenta autoriza otra visita"})
    otra = _hoja_nueva(s)
    _asignar(s, actores, envio, otra)
    assert _hojas(s, envio) == [("ASIGNADO", otra.id)] * 2
    comparar_con_derivacion(s, envio)


def test_asignado_sin_intentos_no_esta_agotado(sesion_lucg: Session, actores: Actores) -> None:
    """Un envío sin INTENTO_FALLIDO se asigna igual que antes, aun con `intentos_max = 1`."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta, {"intentos_max": 1})
    envio, _ = envio_dos_bultos(s, cuenta)
    registrar_evento(
        s,
        de_usuario(
            actores, T.CLASIFICADO, envio_id=envio, payload=payload_bodega(T.CLASIFICADO, zona_de_catalogo(s))
        ),
    )
    hoja = _hoja_nueva(s)
    _asignar(s, actores, envio, hoja)
    assert _hojas(s, envio) == [("ASIGNADO", hoja.id)] * 2


# --- ASIGNADO de un envío por devolver (D-01 de 4.1, ADR-035 §3) ----------------------------------------


def test_asignado_por_devolver_409(sesion_lucg: Session, actores: Actores) -> None:
    """D-01, T-4.1-07: `registrar_evento` directo, sin pasar por `hojas_ruta`, rechaza el envío entero y cada
    bulto sin dejar rastro. Con la decisión cancelada (D-06) el mismo evento entra."""
    s = sesion_lucg
    envio, bultos = _disponible(s, actores)
    decision = sembrar_por_devolver(s, envio, actores["coordinador"])
    hoja = _hoja_nueva(s)
    payload = payload_rutas(T.ASIGNADO, hoja)
    completo = de_usuario(actores, T.ASIGNADO, envio_id=envio, payload=payload)
    for ev in (
        completo,
        de_usuario(actores, T.ASIGNADO, envio_id=envio, bulto_id=bultos[0], payload=payload),
    ):
        assert _codigo(_rechaza(s, envio, ev, PorDevolver)) == ("POR_DEVOLVER", 409)
    assert PorDevolver().detalle == "El envío está por devolver: no se asigna a una hoja de ruta"
    cancelar_por_devolver(s, decision, actores["coordinador"])
    registrar_evento(s, completo)
    assert _hojas(s, envio) == [("ASIGNADO", hoja.id)] * 2
    comparar_con_derivacion(s, envio)


def test_asignado_por_devolver_antes_que_los_intentos(sesion_lucg: Session, actores: Actores) -> None:
    """Agotado y por devolver: gana POR_DEVOLVER; un intento extra no lo saca de ahí."""
    s = sesion_lucg
    envio, hoja = _agotado_reprogramado(s, actores)
    retornar_bulto(s, actores, envio, None, hoja)
    _decidir(s, actores, envio, {"decision": "REINTENTAR"})
    sembrar_por_devolver(s, envio, actores["coordinador"])
    payload = payload_rutas(T.ASIGNADO, _hoja_nueva(s))
    _rechaza(s, envio, de_usuario(actores, T.ASIGNADO, envio_id=envio, payload=payload), PorDevolver)
    _decidir(s, actores, envio, {"decision": "INTENTO_EXTRA", "motivo": "La cuenta autoriza otra visita"})
    _rechaza(s, envio, de_usuario(actores, T.ASIGNADO, envio_id=envio, payload=payload), PorDevolver)


def test_asignado_reprogramado_por_devolver_vuelve_primero(sesion_lucg: Session, actores: Actores) -> None:
    """El bulto que sigue con el repartidor da EN_PODER_REPARTIDOR aunque el envío esté por devolver."""
    s = sesion_lucg
    envio, hoja = _agotado_reprogramado(s, actores)
    retornar_bulto(s, actores, envio, bultos_detalle(s, envio)[0]["id"], hoja)
    sembrar_por_devolver(s, envio, actores["coordinador"])
    ev = de_usuario(
        actores,
        T.ASIGNADO,
        envio_id=envio,
        bulto_id=bultos_detalle(s, envio)[1]["id"],
        payload=payload_rutas(T.ASIGNADO, _hoja_nueva(s)),
    )
    _rechaza(s, envio, ev, EnPoderRepartidor)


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


# --- CUSTODIA_REPARTIDOR por origen (ADR-029 §3) ------------------------------------------------------


def _ficha(s: Session, usuario: uuid.UUID) -> uuid.UUID:
    ficha: uuid.UUID = s.execute(
        text("select id from app.repartidores where usuario_id = :u"), {"u": usuario}
    ).scalar_one()
    return ficha


def _hoja_del_usuario(s: Session, usuario: uuid.UUID, estado: str) -> HojaPrueba:
    """Hoja de hoy de un repartidor existente (por su usuario) en el estado pedido."""
    ficha = _ficha(s, usuario)
    hoja = crear_hoja(
        s, repartidor_id=ficha, vehiculo_id=vehiculo_apto(s, conductores=[ficha]), estado=estado
    )
    return HojaPrueba(*s.execute(_HOJA, {"h": hoja}).one())


def _evento(tipo: T, actor: uuid.UUID, envio_id: uuid.UUID, payload: dict[str, Any]) -> Any:
    return nuevo_evento(tipo, ActorTipo.USUARIO, actor_id=actor, envio_id=envio_id, payload=payload)


def _asignado_a(s: Session, actores: Actores, usuario: uuid.UUID) -> tuple[uuid.UUID, HojaPrueba]:
    """Envío de dos bultos ASIGNADO a la hoja de hoy del repartidor `usuario`."""
    envio, _ = _disponible(s, actores)
    hoja = hoja_de(s, usuario)
    _asignar(s, actores, envio, hoja)
    return envio, hoja


def _en_poder_de(s: Session, actores: Actores, usuario: uuid.UUID) -> tuple[uuid.UUID, HojaPrueba]:
    """Envío de dos bultos EN_PODER_REPARTIDOR de `usuario`, en su hoja."""
    envio, hoja = _asignado_a(s, actores, usuario)
    payload = payload_rutas(T.CUSTODIA_REPARTIDOR, hoja)
    registrar_evento(s, _evento(T.CUSTODIA_REPARTIDOR, usuario, envio, payload))
    return envio, hoja


def test_recibe_con_su_hoja(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, hoja = _en_poder_de(s, actores, a)
    detalle = bultos_detalle(s, envio)
    assert [(b["estado"], b["custodia_id"], b["hoja_ruta_id"]) for b in detalle] == [
        ("EN_PODER_REPARTIDOR", a, hoja.id)
    ] * 2
    comparar_con_derivacion(s, envio)


@pytest.mark.parametrize("payload_de", ["hoja_de_a", "hoja_de_b"])
def test_recibe_un_bulto_de_la_hoja_de_otro(sesion_lucg: Session, actores: Actores, payload_de: str) -> None:
    """T-3.1-21: B no recibe un bulto de la hoja de A, ni con la hoja de A ni con la suya."""
    s = sesion_lucg
    envio, hoja_a = _asignado_a(s, actores, actores["repartidor"])
    b = crear_actor(s, "repartidor")
    hoja = hoja_a if payload_de == "hoja_de_a" else hoja_de(s, b)
    ev = _evento(T.CUSTODIA_REPARTIDOR, b, envio, payload_rutas(T.CUSTODIA_REPARTIDOR, hoja))
    err = _rechaza(s, envio, ev, HojaDeOtroRepartidor)
    assert _codigo(err) == ("HOJA_DE_OTRO_REPARTIDOR", 409)


@pytest.mark.parametrize("caso", ["otra_hoja", "otro_vehiculo", "sin_hoja", "sin_vehiculo"])
def test_recibe_con_datos_distintos_de_la_hoja_vigente(
    sesion_lucg: Session, actores: Actores, caso: str
) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, hoja = _asignado_a(s, actores, a)
    otra = _hoja_nueva(s)
    payload: dict[str, Any] = payload_rutas(T.CUSTODIA_REPARTIDOR, hoja)
    if caso == "otra_hoja":
        payload["hoja_ruta_id"] = str(otra.id)
    elif caso == "otro_vehiculo":
        payload["vehiculo_id"] = str(otra.vehiculo_id)
    else:
        del payload["hoja_ruta_id" if caso == "sin_hoja" else "vehiculo_id"]
    err = _rechaza(s, envio, _evento(T.CUSTODIA_REPARTIDOR, a, envio, payload), HojaInvalida)
    assert _codigo(err) == ("HOJA_INVALIDA", 422)


def test_recibe_un_asignado_sin_hoja_vigente(sesion_lucg: Session, actores: Actores) -> None:
    """T-3.1-88: un ASIGNADO por CORRECCION no se recibe sin pasar por una hoja, aunque el actor tenga
    una."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _ = _disponible(s, actores)
    _corregir(s, actores, envio, E.ASIGNADO)
    payload = payload_rutas(T.CUSTODIA_REPARTIDOR, hoja_de(s, a))
    err = _rechaza(s, envio, _evento(T.CUSTODIA_REPARTIDOR, a, envio, payload), HojaInvalida)
    assert _codigo(err) == ("HOJA_INVALIDA", 422)


def _hoja_en_otro_dia(s: Session, usuario: uuid.UUID, dias: int) -> HojaPrueba:
    """Hoja ABIERTA del repartidor (por su usuario) `dias` días antes o después de hoy en Bogotá."""
    ficha = _ficha(s, usuario)
    hoja = crear_hoja(
        s,
        repartidor_id=ficha,
        vehiculo_id=vehiculo_apto(s, conductores=[ficha]),
        fecha=hoy_bogota() + timedelta(days=dias),
    )
    return HojaPrueba(*s.execute(_HOJA, {"h": hoja}).one())


@pytest.mark.parametrize("dias", [-1, 1])
def test_recibe_en_una_hoja_que_no_es_de_hoy(sesion_lucg: Session, actores: Actores, dias: int) -> None:
    """WR-05 (revisión 3.1; ADR-029 §3 y §7): la recepción es en la hoja de hoy (Bogotá) también por la ruta
    genérica de eventos, no solo por la pantalla del repartidor."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _ = _disponible(s, actores)
    hoja = _hoja_en_otro_dia(s, a, dias)
    _asignar(s, actores, envio, hoja)
    ev = _evento(T.CUSTODIA_REPARTIDOR, a, envio, payload_rutas(T.CUSTODIA_REPARTIDOR, hoja))
    err = _rechaza(s, envio, ev, HojaInvalida)
    assert _codigo(err) == ("HOJA_INVALIDA", 422)


def test_recibe_en_una_hoja_cerrada(sesion_lucg: Session, actores: Actores) -> None:
    """WR-05 (revisión 3.1; ADR-029 §3): una hoja CERRADA (la escribe 3.4) no admite recepciones."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _ = _disponible(s, actores)
    hoja = _hoja_del_usuario(s, a, "EN_CURSO")
    _asignar(s, actores, envio, hoja)
    s.execute(
        text("update app.hojas_ruta set estado = 'CERRADA', regreso_en = now() where id = :h"), {"h": hoja.id}
    )
    ev = _evento(T.CUSTODIA_REPARTIDOR, a, envio, payload_rutas(T.CUSTODIA_REPARTIDOR, hoja))
    err = _rechaza(s, envio, ev, HojaCerrada)
    assert _codigo(err) == ("HOJA_CERRADA", 409)


def _pendiente_recogida(s: Session, actores: Actores) -> uuid.UUID:
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    r = registrar_evento(
        s,
        de_usuario(actores, T.ENVIO_CREADO, payload={"incluye_recogida": True}),
        envio_nuevo=datos_envio(crear_cuenta(s), guia),
    )
    assert r.estado_operativo is E.PENDIENTE_RECOGIDA
    return r.envio_id


def test_recogida_h5_sin_hoja_sigue_funcionando(sesion_lucg: Session, actores: Actores) -> None:
    """Acta de recogida (H5, Pitfall 5): un repartidor con ficha activa y sin ninguna hoja recibe sin
    hoja."""
    s = sesion_lucg
    envio = _pendiente_recogida(s, actores)
    rep = crear_actor(s, "repartidor")
    hojas = text("select count(*) from app.hojas_ruta where repartidor_id = :r")
    assert s.execute(hojas, {"r": _ficha(s, rep)}).scalar_one() == 0
    r = registrar_evento(s, _evento(T.CUSTODIA_REPARTIDOR, rep, envio, {}))
    assert r.estado_operativo is E.EN_TRANSITO_A_LUCG
    [b] = bultos_detalle(s, envio)
    assert (b["custodia_tipo"], b["custodia_id"], b["hoja_ruta_id"]) == ("REPARTIDOR", rep, None)
    comparar_con_derivacion(s, envio)


def test_recogida_h5_con_hoja(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio = _pendiente_recogida(s, actores)
    a = actores["repartidor"]
    payload = payload_rutas(T.CUSTODIA_REPARTIDOR, hoja_de(s, a))
    err = _rechaza(s, envio, _evento(T.CUSTODIA_REPARTIDOR, a, envio, payload), HojaInvalida)
    assert _codigo(err) == ("HOJA_INVALIDA", 422)


# --- TRANSFERENCIA por origen (ADR-029 §3; Pitfalls 5, 6 y 12) ----------------------------------------


def _transferencia(actor: uuid.UUID, envio_id: uuid.UUID, hoja: HojaPrueba, entrega: uuid.UUID) -> Any:
    return _evento(T.TRANSFERENCIA, actor, envio_id, payload_rutas(T.TRANSFERENCIA, hoja, entrega=entrega))


def test_transferencia_con_la_hoja_de_quien_recibe(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _ = _en_poder_de(s, actores, a)
    b = crear_actor(s, "repartidor")
    hoja_b = hoja_de(s, b)
    registrar_evento(s, _transferencia(b, envio, hoja_b, a))
    detalle = bultos_detalle(s, envio)
    assert [(x["estado"], x["custodia_id"], x["hoja_ruta_id"]) for x in detalle] == [
        ("EN_PODER_REPARTIDOR", b, hoja_b.id)
    ] * 2
    comparar_con_derivacion(s, envio)


def test_transferencia_con_la_hoja_de_otro(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, hoja_a = _en_poder_de(s, actores, a)
    b = crear_actor(s, "repartidor")
    err = _rechaza(s, envio, _transferencia(b, envio, hoja_a, a), HojaDeOtroRepartidor)
    assert _codigo(err) == ("HOJA_DE_OTRO_REPARTIDOR", 409)


def test_transferencia_a_hoja_cerrada(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _ = _en_poder_de(s, actores, a)
    b = crear_actor(s, "repartidor")
    hoja_b = _hoja_del_usuario(s, b, "CERRADA")
    err = _rechaza(s, envio, _transferencia(b, envio, hoja_b, a), HojaCerrada)
    assert _codigo(err) == ("HOJA_CERRADA", 409)


@pytest.mark.parametrize("dias", [-1, 1])
def test_transferencia_a_una_hoja_que_no_es_de_hoy(sesion_lucg: Session, actores: Actores, dias: int) -> None:
    """WR-05 (revisión 3.1; ADR-029 §7): quien recibe lo hace en su hoja de hoy (Bogotá), también por la ruta
    genérica de eventos."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _ = _en_poder_de(s, actores, a)
    b = crear_actor(s, "repartidor")
    hoja_b = _hoja_en_otro_dia(s, b, dias)
    err = _rechaza(s, envio, _transferencia(b, envio, hoja_b, a), HojaInvalida)
    assert _codigo(err) == ("HOJA_INVALIDA", 422)


@pytest.mark.parametrize(
    "caso",
    [
        "otro_vehiculo",
        "sin_hoja",
        "hoja_inexistente",
        "sin_entrega",
        "entrega_no_uuid",
        "entrega_otro_usuario",
        "entrega_ficha_de_a",
        "con_custodia_id",
    ],
)
def test_transferencia_con_payload_invalido(sesion_lucg: Session, actores: Actores, caso: str) -> None:
    """D-17, Pitfall 6 (`custodia_id`) y Pitfall 12 (`entrega_repartidor_id` es `usuarios.id`)."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _ = _en_poder_de(s, actores, a)
    b = crear_actor(s, "repartidor")
    payload: dict[str, Any] = payload_rutas(T.TRANSFERENCIA, hoja_de(s, b), entrega=a)
    if caso == "otro_vehiculo":
        payload["vehiculo_id"] = str(_hoja_nueva(s).vehiculo_id)
    elif caso == "hoja_inexistente":
        payload["hoja_ruta_id"] = str(uuid.uuid4())
    elif caso == "entrega_no_uuid":
        payload["entrega_repartidor_id"] = "repartidor-a"
    elif caso == "entrega_otro_usuario":
        payload["entrega_repartidor_id"] = str(crear_actor(s, "repartidor"))
    elif caso == "entrega_ficha_de_a":
        payload["entrega_repartidor_id"] = str(_ficha(s, a))
    elif caso == "con_custodia_id":
        payload["custodia_id"] = str(b)
    else:
        del payload["hoja_ruta_id" if caso == "sin_hoja" else "entrega_repartidor_id"]
    err = _rechaza(s, envio, _evento(T.TRANSFERENCIA, b, envio, payload), HojaInvalida)
    assert _codigo(err) == ("HOJA_INVALIDA", 422)


def _guia_creada(s: Session, actores: Actores) -> uuid.UUID:
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    ev = de_usuario(actores, T.ENVIO_CREADO)
    return registrar_evento(s, ev, envio_nuevo=datos_envio(crear_cuenta(s), guia)).envio_id


def test_troncal_con_hoja(sesion_lucg: Session, actores: Actores) -> None:
    """Pitfall 5: con hoja desde GUIA_CREADA la fila H5 llevaría el bulto al viaje troncal."""
    s = sesion_lucg
    envio = _guia_creada(s, actores)
    a = actores["repartidor"]
    payload = payload_rutas(T.TRANSFERENCIA, hoja_de(s, a), entrega=a)
    ev = de_usuario(actores, T.TRANSFERENCIA, envio_id=envio, payload=payload)
    err = _rechaza(s, envio, ev, HojaInvalida)
    assert _codigo(err) == ("HOJA_INVALIDA", 422)


def test_troncal_sin_hoja_sigue_como_en_h5(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio = _guia_creada(s, actores)
    r = registrar_evento(s, de_usuario(actores, T.TRANSFERENCIA, envio_id=envio))
    assert r.estado_operativo is E.EN_TRANSITO_A_LUCG
    [b] = bultos_detalle(s, envio)
    assert (b["custodia_tipo"], b["hoja_ruta_id"]) == ("VEHICULO_TRONCAL", None)
    comparar_con_derivacion(s, envio)


# --- la derivación no exige los payloads (WR-02) ------------------------------------------------------


def test_rederivar_sin_payloads_de_ruta_no_lanza(sesion_lucg: Session, actores: Actores) -> None:
    """Los mismos eventos sin payload (como lo sembrado en 2.2) re-derivan sin excepción y con hoja nula."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _ = _en_poder_de(s, actores, a)
    b = crear_actor(s, "repartidor")
    registrar_evento(s, _transferencia(b, envio, hoja_de(s, b), a))
    rutas = {T.ASIGNADO, T.CUSTODIA_REPARTIDOR, T.TRANSFERENCIA}
    eventos = [replace(e, payload={}) if e.tipo in rutas else e for e in eventos_aplicables(s, envio)]
    bultos = [(d["id"], d["codigo"]) for d in bultos_detalle(s, envio)]
    derivada = derivar_envio(bultos, eventos, monto_recaudo=None)
    assert [(x.estado, x.custodia_id, x.hoja_ruta_id) for x in derivada.bultos] == [
        (E.EN_PODER_REPARTIDOR, b, None)
    ] * 2
