"""Fixtures de vehículos (fase 3.1, ola 0): sesión, actores con vehículos aptos y cliente HTTP por rol.

Molde de `tests/bodega/conftest.py`: todo vive en una transacción que siempre se revierte; `sesion_lucg` se
define sobre la conexión `postgres` de `conexion` con `set local role lucg_api` y el contexto de coordinador.
Las fábricas de datos están en `tests/fabricas_rutas.py`. `tests/hojas_ruta/conftest.py` reexporta estas
fixtures.
"""

import uuid
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from tests.fabricas import CONTEXTO_COORDINADOR
from tests.fabricas_rutas import ActoresRutas, crear_actores_rutas

Cabeceras = Callable[..., dict[str, str]]


@pytest.fixture
def sesion_lucg(conexion: Connection) -> Iterator[Session]:
    """Sesión `lucg_api` (por SET ROLE sobre `postgres`) con contexto de coordinador; se revierte."""
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    s = Session(bind=conexion, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def actores(sesion_lucg: Session) -> ActoresRutas:
    """Superadministrador, coordinador, bodega y repartidores A y B (usuario, ficha y licencia A2 vigente),
    cada repartidor con su vehículo apto por defecto."""
    return crear_actores_rutas(sesion_lucg)


@pytest.fixture
def vehiculo_a(actores: ActoresRutas) -> uuid.UUID:
    """Vehículo apto con el repartidor A como conductor por defecto."""
    return actores.vehiculo_a


@pytest.fixture
def vehiculo_b(actores: ActoresRutas) -> uuid.UUID:
    """Vehículo apto con el repartidor B como conductor por defecto."""
    return actores.vehiculo_b


@pytest.fixture
def api(api_lectura: TestClient) -> TestClient:
    """Cliente HTTP cuyos endpoints usan `sesion_lucg` con el contexto del token."""
    return api_lectura


@pytest.fixture
def cabeceras(emitir_token: Callable[..., str], actores: ActoresRutas) -> Cabeceras:
    """Cabeceras del usuario de `actores` con ese rol (superadministrador, coordinador, bodega, repartidor,
    repartidor_a, repartidor_b) e Idempotency-Key nueva (o la dada; None la omite)."""

    def _cabeceras(rol: str = "coordinador", clave: str | None = "") -> dict[str, str]:
        h = {"Authorization": f"Bearer {emitir_token(sub=str(actores[rol]))}"}
        if clave is not None:
            h["Idempotency-Key"] = clave or str(uuid.uuid4())
        return h

    return _cabeceras
