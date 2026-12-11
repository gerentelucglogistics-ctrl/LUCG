"""Fixtures de inventario (fase 2.5): conteo físico, cierre y lógico.

Las mismas de `tests/bodega/conftest.py` (sesión que se revierte sobre `postgres` con SET ROLE `lucg_api`,
actores por rol, cuenta sin conector, zona activa y cliente HTTP por rol); `cuenta_imile` viene del conftest
raíz y las fábricas de datos, de `tests/fabricas_bodega.py`. Aquí se agregan los principales de bodega y
coordinador para llamar los servicios directamente y la foto de lo que el conteo nunca debe mover (D-08).
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from tests.bodega.conftest import (  # noqa: F401 (fixtures de pytest)
    Cabeceras,
    actores,
    api,
    cabeceras,
    cuenta_directo,
    sesion_lucg,
    zona_activa,
)
from tests.envios.conftest import UBICACION, Actores

__all__ = ["BODEGA_PRINCIPAL", "Cabeceras", "error_dominio", "foto_operativa", "principal"]

#: La bodega principal sembrada por 0014 (la misma `UBICACION` de los eventos de prueba).
BODEGA_PRINCIPAL: uuid.UUID = UBICACION


def principal(usuarios: Actores, rol: str) -> Principal:
    """Principal interno del usuario real de `usuarios` (los actores) con ese rol."""
    return Principal(user_id=str(usuarios[rol]), org_tipo="lucg", org_id=None, roles=[rol])


# F811: el parámetro es la fixture `actores` importada arriba (así la pide pytest).
@pytest.fixture
def bodega(actores: Actores) -> Principal:  # noqa: F811
    return principal(actores, "bodega")


@pytest.fixture
def coordinador(actores: Actores) -> Principal:  # noqa: F811
    return principal(actores, "coordinador")


def foto_operativa(s: Session) -> dict[str, Any]:
    """Lo que un conteo nunca cambia (D-08): eventos, bultos y envíos por estado."""
    return {
        "eventos": s.execute(text("select count(*) from app.eventos")).scalar_one(),
        "bultos": dict(s.execute(text("select estado::text, count(*) from app.bultos group by 1")).all()),
        "envios": dict(
            s.execute(text("select estado_operativo::text, count(*) from app.envios group by 1")).all()
        ),
    }


@contextmanager
def error_dominio(codigo: str, status: int) -> Iterator[None]:
    """Exige un `ErrorDominio` con ese código y status."""
    with pytest.raises(ErrorDominio) as e:
        yield
    assert (e.value.codigo, e.value.status) == (codigo, status)
