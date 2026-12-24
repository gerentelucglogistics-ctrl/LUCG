"""Entrada y salida de las aceptaciones legales (fase 2.1, ADR-022).

El hash del texto nunca viene del cliente: se lee del catálogo (`extra="forbid"` lo rechaza). Los nombres son
únicos en el OpenAPI: no reutilizar nombres de otros módulos.
"""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.modules.envios.esquemas import HoraDispositivo


class AceptacionIn(BaseModel):
    """Qué texto, en qué versión y a qué hora lo aceptó el usuario en su dispositivo."""

    model_config = ConfigDict(extra="forbid")

    texto_codigo: Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{1,59}$")]
    version: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    aceptado_en_dispositivo: HoraDispositivo | None = None


class AceptacionOut(BaseModel):
    """Aceptación guardada; `hash_texto` es el del catálogo y `aceptado_en` la hora del servidor (UTC)."""

    id: uuid.UUID
    cuenta_id: uuid.UUID | None
    usuario_id: uuid.UUID
    texto_codigo: str
    version: str
    hash_texto: str
    aceptado_en: datetime
    aceptado_en_dispositivo: datetime | None
