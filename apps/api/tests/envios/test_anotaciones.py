"""Anotaciones del servidor en `registrar_evento` (D-15 de 3.2, ADR-030 §4, regla 3; T-3.2-14, T-3.2-15).

Las anotaciones las pone el servidor (nunca el cliente: `_servidor` está reservado en `EventoNuevo`) y van en
`payload._servidor` junto a `conflicto` y `responsables`, con una lista cerrada de claves y valores. La
columna `hora_dispositivo` conserva siempre la del teléfono (regla 7) y un reenvío sigue siendo duplicado con
otras anotaciones o sin ellas (`_servidor` no participa en la idempotencia).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import PayloadInvalido
from app.modules.envios.esquemas import CLAVE_SERVIDOR, EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    UBICACION,
    Actores,
    datos_envio,
    de_usuario,
    hoja_de,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    zona_de_catalogo,
)
from tests.fabricas import crear_cuenta

_T = TipoEvento


def _asignado(s: Session, actores: Actores) -> uuid.UUID:
    """Envío ASIGNADO a la hoja de hoy del repartidor de `actores` (ADR-029 §3)."""
    cuenta, guia = crear_cuenta(s), f"GUIA{uuid.uuid4().hex[:10].upper()}"
    envio_id = registrar_evento(
        s, de_usuario(actores, _T.ENVIO_CREADO), envio_nuevo=datos_envio(cuenta, guia)
    ).envio_id
    registrar_evento(s, de_usuario(actores, _T.RECEPCION_ESCANEO, envio_id=envio_id, ubicacion_id=UBICACION))
    zona, hoja = zona_de_catalogo(s), hoja_de(s, actores["repartidor"])
    for tipo in (_T.CLASIFICADO, _T.ASIGNADO):
        payload = payload_bodega(tipo, zona) | payload_rutas(tipo, hoja)
        registrar_evento(s, de_usuario(actores, tipo, envio_id=envio_id, payload=payload))
    return envio_id


def _custodia(s: Session, actores: Actores, envio_id: uuid.UUID, hora: datetime) -> EventoNuevo:
    repartidor = actores["repartidor"]
    return nuevo_evento(
        _T.CUSTODIA_REPARTIDOR,
        ActorTipo.USUARIO,
        actor_id=repartidor,
        envio_id=envio_id,
        hora_dispositivo=hora,
        payload=payload_rutas(_T.CUSTODIA_REPARTIDOR, hoja_de(s, repartidor)),
    )


def _guardado(s: Session, evento_id: uuid.UUID) -> Any:
    return (
        s.execute(text("select payload, hora_dispositivo from app.eventos where id = :i"), {"i": evento_id})
        .mappings()
        .one()
    )


def _conteo(s: Session, envio_id: uuid.UUID) -> int:
    return int(
        s.execute(text("select count(*) from app.eventos where envio_id = :e"), {"e": envio_id}).scalar_one()
    )


@pytest.mark.parametrize(
    "anotaciones",
    [
        {"hora_dispositivo_descartada": "FUTURA"},
        {"hora_dispositivo_descartada": "ANTERIOR_A_ASIGNACION"},
        {"dispositivo_revocado": True},
        {"hora_dispositivo_descartada": "FUTURA", "dispositivo_revocado": True},
    ],
    ids=["futura", "anterior_a_asignacion", "revocado", "ambas"],
)
def test_anotaciones_se_guardan_en_servidor(
    sesion_lucg: Session, actores: Actores, anotaciones: dict[str, Any]
) -> None:
    s = sesion_lucg
    envio_id = _asignado(s, actores)
    hora = datetime.now(UTC) + timedelta(days=2)  # del teléfono, futura: se conserva tal cual (regla 7)
    ev = _custodia(s, actores, envio_id, hora)
    r = registrar_evento(s, ev, anotaciones=anotaciones)
    assert r.estado_operativo is EstadoOperativo.EN_PODER_REPARTIDOR
    assert r.conflicto is None
    fila = _guardado(s, ev.id)
    assert fila["payload"][CLAVE_SERVIDOR] == anotaciones
    assert fila["hora_dispositivo"] == hora


@pytest.mark.parametrize(
    "anotaciones",
    [
        {"x": 1},
        {"hora_dispositivo_descartada": "AYER"},
        {"hora_dispositivo_descartada": None},
        {"dispositivo_revocado": False},
        {"dispositivo_revocado": 1},
        {"dispositivo_revocado": "true"},
        {"conflicto": "HORA_DISTINTA"},
        {"responsables": []},
    ],
    ids=["desconocida", "valor_fuera", "nulo", "revocado_falso", "uno", "texto", "conflicto", "resp"],
)
def test_anotaciones_invalidas_sin_evento(
    sesion_lucg: Session, actores: Actores, anotaciones: dict[str, Any]
) -> None:
    s = sesion_lucg
    envio_id = _asignado(s, actores)
    antes = _conteo(s, envio_id)
    ev = _custodia(s, actores, envio_id, datetime.now(UTC))
    with pytest.raises(PayloadInvalido) as exc:
        registrar_evento(s, ev, anotaciones=anotaciones)
    assert "AYER" not in exc.value.detalle and "HORA_DISTINTA" not in exc.value.detalle  # sin valores
    assert _conteo(s, envio_id) == antes


def test_anotaciones_invalidas_antes_del_permiso(sesion_lucg: Session, actores: Actores) -> None:
    """La lista cerrada se valida antes del permiso del actor: un actor sin permiso no la salta."""
    s = sesion_lucg
    envio_id = _asignado(s, actores)
    ev = nuevo_evento(
        _T.CUSTODIA_REPARTIDOR, ActorTipo.USUARIO, actor_id=uuid.uuid4(), envio_id=envio_id, payload={}
    )
    with pytest.raises(PayloadInvalido):
        registrar_evento(s, ev, anotaciones={"x": 1})


@pytest.mark.parametrize(
    ("primera", "segunda"),
    [
        ({"hora_dispositivo_descartada": "FUTURA"}, None),
        (None, {"dispositivo_revocado": True}),
        ({"hora_dispositivo_descartada": "FUTURA"}, {"hora_dispositivo_descartada": "ANTERIOR_A_ASIGNACION"}),
    ],
    ids=["luego_sin", "luego_con", "luego_otras"],
)
def test_anotaciones_reenvio_es_duplicado(
    sesion_lucg: Session,
    actores: Actores,
    primera: dict[str, Any] | None,
    segunda: dict[str, Any] | None,
) -> None:
    s = sesion_lucg
    envio_id = _asignado(s, actores)
    ev = _custodia(s, actores, envio_id, datetime.now(UTC))
    original = registrar_evento(s, ev, anotaciones=primera)
    antes = _conteo(s, envio_id)
    r = registrar_evento(s, ev, anotaciones=segunda)
    assert r.duplicado and r.evento_id == ev.id and r.hora_servidor == original.hora_servidor
    assert _conteo(s, envio_id) == antes
    payload = _guardado(s, ev.id)["payload"]
    assert payload.get(CLAVE_SERVIDOR) == primera  # gana la primera versión


def test_sin_anotaciones_no_cambia(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio_id = _asignado(s, actores)
    ev = _custodia(s, actores, envio_id, datetime.now(UTC))
    registrar_evento(s, ev)
    assert CLAVE_SERVIDOR not in _guardado(s, ev.id)["payload"]
    registrar_evento(s, ev, anotaciones={})  # vacías: igual que sin anotaciones (duplicado)
    assert CLAVE_SERVIDOR not in _guardado(s, ev.id)["payload"]


def test_anotaciones_junto_a_conflicto(sesion_lucg: Session, actores: Actores) -> None:
    """Una entrega IMILE repetida con otra hora es conflicto; la anotación se suma sin pisarlo."""
    s = sesion_lucg
    cuenta, guia = crear_cuenta(s), f"GUIA{uuid.uuid4().hex[:10].upper()}"
    primera = registrar_evento(
        s,
        nuevo_evento(_T.IMILE_ENTREGA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(cuenta, guia),
    )
    ev = nuevo_evento(
        _T.IMILE_ENTREGA,
        ActorTipo.CONECTOR,
        envio_id=primera.envio_id,
        hora_dispositivo=datetime.now(UTC) + timedelta(hours=1),
    )
    r = registrar_evento(s, ev, anotaciones={"dispositivo_revocado": True})
    assert r.conflicto is not None
    servidor = _guardado(s, ev.id)["payload"][CLAVE_SERVIDOR]
    assert servidor["conflicto"] == r.conflicto and servidor["dispositivo_revocado"] is True
