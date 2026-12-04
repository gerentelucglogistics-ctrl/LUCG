"""Derivación pura del estado del envío (esqueleto RED, plan 01.1-05)."""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.modules.envios.estados import (
    ActorTipo,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)


@dataclass(frozen=True)
class Proyeccion:
    estado: EstadoOperativo | None
    custodia_tipo: TipoCustodia
    custodia_id: uuid.UUID | None
    estado_recaudo: EstadoRecaudo
    estado_facturacion: EstadoFacturacion
    marcas: frozenset[str]


@dataclass(frozen=True)
class EventoAplicable:
    id: uuid.UUID
    tipo: TipoEvento
    actor_tipo: ActorTipo
    hora_servidor: datetime
    actor_id: uuid.UUID | None = None
    ubicacion_id: uuid.UUID | None = None
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Aplicacion:
    proyeccion: Proyeccion
    conflicto: str | None


@dataclass(frozen=True)
class Correccion:
    estado_destino: EstadoOperativo
    custodia_tipo: TipoCustodia | None
    custodia_id: uuid.UUID | None
    motivo: str
    corrige_evento_id: uuid.UUID | None


def inicial(monto_recaudo: Decimal | None) -> Proyeccion:
    raise NotImplementedError


def leer_correccion(payload: Mapping[str, Any]) -> Correccion:
    raise NotImplementedError


def aplicar(p: Proyeccion, e: EventoAplicable, *, evento_facturable: str = "ENTREGADO") -> Aplicacion:
    raise NotImplementedError


def derivar_estado(
    eventos: Iterable[EventoAplicable],
    *,
    monto_recaudo: Decimal | None,
    evento_facturable: str = "ENTREGADO",
) -> Proyeccion:
    raise NotImplementedError
