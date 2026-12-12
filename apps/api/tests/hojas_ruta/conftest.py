"""Fixtures de hojas de ruta (fase 3.1, ola 0).

Las de `tests/vehiculos/conftest.py`: sesión que se revierte sobre `postgres` con SET ROLE `lucg_api`,
`vehiculo_a` y `vehiculo_b` aptos con su conductor por defecto, cliente HTTP y cabeceras por rol. `actores`
(superadministrador, coordinador, bodega y repartidores A y B con usuario, ficha y licencia A2 vigente) se
define aquí con la misma fábrica. Las fábricas de vehículos y hojas (`crear_hoja`, `vehiculo_soat_vencido`, …)
están en `tests/fabricas_rutas.py`.
"""

import pytest
from sqlalchemy.orm import Session

from tests.fabricas_rutas import ActoresRutas, crear_actores_rutas
from tests.vehiculos.conftest import (  # noqa: F401 (fixtures de pytest)
    Cabeceras,
    api,
    cabeceras,
    sesion_lucg,
    vehiculo_a,
    vehiculo_b,
)

__all__ = ["Cabeceras"]


@pytest.fixture
def actores(sesion_lucg: Session) -> ActoresRutas:  # noqa: F811 (la fixture importada de vehículos)
    """Superadministrador, coordinador, bodega y repartidores A y B (usuario, ficha y licencia A2 vigente),
    cada repartidor con su vehículo apto por defecto (`vehiculo_a`, `vehiculo_b`)."""
    return crear_actores_rutas(sesion_lucg)
