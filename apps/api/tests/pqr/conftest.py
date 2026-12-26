"""Fixtures de PQR (fase 4.3, ADR-037): sesión `lucg_api` que se revierte, actores y cuenta directa de
`tests/inventario/conftest.py`; `cuenta_imile` (la de un aliado) viene del conftest raíz."""

import uuid
from typing import Any

from tests.envios.conftest import Actores
from tests.inventario.conftest import (  # noqa: F401 (fixtures de pytest)
    actores,
    coordinador,
    cuenta_directo,
    error_dominio,
    sesion_lucg,
)

#: Quien presenta la PQR en las pruebas: no puede aparecer fuera de `app.pqr`.
NOMBRE = "Zoraida Quintanamarca"
TELEFONO = "3009998877"
DESCRIPCION = "Descripción irrepetible de Quintanamarca"


def cuerpo_pqr(actores_: Actores, **campos: Any) -> dict[str, Any]:
    """Cuerpo válido de una petición sin envío ni cuenta, recibida el 7 dic 2026; `campos` lo pisa."""
    responsable: uuid.UUID = actores_["coordinador"]
    return {
        "clase": "PETICION",
        "descripcion": DESCRIPCION,
        "nombre": NOMBRE,
        "relacion": "DESTINATARIO",
        "telefono": TELEFONO,
        "recibida_en": "2026-12-07",
        "canal": "TELEFONO",
        "responsable_id": str(responsable),
        **campos,
    }
