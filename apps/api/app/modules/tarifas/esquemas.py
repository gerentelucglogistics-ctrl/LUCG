"""Entrada y salida de las tarifas de cuenta (fase 5.1, ADR-040).

Los nombres son únicos en el OpenAPI: `TarifaIn` y `TarifaOut` son de liquidación. Montos en pesos enteros
antes de impuestos (D-17).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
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
#: Con qué se cobra hoy (D-05): su tarifa, la general, o nada, según sea aliado o no. El panel de la general
#: solo usa CON_TARIFA y SIN_GENERAL.
SituacionTarifa = Literal["CON_TARIFA", "ALIADO_SIN_TARIFA", "USA_GENERAL", "SIN_GENERAL"]
AccionTarifa = Literal["EDITAR", "CORREGIR"]
#: Por qué un envío no tiene precio: se aceptó antes de la primera tarifa que le sirve, no hay ninguna (la del
#: aliado o la general) o a la tarifa le falta el destino (D-05, D-12, D-22).
MotivoSinTarifa = Literal["ANTERIOR_A_LA_TARIFA", "CUENTA_SIN_TARIFA", "SIN_TARIFA_GENERAL", "SIN_DESTINO"]
TipoRevision = Literal["CREADA", "EDITADA", "CORREGIDA"]
CampoTarifa = Literal["BASE", "KILOS_INCLUIDOS", "KILO_ADICIONAL", "BULTO_ADICIONAL", "DEVOLUCION"]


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


class ValoresYExcepcionesIn(BaseModel):
    """Todos los valores de una tarifa, al crearla o al corregirla."""

    model_config = ConfigDict(extra="forbid")

    #: El precio de todos los destinos, obligatorio.
    valores: ValoresTarifaIn
    excepciones: Annotated[list[ExcepcionTarifaIn], Field(max_length=MAX_EXCEPCIONES)] = []

    @model_validator(mode="after")
    def _destinos_distintos(self) -> Self:
        destinos = {(e.municipio_codigo, e.zona_id) for e in self.excepciones}
        if len(destinos) != len(self.excepciones):
            raise ValueError("hay dos excepciones para el mismo destino")
        return self


class TarifaCuentaIn(ValoresYExcepcionesIn):
    vigente_desde: Annotated[date, Field(le=date(2100, 12, 31))]


#: El número de revisión que se tenía a la vista; el tope es el de la columna.
RevisionVista = Annotated[int, Field(ge=1, le=2**31 - 1)]


class TarifaEdicionIn(TarifaCuentaIn):
    """Lo que reemplaza a una programada, con la `revision_actual` que tenía a la vista quien edita."""

    revision_vista: RevisionVista


class ValoresTarifaOut(BaseModel):
    base: int
    kilos_incluidos: int | None
    kilo_adicional: int
    bulto_adicional: int
    devolucion: int | None


class ExcepcionTarifaOut(ValoresTarifaOut):
    municipio_codigo: str
    municipio: str
    zona_id: uuid.UUID | None
    zona: str | None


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
    servicio_nombre: str
    vigente_desde: date
    vigente_hasta: date | None
    estado: EstadoTarifa
    revision_actual: int
    valores: ValoresTarifaOut
    #: Por nombre del destino.
    excepciones: list[ExcepcionTarifaOut]


class TarifaResumenOut(BaseModel):
    """Una tarifa del historial."""

    id: uuid.UUID
    vigente_desde: date
    vigente_hasta: date | None
    estado: EstadoTarifa
    #: El precio de todos los destinos.
    base: int
    excepciones: int
    #: La última corrección; nulo si nunca se corrigió.
    corregida_en: datetime | None


class PanelTarifasOut(BaseModel):
    """Lo que se le cobra a una cuenta, o la tarifa general, y desde cuándo (D-05, D-08)."""

    situacion: SituacionTarifa
    #: Envíos de la cuenta que siguen sin tarifa; nulo en el panel de la general.
    envios_sin_tarifa: int | None
    #: Cuentas activas a las que hoy les toca la general; nulo en el panel de una cuenta.
    cuentas_que_la_usan: int | None
    #: La de una tarifa nueva; la de una programada que se edita va en su detalle.
    fecha_minima: FechaMinimaOut
    vigente: TarifaCuentaOut | None
    #: La más reciente primero; las de la general no salen en el de una cuenta.
    historial: list[TarifaResumenOut]


class CambioValorOut(BaseModel):
    """Nulo es que el destino no tenía ese valor, o que no se cobra."""

    campo: CampoTarifa
    antes: int | None
    despues: int | None


class CambioDestinoOut(BaseModel):
    """Lo que una revisión cambió en un destino; sin municipio es el precio de todos los destinos."""

    municipio: str | None
    zona: str | None
    tipo: Literal["NUEVO", "QUITADO", "CAMBIADO"]
    valores: list[CambioValorOut]


class CambioFechaOut(BaseModel):
    antes: date
    despues: date


class RevisionTarifaOut(BaseModel):
    numero: int
    tipo: TipoRevision
    autor: str
    creado_en: datetime
    motivo: str | None
    #: Envíos cuyo precio cambió con una corrección.
    envios_cambiados: int
    #: Solo si la edición movió la fecha.
    vigente_desde: CambioFechaOut | None
    #: Frente a la revisión anterior; vacío en la primera.
    cambios: list[CambioDestinoOut]


class TarifaDetalleOut(TarifaCuentaOut):
    #: Nulo en la tarifa general.
    cuenta_nombre: str | None
    acciones_permitidas: list[AccionTarifa]
    #: Desde cuándo puede empezar al editarla; nulo si ya no se edita.
    fecha_minima: FechaMinimaOut | None
    #: La más reciente primero.
    revisiones: list[RevisionTarifaOut]


class DestinoTarifaOut(BaseModel):
    """Un destino que puede tener excepción (D-03); sin zona es todo el municipio."""

    municipio_codigo: str
    municipio: str
    zona_id: uuid.UUID | None
    zona: str | None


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


class CambioPesoOut(BaseModel):
    """Nulo es «sin peso»."""

    antes: Decimal | None
    despues: Decimal | None


class CambioDestinoPrecioOut(BaseModel):
    """El destino de la tarifa que se aplicaba y el que se aplica."""

    antes: DestinoPrecioOut
    despues: DestinoPrecioOut


class CambioDevolucionOut(BaseModel):
    """Lo que se cobraría por devolverlo; nulo es que no se cobra."""

    antes: int | None
    despues: int | None


class CambioPrecioOut(BaseModel):
    """Una entrada del historial del precio (D-07). `antes` y `despues` son totales; nulo es «sin tarifa»,
    salvo en `antes` de la causa INICIAL, que es el primer precio. `peso`, `destino` y `devolucion` van solo
    si cambiaron; los dos últimos, entre dos precios."""

    causa: Literal["INICIAL", "PESO", "DESTINO", "CORRECCION", "ASIGNACION", "LLEGADA"]
    antes: int | None
    despues: int | None
    peso: CambioPesoOut | None
    destino: CambioDestinoPrecioOut | None
    #: Puede ser lo único que cambió: entonces `antes` y `despues` son iguales.
    devolucion: CambioDevolucionOut | None
    motivo: str | None
    #: Nulo si lo hizo la plataforma.
    autor: str | None
    creado_en: datetime


class DevolucionPrecioOut(BaseModel):
    """Qué se cobra de un envío con algún bulto devuelto: la entrega o la devolución, nunca las dos (D-13,
    D-20). ENTREGA_PARCIAL: otra parte se entregó y se cobra el precio completo del envío."""

    caso: Literal["DEVOLUCION_COBRADA", "DEVOLUCION_SIN_COBRO", "ENTREGA_PARCIAL"]
    #: Solo en DEVOLUCION_COBRADA.
    valor: int | None


class ListaDelPrecioOut(BaseModel):
    """La lista de facturables confirmada donde salió el envío: su precio ya no cambia."""

    #: Mes, «AAAA-MM».
    periodo: str
    cuenta_id: uuid.UUID


class RedondeoPrecioOut(BaseModel):
    """El kilo empezado se cobra completo (D-18). `peso_kg` es el que se cobró: en una lista confirmada puede
    no ser el que el envío tiene hoy."""

    peso_kg: Decimal
    #: Kilos por encima de los incluidos.
    exceso_kg: Decimal
    cobrados: int


class PrecioEnvioOut(BaseModel):
    """Precio guardado de un envío, antes de impuestos (D-07, D-17). Solo para quien tiene `tarifas.ver`."""

    situacion: Literal["PRECIO_AL_LLEGAR", "CON_PRECIO", "SIN_TARIFA"]
    #: Solo en SIN_TARIFA.
    motivo: MotivoSinTarifa | None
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
    #: Solo si el exceso de peso se redondeó.
    redondeo: RedondeoPrecioOut | None
    #: Nulo si no se devolvió ningún bulto, si aún no se sabe qué se cobra o si no hay precio.
    devolucion: DevolucionPrecioOut | None
    lista: ListaDelPrecioOut | None
    #: Lo que puede hacer con el precio quien lo pide.
    acciones_permitidas: list[Literal["ASIGNAR"]]
    #: El más reciente primero.
    historial: list[CambioPrecioOut]
