"""Fixtures de tarifas (fase 5.1, ADR-040): las de devoluciones (`tests/inventario/conftest.py`), con una
`sesion_lucg` que además empieza sin tarifa general.

El e2e local deja una tarifa general y una general no se borra: cada sesión que se revierte la aparta primero,
así ninguna prueba depende de lo que haya en la base.
"""

import pytest
from sqlalchemy.orm import Session

from tests.bodega.conftest import sesion_lucg as sesion_bodega  # noqa: F401 (fixture de pytest)
from tests.fabricas import apartar_tarifa_general
from tests.inventario.conftest import (  # noqa: F401 (fixtures de pytest)
    actores,
    api,
    bodega,
    cabeceras,
    coordinador,
    cuenta_directo,
    zona_activa,
)


@pytest.fixture
def sesion_lucg(sesion_bodega: Session) -> Session:  # noqa: F811
    """La de `tests/bodega/conftest.py`, sin tarifa general. El `commit` solo libera el savepoint de la
    sesión: un `rollback` dentro de la prueba no trae la general de vuelta."""
    apartar_tarifa_general(sesion_bodega)
    sesion_bodega.commit()
    return sesion_bodega
