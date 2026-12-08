"""Entrada y salida de cuentas y contratos (D-01 de 1.5; fase 2.1).

Los nombres son únicos en el OpenAPI: no reutilizar nombres de otros módulos.
"""

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.modules.cuentas.reglas import FormatoReporte, ReglasContrato

ModalidadLegal = Literal["SUBCONTRATISTA", "SERVICIO_PROPIO"]
EstadoContrato = Literal["VIGENTE", "PROGRAMADO", "CERRADO"]

_RazonSocial = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
_Nit = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9][0-9.\-]{4,19}$")]


class CuentaOut(BaseModel):
    """Cuenta con conector; `contrato_vigente` no expone reglas ni montos, solo si hay contrato hoy."""

    id: uuid.UUID
    nombre: str
    tipo: str
    contrato_vigente: bool


class OperadorResponsable(BaseModel):
    """Operador postal habilitado responsable del servicio (D-21)."""

    model_config = ConfigDict(extra="forbid")

    razon_social: _RazonSocial
    nit: _Nit


class ContratoIn(BaseModel):
    """Contrato nuevo: vigente desde una fecha, con reglas y formato validados por esquema (D-10)."""

    model_config = ConfigDict(extra="forbid")

    vigente_desde: date
    reglas: ReglasContrato = ReglasContrato()
    formato_reporte: FormatoReporte = FormatoReporte()
    modalidad_legal: ModalidadLegal
    operador_responsable: OperadorResponsable | None = None


class ContratoCambiosIn(BaseModel):
    """Cambios de un contrato futuro; lo que no viene no se toca (`model_fields_set`)."""

    model_config = ConfigDict(extra="forbid")

    vigente_desde: date | None = None
    reglas: ReglasContrato | None = None
    formato_reporte: FormatoReporte | None = None
    modalidad_legal: ModalidadLegal | None = None
    operador_responsable: OperadorResponsable | None = None


class ContratoOut(BaseModel):
    """Contrato con su estado calculado en la API (regla 5)."""

    id: uuid.UUID
    cuenta_id: uuid.UUID
    vigente_desde: date
    vigente_hasta: date | None
    estado: EstadoContrato
    reglas: dict[str, Any]
    formato_reporte: dict[str, Any]
    modalidad_legal: str
    operador_responsable: dict[str, Any] | None


class ReceptorOpcionOut(BaseModel):
    codigo: str
    nombre: str


class OpcionesContratoOut(BaseModel):
    """Todo lo que la consola necesita para armar el formulario sin reglas propias (D-10)."""

    defecto: dict[str, Any]
    esquema: dict[str, Any]
    receptores: list[ReceptorOpcionOut]
    estados_facturables: list[str]
    tipos_multa: list[str]
    plantillas_formato: list[str]
    modalidades: list[str]
