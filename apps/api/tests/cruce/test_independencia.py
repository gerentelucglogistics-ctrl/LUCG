"""El cruce no usa la vía de la importación (ADR-038 §1): se revisa el árbol de código de todo el módulo.

Si el cruce leyera con el lector del conector, o mirara lo que la importación anotó fila por fila,
solo probaría que la importación funcionó.
"""

import ast
import re
from pathlib import Path

import pytest

import app.modules.cruce

_PROHIBIDOS = re.compile(
    r"conectores\.imile\.(lectura|normalizacion|payloads|servicio|columnas)\b"
    r"|conectores\.imile$"  # el paquete entero deja a la mano cualquiera de los anteriores
    r"|importacion_filas"
)


def _importados(arbol: ast.AST) -> list[str]:
    """Cada módulo y cada `módulo.nombre` importado, en cualquier nivel del archivo."""
    nombres: list[str] = []
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            nombres += [a.name for a in nodo.names]
        elif isinstance(nodo, ast.ImportFrom):
            modulo = nodo.module or ""
            nombres += [f"{modulo}.{a.name}" for a in nodo.names]
            # El módulo solo cuenta si es uno prohibido: importar `errores` del paquete está permitido.
            if not modulo.endswith("conectores.imile"):
                nombres.append(modulo)
    return nombres


def _cadenas(arbol: ast.AST) -> list[str]:
    """Las cadenas del código (SQL, `import_module`, trozos de f-string), sin los docstrings."""
    docstrings = {
        id(n.value) for n in ast.walk(arbol) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
    }
    return [
        n.value
        for n in ast.walk(arbol)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
    ]


def _faltas(fuente: str) -> set[str]:
    arbol = ast.parse(fuente)
    return {m.group() for t in [*_importados(arbol), *_cadenas(arbol)] for m in _PROHIBIDOS.finditer(t)}


def test_ningun_archivo_del_cruce_usa_la_via_de_la_importacion() -> None:
    archivos = sorted(Path(app.modules.cruce.__file__).parent.rglob("*.py"))

    assert {"lector.py", "medicion.py"} <= {a.name for a in archivos}
    assert {a.name: _faltas(a.read_text(encoding="utf-8")) for a in archivos} == {
        a.name: set() for a in archivos
    }


@pytest.mark.parametrize(
    "fuente",
    [
        "import app.modules.conectores.imile.lectura",
        "import app.modules.conectores.imile as conector",
        "from app.modules.conectores.imile import normalizacion",
        "from app.modules.conectores.imile.payloads import armar",
        "from app.modules.conectores import imile",
        "from ..conectores.imile import servicio",
        "def f():\n    from app.modules.conectores.imile.columnas import TipoArchivo",
        'M = import_module("app.modules.conectores.imile.lectura")',
        'X = text("select guia from app.importacion_filas")',
        'X = f"select fila from app.importacion_filas where fila = {1}"',
    ],
)
def test_la_guardiana_ve_cada_forma_prohibida(fuente: str) -> None:
    assert _faltas(fuente)


def test_la_guardiana_no_ve_lo_permitido() -> None:
    fuente = (
        '"""No lee app.importacion_filas."""\n'
        "from app.modules.conectores.imile.errores import StorageNoDisponible\n"
        "from app.modules.envios.pasos import pasos\n"
        'X = text("select ruta_storage from app.importaciones")'
    )
    assert _faltas(fuente) == set()
