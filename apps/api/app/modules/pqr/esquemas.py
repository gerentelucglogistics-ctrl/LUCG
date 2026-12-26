"""Entrada y salida de la PQR (ADR-037). El plazo, la cuenta de un envío y el número los decide el servidor:
la entrada no los admite."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

from app.modules.envios.esquemas import ConEstadoPresentado
from app.modules.envios.vencimientos import Nivel

ClasePqr = Literal["PETICION", "QUEJA", "RECLAMO", "CONSULTA_DATOS", "RECLAMO_DATOS"]
MotivoReclamo = Literal["PERDIDA", "DANO", "OTRO"]
Relacion = Literal["DESTINATARIO", "REMITENTE", "CUENTA", "OTRA"]
Canal = Literal["TELEFONO", "WHATSAPP", "CORREO", "PERSONA", "CUENTA"]
EstadoPqr = Literal["ABIERTA", "REABIERTA", "CERRADA"]
TipoMovimiento = Literal[
    "REGISTRO", "NOTA", "RESPONSABLE", "CORRECCION", "RESPUESTA", "REAPERTURA", "SINIESTRO"
]
AccionPqr = Literal["NOTA", "RESPONSABLE", "CORREGIR", "RESPONDER", "REABRIR", "SINIESTRO"]
ResultadoPlazo = Literal["A_TIEMPO", "FUERA_DE_PLAZO"]


def _en_blanco_es_nada(v: object) -> object:
    """Un teléfono o correo en blanco cuenta como no enviado."""
    return None if isinstance(v, str) and not v.strip() else v


# Los topes son los de la migración 0031: pasarse es un 422, nunca un error de la base.
Descripcion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Nombre = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Telefono = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None,
    BeforeValidator(_en_blanco_es_nada),
]
Correo = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=254)] | None,
    BeforeValidator(_en_blanco_es_nada),
]
ValorDeclarado = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]


class PqrIn(BaseModel):
    """Registro de una PQR. Con `envio_id`, `cuenta_id` se ignora: la cuenta es la del envío."""

    model_config = ConfigDict(extra="forbid")

    clase: ClasePqr
    motivo_reclamo: MotivoReclamo | None = None
    descripcion: Descripcion
    valor_declarado: ValorDeclarado | None = None
    envio_id: uuid.UUID | None = None
    cuenta_id: uuid.UUID | None = None
    nombre: Nombre
    relacion: Relacion
    telefono: Telefono = None
    correo: Correo = None
    recibida_en: date
    canal: Canal
    responsable_id: uuid.UUID

    @model_validator(mode="after")
    def _coherente(self) -> Self:
        if self.telefono is None and self.correo is None:
            raise ValueError("Escribe un teléfono o un correo")
        if (self.clase == "RECLAMO") != (self.motivo_reclamo is not None):
            raise ValueError("El motivo del reclamo va solo y siempre en un reclamo")
        if self.valor_declarado is not None and self.motivo_reclamo not in ("PERDIDA", "DANO"):
            raise ValueError("El valor declarado solo va en una pérdida o un daño")
        return self


class PlazoPqrOut(BaseModel):
    """Plazo de respuesta. Abierta: `nivel` y `habiles` (negativo si venció). Cerrada: solo `resultado`."""

    vence_en: date
    nivel: Nivel | None
    habiles: int | None
    resultado: ResultadoPlazo | None


class DatosMovimientoOut(BaseModel):
    """Lo que cambió en un movimiento, ya resuelto a nombres: ningún id sale de aquí."""

    clase: ClasePqr | None = None
    motivo_reclamo: MotivoReclamo | None = None
    valor_declarado: Decimal | None = None
    recibida_en: date | None = None
    inicio_plazo: date | None = None
    vence_en: date | None = None
    responsable_nombre: str | None = None
    cuenta_nombre: str | None = None
    guia_lucg: str | None = None
    bultos: list[str] | None = None


class MovimientoPqrOut(BaseModel):
    id: uuid.UUID
    tipo: TipoMovimiento
    texto: str | None
    motivo: str | None
    fecha: date | None
    canal: Canal | None
    vence_en: date | None
    a_tiempo: bool | None  # solo en una respuesta
    antes: DatosMovimientoOut | None = None
    despues: DatosMovimientoOut | None = None
    tiene_adjunto: bool
    actor_nombre: str | None
    registrado_en: datetime


class BultoSiniestrableOut(BaseModel):
    id: uuid.UUID
    codigo: str


class EnvioPqrOut(ConEstadoPresentado):
    id: uuid.UUID
    guia_lucg: str
    fecha_limite: datetime | None
    nivel: Nivel | None
    calculado_en: datetime
    bultos_siniestrables: list[BultoSiniestrableOut]


class ResponsablePqrOut(BaseModel):
    id: uuid.UUID
    nombre: str


class PqrOut(BaseModel):
    """Ficha de la PQR. Lleva datos personales: solo sale con `pqr.ver`."""

    id: uuid.UUID
    numero: int
    estado: EstadoPqr
    version: int
    clase: ClasePqr
    motivo_reclamo: MotivoReclamo | None
    descripcion: str
    valor_declarado: Decimal | None
    nombre: str
    relacion: Relacion
    telefono: str | None
    correo: str | None
    canal: Canal
    recibida_en: date
    inicio_plazo: date
    creado_en: datetime
    registrado_por_nombre: str | None
    responsable: ResponsablePqrOut | None
    cuenta_id: uuid.UUID | None
    cuenta_nombre: str | None
    responde_aliado: bool
    envio: EnvioPqrOut | None
    plazo: PlazoPqrOut
    acciones_permitidas: list[AccionPqr]
    movimientos: list[MovimientoPqrOut]
