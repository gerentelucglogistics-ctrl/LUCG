"""Esquemas de entrada y salida de `registrar_evento` (D-01, D-07, D-11; R10, R11).

Los enums de `estados.py` son los tipos de los campos, para que el OpenAPI los exponga tal cual.
"""

import json
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import AwareDatetime, BaseModel, Field, field_validator

from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento

MAX_PAYLOAD_BYTES = 8192
# Clave del payload reservada para lo que agrega el servidor (motivo de un conflicto, D-12; Pitfall 4).
CLAVE_SERVIDOR = "_servidor"
MAX_REFERENCIA = 100


class EventoNuevo(BaseModel):
    """Un evento tal como lo envía el origen; `id` lo genera el origen (idempotencia natural, D-11)."""

    id: uuid.UUID
    envio_id: uuid.UUID | None = None
    bulto_id: uuid.UUID | None = None
    tipo: TipoEvento
    actor_tipo: ActorTipo
    actor_id: uuid.UUID | None = None
    hora_dispositivo: AwareDatetime | None = None
    ubicacion_id: uuid.UUID | None = None
    coordenadas: tuple[float, float] | None = None
    dispositivo_id: str | None = Field(default=None, max_length=200)
    payload: dict[str, Any] = Field(default_factory=dict)
    corrige_evento_id: uuid.UUID | None = None

    @field_validator("payload")
    @classmethod
    def _payload_valido(cls, v: dict[str, Any]) -> dict[str, Any]:
        if CLAVE_SERVIDOR in v:
            raise ValueError(f"La clave {CLAVE_SERVIDOR} del payload está reservada para el servidor")
        # Bytes UTF-8 tal como se guarda (ensure_ascii=False), igual que en prueba_campo.
        if len(json.dumps(v, separators=(",", ":"), ensure_ascii=False).encode()) > MAX_PAYLOAD_BYTES:
            raise ValueError(f"El payload supera {MAX_PAYLOAD_BYTES} bytes")
        return v


class DatosEnvioNuevo(BaseModel):
    """Datos para crear el envío si no existe (D-07). La primera referencia lo identifica en la cuenta."""

    cuenta_id: uuid.UUID
    referencias: list[tuple[str, str]] = Field(min_length=1)
    bultos: list[str] = Field(min_length=1)
    municipio_codigo: str | None = None
    direccion: str | None = None
    servicio: str | None = None
    destinatario: dict[str, Any] = Field(default_factory=dict)
    monto_recaudo: Decimal | None = None
    valor_declarado: Decimal | None = None

    @field_validator("referencias")
    @classmethod
    def _referencias_validas(cls, v: list[tuple[str, str]]) -> list[tuple[str, str]]:
        limpias = [(tipo.strip(), valor.strip()) for tipo, valor in v]
        for tipo, valor in limpias:
            if not tipo or not 1 <= len(valor) <= MAX_REFERENCIA:
                raise ValueError(f"Cada referencia lleva tipo y un valor de 1 a {MAX_REFERENCIA} caracteres")
        return limpias

    @field_validator("bultos")
    @classmethod
    def _bultos_validos(cls, v: list[str]) -> list[str]:
        # D-07: el código del bulto se guarda tal cual (sin reetiquetar); solo se rechaza el vacío.
        if any(not codigo.strip() for codigo in v):
            raise ValueError("Los códigos de bulto no pueden ser vacíos")
        return v


class EventoRegistrado(BaseModel):
    """Resultado de `registrar_evento`: el evento, la proyección resultante y si fue un reenvío."""

    evento_id: uuid.UUID
    envio_id: uuid.UUID
    hora_servidor: datetime
    duplicado: bool
    conflicto: str | None
    estado_operativo: EstadoOperativo
    marcas: list[str]
