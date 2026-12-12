"""Entradas y salidas del catálogo de vehículos (fase 3.1, R34, D-14, D-15).

Las entradas rechazan campos de más (`extra="forbid"`); tipo, categoría, propietario y conductores los valida
el servicio contra la base para responder con códigos estables. La placa se normaliza aquí (mayúsculas, sin
espacios ni guiones) y debe tener la forma AAA000 o AAA00A (supuesto A3 de ADR-029). Los estados de SOAT y RTM
los calcula la API con hoy de Bogotá (regla 5): el navegador no calcula fechas.
"""

import uuid
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

from app.modules.liquidacion.esquemas import CategoriaLicencia, Nombre
from app.modules.vehiculos.aptitud import EstadoVencimiento

PATRON_PLACA = r"^[A-Z]{3}[0-9]{2}[0-9A-Z]$"
MAX_CONDUCTORES = 50

PropietarioTipo = Literal["LUCG", "REPARTIDOR", "PROVEEDOR"]
FiltroEstado = Literal["activo", "inactivo"]
FiltroDocumentos = Literal["por_vencer"]


def _normalizar_placa(v: object) -> object:
    """Mayúsculas y sin espacios ni guiones: « abc-123 » → «ABC123»."""
    if not isinstance(v, str):
        return v
    return "".join(c for c in v.upper() if not c.isspace() and c != "-")


Placa = Annotated[str, BeforeValidator(_normalizar_placa), StringConstraints(pattern=PATRON_PLACA)]
#: Código de app.tipos_vehiculo; que exista y esté activo lo valida el servicio (CATALOGO_INVALIDO).
TipoVehiculo = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=20)
]
Capacidad = Annotated[int, Field(gt=0, le=100_000)]


class ConductorIn(BaseModel):
    """Conductor autorizado (id de la ficha en `app.repartidores`, no del usuario: Pitfall 12)."""

    model_config = ConfigDict(extra="forbid")

    repartidor_id: uuid.UUID
    por_defecto: bool = False


def _sin_repetidos(conductores: list[ConductorIn] | None) -> None:
    if conductores is None:
        return
    ids = [c.repartidor_id for c in conductores]
    if len(ids) != len(set(ids)):
        raise ValueError("Un conductor aparece más de una vez")


class VehiculoIn(BaseModel):
    """Alta de un vehículo (D-14). Con propietario REPARTIDOR, el repartidor queda también autorizado."""

    model_config = ConfigDict(extra="forbid")

    placa: Placa
    tipo: TipoVehiculo
    capacidad: Capacidad
    propietario_tipo: PropietarioTipo = "LUCG"
    propietario_repartidor_id: uuid.UUID | None = None
    propietario_nombre: Nombre | None = None
    categoria_licencia_requerida: CategoriaLicencia
    soat_vence: date | None = None
    rtm_vence: date | None = None
    activo: bool = True
    conductores: list[ConductorIn] = Field(default_factory=list, max_length=MAX_CONDUCTORES)

    @model_validator(mode="after")
    def _conductores_unicos(self) -> Self:
        _sin_repetidos(self.conductores)
        return self


class VehiculoCambiosIn(BaseModel):
    """Edición parcial: solo cambia lo enviado. `conductores` reemplaza la lista completa; `activo = false`
    desactiva (no se borra ni se quitan los conductores)."""

    model_config = ConfigDict(extra="forbid")

    placa: Placa | None = None
    tipo: TipoVehiculo | None = None
    capacidad: Capacidad | None = None
    propietario_tipo: PropietarioTipo | None = None
    propietario_repartidor_id: uuid.UUID | None = None
    propietario_nombre: Nombre | None = None
    categoria_licencia_requerida: CategoriaLicencia | None = None
    soat_vence: date | None = None
    rtm_vence: date | None = None
    activo: bool | None = None
    conductores: list[ConductorIn] | None = Field(default=None, max_length=MAX_CONDUCTORES)

    @model_validator(mode="after")
    def _conductores_unicos(self) -> Self:
        _sin_repetidos(self.conductores)
        return self


class ConductorOut(BaseModel):
    repartidor_id: uuid.UUID
    nombre: str
    por_defecto: bool


class VehiculoOut(BaseModel):
    """Vehículo con el estado de SOAT y RTM calculado con hoy de Bogotá y `documentos_aviso_dias` (D-15)."""

    id: uuid.UUID
    placa: str
    tipo: str
    capacidad: int
    propietario_tipo: PropietarioTipo
    propietario_repartidor_id: uuid.UUID | None
    propietario_nombre: str | None
    categoria_licencia_requerida: str
    soat_vence: date | None
    soat_estado: EstadoVencimiento
    rtm_vence: date | None
    rtm_estado: EstadoVencimiento
    activo: bool
    conductores: list[ConductorOut]


class OpcionCatalogoOut(BaseModel):
    codigo: str
    nombre: str


class CatalogosVehiculoOut(BaseModel):
    """Tipos de vehículo y categorías de licencia activos, para los selectores de la consola."""

    tipos: list[OpcionCatalogoOut]
    categorias: list[OpcionCatalogoOut]
