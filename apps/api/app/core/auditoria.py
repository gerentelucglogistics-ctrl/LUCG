"""Auditoría compartida: liquidación (fase 1.4; R14), cuentas, contratos y usuarios (movida a core en 2.1).

Nunca guarda nombres ni documentos en claro: quien llama pasa marcas como `{"documento_cambiado": True}`.
"""

import json
import uuid
from collections.abc import Mapping
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

_INSERTAR = text(
    "insert into app.auditoria (actor_id, accion, objeto, objeto_id, valor_anterior, valor_nuevo, motivo)"
    " values (:actor, :accion, :objeto, :objeto_id, cast(:antes as jsonb), cast(:despues as jsonb), :motivo)"
)


def a_json(valor: Mapping[str, Any] | None) -> str | None:
    return None if valor is None else json.dumps(dict(valor), default=str)


def auditar(
    s: Session,
    *,
    actor_id: uuid.UUID | None,
    accion: str,
    objeto: str,
    objeto_id: uuid.UUID | None,
    antes: Mapping[str, Any] | None,
    despues: Mapping[str, Any] | None,
    motivo: str | None,
) -> None:
    """Inserta una fila en app.auditoria (jsonb de antes y después, sin datos personales)."""
    s.execute(
        _INSERTAR,
        {
            "actor": actor_id,
            "accion": accion,
            "objeto": objeto,
            "objeto_id": objeto_id,
            "antes": a_json(antes),
            "despues": a_json(despues),
            "motivo": motivo,
        },
    )
