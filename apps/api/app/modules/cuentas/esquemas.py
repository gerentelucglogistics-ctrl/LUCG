"""Entrada y salida de cuentas y contratos (D-01 de 1.5; fase 2.1).

Los nombres son únicos en el OpenAPI: no reutilizar nombres de otros módulos.
"""

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.modules.cuentas.reglas import FormatoReporte, ReglasContrato

TipoCuenta = Literal["ALIADO", "DIRECTO", "OCASIONAL", "TIENDA"]
EstadoCuenta = Literal["ACTIVA", "INACTIVA"]
ModalidadLegal = Literal["SUBCONTRATISTA", "SERVICIO_PROPIO"]
EstadoContrato = Literal["VIGENTE", "PROGRAMADO", "CERRADO"]

_RazonSocial = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
_Nit = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9][0-9.\-]{4,19}$")]

# Correo de notificación (D-13 de 2.3). Expresión estricta propia (sin `email-validator`, que no está
# instalado): solo la dirección, sin nombre, comas, espacios ni saltos de línea (T-2.3-25). Se guarda en
# minúsculas; el mensaje de error nunca repite el valor (`core/errors.py`).
_Correo = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=254,
        # pydantic valida el patrón antes de `to_lower`: las clases aceptan mayúsculas
        pattern=r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?"
        r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)+$",
    ),
]
MAX_CORREOS_NOTIFICACION = 10


class ClausulaTransmisionOut(BaseModel):
    """Cláusula de transmisión internacional firmada por un aliado (D-21, DP-09)."""

    version: str
    firmada_el: date


class CuentaOut(BaseModel):
    """Cuenta de la lista; `contrato_vigente` no expone reglas ni montos, solo si hay contrato hoy.

    `clausula_pendiente` se calcula en la API: ALIADO sin la cláusula de transmisión registrada.
    `usa_conector` (IMILE) también: la consola nunca lo deduce del nombre (D-02 de 3.5.1).
    """

    id: uuid.UUID
    nombre: str
    tipo: str
    contrato_vigente: bool
    estado: EstadoCuenta
    clausula_transmision: ClausulaTransmisionOut | None
    clausula_pendiente: bool
    usa_conector: bool


class ContactoCuenta(BaseModel):
    """Contacto de la cuenta (dato personal: la auditoría solo registra que cambió)."""

    model_config = ConfigDict(extra="forbid")

    nombre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = (
        None
    )
    telefono: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None = (
        None
    )
    correo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)] | None = (
        None
    )


class ClausulaTransmisionIn(BaseModel):
    """Registro de la cláusula de transmisión: versión del texto y fecha de firma."""

    model_config = ConfigDict(extra="forbid")

    version: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    firmada_el: date


class MotivoCuentaIn(BaseModel):
    """Motivo obligatorio para desactivar o reactivar una cuenta (D-11)."""

    model_config = ConfigDict(extra="forbid")

    motivo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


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


class CuentaOpcionOut(BaseModel):
    """Cuenta para el selector de filtro de las pantallas de bodega e inventario: solo id y nombre (ME-03 de
    2.5). Se sirve con el permiso de la pantalla, no con `cuentas.ver`, que bodega no tiene."""

    id: uuid.UUID
    nombre: str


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
    # Umbrales que aplica el sistema cuando el contrato no fija los suyos (`controles_calidad: null` o una
    # clave ausente): solo para mostrarlos; el formulario sigue mandando únicamente lo que la persona cambió.
    umbrales_calidad: dict[str, Any]


class CuentaIn(BaseModel):
    """Alta de cuenta de cualquiera de los cuatro tipos (D-05). OCASIONAL y TIENDA exigen contrato inicial."""

    model_config = ConfigDict(extra="forbid")

    tipo: TipoCuenta
    nombre: _RazonSocial
    nit: _Nit | None = None
    contacto: ContactoCuenta | None = None
    contrato_inicial: ContratoIn | None = None


class CuentaCambiosIn(BaseModel):
    """Cambios de una cuenta; el tipo no se edita y lo que no viene no se toca (`model_fields_set`)."""

    model_config = ConfigDict(extra="forbid")

    nombre: _RazonSocial | None = None
    nit: _Nit | None = None
    contacto: ContactoCuenta | None = None
    # Destinatarios del acta de recepción (D-13); `[]` los quita. Sin duplicados, en el orden recibido.
    correos_notificacion: Annotated[list[_Correo], Field(max_length=MAX_CORREOS_NOTIFICACION)] = []

    @field_validator("correos_notificacion")
    @classmethod
    def _sin_duplicados(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))


class CuentaFichaOut(CuentaOut):
    """Ficha de la cuenta con su contrato vigente (si lo hay) y sus correos de notificación."""

    nit: str | None
    contacto: dict[str, Any]
    contrato: ContratoOut | None
    correos_notificacion: list[str]
