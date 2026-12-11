"""Fixtures de inventario (fase 2.5): conteo físico, cierre y lógico.

Las mismas de `tests/bodega/conftest.py` (sesión que se revierte sobre `postgres` con SET ROLE `lucg_api`,
actores por rol, cuenta sin conector, zona activa y cliente HTTP por rol); `cuenta_imile` viene del conftest
raíz y las fábricas de datos, de `tests/fabricas_bodega.py`.
"""

from tests.bodega.conftest import (  # noqa: F401 (fixtures de pytest)
    Cabeceras,
    actores,
    api,
    cabeceras,
    cuenta_directo,
    sesion_lucg,
    zona_activa,
)

__all__ = ["Cabeceras"]
