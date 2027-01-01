"""Entrada y salida de «Precios por resolver» y de asignar una tarifa (fase 5.1, D-11, D-12, D-22)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.modules.tarifas.esquemas import MotivoSinTarifa
from app.modules.tarifas.esquemas_correccion import HuellaVista, MotivoTarifa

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
    #: El peso es el de todos juntos: al corregirlo hay que decirlo.
    bultos: int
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


class AlcanceEnvioIn(BaseModel):
    """Un envío."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID


class AlcanceCuentaIn(BaseModel):
    """Todos los envíos sin tarifa de la cuenta. Los elige el servidor: aquí no viajan ids."""

    model_config = ConfigDict(extra="forbid")

    cuenta_id: uuid.UUID
    aviso: Literal["SIN_TARIFA"]


AlcanceIn = AlcanceEnvioIn | AlcanceCuentaIn


class EfectoAsignacionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alcance: AlcanceIn
    tarifa_id: uuid.UUID


class AsignacionTarifaIn(EfectoAsignacionIn):
    motivo: MotivoTarifa
    huella: HuellaVista


class OpcionTarifaOut(BaseModel):
    """Una tarifa que se les puede asignar a los envíos de una cuenta (D-05)."""

    id: uuid.UUID
    #: La tarifa general de LUCG, no una propia de la cuenta.
    general: bool
    vigente_desde: date
    vigente_hasta: date | None
    #: El precio de todos los destinos.
    base: int


class AsignacionTarifaOut(BaseModel):
    envios: int
    #: La suma de sus precios; con uno solo, el suyo.
    total: int


class EfectoAsignacionOut(AsignacionTarifaOut):
    """Lo que haría la asignación."""

    huella: str
