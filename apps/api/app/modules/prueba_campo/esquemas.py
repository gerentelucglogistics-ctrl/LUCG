import json
import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, Field, field_validator

MAX_PAYLOAD_BYTES = 8192

TipoEvento = Literal["RECEPCION", "ENTREGA", "ENTREGA_PARCIAL", "NOVEDAD", "CIERRE_RUTA", "PASO_PRUEBA"]


class BultoOut(BaseModel):
    bulto_ref: str


class ParadaOut(BaseModel):
    id: uuid.UUID
    orden: int
    envio_ref: str
    destinatario: str
    telefono: str
    direccion: str
    municipio: str
    estado_codigo: str
    estado_nombre: str
    grupo: str
    bultos: list[BultoOut]
    recaudo: int | None


class CausaOut(BaseModel):
    codigo: str
    nombre: str
    categoria: str


class ReceptorOut(BaseModel):
    codigo: str
    nombre: str


class CatalogosOut(BaseModel):
    causas_novedad: list[CausaOut]
    tipos_receptor: list[ReceptorOut]


class RutaOut(BaseModel):
    id: uuid.UUID
    version: int
    fecha: date
    paradas: list[ParadaOut]
    catalogos: CatalogosOut


class ItemIn(BaseModel):
    id: uuid.UUID
    tipo: TipoEvento
    envio_ref: str = Field(min_length=1, max_length=50)
    bulto_ref: str | None = Field(default=None, max_length=60)
    hora_dispositivo: AwareDatetime
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("payload")
    @classmethod
    def _payload_acotado(cls, v: dict[str, Any]) -> dict[str, Any]:
        # Bytes UTF-8 tal como se guarda (ensure_ascii=False): escapar en ASCII inflaría la «ñ» a 6 bytes.
        if len(json.dumps(v, separators=(",", ":"), ensure_ascii=False).encode()) > MAX_PAYLOAD_BYTES:
            raise ValueError(f"El payload supera {MAX_PAYLOAD_BYTES} bytes")
        return v


class LoteIn(BaseModel):
    lote_id: uuid.UUID
    dispositivo_id: str = Field(min_length=1, max_length=100)
    items: list[ItemIn] = Field(min_length=1, max_length=50)


class ItemOut(BaseModel):
    id: uuid.UUID
    resultado: Literal["aceptado", "duplicado", "rechazado"]
    motivo: str | None = None
    hora_servidor: datetime | None = None


class LoteOut(BaseModel):
    lote_id: uuid.UUID
    items: list[ItemOut]


class FotoIn(BaseModel):
    id: uuid.UUID
    evento_id: uuid.UUID
    bytes: int = Field(ge=1, le=307200)


class FotosIn(BaseModel):
    fotos: list[FotoIn] = Field(min_length=1, max_length=20)


class FotoUrlOut(BaseModel):
    id: uuid.UUID
    estado: Literal["PENDIENTE", "SUBIDA", "rechazada"]
    url: str | None = None
    motivo: str | None = None


class FotosOut(BaseModel):
    fotos: list[FotoUrlOut]


class FotoConfirmadaOut(BaseModel):
    id: uuid.UUID
    estado: Literal["SUBIDA"]
    bytes: int
