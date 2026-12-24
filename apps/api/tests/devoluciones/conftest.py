"""Fixtures de devoluciones (fase 4.1, ADR-035): las de `tests/inventario/conftest.py` (sesión que se revierte
sobre `postgres` con SET ROLE `lucg_api`, actores, cuenta directa, cliente HTTP por rol, principales de bodega
y coordinador y `error_dominio`). La cola del PDF va sustituida."""

import uuid

import pytest

from app.modules.devoluciones import router as router_devoluciones
from tests.inventario.conftest import (  # noqa: F401 (fixtures de pytest)
    actores,
    api,
    bodega,
    cabeceras,
    coordinador,
    cuenta_directo,
    error_dominio,
    sesion_lucg,
    zona_activa,
)


@pytest.fixture(autouse=True)
def sin_cola(monkeypatch: pytest.MonkeyPatch) -> None:
    """Las rutas no encolan de verdad: la API de las pruebas no abre la cola (`test_worker_lote.py` sí)."""

    async def _nada(_lote_id: uuid.UUID) -> None:
        return None

    monkeypatch.setattr(router_devoluciones, "encolar_lote_devolucion", _nada)
