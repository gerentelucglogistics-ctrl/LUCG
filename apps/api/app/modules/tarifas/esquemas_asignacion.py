"""Entrada y salida de «Precios por resolver» y de asignar una tarifa (fase 5.1, D-11, D-12, D-22)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.modules.tarifas.esquemas import MotivoSinTarifa

AvisoPrecio = Literal["SIN_TARIFA", "SIN_PESO"]
MotivoPorResolver = MotivoSinTarifa | Literal["SIN_PESO"]
AccionPrecio = Literal["ASIGNAR", "CORREGIR_PESO"]


class PrecioPorResolverOut(BaseModel):
    """Un envío sin tarifa, o cobrado con el base porque falta el peso."""

    envio_id: uuid.UUID
    guia_lucg: str
    cuenta_id: uuid.UUID
    cuenta: str
    #: Nulo si el envío no tiene municipio.
    municipio: str | None
    #: Solo si el precio salió de la excepción de esa zona.
    zona: str | None
    #: Día de Bogotá: la llegada a bodega en un aliado; la creación de la guía en las demás cuentas.
    aceptado_el: date
    #: La fecha es la de la entrega porque falta la llegada (D-21).
    provisional: bool
    peso_kg: Decimal | None
    #: Nulo es «sin precio».
    total: int | None
    aviso: AvisoPrecio
    motivo: MotivoPorResolver
    acciones_permitidas: list[AccionPrecio]


class PaginaPorResolver(BaseModel):
    #: Los del filtro completo, no los de la página.
    total: int
    #: De ellos, a cuántos se les puede asignar una tarifa.
    asignables: int
    posicion: int
    limite: int
    items: list[PrecioPorResolverOut]
