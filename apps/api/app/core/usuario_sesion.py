"""Lectura de la fila de sesión del usuario (D-01, ADR-020).

La API autoriza con lo que dice `app.usuarios`, no con los metadatos del JWT. Sin ciclo de imports:
este módulo importa `core/db.py` solo dentro de la función y `auth.py` carga `cargar_usuario` diferido.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import text


@dataclass(frozen=True)
class FilaUsuario:
    """Lo que devuelve `app.usuario_sesion(uuid)` para un usuario."""

    org_tipo: str  # 'lucg' | 'cuenta'
    cuenta_id: uuid.UUID | None
    roles: list[str]
    estado: str  # 'ACTIVO' | 'INACTIVO'
    estado_cuenta: str | None  # None para usuarios internos


def cargar_usuario(sub: uuid.UUID) -> FilaUsuario | None:
    """Carga la fila del usuario en una conexión corta que se devuelve al pool antes de abrir la sesión.

    Sin caché entre peticiones (T-2.1-10): una baja o un cambio de rol vale en la petición siguiente.
    """
    from app.core.db import _engine

    with _engine.connect() as c:
        fila = c.execute(text("select * from app.usuario_sesion(:u)"), {"u": sub}).mappings().first()
    if fila is None:
        return None
    return FilaUsuario(
        org_tipo=fila["org_tipo"],
        cuenta_id=fila["cuenta_id"],
        roles=list(fila["roles"] or []),
        estado=fila["estado"],
        estado_cuenta=fila["estado_cuenta"],
    )
