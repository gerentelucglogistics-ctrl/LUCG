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


#: Roles que usan teléfono (permiso `dispositivos.registrar`): sus cabeceras llevan `X-Dispositivo-Id`.
ROLES_CON_TELEFONO = frozenset({"superadministrador", "repartidor", "repartidor_a", "repartidor_b"})


def usuario_de_rol(rol: str) -> str:
    """`repartidor` y `repartidor_a` son el mismo usuario (y el mismo teléfono)."""
    return "repartidor_a" if rol == "repartidor" else rol


def sesion_de_rol(sesiones: dict[str, str], rol: str) -> str:
    """`session_id` estable del usuario de ese rol durante la prueba."""
    return sesiones.setdefault(usuario_de_rol(rol), str(uuid.uuid4()))


def dispositivo_de_rol(rol: str) -> str:
    """`X-Dispositivo-Id` estable del teléfono del usuario de ese rol."""
    return f"tel-{usuario_de_rol(rol)}"


@pytest.fixture
def sesiones_por_rol() -> dict[str, str]:
    """`session_id` por usuario, estable durante la prueba (fase 3.2: el teléfono se liga a la sesión)."""
    return {}


@pytest.fixture
def cabeceras(
    emitir_token: Callable[..., str], actores: ActoresRutas, sesiones_por_rol: dict[str, str]
) -> Cabeceras:
    """Cabeceras del usuario de `actores` con ese rol (superadministrador, coordinador, bodega, repartidor,
    repartidor_a, repartidor_b) e Idempotency-Key nueva (o la dada; None la omite). El token lleva un
    `session_id` estable por usuario y, para los roles con teléfono, `X-Dispositivo-Id` (fase 3.2, D-01): una
    vez registrado ese teléfono, las rutas `/hojas-ruta/mia*` lo reconocen."""

    def _cabeceras(rol: str = "coordinador", clave: str | None = "") -> dict[str, str]:
        token = emitir_token(sub=str(actores[rol]), session_id=sesion_de_rol(sesiones_por_rol, rol))
        h = {"Authorization": f"Bearer {token}"}
        if rol in ROLES_CON_TELEFONO:
            h["X-Dispositivo-Id"] = dispositivo_de_rol(rol)
        if clave is not None:
            h["Idempotency-Key"] = clave or str(uuid.uuid4())
        return h

    return _cabeceras
