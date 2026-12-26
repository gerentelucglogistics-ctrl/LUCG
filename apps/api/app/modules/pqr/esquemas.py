"""Entrada y salida de la PQR (ADR-037). El plazo, la cuenta de un envío y el número los decide el servidor:
la entrada no los admite."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

from app.core.adjuntos import MimeAdjunto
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
FiltroEstadoPqr = Literal["sin_cerrar", "cerradas", "todas"]
#: Motivos de reclamo que admiten declarar un siniestro (D-03) y llevar valor declarado.
MOTIVOS_SINIESTRO: tuple[MotivoReclamo, ...] = ("PERDIDA", "DANO")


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
#: Texto de una nota, una respuesta o lo que pide quien recurre.
Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Motivo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)]


def _exigir_reclamo_coherente(
    clase: ClasePqr, motivo_reclamo: MotivoReclamo | None, valor_declarado: Decimal | None
) -> None:
    if (clase == "RECLAMO") != (motivo_reclamo is not None):
        raise ValueError("El motivo del reclamo va solo y siempre en un reclamo")
    if valor_declarado is not None and motivo_reclamo not in MOTIVOS_SINIESTRO:
        raise ValueError("El valor declarado solo va en una pérdida o un daño")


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
        _exigir_reclamo_coherente(self.clase, self.motivo_reclamo, self.valor_declarado)
        return self


class NotaIn(BaseModel):
    """Nota de la investigación: se agrega y no cambia (D-03)."""

    model_config = ConfigDict(extra="forbid")

    texto: Texto


class ResponsableIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    responsable_id: uuid.UUID
    version: int


class CorreccionIn(BaseModel):
    """Los datos corregibles tal como deben quedar. `fecha` es la de recepción; en una REABIERTA, la del
    recurso. Con `envio_id`, `cuenta_id` se ignora."""

    model_config = ConfigDict(extra="forbid")

    version: int
    motivo: Motivo
    clase: ClasePqr
    motivo_reclamo: MotivoReclamo | None = None
    valor_declarado: ValorDeclarado | None = None
    envio_id: uuid.UUID | None = None
    cuenta_id: uuid.UUID | None = None
    fecha: date

    @model_validator(mode="after")
    def _coherente(self) -> Self:
        _exigir_reclamo_coherente(self.clase, self.motivo_reclamo, self.valor_declarado)
        return self


class RespuestaIn(BaseModel):
    """Lo que ya se respondió por el canal habitual (D-04). El adjunto se sube antes: aquí va su huella."""

    model_config = ConfigDict(extra="forbid")

    version: int
    texto: Texto
    fecha: date
    canal: Canal
    archivo_sha256: Annotated[str, StringConstraints(pattern="^[0-9a-f]{64}$")] | None = None
    archivo_mime: MimeAdjunto | None = None

    @model_validator(mode="after")
    def _archivo_completo(self) -> Self:
        if (self.archivo_sha256 is None) != (self.archivo_mime is None):
            raise ValueError("El adjunto va con su huella y su tipo")
        return self


class ReaperturaIn(BaseModel):
    """La persona recurrió: `fecha` es la del recurso y `texto`, lo que pide."""

    model_config = ConfigDict(extra="forbid")

    version: int
    fecha: date
    texto: Texto


class BultoSiniestroIn(BaseModel):
    """Lo que la cuenta cobró por el bulto. Admite 0 y nunca se propone."""

    model_config = ConfigDict(extra="forbid")

    bulto_id: uuid.UUID
    valor_cobrado: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


class SiniestroPqrIn(BaseModel):
    """Siniestro declarado desde la PQR (D-03). `motivo` es el `soporte` del evento, que no se puede borrar:
    es un texto operativo y no lleva datos de quien reclama."""

    model_config = ConfigDict(extra="forbid")

    version: int
    motivo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=500)]
    bultos: Annotated[list[BultoSiniestroIn], Field(min_length=1, max_length=200)]

    @model_validator(mode="after")
    def _sin_repetidos(self) -> Self:
        if len({b.bulto_id for b in self.bultos}) != len(self.bultos):
            raise ValueError("Cada bulto se marca una sola vez")
        return self


class AdjuntoPqrOut(BaseModel):
    sha256: str
    mime: MimeAdjunto


class UrlAdjuntoOut(BaseModel):
    url: str
    segundos: int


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


class EnvioDePqrOut(BaseModel):
    id: uuid.UUID
    guia_lucg: str


class PqrFilaOut(BaseModel):
    """Fila de la lista: sin nombre, contacto, descripción ni notas (minimización, T-4.3-32)."""

    id: uuid.UUID
    numero: int
    clase: ClasePqr
    estado: EstadoPqr
    envio: EnvioDePqrOut | None
    cuenta_id: uuid.UUID | None
    cuenta_nombre: str | None
    recibida_en: date
    plazo: PlazoPqrOut
    responsable_nombre: str | None
    responde_aliado: bool


class PaginaPqr(BaseModel):
    total: int
    filas: list[PqrFilaOut]
