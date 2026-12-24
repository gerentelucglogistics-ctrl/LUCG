"""Fixtures de devoluciones (fase 4.1, ADR-035): las de `tests/inventario/conftest.py` (sesión que se revierte
sobre `postgres` con SET ROLE `lucg_api`, actores, cuenta directa, cliente HTTP por rol, principales de bodega
y coordinador y `error_dominio`)."""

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
