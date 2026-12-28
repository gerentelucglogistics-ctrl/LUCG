"""Fixtures de tarifas (fase 5.1, ADR-040): las de devoluciones (`tests/inventario/conftest.py`), con una
`sesion_lucg` que además empieza sin tarifa general.

El e2e local deja una tarifa general y una general no se borra: cada sesión que se revierte la aparta primero,
así ninguna prueba depende de lo que haya en la base.
"""

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from tests.fabricas import CONTEXTO_COORDINADOR, apartar_tarifa_general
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
def sesion_lucg(conexion: Connection) -> Iterator[Session]:
    """La de `tests/bodega/conftest.py`, sin tarifa general. El `commit` solo libera el savepoint de la
    sesión: un `rollback` dentro de la prueba no trae la general de vuelta."""
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    s = Session(bind=conexion, join_transaction_mode="create_savepoint")
    try:
        apartar_tarifa_general(s)
        s.commit()
        yield s
    finally:
        s.close()
