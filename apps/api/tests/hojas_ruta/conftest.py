"""Fixtures de hojas de ruta (fase 3.1, ola 0).

Las de `tests/vehiculos/conftest.py`: sesión que se revierte sobre `postgres` con SET ROLE `lucg_api`,
`vehiculo_a` y `vehiculo_b` aptos con su conductor por defecto, cliente HTTP y cabeceras por rol. `actores`
(superadministrador, coordinador, bodega y repartidores A y B con usuario, ficha y licencia A2 vigente) se
define aquí con la misma fábrica. Las fábricas de vehículos y hojas (`crear_hoja`, `vehiculo_soat_vencido`, …)
están en `tests/fabricas_rutas.py`.

Fase 3.2 (D-01): las rutas `/hojas-ruta/mia*` exigen el teléfono activo de la sesión. En toda prueba que use
`cabeceras`, `_telefonos_registrados` registra (POST `/api/v1/dispositivos`) el teléfono de los usuarios con
permiso `hojas_ruta.mia` de `actores`, con la misma sesión y cabecera que luego emite `cabeceras`.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.fabricas_rutas import ActoresRutas, crear_actores_rutas
from tests.vehiculos.conftest import (  # noqa: F401 (fixtures de pytest)
    Cabeceras,
    api,
    cabeceras,
    sesion_lucg,
    sesiones_por_rol,
    vehiculo_a,
    vehiculo_b,
)

__all__ = ["Cabeceras"]


@pytest.fixture
def actores(sesion_lucg: Session) -> ActoresRutas:  # noqa: F811 (la fixture importada de vehículos)
    """Superadministrador, coordinador, bodega y repartidores A y B (usuario, ficha y licencia A2 vigente),
    cada repartidor con su vehículo apto por defecto (`vehiculo_a`, `vehiculo_b`)."""
    return crear_actores_rutas(sesion_lucg)


#: Usuarios de `actores` con `hojas_ruta.mia` (y `dispositivos.registrar`).
_CON_HOJA_MIA = ("superadministrador", "repartidor_a", "repartidor_b")


@pytest.fixture(autouse=True)
def _telefonos_registrados(request: pytest.FixtureRequest) -> None:
    """Registra el teléfono de cada usuario de `_CON_HOJA_MIA` en las pruebas HTTP (las que usan
    `cabeceras`); las del servicio no lo necesitan."""
    if "cabeceras" not in request.fixturenames:
        return
    cliente: TestClient = request.getfixturevalue("api")
    emitir: Cabeceras = request.getfixturevalue("cabeceras")
    for rol in _CON_HOJA_MIA:
        r = cliente.post("/api/v1/dispositivos", json={"instalada": True}, headers=emitir(rol))
        assert r.status_code == 201, r.text
