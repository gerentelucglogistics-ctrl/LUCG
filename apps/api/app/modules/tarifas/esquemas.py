"""Entrada y salida de las tarifas de cuenta (fase 5.1, ADR-040).

Los nombres son únicos en el OpenAPI: `TarifaIn` y `TarifaOut` son de liquidación. Montos en pesos enteros
antes de impuestos (D-17).
"""

import uuid
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.tarifas.calculo import Concepto

_MAXIMO = 1_000_000_000
#: Las excepciones son por municipio o zona de la cobertura: de sobra, y acota el cuerpo.
MAX_EXCEPCIONES = 200
_Base = Annotated[int, Field(strict=True, ge=1, le=_MAXIMO)]
_Monto = Annotated[int, Field(strict=True, ge=0, le=_MAXIMO)]
_Kilos = Annotated[int, Field(strict=True, ge=0, le=1_000)]

EstadoTarifa = Literal["VIGENTE", "PROGRAMADA", "CERRADA"]
#: Por qué la fecha mínima es esa: nada rige ni está programado, hay una vigente o hay una programada.
RazonFechaMinima = Literal["PRIMERA", "SIGUIENTE", "CON_PROGRAMADA"]


class ValoresTarifaIn(BaseModel):
    """Precio de un destino. En devolución y adicionales, 0 es «no se cobra»."""

    model_config = ConfigDict(extra="forbid")

    base: _Base
    kilos_incluidos: _Kilos | None = None
    kilo_adicional: _Monto = 0
    bulto_adicional: _Monto = 0
    devolucion: _Monto | None = None

    @field_validator("devolucion")
    @classmethod
    def _sin_devolucion(cls, valor: int | None) -> int | None:
        return valor or None

    @model_validator(mode="after")
    def _kilos(self) -> Self:
        if self.kilo_adicional and self.kilos_incluidos is None:
            raise ValueError("con kilo adicional faltan los kilos incluidos")
        return self


class ExcepcionTarifaIn(ValoresTarifaIn):
    """Reemplaza los cinco valores en un municipio o en una de sus zonas."""

    municipio_codigo: Annotated[str, Field(pattern=r"^[0-9]{5}$")]
    zona_id: uuid.UUID | None = None


class TarifaCuentaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vigente_desde: Annotated[date, Field(le=date(2100, 12, 31))]
    #: El precio de todos los destinos, obligatorio.
    valores: ValoresTarifaIn
    excepciones: Annotated[list[ExcepcionTarifaIn], Field(max_length=MAX_EXCEPCIONES)] = []

    @model_validator(mode="after")
    def _destinos_distintos(self) -> Self:
        destinos = {(e.municipio_codigo, e.zona_id) for e in self.excepciones}
        if len(destinos) != len(self.excepciones):
            raise ValueError("hay dos excepciones para el mismo destino")
        return self


class ValoresTarifaOut(BaseModel):
    base: int
    kilos_incluidos: int | None
    kilo_adicional: int
    bulto_adicional: int
    devolucion: int | None


class ExcepcionTarifaOut(ValoresTarifaOut):
    municipio_codigo: str
    zona_id: uuid.UUID | None


class FechaMinimaOut(BaseModel):
    """Desde qué día puede empezar una tarifa nueva o una programada que se edita (D-08)."""

    fecha: date
    razon: RazonFechaMinima


class TarifaCuentaOut(BaseModel):
    """Una tarifa con los valores de su revisión actual."""

    id: uuid.UUID
    #: Nulo en la tarifa general.
    cuenta_id: uuid.UUID | None
    servicio: str
    vigente_desde: date
    vigente_hasta: date | None
    estado: EstadoTarifa
    revision_actual: int
    valores: ValoresTarifaOut
    excepciones: list[ExcepcionTarifaOut]


class LineaPrecioOut(BaseModel):
    concepto: Concepto
    cantidad: int
    unitario: int
    subtotal: int


class DestinoPrecioOut(BaseModel):
    """El destino de la tarifa que se aplicó, por nombre; los dos nulos: todos los destinos."""

    municipio: str | None
    zona: str | None


class TarifaDelPrecioOut(BaseModel):
    id: uuid.UUID
    #: La tarifa general de LUCG, no una propia de la cuenta (D-05).
    general: bool
    vigente_desde: date
    #: Nulo si falta el destino (SIN_DESTINO).
    destino: DestinoPrecioOut | None


class PrecioEnvioOut(BaseModel):
    """Precio guardado de un envío, antes de impuestos (D-07, D-17). Solo para quien tiene `tarifas.ver`."""

    situacion: Literal["PRECIO_AL_LLEGAR", "CON_PRECIO", "SIN_TARIFA"]
    motivo: Literal["SIN_DESTINO"] | None
    #: Nulo es «sin precio»; 0 es un precio.
    total: int | None
    #: Los sumandos del total, sin los que suman 0; vacío sin precio.
    lineas: list[LineaPrecioOut]
    #: Los que cubre el base; nulo si la tarifa no cobra kilo adicional.
    kilos_incluidos: int | None
    tarifa: TarifaDelPrecioOut | None
    #: Día de Bogotá que decidió la tarifa; nulo mientras un aliado no llega.
    aceptado_el: date | None
    #: La fecha es la de la entrega porque falta la llegada (D-21).
    provisional: bool
    #: Se cobró el base porque falta el peso (D-11).
    sin_peso: bool
