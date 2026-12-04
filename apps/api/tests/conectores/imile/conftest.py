"""Fixtures del conector IMILE.

`sesion_lucg`, `engine_lucg` y `clave_servicio` se heredan de tests/conftest.py. Las pruebas con `sesion_lucg`
terminan en rollback; las que confirman de verdad (worker, CLI, API real) usan cuentas y guías únicas porque
`app.eventos` no admite DELETE y lo confirmado se queda en la base local.
"""

import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook
from sqlalchemy.orm import Session

from tests.envios.conftest import crear_contrato, crear_cuenta

FIXTURES = Path(__file__).parents[2] / "fixtures" / "imile"


def fixture_bytes(nombre: str) -> bytes:
    """Bytes de una fixture anonimizada de tests/fixtures/imile (p. ej. `llegada.xlsx`)."""
    return (FIXTURES / nombre).read_bytes()


def hacer_libro(cabecera: list[str], filas: list[list[Any]]) -> bytes:
    """Libro xlsx en memoria con una hoja `sheet1`: la cabecera en la fila 1 y los datos desde la fila 2."""
    libro = Workbook()
    hoja = libro.active
    assert hoja is not None
    hoja.title = "sheet1"
    hoja.append(cabecera)
    for fila in filas:
        hoja.append(fila)
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


@pytest.fixture
def cuenta_imile(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta ALIADO nueva con contrato vigente (plazo de 2 días con corte a fin de día)."""
    cuenta = crear_cuenta(sesion_lucg, f"IMILE prueba {uuid.uuid4().hex[:8]}")
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 2, "plazo_corte": "fin_de_dia"})
    return cuenta
