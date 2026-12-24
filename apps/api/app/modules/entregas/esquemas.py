"""Contratos del módulo `entregas` (fase 3.3; ADR-031 §1, §2, §6-§8).

- Entradas de la cola del teléfono (`/sync/eventos`): `PayloadRutaIniciada` y `PayloadEntrega`. Se validan
  dentro del manejador: un payload que no cumple rechaza solo ese ítem (PAYLOAD_INVALIDO). Sin claves extra.
- El documento del receptor es **digitado** (nunca una foto) con los seis tipos de liquidación, sin TI (D-23).
- Ubicación: exactamente uno de `ubicacion` (punto de la entrega, D-03) o `ubicacion_falta` (D-04: nunca
  bloquea la entrega).
- Evidencias declaradas: ≤ 3 FOTO y ≤ 1 FIRMA, JPEG ≤ 512 KB (límite del bucket `evidencias`).
- `recaudo`: texto decimal en el JSON, solo efectivo y por el valor completo (D-13, D-14); misma escala que
  `envios.monto_recaudo` (numeric(14,2)).
- Salidas de consola con nombres únicos en el OpenAPI.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.envios.esquemas import HoraDispositivo
from app.modules.liquidacion.esquemas import TipoDocumento

#: Fotos por entrega (D-11).
MAX_FOTOS = 3
#: Firmas por entrega.
MAX_FIRMAS = 1
#: Precisión del GPS a partir de la cual la consola marca PRECISION_BAJA (ADR-031 §7).
PRECISION_BAJA_M = 100
#: Tamaño máximo de una evidencia (`file_size_limit` del bucket `evidencias`).
MAX_BYTES_EVIDENCIA = 524_288

ClaseEvidencia = Literal["FOTO", "FIRMA"]
UbicacionFalta = Literal["SIN_PERMISO", "SIN_POSICION"]
MarcaUbicacion = Literal["SIN_COORDENADAS", "PRECISION_BAJA"]


class PayloadRutaIniciada(BaseModel):
    """Payload de RUTA_INICIADA (D-01): un ítem por bulto; la hoja y el vehículo los resuelve el servidor."""

    model_config = ConfigDict(extra="forbid")

    bulto_id: uuid.UUID


class ReceptorIn(BaseModel):
    """Quien recibió (HP-06): tipo de `app.tipos_receptor`, nombre legible y documento digitado (D-10)."""

    model_config = ConfigDict(extra="forbid")

    tipo: str = Field(min_length=1, max_length=20)
    nombre: str = Field(min_length=2, max_length=120)
    documento_tipo: TipoDocumento
    documento: str = Field(pattern=r"^[0-9A-Za-z]{3,20}$")


class UbicacionIn(BaseModel):
    """El punto de la entrega (una lectura, D-03) con la hora de la posición (regla 7)."""

    model_config = ConfigDict(extra="forbid")

    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    precision_m: float = Field(ge=0, le=100_000, allow_inf_nan=False)
    hora: HoraDispositivo


class EvidenciaDeclarada(BaseModel):
    """Una foto o firma que el teléfono subirá después del ítem (D-20); `id` lo genera el teléfono."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    clase: ClaseEvidencia
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: int = Field(ge=1, le=MAX_BYTES_EVIDENCIA)


class PayloadEntrega(BaseModel):
    """Payload del ítem ENTREGA (D-05..D-16): uno o varios bultos de un envío entregados a la vez."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID
    bultos: list[uuid.UUID] = Field(min_length=1, max_length=100)
    receptor: ReceptorIn
    observaciones: str | None = Field(default=None, max_length=500)
    evidencias: list[EvidenciaDeclarada] = Field(default_factory=list, max_length=MAX_FOTOS + MAX_FIRMAS)
    ubicacion: UbicacionIn | None = None
    ubicacion_falta: UbicacionFalta | None = None
    recaudo: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)

    @model_validator(mode="after")
    def _coherente(self) -> Self:
        if len(set(self.bultos)) != len(self.bultos):
            raise ValueError("bultos repetidos")
        if (self.ubicacion is None) == (self.ubicacion_falta is None):
            raise ValueError("exactamente uno de ubicacion y ubicacion_falta")
        if len({e.id for e in self.evidencias}) != len(self.evidencias):
            raise ValueError("evidencias repetidas")
        fotos = sum(1 for e in self.evidencias if e.clase == "FOTO")
        if fotos > MAX_FOTOS or len(self.evidencias) - fotos > MAX_FIRMAS:
            raise ValueError("demasiadas evidencias de una clase")
        return self


# --- salidas de consola ------------------------------------------------------------------------------------


class EvidenciaEntregaOut(BaseModel):
    """Una evidencia de la entrega; `url` firmada (300 s) solo si ya subió."""

    id: uuid.UUID
    clase: ClaseEvidencia
    subida: bool
    url: str | None = None
    expira_en_segundos: int | None = None


class PruebaEntregaOut(BaseModel):
    """Prueba de entrega (HP-06) con el documento enmascarado (D-10) y las marcas derivadas del GPS."""

    entrega_id: uuid.UUID
    hora: datetime
    hora_dispositivo: datetime | None = None
    bultos: list[uuid.UUID]
    receptor_tipo: str
    receptor_tipo_nombre: str | None = None
    receptor_nombre: str
    documento: str  # enmascarado, p. ej. «CC ••••5678»
    observaciones: str | None = None
    mapa: str | None = None
    precision_m: float | None = None
    marca_ubicacion: MarcaUbicacion | None = None
    evidencias: list[EvidenciaEntregaOut]
    evidencias_pendientes: int


class PruebaNovedadOut(BaseModel):
    """Prueba de una novedad (D-02, Hallazgo 5; ADR-033 §9): causa, nota, repartidor, ubicación y fotos.

    Misma forma que `PruebaEntregaOut` en hora, ubicación y evidencias (la consola reutiliza sus piezas):
    `hora` es la efectiva (D-17 de 3.3) y `hora_dispositivo` la del teléfono (regla 7).
    """

    novedad_id: uuid.UUID
    hora: datetime
    hora_dispositivo: datetime | None = None
    bultos: list[uuid.UUID]
    causa: str
    causa_nombre: str | None = None
    nota: str | None = None
    repartidor_nombre: str | None = None
    mapa: str | None = None
    precision_m: float | None = None
    marca_ubicacion: MarcaUbicacion | None = None
    evidencias: list[EvidenciaEntregaOut]
    evidencias_pendientes: int


class EvidenciaSubidaOut(BaseModel):
    """Respuesta de la subida de una evidencia declarada (idempotente por `evidencia_id`)."""

    evidencia_id: uuid.UUID
    subida_en: datetime
