"""Ruta iniciada y entrega por bulto en registrar_evento (fase 3.3; D-02, D-05, D-22; ADR-031 §3-4).

`_validar_rutas` exige a RUTA_INICIADA e INTENTO_EXITOSO, en toda puerta: la hoja vigente del bulto y su
vehículo en el payload, que la hoja sea del actor, no CERRADA y EN_CURSO (bodega registró la salida) y que el
bulto esté bajo custodia del actor. No exige la hoja de hoy: una hoja EN_CURSO de ayer sigue valiendo (D-22).
INTENTO_PARCIAL de USUARIO sin `bulto_id` se rechaza (D-05). Un rechazo no deja evento, ni cambia la
proyección, ni lleva uuids en el mensaje. Todo corre en la transacción de `sesion_lucg` y se revierte.
"""

import re
import uuid
from datetime import datetime, timedelta, tzinfo
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.envios import servicio
from app.modules.envios.errores import (
    HojaCerrada,
    HojaDeOtroRepartidor,
    HojaInvalida,
    HojaSinSalida,
    NoLoTienes,
    PayloadInvalido,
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
    de_usuario,
    envio_dos_bultos,
    hoja_de,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    registrar_salida_prueba,
    zona_de_catalogo,
)
from tests.fabricas import crear_actor, crear_cuenta
from tests.fabricas_rutas import crear_hoja, vehiculo_apto

E = EstadoOperativo
T = TipoEvento
MOTIVO = "Preparación de la prueba de ruta y entrega"
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_HOJA = text(
    "select h.id, h.numero, h.fecha, r.nombre, v.placa, h.vehiculo_id, h.repartidor_id"
    " from app.hojas_ruta h join app.repartidores r on r.id = h.repartidor_id"
    " join app.vehiculos v on v.id = h.vehiculo_id where h.id = :h"
)


# --- ayudas --------------------------------------------------------------------------------------------


def _foto(s: Session, envio_id: uuid.UUID) -> tuple[Any, ...]:
    """Eventos del envío y filas del envío y de sus bultos: un rechazo no cambia nada."""
    return tuple(
        s.execute(
            text(
                "select (select count(*) from app.eventos where envio_id = :e),"
                " (select to_jsonb(e)::text from app.envios e where e.id = :e),"
                " (select jsonb_agg(to_jsonb(b) order by b.codigo, b.id)::text from app.bultos b"
                " where b.envio_id = :e)"
            ),
            {"e": envio_id},
        ).one()
    )


def _rechaza(s: Session, envio_id: uuid.UUID, ev: Any, error: type[ErrorDominio]) -> tuple[str, int]:
    """El evento falla con `error`, sin rastro (SAVEPOINT) y con un mensaje sin uuids (T-3.3-24)."""
    antes = _foto(s, envio_id)
    with pytest.raises(error) as info:
        registrar_evento(s, ev)
    assert _foto(s, envio_id) == antes, "el rechazo cambió algo"
    assert not _UUID.search(info.value.detalle), "el mensaje lleva un uuid"
    return info.value.codigo, info.value.status


def _evento(
    tipo: T, actor: uuid.UUID, envio_id: uuid.UUID, payload: dict[str, Any], bulto_id: uuid.UUID | None = None
) -> Any:
    return nuevo_evento(
        tipo, ActorTipo.USUARIO, actor_id=actor, envio_id=envio_id, bulto_id=bulto_id, payload=payload
    )


def _ficha(s: Session, usuario: uuid.UUID) -> uuid.UUID:
    ficha: uuid.UUID = s.execute(
        text("select id from app.repartidores where usuario_id = :u"), {"u": usuario}
    ).scalar_one()
    return ficha


def _en_poder(
    s: Session, actores: Actores, hoja: HojaPrueba | None = None
) -> tuple[uuid.UUID, list[uuid.UUID], HojaPrueba]:
    """Envío de dos bultos clasificado, asignado a `hoja` (por defecto la de hoy del repartidor de
    `actores`) y en poder de su repartidor. La hoja queda como esté (ABIERTA por defecto)."""
    a = actores["repartidor"]
    hoja = hoja or hoja_de(s, a)
    envio, bultos = envio_dos_bultos(s, crear_cuenta(s))
    for tipo in (T.CLASIFICADO, T.ASIGNADO):
        payload = payload_bodega(tipo, zona_de_catalogo(s)) | payload_rutas(tipo, hoja)
        registrar_evento(s, de_usuario(actores, tipo, envio_id=envio, payload=payload))
    registrar_evento(s, _evento(T.CUSTODIA_REPARTIDOR, a, envio, payload_rutas(T.CUSTODIA_REPARTIDOR, hoja)))
    return envio, bultos, hoja


def _con_salida(s: Session, actores: Actores) -> tuple[uuid.UUID, list[uuid.UUID], HojaPrueba]:
    envio, bultos, hoja = _en_poder(s, actores)
    registrar_salida_prueba(s, hoja)
    return envio, bultos, hoja


def _iniciar(s: Session, actor: uuid.UUID, envio: uuid.UUID, hoja: HojaPrueba) -> None:
    registrar_evento(s, _evento(T.RUTA_INICIADA, actor, envio, payload_rutas(T.RUTA_INICIADA, hoja)))


def _en_ruta(s: Session, actores: Actores) -> tuple[uuid.UUID, list[uuid.UUID], HojaPrueba]:
    """Envío de dos bultos EN_RUTA con el repartidor de `actores`, en su hoja EN_CURSO de hoy."""
    envio, bultos, hoja = _con_salida(s, actores)
    _iniciar(s, actores["repartidor"], envio, hoja)
    return envio, bultos, hoja


def _corregir(s: Session, actores: Actores, envio_id: uuid.UUID, estado: E, custodia: dict[str, str]) -> None:
    """CORRECCION del coordinador al estado y la custodia pedidos: conserva la hoja vigente (ADR-029 §2)."""
    payload = {"motivo": MOTIVO, "estado_destino": estado.value, "custodia": custodia}
    registrar_evento(s, de_usuario(actores, T.CORRECCION, envio_id=envio_id, payload=payload))


def _estados(s: Session, envio_id: uuid.UUID) -> list[tuple[str, str, Any]]:
    return [(b["estado"], b["custodia_tipo"], b["hoja_ruta_id"]) for b in bultos_detalle(s, envio_id)]


# --- RUTA_INICIADA (D-02) -------------------------------------------------------------------------------


def test_ruta_iniciada_con_la_hoja_en_curso(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, _, hoja = _en_ruta(s, actores)
    assert _estados(s, envio) == [("EN_RUTA", "REPARTIDOR", hoja.id)] * 2
    comparar_con_derivacion(s, envio)


def test_ruta_iniciada_sin_la_salida_de_bodega(sesion_lucg: Session, actores: Actores) -> None:
    """T-3.3-22: la hoja ABIERTA (sin salida ni aptitud registradas) no deja iniciar la ruta."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _, hoja = _en_poder(s, actores)
    ev = _evento(T.RUTA_INICIADA, a, envio, payload_rutas(T.RUTA_INICIADA, hoja))
    assert _rechaza(s, envio, ev, HojaSinSalida) == ("HOJA_SIN_SALIDA", 409)
    assert HojaSinSalida().detalle == "Falta que bodega registre la salida"


def test_ruta_iniciada_con_la_hoja_cerrada(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _, hoja = _con_salida(s, actores)
    s.execute(
        text("update app.hojas_ruta set estado = 'CERRADA', regreso_en = now() where id = :h"), {"h": hoja.id}
    )
    ev = _evento(T.RUTA_INICIADA, a, envio, payload_rutas(T.RUTA_INICIADA, hoja))
    assert _rechaza(s, envio, ev, HojaCerrada) == ("HOJA_CERRADA", 409)


@pytest.mark.parametrize("caso", ["otra_hoja", "otro_vehiculo", "sin_hoja", "sin_vehiculo", "no_uuid"])
def test_ruta_iniciada_con_datos_distintos_de_la_hoja_vigente(
    sesion_lucg: Session, actores: Actores, caso: str
) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _, hoja = _con_salida(s, actores)
    otro = crear_actor(s, "repartidor")
    otra = hoja_de(s, otro)
    payload: dict[str, Any] = payload_rutas(T.RUTA_INICIADA, hoja)
    if caso == "otra_hoja":
        payload["hoja_ruta_id"] = str(otra.id)
    elif caso == "otro_vehiculo":
        payload["vehiculo_id"] = str(otra.vehiculo_id)
    elif caso == "no_uuid":
        payload["hoja_ruta_id"] = "hoja-1"
    else:
        del payload["hoja_ruta_id" if caso == "sin_hoja" else "vehiculo_id"]
    ev = _evento(T.RUTA_INICIADA, a, envio, payload)
    assert _rechaza(s, envio, ev, HojaInvalida) == ("HOJA_INVALIDA", 422)


@pytest.mark.parametrize("payload_de", ["hoja_de_a", "hoja_de_b"])
def test_ruta_iniciada_por_otro_repartidor(sesion_lucg: Session, actores: Actores, payload_de: str) -> None:
    """T-3.3-21: B no inicia la ruta de un bulto de la hoja de A, ni con la hoja de A ni con la suya."""
    s = sesion_lucg
    envio, _, hoja_a = _con_salida(s, actores)
    b = crear_actor(s, "repartidor")
    hoja = hoja_a if payload_de == "hoja_de_a" else hoja_de(s, b)
    ev = _evento(T.RUTA_INICIADA, b, envio, payload_rutas(T.RUTA_INICIADA, hoja))
    assert _rechaza(s, envio, ev, HojaDeOtroRepartidor) == ("HOJA_DE_OTRO_REPARTIDOR", 409)


def test_ruta_iniciada_sin_hoja_vigente(sesion_lucg: Session, actores: Actores) -> None:
    """Un bulto EN_PODER_REPARTIDOR por CORRECCION (sin pasar por una hoja) no sale a ruta."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _ = envio_dos_bultos(s, crear_cuenta(s))
    _corregir(s, actores, envio, E.EN_PODER_REPARTIDOR, {"tipo": "REPARTIDOR", "id": str(a)})
    ev = _evento(T.RUTA_INICIADA, a, envio, payload_rutas(T.RUTA_INICIADA, hoja_de(s, a)))
    assert _rechaza(s, envio, ev, HojaInvalida) == ("HOJA_INVALIDA", 422)


def test_ruta_iniciada_de_un_bulto_que_tiene_otro(sesion_lucg: Session, actores: Actores) -> None:
    """T-3.3-21: el bulto sigue en la hoja de A, pero lo tiene B (CORRECCION): A no inicia su ruta."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _, hoja = _con_salida(s, actores)
    b = crear_actor(s, "repartidor")
    _corregir(s, actores, envio, E.EN_PODER_REPARTIDOR, {"tipo": "REPARTIDOR", "id": str(b)})
    ev = _evento(T.RUTA_INICIADA, a, envio, payload_rutas(T.RUTA_INICIADA, hoja))
    assert _rechaza(s, envio, ev, NoLoTienes) == ("NO_LO_TIENES", 409)


def test_ruta_iniciada_desde_reprogramado(sesion_lucg: Session, actores: Actores) -> None:
    """REPROGRAMADO → EN_RUTA con el mismo repartidor y la misma hoja EN_CURSO (fila H3 de la matriz)."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _, hoja = _en_ruta(s, actores)
    _corregir(s, actores, envio, E.REPROGRAMADO, {"tipo": "REPARTIDOR", "id": str(a)})
    _iniciar(s, a, envio, hoja)
    assert _estados(s, envio) == [("EN_RUTA", "REPARTIDOR", hoja.id)] * 2
    comparar_con_derivacion(s, envio)


# --- INTENTO_EXITOSO (D-02, D-05, D-22) -----------------------------------------------------------------


def _entrega(actor: uuid.UUID, envio: uuid.UUID, hoja: HojaPrueba, bulto_id: uuid.UUID | None = None) -> Any:
    return _evento(T.INTENTO_EXITOSO, actor, envio, payload_rutas(T.INTENTO_EXITOSO, hoja), bulto_id)


def test_intento_exitoso_con_la_hoja_en_curso(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, _, hoja = _en_ruta(s, actores)
    r = registrar_evento(s, _entrega(actores["repartidor"], envio, hoja))
    assert r.estado_operativo is E.ENTREGADO
    assert [b[:2] for b in _estados(s, envio)] == [("ENTREGADO", "DESTINATARIO")] * 2
    comparar_con_derivacion(s, envio)


def test_intento_exitoso_por_bulto_deja_el_envio_entregado_parcial(
    sesion_lucg: Session, actores: Actores
) -> None:
    """D-05 (A2): un INTENTO_EXITOSO por bulto; el envío pasa por ENTREGADO_PARCIAL hasta el último."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, bultos, hoja = _en_ruta(s, actores)
    r = registrar_evento(s, _entrega(a, envio, hoja, bultos[0]))
    assert r.estado_operativo is E.ENTREGADO_PARCIAL
    assert [b[0] for b in _estados(s, envio)] == ["ENTREGADO", "EN_RUTA"]
    comparar_con_derivacion(s, envio)
    r = registrar_evento(s, _entrega(a, envio, hoja, bultos[1]))
    assert r.estado_operativo is E.ENTREGADO
    assert [b[0] for b in _estados(s, envio)] == ["ENTREGADO", "ENTREGADO"]
    comparar_con_derivacion(s, envio)


@pytest.mark.parametrize("caso", ["sin_hoja", "sin_vehiculo", "otra_hoja"])
def test_intento_exitoso_sin_la_hoja_vigente_en_el_payload(
    sesion_lucg: Session, actores: Actores, caso: str
) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _, hoja = _en_ruta(s, actores)
    payload: dict[str, Any] = payload_rutas(T.INTENTO_EXITOSO, hoja)
    if caso == "otra_hoja":
        payload["hoja_ruta_id"] = str(hoja_de(s, crear_actor(s, "repartidor")).id)
    else:
        del payload["hoja_ruta_id" if caso == "sin_hoja" else "vehiculo_id"]
    ev = _evento(T.INTENTO_EXITOSO, a, envio, payload)
    assert _rechaza(s, envio, ev, HojaInvalida) == ("HOJA_INVALIDA", 422)


def test_intento_exitoso_por_otro_repartidor(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, _, hoja = _en_ruta(s, actores)
    b = crear_actor(s, "repartidor")
    ev = _entrega(b, envio, hoja)
    assert _rechaza(s, envio, ev, HojaDeOtroRepartidor) == ("HOJA_DE_OTRO_REPARTIDOR", 409)


def test_intento_exitoso_de_un_bulto_que_no_tiene(sesion_lucg: Session, actores: Actores) -> None:
    """T-3.3-21: EN_RUTA en la hoja de A pero bajo custodia de bodega (CORRECCION): A no lo entrega."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _, hoja = _en_ruta(s, actores)
    _corregir(s, actores, envio, E.EN_RUTA, {"tipo": "BODEGA", "id": str(UBICACION)})
    assert _rechaza(s, envio, _entrega(a, envio, hoja), NoLoTienes) == ("NO_LO_TIENES", 409)


def test_intento_exitoso_sin_la_salida_de_bodega(sesion_lucg: Session, actores: Actores) -> None:
    """EN_RUTA por CORRECCION sobre una hoja todavía ABIERTA: no se entrega sin la salida (D-02)."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _, hoja = _en_poder(s, actores)
    _corregir(s, actores, envio, E.EN_RUTA, {"tipo": "REPARTIDOR", "id": str(a)})
    assert _rechaza(s, envio, _entrega(a, envio, hoja), HojaSinSalida) == ("HOJA_SIN_SALIDA", 409)


def test_intento_exitoso_con_la_hoja_cerrada(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _, hoja = _en_ruta(s, actores)
    s.execute(
        text("update app.hojas_ruta set estado = 'CERRADA', regreso_en = now() where id = :h"), {"h": hoja.id}
    )
    assert _rechaza(s, envio, _entrega(a, envio, hoja), HojaCerrada) == ("HOJA_CERRADA", 409)


class _Ayer(datetime):
    """Reloj del servicio un día atrás: la recepción en la hoja de ayer ocurrió «ayer» (WR-05 de 3.1)."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> "_Ayer":
        hora = datetime.now(tz) - timedelta(days=1)
        return cls.fromtimestamp(hora.timestamp(), tz)


def test_ruta_y_entrega_en_la_hoja_en_curso_de_ayer(
    sesion_lucg: Session, actores: Actores, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-22: la ruta que salió ayer y no se ha cerrado sigue valiendo hoy para iniciar y entregar."""
    s = sesion_lucg
    a = actores["repartidor"]
    ficha = _ficha(s, a)
    hoja_id = crear_hoja(
        s,
        repartidor_id=ficha,
        vehiculo_id=vehiculo_apto(s, conductores=[ficha]),
        fecha=hoy_bogota() - timedelta(days=1),
        estado="EN_CURSO",
    )
    hoja = HojaPrueba(*s.execute(_HOJA, {"h": hoja_id}).one())
    with monkeypatch.context() as m:  # la recepción exige la hoja de hoy: ocurrió ayer
        m.setattr(servicio, "datetime", _Ayer)
        envio, _, _ = _en_poder(s, actores, hoja)
    _iniciar(s, a, envio, hoja)
    assert _estados(s, envio) == [("EN_RUTA", "REPARTIDOR", hoja.id)] * 2
    r = registrar_evento(s, _entrega(a, envio, hoja))
    assert r.estado_operativo is E.ENTREGADO
    comparar_con_derivacion(s, envio)


# --- INTENTO_PARCIAL (D-05) -----------------------------------------------------------------------------


def test_intento_parcial_de_usuario_sin_bulto(sesion_lucg: Session, actores: Actores) -> None:
    """T-3.3-23: la entrega parcial dice qué bulto se entregó; sin `bulto_id` no entra (antes de la
    matriz)."""
    s = sesion_lucg
    envio, _, _ = _en_ruta(s, actores)
    ev = _evento(T.INTENTO_PARCIAL, actores["repartidor"], envio, {})
    assert _rechaza(s, envio, ev, PayloadInvalido) == ("PAYLOAD_INVALIDO", 422)


def test_intento_parcial_de_usuario_sin_bulto_sobre_un_envio_que_no_lo_admite(
    sesion_lucg: Session, actores: Actores
) -> None:
    """El rechazo va antes de la matriz: también sobre un envío que no está EN_RUTA."""
    s = sesion_lucg
    envio, _ = envio_dos_bultos(s, crear_cuenta(s))
    ev = _evento(T.INTENTO_PARCIAL, actores["repartidor"], envio, {})
    assert _rechaza(s, envio, ev, PayloadInvalido) == ("PAYLOAD_INVALIDO", 422)


def test_intento_parcial_de_usuario_con_bulto_sigue_la_matriz(sesion_lucg: Session, actores: Actores) -> None:
    """Con `bulto_id` la matriz decide como antes (fila EN_RUTA → ENTREGADO_PARCIAL del bulto)."""
    s = sesion_lucg
    envio, bultos, hoja = _en_ruta(s, actores)
    registrar_evento(s, _evento(T.INTENTO_PARCIAL, actores["repartidor"], envio, {}, bultos[0]))
    assert _estados(s, envio) == [
        ("ENTREGADO_PARCIAL", "REPARTIDOR", hoja.id),
        ("EN_RUTA", "REPARTIDOR", hoja.id),
    ]
    comparar_con_derivacion(s, envio)
