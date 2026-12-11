"""Fixtures de bodega (fase 2.5): clasificación, retenidos y lo que comparten con inventario.

Todo vive en una transacción que siempre se revierte. `sesion_lucg` se redefine sobre la conexión
`postgres` de `conexion` con `set local role lucg_api` y el contexto de coordinador (como
tests/envios/test_custodia.py): así `envio_imile_legado` puede escribir como `postgres` el envío IMILE
anterior a 0014 y volver a `lucg_api`. Las fábricas de datos (zonas, envíos de varios bultos, rótulo
repetido) están en `tests/fabricas_bodega.py`; `cuenta_imile` viene del conftest raíz. `api` y `cabeceras`
dan un cliente HTTP por rol de `actores` (token con el usuario real del rol e Idempotency-Key).
"""

import uuid
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from tests.envios.conftest import Actores, crear_actores
from tests.fabricas import CONTEXTO_COORDINADOR
from tests.fabricas_bodega import zona_de_municipio
from tests.recepcion.conftest import crear_cuenta_relacion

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
def actores(sesion_lucg: Session) -> Actores:
    """Usuarios reales: superadministrador, coordinador, bodega (y repartidor con ficha), por rol."""
    return crear_actores(sesion_lucg)


@pytest.fixture
def cuenta_directo(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta DIRECTO (sin conector) ACTIVA con contrato vigente."""
    return crear_cuenta_relacion(sesion_lucg, "DIRECTO")


@pytest.fixture
def zona_activa(sesion_lucg: Session) -> uuid.UUID:
    """La zona activa de Apartadó (municipio de la bodega principal)."""
    return zona_de_municipio(sesion_lucg)


@pytest.fixture
def api(api_lectura: TestClient) -> TestClient:
    """Cliente HTTP cuyos endpoints usan `sesion_lucg` con el contexto del token."""
    return api_lectura


@pytest.fixture
def cabeceras(emitir_token: Callable[..., str], actores: Actores) -> Cabeceras:
    """Cabeceras del usuario de `actores` con ese rol e Idempotency-Key nueva (o la dada; None la omite)."""

    def _cabeceras(rol: str = "bodega", clave: str | None = "") -> dict[str, str]:
        h = {"Authorization": f"Bearer {emitir_token(sub=str(actores[rol]))}"}
        if clave is not None:
            h["Idempotency-Key"] = clave or str(uuid.uuid4())
        return h

    return _cabeceras
