"""Ayudas compartidas de las pruebas de scripts IMILE."""

from pathlib import Path

from openpyxl import Workbook


def guardar(ruta: Path, titulo: str, filas: list[list[object]]) -> Path:
    """Escribe un xlsx sintético de una hoja y devuelve la ruta."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = titulo
    for fila in filas:
        ws.append(fila)
    wb.save(ruta)
    return ruta
