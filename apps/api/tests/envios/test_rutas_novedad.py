"""Novedad, reprogramación, faltante y decisión en registrar_evento (fase 3.4; D-01, D-08, D-11, D-15, D-16,
D-17; ADR-033).

`_validar_rutas` exige a INTENTO_FALLIDO, en toda puerta, lo mismo que a la entrega: la hoja vigente del bulto
y su vehículo en el payload, del actor, no CERRADA, EN_CURSO y el bulto bajo su custodia. REPROGRAMADO exige
la hoja vigente para todo actor; el repartidor de la hoja necesita la custodia y el coordinador no; la fecha
acordada, si viene, va del día del hecho a 7 días después. FALTANTE de USUARIO exige observación y
NOVEDAD_DECISION una decisión válida (con motivo o fecha según la decisión). Un rechazo no deja evento ni
cambia la proyección, y su mensaje no lleva valores. Todo corre en la transacción de `sesion_lucg`.
"""

import re
import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.envios.errores import (
    FechaAcordadaInvalida,
    FechaFueraDeVentana,
    HojaCerrada,
    HojaDeOtroRepartidor,
    HojaInvalida,
    HojaSinSalida,
    NoLoTienes,
    PayloadInvalido,
)
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.intentos import HORIZONTE_FECHA_ACORDADA_DIAS, validar_fecha_acordada
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.comun import MAX_DIAS_ADELANTE
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.envios.conftest import (
    Actores,
    HojaPrueba,
    bultos_detalle,
    comparar_con_derivacion,
    de_usuario,
    envio_dos_bultos,
    hoja_de,
    llevar_a_novedad,
    llevar_a_ruta,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    registrar_novedad,
    retornar_bulto,
    zona_de_catalogo,
)
from tests.fabricas import crear_actor, crear_contrato, crear_cuenta

E = EstadoOperativo
T = TipoEvento
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


# --- ayudas --------------------------------------------------------------------------------------------


def _foto(s: Session, envio_id: uuid.UUID) -> tuple[Any, ...]:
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
    """El evento falla con `error`, sin rastro (SAVEPOINT) y con un mensaje sin valores (T-3.4-18)."""
    antes = _foto(s, envio_id)
    with pytest.raises(error) as info:
        registrar_evento(s, ev)
    assert _foto(s, envio_id) == antes, "el rechazo cambió algo"
    assert not _UUID.search(info.value.detalle), "el mensaje lleva un uuid"
    for valor in ev.payload.values():  # los valores en blanco o de pocas letras no se buscan
        assert len(str(valor).strip()) < 4 or str(valor) not in info.value.detalle
    return info.value.codigo, info.value.status


def _evento(tipo: T, actor: uuid.UUID, envio_id: uuid.UUID, payload: dict[str, Any]) -> Any:
    return nuevo_evento(tipo, ActorTipo.USUARIO, actor_id=actor, envio_id=envio_id, payload=payload)


def _en_ruta(s: Session, actores: Actores) -> tuple[uuid.UUID, HojaPrueba]:
    envio, _ = envio_dos_bultos(s, crear_cuenta(s))
    llevar_a_ruta(s, actores, envio)
    return envio, hoja_de(s, actores["repartidor"])


def _con_novedad(s: Session, actores: Actores, **reglas: Any) -> tuple[uuid.UUID, HojaPrueba]:
    cuenta = crear_cuenta(s)
    if reglas:
        crear_contrato(s, cuenta, reglas)
    envio, _ = envio_dos_bultos(s, cuenta)
    llevar_a_novedad(s, actores, envio)
    return envio, hoja_de(s, actores["repartidor"])


def _fallido(actor: uuid.UUID, envio: uuid.UUID, hoja: HojaPrueba) -> Any:
    return _evento(
        T.INTENTO_FALLIDO, actor, envio, payload_rutas(T.INTENTO_FALLIDO, hoja) | {"causa": "AUSENTE"}
    )


def _reprogramado(actor: uuid.UUID, envio: uuid.UUID, hoja: HojaPrueba, **extra: Any) -> Any:
    return _evento(T.REPROGRAMADO, actor, envio, payload_rutas(T.REPROGRAMADO, hoja) | extra)


def _cerrar(s: Session, hoja: HojaPrueba) -> None:
    s.execute(
        text("update app.hojas_ruta set estado = 'CERRADA', regreso_en = now() where id = :h"), {"h": hoja.id}
    )


def _estados(s: Session, envio_id: uuid.UUID) -> list[str]:
    return [b["estado"] for b in bultos_detalle(s, envio_id)]


def _hoy() -> date:
    return hoy_bogota()


# --- fecha acordada (A6) --------------------------------------------------------------------------------


def test_horizonte_igual_al_de_las_hojas() -> None:
    """A6: la constante propia de `envios` es la de `hojas_ruta` (no se importa por el ciclo)."""
    assert HORIZONTE_FECHA_ACORDADA_DIAS == MAX_DIAS_ADELANTE == 7


@pytest.mark.parametrize("dias", [0, 2, 7])
def test_fecha_acordada_en_el_horizonte(dias: int) -> None:
    dia = date(2026, 12, 18)
    fecha = dia + timedelta(days=dias)
    assert validar_fecha_acordada(fecha.isoformat(), dia_del_hecho=dia) == fecha


@pytest.mark.parametrize(
    "valor",
    [
        "2026-12-17",
        "2026-12-26",
        "no-fecha",
        "20261220",
        "2026-02-30",
        "\uff12\uff10\uff12\uff16-12-20",  # dígitos de ancho completo
        20261220,
        None,
    ],
)
def test_fecha_acordada_fuera_del_horizonte_o_mal_formada(valor: object) -> None:
    with pytest.raises(FechaAcordadaInvalida) as info:
        validar_fecha_acordada(valor, dia_del_hecho=date(2026, 12, 18))
    assert (info.value.codigo, info.value.status) == ("FECHA_ACORDADA_INVALIDA", 422)
    assert str(valor) not in info.value.detalle


# --- INTENTO_FALLIDO (D-01, D-17) -----------------------------------------------------------------------


def test_intento_fallido_con_la_hoja_en_curso(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, hoja = _en_ruta(s, actores)
    r = registrar_evento(s, _fallido(actores["repartidor"], envio, hoja))
    assert r.estado_operativo is E.CON_NOVEDAD
    assert [(b["estado"], b["hoja_ruta_id"]) for b in bultos_detalle(s, envio)] == [
        ("CON_NOVEDAD", hoja.id)
    ] * 2
    comparar_con_derivacion(s, envio)


def test_segunda_novedad_el_mismo_dia(sesion_lucg: Session, actores: Actores) -> None:
    """Fila CON_NOVEDAD · INTENTO_FALLIDO del plan 02: otra visita el mismo día sigue CON_NOVEDAD."""
    s = sesion_lucg
    envio, _ = _con_novedad(s, actores)
    r = registrar_novedad(s, actores, envio, causa="DIRECCION_INCORRECTA")
    assert r.estado_operativo is E.CON_NOVEDAD
    comparar_con_derivacion(s, envio)


def test_intento_fallido_con_la_hoja_cerrada(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, hoja = _en_ruta(s, actores)
    _cerrar(s, hoja)
    assert _rechaza(s, envio, _fallido(actores["repartidor"], envio, hoja), HojaCerrada) == (
        "HOJA_CERRADA",
        409,
    )


def test_intento_fallido_sin_la_salida_de_bodega(sesion_lucg: Session, actores: Actores) -> None:
    """EN_RUTA por CORRECCION sobre una hoja ABIERTA: sin salida no hay novedad (D-02 de 3.3)."""
    s = sesion_lucg
    a = actores["repartidor"]
    envio, _ = envio_dos_bultos(s, crear_cuenta(s))
    hoja = hoja_de(s, a)
    for tipo in (T.CLASIFICADO, T.ASIGNADO):
        payload = payload_bodega(tipo, zona_de_catalogo(s)) | payload_rutas(tipo, hoja)
        registrar_evento(s, de_usuario(actores, tipo, envio_id=envio, payload=payload))
    registrar_evento(s, _evento(T.CUSTODIA_REPARTIDOR, a, envio, payload_rutas(T.CUSTODIA_REPARTIDOR, hoja)))
    correccion = {
        "motivo": "Preparación",
        "estado_destino": "EN_RUTA",
        "custodia": {"tipo": "REPARTIDOR", "id": str(a)},
    }
    registrar_evento(s, de_usuario(actores, T.CORRECCION, envio_id=envio, payload=correccion))
    assert _rechaza(s, envio, _fallido(a, envio, hoja), HojaSinSalida) == ("HOJA_SIN_SALIDA", 409)


@pytest.mark.parametrize("payload_de", ["hoja_de_a", "hoja_de_b"])
def test_intento_fallido_por_otro_repartidor(sesion_lucg: Session, actores: Actores, payload_de: str) -> None:
    """T-3.4-15: B no marca la novedad de un bulto de la hoja de A."""
    s = sesion_lucg
    envio, hoja_a = _en_ruta(s, actores)
    b = crear_actor(s, "repartidor")
    hoja = hoja_a if payload_de == "hoja_de_a" else hoja_de(s, b)
    assert _rechaza(s, envio, _fallido(b, envio, hoja), HojaDeOtroRepartidor) == (
        "HOJA_DE_OTRO_REPARTIDOR",
        409,
    )


def test_intento_fallido_de_un_bulto_que_no_tiene(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, hoja = _en_ruta(s, actores)
    b = crear_actor(s, "repartidor")
    correccion = {
        "motivo": "Preparación",
        "estado_destino": "EN_RUTA",
        "custodia": {"tipo": "REPARTIDOR", "id": str(b)},
    }
    registrar_evento(s, de_usuario(actores, T.CORRECCION, envio_id=envio, payload=correccion))
    assert _rechaza(s, envio, _fallido(a, envio, hoja), NoLoTienes) == ("NO_LO_TIENES", 409)


@pytest.mark.parametrize("caso", ["sin_hoja", "sin_vehiculo", "otra_hoja"])
def test_intento_fallido_sin_la_hoja_vigente(sesion_lucg: Session, actores: Actores, caso: str) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, hoja = _en_ruta(s, actores)
    payload: dict[str, Any] = payload_rutas(T.INTENTO_FALLIDO, hoja) | {"causa": "AUSENTE"}
    if caso == "otra_hoja":
        payload["hoja_ruta_id"] = str(hoja_de(s, crear_actor(s, "repartidor")).id)
    else:
        del payload["hoja_ruta_id" if caso == "sin_hoja" else "vehiculo_id"]
    assert _rechaza(s, envio, _evento(T.INTENTO_FALLIDO, a, envio, payload), HojaInvalida) == (
        "HOJA_INVALIDA",
        422,
    )


# --- REPROGRAMADO (D-08) --------------------------------------------------------------------------------


@pytest.mark.parametrize("dias", [None, 0, 2, 7])
def test_reprogramado_del_repartidor(sesion_lucg: Session, actores: Actores, dias: int | None) -> None:
    """A6: del día del hecho a 7 días después; con una ventana de 10 días (WR-03: la fecha debe caber en la
    ventana del contrato, ver `test_reprogramado_fuera_de_la_ventana`)."""
    s = sesion_lucg
    envio, hoja = _con_novedad(s, actores, intentos_ventana_dias=10)
    extra = {} if dias is None else {"fecha_acordada": (_hoy() + timedelta(days=dias)).isoformat()}
    r = registrar_evento(s, _reprogramado(actores["repartidor"], envio, hoja, **extra))
    assert r.estado_operativo is E.REPROGRAMADO
    assert _estados(s, envio) == ["REPROGRAMADO"] * 2
    comparar_con_derivacion(s, envio)


def test_reprogramado_fuera_de_la_ventana(sesion_lucg: Session, actores: Actores) -> None:
    """WR-03 (revisión de 3.4): con la ventana por defecto (3 días desde hoy), el día 3 ya no cabe."""
    s = sesion_lucg
    envio, hoja = _con_novedad(s, actores)
    fecha = (_hoy() + timedelta(days=3)).isoformat()
    ev = _reprogramado(actores["repartidor"], envio, hoja, fecha_acordada=fecha)
    assert _rechaza(s, envio, ev, FechaFueraDeVentana) == ("FECHA_FUERA_DE_VENTANA", 422)


@pytest.mark.parametrize("fecha", ["ayer", "mas_ocho", "no-fecha", "2026/12/20"])
def test_reprogramado_con_fecha_acordada_invalida(sesion_lucg: Session, actores: Actores, fecha: str) -> None:
    s = sesion_lucg
    envio, hoja = _con_novedad(s, actores)
    valor = {
        "ayer": (_hoy() - timedelta(days=1)).isoformat(),
        "mas_ocho": (_hoy() + timedelta(days=8)).isoformat(),
    }.get(fecha, fecha)
    ev = _reprogramado(actores["repartidor"], envio, hoja, fecha_acordada=valor)
    assert _rechaza(s, envio, ev, FechaAcordadaInvalida) == ("FECHA_ACORDADA_INVALIDA", 422)


def test_reprogramado_del_coordinador_sin_custodia(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, hoja = _con_novedad(s, actores)
    fecha = (_hoy() + timedelta(days=1)).isoformat()
    r = registrar_evento(s, _reprogramado(actores["coordinador"], envio, hoja, fecha_acordada=fecha))
    assert r.estado_operativo is E.REPROGRAMADO
    comparar_con_derivacion(s, envio)


def test_reprogramado_de_otro_repartidor(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, hoja = _con_novedad(s, actores)
    b = crear_actor(s, "repartidor")
    ev = _reprogramado(b, envio, hoja)
    assert _rechaza(s, envio, ev, HojaDeOtroRepartidor) == ("HOJA_DE_OTRO_REPARTIDOR", 409)


def test_reprogramado_del_repartidor_sin_custodia(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    a = actores["repartidor"]
    envio, hoja = _con_novedad(s, actores)
    correccion = {
        "motivo": "Preparación",
        "estado_destino": "CON_NOVEDAD",
        "custodia": {"tipo": "REPARTIDOR", "id": str(crear_actor(s, "repartidor"))},
    }
    registrar_evento(s, de_usuario(actores, T.CORRECCION, envio_id=envio, payload=correccion))
    assert _rechaza(s, envio, _reprogramado(a, envio, hoja), NoLoTienes) == ("NO_LO_TIENES", 409)


@pytest.mark.parametrize("actor", ["repartidor", "coordinador"])
@pytest.mark.parametrize("caso", ["sin_hoja", "otra_hoja", "no_uuid"])
def test_reprogramado_sin_la_hoja_vigente(
    sesion_lucg: Session, actores: Actores, actor: str, caso: str
) -> None:
    s = sesion_lucg
    envio, hoja = _con_novedad(s, actores)
    payload: dict[str, Any] = payload_rutas(T.REPROGRAMADO, hoja)
    if caso == "sin_hoja":
        del payload["hoja_ruta_id"]
    else:
        payload["hoja_ruta_id"] = (
            "hoja-1" if caso == "no_uuid" else str(hoja_de(s, crear_actor(s, "repartidor")).id)
        )
    ev = _evento(T.REPROGRAMADO, actores[actor], envio, payload)
    assert _rechaza(s, envio, ev, HojaInvalida) == ("HOJA_INVALIDA", 422)


def test_reprogramado_con_la_hoja_cerrada(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, hoja = _con_novedad(s, actores)
    _cerrar(s, hoja)
    ev = _reprogramado(actores["repartidor"], envio, hoja)
    assert _rechaza(s, envio, ev, HojaCerrada) == ("HOJA_CERRADA", 409)


# --- FALTANTE (D-11) ------------------------------------------------------------------------------------


@pytest.mark.parametrize("observacion", [None, "", "   ", "x" * 501])
def test_faltante_sin_observacion(sesion_lucg: Session, actores: Actores, observacion: str | None) -> None:
    s = sesion_lucg
    envio, _ = _en_ruta(s, actores)
    payload = {} if observacion is None else {"observacion": observacion}
    ev = de_usuario(actores, T.FALTANTE, envio_id=envio, payload=payload)
    assert _rechaza(s, envio, ev, PayloadInvalido) == ("PAYLOAD_INVALIDO", 422)


def test_faltante_con_observacion_guarda_responsables(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio, _ = _en_ruta(s, actores)
    ev = de_usuario(actores, T.FALTANTE, envio_id=envio, payload={"observacion": "No volvió al cerrar ruta"})
    r = registrar_evento(s, ev)
    assert r.estado_operativo is E.FALTANTE
    servidor = s.execute(
        text("select payload -> '_servidor' from app.eventos where id = :id"), {"id": ev.id}
    ).scalar_one()
    responsables = {(x["custodia_tipo"], x["custodia_id"]) for x in servidor["responsables"]}
    assert responsables == {("REPARTIDOR", str(actores["repartidor"]))}
    assert len(servidor["responsables"]) == 2
    comparar_con_derivacion(s, envio)


# --- NOVEDAD_DECISION (D-15, D-16) ----------------------------------------------------------------------


def _devuelto(s: Session, actores: Actores) -> uuid.UUID:
    envio, hoja = _con_novedad(s, actores)
    retornar_bulto(s, actores, envio, None, hoja)
    assert _estados(s, envio) == ["DEVUELTO_BODEGA"] * 2
    return envio


@pytest.mark.parametrize(
    ("payload", "error"),
    [
        ({}, PayloadInvalido),
        ({"decision": "reasignar"}, PayloadInvalido),
        ({"decision": "INTENTO_EXTRA"}, PayloadInvalido),
        ({"decision": "INTENTO_EXTRA", "motivo": "  "}, PayloadInvalido),
        ({"decision": "REPROGRAMAR"}, FechaAcordadaInvalida),
        ({"decision": "REPROGRAMAR", "fecha_acordada": "no-fecha"}, FechaAcordadaInvalida),
    ],
)
def test_decision_con_payload_invalido(
    sesion_lucg: Session, actores: Actores, payload: dict[str, Any], error: type[ErrorDominio]
) -> None:
    s = sesion_lucg
    envio = _devuelto(s, actores)
    _rechaza(s, envio, de_usuario(actores, T.NOVEDAD_DECISION, envio_id=envio, payload=payload), error)


def test_decision_reprogramar_fuera_del_horizonte(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio = _devuelto(s, actores)
    payload = {"decision": "REPROGRAMAR", "fecha_acordada": (_hoy() + timedelta(days=8)).isoformat()}
    ev = de_usuario(actores, T.NOVEDAD_DECISION, envio_id=envio, payload=payload)
    assert _rechaza(s, envio, ev, FechaAcordadaInvalida) == ("FECHA_ACORDADA_INVALIDA", 422)


@pytest.mark.parametrize(
    "payload",
    [
        {"decision": "REINTENTAR"},
        {"decision": "INTENTO_EXTRA", "motivo": "El destinatario confirmó que estará"},
        {"decision": "REPROGRAMAR", "fecha_acordada": "hoy"},
    ],
)
def test_decision_sobre_devuelto_bodega(
    sesion_lucg: Session, actores: Actores, payload: dict[str, Any]
) -> None:
    s = sesion_lucg
    envio = _devuelto(s, actores)
    if payload.get("fecha_acordada") == "hoy":  # el último día de la ventana por defecto (WR-03)
        payload = payload | {"fecha_acordada": (_hoy() + timedelta(days=2)).isoformat()}
    r = registrar_evento(s, de_usuario(actores, T.NOVEDAD_DECISION, envio_id=envio, payload=payload))
    assert r.estado_operativo is E.DISPONIBLE_ASIGNACION
    comparar_con_derivacion(s, envio)


def test_intento_extra_sobre_disponible_no_cambia_el_estado(sesion_lucg: Session, actores: Actores) -> None:
    """EVENTOS_SIN_CAMBIO del plan 02: (NOVEDAD_DECISION, USUARIO) sobre DISPONIBLE_ASIGNACION."""
    s = sesion_lucg
    envio, _ = envio_dos_bultos(s, crear_cuenta(s))
    clasificado = payload_bodega(T.CLASIFICADO, zona_de_catalogo(s))
    registrar_evento(s, de_usuario(actores, T.CLASIFICADO, envio_id=envio, payload=clasificado))
    payload = {"decision": "INTENTO_EXTRA", "motivo": "Autorizado por la cuenta"}
    r = registrar_evento(s, de_usuario(actores, T.NOVEDAD_DECISION, envio_id=envio, payload=payload))
    assert r.estado_operativo is E.DISPONIBLE_ASIGNACION
    assert _estados(s, envio) == ["DISPONIBLE_ASIGNACION"] * 2
    comparar_con_derivacion(s, envio)
