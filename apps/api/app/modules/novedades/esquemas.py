"""Contratos del módulo `novedades` (fase 3.4; ADR-033 §3, §4).

Entradas de la cola del teléfono (`/sync/eventos`), validadas dentro del manejador: un payload que no cumple
rechaza solo ese ítem (PAYLOAD_INVALIDO). Sin claves extra.

- `PayloadNovedad` (D-01, D-02): uno o varios bultos de un envío, una causa del catálogo (la API la revalida
  contra `app.causas_novedad`), nota opcional, de 0 a 3 fotos (nunca firma) y exactamente uno de `ubicacion`
  o `ubicacion_falta` (como la entrega: un punto inválido no rechaza el ítem).
- `PayloadReprogramado` (D-08): los bultos CON_NOVEDAD a reprogramar, la fecha acordada opcional (su rango lo
  valida `registrar_evento`, A6) y la novedad de la que viene.
"""

import uuid
from datetime import date
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.entregas.esquemas import MAX_FOTOS, EvidenciaDeclarada, UbicacionFalta, UbicacionIn


class PayloadNovedad(BaseModel):
    """Payload del ítem NOVEDAD: un INTENTO_FALLIDO por bulto con una sola causa y una sola evidencia."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID
    bultos: list[uuid.UUID] = Field(min_length=1, max_length=100)
    causa: str = Field(min_length=1, max_length=40)
    nota: str | None = Field(default=None, max_length=500)
    evidencias: list[EvidenciaDeclarada] = Field(default_factory=list, max_length=MAX_FOTOS)
    ubicacion: UbicacionIn | None = None
    ubicacion_falta: UbicacionFalta | None = None

    @model_validator(mode="after")
    def _coherente(self) -> Self:
        if len(set(self.bultos)) != len(self.bultos):
            raise ValueError("bultos repetidos")
        if (self.ubicacion is None) == (self.ubicacion_falta is None):
            raise ValueError("exactamente uno de ubicacion y ubicacion_falta")
        if len({e.id for e in self.evidencias}) != len(self.evidencias):
            raise ValueError("evidencias repetidas")
        if any(e.clase != "FOTO" for e in self.evidencias):
            raise ValueError("la novedad solo lleva fotos")
        return self


class PayloadReprogramado(BaseModel):
    """Payload del ítem REPROGRAMADO: un REPROGRAMADO por bulto, con la fecha acordada si la hay."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID
    bultos: list[uuid.UUID] = Field(min_length=1, max_length=100)
    fecha_acordada: date | None = None
    novedad_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _coherente(self) -> Self:
        if len(set(self.bultos)) != len(self.bultos):
            raise ValueError("bultos repetidos")
        return self
