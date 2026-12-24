"""Entradas y salidas de la API de devoluciones (fase 4.1, D-01..D-06; ADR-035).

Las entradas rechazan campos de más (`extra="forbid"`) y recortan los textos. Las salidas no llevan datos del
destinatario ni la observación libre. `motivo` y `motivo_crc` van siempre en campos separados (ADR-035 §2).
"""

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints

from app.modules.envios.esquemas import HoraUTC
from app.modules.envios.estados import EstadoOperativo

EstadoDevolucion = Literal["POR_DEVOLVER", "EN_LOTE", "CANCELADA"]


def _recortar(v: object) -> object:
    return v.strip() if isinstance(v, str) else v


def _recortar_u_omitir(v: object) -> object:
    """Un texto en blanco cuenta como no enviado."""
    texto = _recortar(v)
    return None if texto == "" else texto


Observacion = Annotated[
    Annotated[str, StringConstraints(max_length=500)] | None, BeforeValidator(_recortar_u_omitir)
]
MotivoCancelacion = Annotated[
    str, BeforeValidator(_recortar), StringConstraints(min_length=10, max_length=500)
]


class DevolverIn(BaseModel):
    """Decisión de devolver. `motivo_codigo` solo sin intento fallido (D-04)."""

    model_config = ConfigDict(extra="forbid")

    motivo_codigo: Annotated[str, StringConstraints(max_length=60)] | None = None
    observacion: Observacion = None


class CancelarDevolucionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    motivo: MotivoCancelacion


class BultoDevolucionOut(BaseModel):
    bulto_id: uuid.UUID
    codigo_mostrado: str
    posicion: str
    estado: EstadoOperativo


class MotivoDerivadoOut(BaseModel):
    """Motivo que sale del último intento fallido; `texto` es solo para mostrar."""

    motivo: str
    motivo_crc: str
    texto: str


class MotivoDevolucionOut(BaseModel):
    """Motivo del catálogo para un envío sin intento fallido."""

    codigo: str
    nombre: str
    exige_observacion: bool


class LoteDevolucionAbiertoOut(BaseModel):
    """Lote abierto que ya tiene bultos del envío."""

    id: uuid.UUID
    numero: int


class PropuestaDevolucionOut(BaseModel):
    """Lo que pasaría al devolver el envío (D-03): no se eligen bultos sueltos."""

    envio_id: uuid.UUID
    guia: str
    cuenta: str
    total_bultos: int
    bultos_que_entran: list[BultoDevolucionOut]
    bultos_que_no: list[BultoDevolucionOut]
    motivo_derivado: MotivoDerivadoOut | None
    motivos: list[MotivoDevolucionOut]
    lote: LoteDevolucionAbiertoOut | None


class DevolucionOut(BaseModel):
    """La decisión de devolver un envío. Es lo que se guarda para la idempotencia: sin la observación."""

    id: uuid.UUID
    envio_id: uuid.UUID
    estado: EstadoDevolucion
    motivo: str
    motivo_crc: str
    decidido_en: HoraUTC
    cancelado_en: HoraUTC | None = None
