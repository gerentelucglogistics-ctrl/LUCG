"""Hora efectiva de un evento (D-17, WR-06).

Invariante (ADR-030 §4): la hora del hecho es `hora_dispositivo`, salvo que el servidor la haya descartado
por absurda (`payload["_servidor"]["hora_dispositivo_descartada"]`, D-15); entonces vale `hora_servidor`.
Es el par exacto de la función SQL `app.hora_efectiva(ev)` de la migración 0023: si una cambia, cambia la
otra (la paridad la prueba `tests/envios/test_hora_efectiva.py`).
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from app.modules.envios.esquemas import CLAVE_SERVIDOR

MARCA_HORA_DESCARTADA = "hora_dispositivo_descartada"


def hora_efectiva(
    hora_dispositivo: datetime | None, hora_servidor: datetime, payload: Mapping[str, Any]
) -> datetime | None:
    """`hora_servidor` si el servidor descartó la hora del teléfono; si no, `hora_dispositivo` (o None)."""
    servidor = payload.get(CLAVE_SERVIDOR)
    if isinstance(servidor, Mapping) and MARCA_HORA_DESCARTADA in servidor:
        return hora_servidor
    return hora_dispositivo
