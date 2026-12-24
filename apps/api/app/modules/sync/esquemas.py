"""Contrato de `/sync/eventos` (D-13; ADR-030 §3). Publicado para colas de teléfonos ya instalados: cambiarlo
exige versionar el endpoint.

- La forma del lote (≤ 50 ítems, ids uuid, horas con zona, payload ≤ 8 KB, sin claves extra) produce 422 del
  lote; el **tipo** es texto libre y se valida por ítem (TIPO_NO_ADMITIDO), igual que el payload de cada
  tipo (PAYLOAD_INVALIDO), para que una app más vieja o más nueva no tumbe la cola.
- No hay orden por `hora_dispositivo` (Pitfall 7): el servidor procesa en el orden recibido.
"""

import json
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.envios.esquemas import HoraDispositivo

MAX_PAYLOAD_BYTES = 8192
MAX_ITEMS = 50


class ItemSyncIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID  # generado en el teléfono
    tipo: str = Field(min_length=1, max_length=40)
    hora_dispositivo: HoraDispositivo
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("payload")
    @classmethod
    def _payload_acotado(cls, v: dict[str, Any]) -> dict[str, Any]:
        # Bytes UTF-8 tal como se guarda (ensure_ascii=False): escapar en ASCII inflaría la «ñ» a 6 bytes.
        if len(json.dumps(v, separators=(",", ":"), ensure_ascii=False).encode()) > MAX_PAYLOAD_BYTES:
            raise ValueError(f"El payload supera {MAX_PAYLOAD_BYTES} bytes")
        return v


class LoteSyncIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lote_id: uuid.UUID
    items: list[ItemSyncIn] = Field(min_length=1, max_length=MAX_ITEMS)


Resultado = Literal["aceptado", "duplicado", "rechazado"]


class ItemSyncOut(BaseModel):
    id: uuid.UUID
    resultado: Resultado
    motivo: str | None = None  # código estable; la app lo traduce
    hora_servidor: datetime | None = None
    # 3.5: el rechazo quedó en la bandeja del coordinador (D-10, ADR-034 §4; aditivo, ADR-030 §3).
    conflicto: bool = False


class LoteSyncOut(BaseModel):
    lote_id: uuid.UUID
    items: list[ItemSyncOut]


class PayloadCustodia(BaseModel):
    """Payload de CUSTODIA_REPARTIDOR (D-12): el bulto que el teléfono identificó con su mapa de lecturas."""

    model_config = ConfigDict(extra="forbid")

    bulto_id: uuid.UUID
    codigo_leido: str | None = Field(default=None, max_length=200)
    leido_por: Literal["camara", "teclado"]
