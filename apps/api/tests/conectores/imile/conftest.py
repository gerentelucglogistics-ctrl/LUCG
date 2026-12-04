"""Fixtures del conector IMILE.

`sesion_lucg`, `engine_lucg` y `clave_servicio` se heredan de tests/conftest.py. Las pruebas con `sesion_lucg`
terminan en rollback; las que confirman de verdad (worker, CLI, API real) usan cuentas y guías únicas porque
`app.eventos` no admite DELETE y lo confirmado se queda en la base local.
"""

import os
import uuid
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import pytest
from openpyxl import Workbook
from sqlalchemy import Engine, create_engine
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


@pytest.fixture(scope="module")
def engine_admin() -> Iterator[Engine]:
    engine = create_engine(os.environ["DATABASE_URL_ADMIN"])
    yield engine
    engine.dispose()


@pytest.fixture
def cuenta_confirmada(engine_admin: Engine) -> uuid.UUID:
    """Cuenta ALIADO con contrato vigente, confirmada de verdad (el worker y el CLI abren otra conexión)."""
    with Session(engine_admin) as s:
        cuenta = crear_cuenta(s, f"IMILE confirmada {uuid.uuid4().hex[:8]}")
        crear_contrato(s, cuenta, {"plazo_dias": 2, "plazo_corte": "fin_de_dia"})
        s.commit()
    return cuenta


PREFIJO_STORAGE = "/storage/v1/object/importaciones/"


@pytest.fixture
def storage_falso(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, bytes]]:
    """Storage en memoria: los POST guardan el archivo por ruta y los GET lo devuelven (o 400 not_found)."""
    from app.core.config import get_settings
    from app.modules.conectores.imile import storage

    objetos: dict[str, bytes] = {}

    def responder(r: httpx.Request) -> httpx.Response:
        ruta = r.url.path.removeprefix(PREFIJO_STORAGE)
        if r.method == "POST":
            # Cuerpo multipart: basta con extraer el contenido del único campo `file`.
            cuerpo = r.read()
            frontera = r.headers["content-type"].split("boundary=")[1].encode()
            parte = cuerpo.split(b"--" + frontera)[1]
            objetos[ruta] = parte.split(b"\r\n\r\n", 1)[1].removesuffix(b"\r\n")
            return httpx.Response(200, json={"Key": f"importaciones/{ruta}"})
        if ruta in objetos:
            return httpx.Response(200, content=objetos[ruta])
        return httpx.Response(400, json={"statusCode": "404", "error": "not_found"})

    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "clave-falsa-de-prueba")
    get_settings.cache_clear()
    monkeypatch.setattr(storage, "_cliente", httpx.Client(transport=httpx.MockTransport(responder)))
    yield objetos
    get_settings.cache_clear()
