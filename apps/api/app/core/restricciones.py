"""Gestión compartida de restricciones con nombre (fase 2.1; copia de `liquidacion/repartidores.py`)."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio


def restriccion(e: IntegrityError) -> str | None:
    """Nombre de la restricción violada, si el driver lo informa."""
    diag = getattr(e.orig, "diag", None)
    nombre = getattr(diag, "constraint_name", None)
    return nombre if isinstance(nombre, str) else None


def candado_ocupado(e: OperationalError) -> bool:
    """Falló por no obtener un candado, con `nowait` o al vencer `lock_timeout` (lock_not_available)."""
    return getattr(e.orig, "sqlstate", None) == "55P03"


@contextmanager
def savepoint(s: Session, nombre: str, error: Callable[[], ErrorDominio]) -> Iterator[None]:
    """SAVEPOINT cuya violación de `nombre` se vuelve el error de dominio; otra integridad se propaga."""
    try:
        with s.begin_nested():
            yield
    except IntegrityError as e:
        if restriccion(e) == nombre:
            raise error() from e
        raise
