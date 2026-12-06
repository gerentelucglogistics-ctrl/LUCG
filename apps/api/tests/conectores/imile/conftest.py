"""Funciones auxiliares del conector IMILE.

Las fixtures (`sesion_lucg`, `engine_lucg`, `clave_servicio`, `engine_admin`, `cuenta_imile`,
`cuenta_confirmada` y `storage_falso`) viven en tests/conftest.py para que tests/envios y tests/conectores las
vean sin importar fixtures entre carpetas. Aquí solo hay funciones normales, que sí se importan. Las pruebas
con `sesion_lucg` terminan en rollback; las que confirman de verdad (worker, CLI, API real) usan cuentas y
guías únicas porque `app.eventos` no admite DELETE y lo confirmado se queda en la base local.
"""

import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from sqlalchemy.orm import Session

from app.modules.conectores.imile import servicio
from app.modules.conectores.imile.esquemas import ImportacionOut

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


def importar_bytes(s: Session, cuenta: uuid.UUID, datos: bytes) -> ImportacionOut:
    """Crea la importación (origen CLI, sin principal ni clave) y la procesa en la misma sesión.

    Requiere la fixture `storage_falso` activa: el original se sube a Storage antes de procesar.
    """
    imp = servicio.crear_importacion(
        s,
        cuenta_id=cuenta,
        datos=datos,
        nombre_archivo="archivo.xlsx",
        origen="CLI",
        principal=None,
        clave=None,
    ).importacion
    return servicio.procesar_importacion(s, imp.id)


def importar_fixture(s: Session, cuenta: uuid.UUID, nombre: str) -> ImportacionOut:
    """Importa una fixture anonimizada de tests/fixtures/imile (requiere `storage_falso`)."""
    return importar_bytes(s, cuenta, fixture_bytes(nombre))
