"""Ayudas de las pruebas de la consola de novedades (fase 3.4, plan 11): lista «Novedades» y decisiones.

Escenarios con eventos reales (`registrar_evento`, nunca INSERT de eventos) sobre la hoja de hoy del
repartidor A de `ActoresRutas` (`operacion_de`): novedad, retorno a bodega, reintentar, reprogramar y
entrega. Todo se revierte con `sesion_lucg`.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    Actores,
    de_usuario,
    hoja_de,
    llevar_a_novedad,
    nuevo_evento,
    retornar_bulto,
)
from tests.fabricas import crear_contrato, crear_cuenta
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_rutas import ActoresRutas
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.recepcion.conftest import REGLAS_RELACION

T = TipoEvento
MOTIVO = "El destinatario llamó y pidió otra visita"


def principal(actores: ActoresRutas, rol: str) -> Principal:
    return Principal(user_id=str(actores[rol]), org_tipo="lucg", org_id=None, roles=[rol])


def hoy() -> date:
    return datetime.now(BOGOTA).date()


def hace_dias(dias: int) -> datetime:
    """Mediodía de Bogotá de hace `dias` días (hora del dispositivo de un intento del pasado)."""
    return datetime.combine(hoy() - timedelta(days=dias), datetime.min.time(), BOGOTA).replace(hour=12)


def cuenta(s: Session, **reglas: Any) -> uuid.UUID:
    """Cuenta DIRECTO con contrato vigente `REGLAS_RELACION` más `reglas` (p. ej. `intentos_max=1`)."""
    c = crear_cuenta(s, f"Cuenta novedades {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    crear_contrato(s, c, {**REGLAS_RELACION, **reglas})
    return c


def envio(s: Session, cuenta_id: uuid.UUID, operacion: Actores, n: int = 1) -> EnvioBultos:
    """Envío de `n` bultos RECIBIDO_BODEGA (los ayudantes de `tests/envios` lo llevan a la ruta)."""
    contexto_coordinador(s)
    return crear_envio_bultos(s, cuenta_id, n=n, actores=operacion)


def con_novedad(
    s: Session,
    operacion: Actores,
    cuenta_id: uuid.UUID,
    *,
    causa: str = "AUSENTE",
    hora: datetime | None = None,
) -> EnvioBultos:
    """Envío de un bulto CON_NOVEDAD en la hoja EN_CURSO de hoy del repartidor A."""
    e = envio(s, cuenta_id, operacion)
    llevar_a_novedad(s, operacion, e.envio_id, causa=causa, hora=hora)
    return e


def devuelto(
    s: Session, operacion: Actores, cuenta_id: uuid.UUID, *, hora: datetime | None = None
) -> EnvioBultos:
    """Envío de un bulto DEVUELTO_BODEGA tras una novedad (RETORNO_BODEGA con la hoja del intento)."""
    e = con_novedad(s, operacion, cuenta_id, hora=hora)
    retornar_bulto(s, operacion, e.envio_id, e.bultos[0], hoja_de(s, operacion["repartidor"]))
    return e


def decision(s: Session, operacion: Actores, e: EnvioBultos, **payload: Any) -> None:
    """NOVEDAD_DECISION explícita por `registrar_evento` (p. ej. `decision="REINTENTAR"`), por bulto."""
    hora = datetime.now(UTC)
    for b in e.bultos:
        ev = de_usuario(
            operacion,
            T.NOVEDAD_DECISION,
            envio_id=e.envio_id,
            bulto_id=b,
            hora_dispositivo=hora,
            payload=payload,
        )
        registrar_evento(s, ev)


def disponible_tras_novedad(
    s: Session, operacion: Actores, cuenta_id: uuid.UUID, *, hora: datetime | None = None
) -> EnvioBultos:
    """Retornado y reintentado (NOVEDAD_DECISION REINTENTAR): DISPONIBLE_ASIGNACION con un intento usado."""
    e = devuelto(s, operacion, cuenta_id, hora=hora)
    decision(s, operacion, e, decision="REINTENTAR")
    return e


def reprogramado_por_repartidor(s: Session, operacion: Actores, e: EnvioBultos, fecha: date | None) -> None:
    """REPROGRAMADO del repartidor A (con la custodia) con la hoja vigente y la fecha acordada si viene."""
    hoja = hoja_de(s, operacion["repartidor"])
    payload: dict[str, Any] = {"hoja_ruta_id": str(hoja.id)}
    if fecha is not None:
        payload["fecha_acordada"] = fecha.isoformat()
    for b in e.bultos:
        ev = nuevo_evento(
            T.REPROGRAMADO,
            ActorTipo.USUARIO,
            actor_id=operacion["repartidor"],
            envio_id=e.envio_id,
            bulto_id=b,
            payload=payload,
        )
        registrar_evento(s, ev)


def estado(s: Session, bulto_id: uuid.UUID) -> str:
    valor: str = s.execute(
        text("select estado::text from app.bultos where id = :b"), {"b": bulto_id}
    ).scalar_one()
    return valor


def eventos(s: Session, envio_id: uuid.UUID, tipo: str) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select id, bulto_id, actor_id, payload, hora_dispositivo from app.eventos"
            " where envio_id = :e and tipo::text = :t order by hora_servidor, id"
        ),
        {"e": envio_id, "t": tipo},
    ).mappings()
    return [dict(f) for f in filas]


@dataclass(frozen=True)
class Hoja:
    id: uuid.UUID
    repartidor_nombre: str


def hoja_del_repartidor(s: Session, operacion: Actores) -> Hoja:
    h = hoja_de(s, operacion["repartidor"])
    return Hoja(h.id, h.repartidor_nombre)
