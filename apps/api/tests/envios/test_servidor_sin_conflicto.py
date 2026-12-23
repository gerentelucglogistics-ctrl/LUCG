"""Regresión de ADR-030 §4: `payload._servidor` ya no significa conflicto (T-3.2-17b).

Las consultas que excluyen los eventos en conflicto (`envios/consulta.py`, `envios/seguimiento.py` y
`conectores/imile/cierre_mes.py`) miran `_servidor -> 'conflicto'`: un evento con solo anotaciones del
servidor (D-15 de 3.2) cuenta y uno con conflicto (con anotaciones o sin ellas) sigue excluido.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conectores.imile import cierre_mes
from app.modules.envios import consulta, seguimiento
from app.modules.envios.esquemas import EventoRegistrado
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import UBICACION, datos_envio, nuevo_evento
from tests.fabricas import crear_cuenta_imile

_T = TipoEvento
REVOCADO: dict[str, Any] = {"dispositivo_revocado": True}
#: Base de las horas del dispositivo: mediodía de Bogotá de hace cinco días (contrato vigente, sin futuro).
BASE = (datetime.now(BOGOTA) - timedelta(days=5)).replace(hour=12, minute=0, second=0, microsecond=0)
AHORA = datetime.now(UTC)


def _llegada(
    s: Session, cuenta: uuid.UUID, hora: datetime, anotaciones: dict[str, Any] | None = None
) -> EventoRegistrado:
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    ev = nuevo_evento(_T.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION, hora_dispositivo=hora)
    return registrar_evento(s, ev, envio_nuevo=datos_envio(cuenta, guia), anotaciones=anotaciones)


def _sobre(
    s: Session,
    tipo: TipoEvento,
    envio_id: uuid.UUID,
    hora: datetime,
    anotaciones: dict[str, Any] | None = None,
) -> EventoRegistrado:
    extra = {"ubicacion_id": UBICACION} if tipo is _T.IMILE_LLEGADA else {}
    ev = nuevo_evento(tipo, ActorTipo.CONECTOR, envio_id=envio_id, hora_dispositivo=hora, **extra)
    return registrar_evento(s, ev, anotaciones=anotaciones)


def _entregado(s: Session, anotaciones: dict[str, Any] | None = None) -> tuple[uuid.UUID, uuid.UUID]:
    """(cuenta, envío) con llegada y entrega del conector, ambas con `anotaciones`; la entrega en BASE."""
    cuenta = crear_cuenta_imile(s)
    envio_id = _llegada(s, cuenta, BASE - timedelta(days=1), anotaciones).envio_id
    r = _sobre(s, _T.IMILE_ENTREGA, envio_id, BASE, anotaciones)
    assert r.conflicto is None
    return cuenta, envio_id


def _conflicto(s: Session, tipo: TipoEvento, envio_id: uuid.UUID, hora: datetime) -> None:
    """Repetido del conector con otra hora: conflicto, además con una anotación (sigue siendo conflicto)."""
    r = _sobre(s, tipo, envio_id, hora, REVOCADO)
    assert r.conflicto is not None


# --- envios/consulta.py ----------------------------------------------------------------------------------


def test_consulta_anotado_cuenta(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, envio_id = _entregado(s, REVOCADO)
    [entrega] = consulta.entregas_imile_del_dia(s, cuenta, BASE.date())
    assert (entrega.envio_id, entrega.llegadas) == (envio_id, 1)
    assert consulta.dias_de_entrega(s, [envio_id]) == [BASE.date()]
    assert cuenta in consulta.cuentas_con_entregas_imile(s)


def test_consulta_conflicto_no_cuenta(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, envio_id = _entregado(s)
    otro_dia = BASE + timedelta(days=2)
    _conflicto(s, _T.IMILE_ENTREGA, envio_id, otro_dia)
    _conflicto(s, _T.IMILE_LLEGADA, envio_id, BASE - timedelta(days=2))
    assert consulta.entregas_imile_del_dia(s, cuenta, otro_dia.date()) == []
    [entrega] = consulta.entregas_imile_del_dia(s, cuenta, BASE.date())
    assert entrega.llegadas == 1
    assert consulta.dias_de_entrega(s, [envio_id]) == [BASE.date()]


# --- envios/seguimiento.py -------------------------------------------------------------------------------


def test_seguimiento_anotado_cuenta(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    hora = BASE - timedelta(days=1)
    envio_id = _llegada(s, cuenta, hora, REVOCADO).envio_id
    [p] = seguimiento.pendientes(s, cuenta, ahora=AHORA).items
    assert (p.envio_id, p.llegada) == (envio_id, hora)
    assert seguimiento.resumen(s, cuenta, ahora=AHORA).pendientes_sin_llegada == 0

    _sobre(s, _T.IMILE_ENTREGA, envio_id, BASE, REVOCADO)
    assert seguimiento.aviso_datos(s, cuenta, ahora=AHORA).ultima_entrega_importada == BASE
    assert seguimiento.pendientes(s, cuenta, ahora=AHORA).total == 0  # entregado


def test_seguimiento_conflicto_no_cuenta(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    hora = BASE - timedelta(days=1)
    envio_id = _llegada(s, cuenta, hora).envio_id
    _conflicto(s, _T.IMILE_LLEGADA, envio_id, hora - timedelta(days=1))
    [p] = seguimiento.pendientes(s, cuenta, ahora=AHORA).items
    assert p.llegada == hora  # la llegada en conflicto (más temprana) no la mueve

    _sobre(s, _T.IMILE_ENTREGA, envio_id, BASE)
    _conflicto(s, _T.IMILE_ENTREGA, envio_id, BASE + timedelta(hours=3))
    assert seguimiento.aviso_datos(s, cuenta, ahora=AHORA).ultima_entrega_importada == BASE


# --- entrega aplicada desde la bandeja (ADR-034 §8, enmienda de ADR-032) ----------------------------------


def test_correccion_de_conflicto_la_confirma_imile(sesion_lucg: Session, coordinador: uuid.UUID) -> None:
    """La CORRECCION de conflicto lleva la marca; la IMILE_ENTREGA posterior la confirma sin conflicto."""
    s = sesion_lucg
    envio_id = _llegada(s, crear_cuenta_imile(s), BASE - timedelta(days=1)).envio_id
    payload = {
        "estado_destino": "ENTREGADO",
        "motivo": "Entrega aplicada desde la bandeja",
        "custodia": {"tipo": "DESTINATARIO"},
        "conflicto_id": str(uuid.uuid4()),
    }
    aplicada = nuevo_evento(
        _T.CORRECCION, ActorTipo.USUARIO, envio_id=envio_id, actor_id=coordinador, payload=payload
    )
    registrar_evento(s, aplicada)
    assert "entregado_por_lucg" in _marcas(s, envio_id)
    r = _sobre(s, _T.IMILE_ENTREGA, envio_id, BASE)
    assert r.conflicto is None
    assert _marcas(s, envio_id) == ["entregado_por_lucg"]


def test_correccion_a_entregado_sin_conflicto_id_sigue_en_conflicto(
    sesion_lucg: Session, coordinador: uuid.UUID
) -> None:
    s = sesion_lucg
    envio_id = _llegada(s, crear_cuenta_imile(s), BASE - timedelta(days=1)).envio_id
    payload = {"estado_destino": "ENTREGADO", "motivo": "Entregado", "custodia": {"tipo": "DESTINATARIO"}}
    corr = nuevo_evento(
        _T.CORRECCION, ActorTipo.USUARIO, envio_id=envio_id, actor_id=coordinador, payload=payload
    )
    registrar_evento(s, corr)
    assert "entregado_por_lucg" not in _marcas(s, envio_id)
    assert _sobre(s, _T.IMILE_ENTREGA, envio_id, BASE).conflicto is not None


def _marcas(s: Session, envio_id: uuid.UUID) -> list[str]:
    return sorted(
        s.execute(text("select marcas from app.envios where id = :id"), {"id": envio_id}).scalar_one() or []
    )


# --- conectores/imile/cierre_mes.py ----------------------------------------------------------------------


def test_cierre_anotado_cuenta(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    _llegada(s, cuenta, BASE, REVOCADO)
    assert cuenta in cierre_mes._cuentas_del_cierre(s, BASE + timedelta(hours=1))


def test_cierre_conflicto_no_cuenta(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    envio_id = _llegada(s, cuenta, BASE).envio_id
    _conflicto(s, _T.IMILE_LLEGADA, envio_id, BASE - timedelta(days=2))
    corte = BASE - timedelta(days=1)  # solo la llegada en conflicto cae antes del corte
    assert cuenta not in cierre_mes._cuentas_del_cierre(s, corte)
    assert cuenta in cierre_mes._cuentas_del_cierre(s, BASE)
