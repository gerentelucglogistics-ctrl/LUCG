"""Excel sintéticos de llegada y de entregas para las pruebas del cruce.

No comparten nada con el conector: solo las cabeceras que documenta la skill imile-conector. La hora y la guía
se escriben tal como llegan (fecha, texto o serial), para probar cómo las lee el cruce.
"""

import re
import zipfile
from collections.abc import Iterable, Sequence
from io import BytesIO
from typing import Any

from openpyxl import Workbook

LLEGADA_CABECERA = ("Waybill Number", "Scan Time", "Scan Type")
ENTREGAS_CABECERA = ("Waybill No.", "Delivered time")

Fila = Sequence[Any]


def llegada(*hojas: Iterable[Fila]) -> bytes:
    """Libro de llegada; cada hoja es una lista de (guía, hora) o (guía, hora, tipo de escaneo)."""
    completas = [[f if len(f) > 2 else (*f, "Llegar") for f in filas] for filas in hojas]
    return _libro(LLEGADA_CABECERA, completas)


def entregas(*hojas: Iterable[Fila]) -> bytes:
    """Libro de entregas; cada hoja es una lista de (guía, hora de entrega)."""
    return _libro(ENTREGAS_CABECERA, hojas)


def con_dimension_falsa(datos: bytes, rango: str) -> bytes:
    """El mismo libro declarando `rango` como dimensión de cada hoja."""
    salida = BytesIO()
    cambiadas = 0
    with zipfile.ZipFile(BytesIO(datos)) as origen, zipfile.ZipFile(salida, "w") as destino:
        for entrada in origen.infolist():
            contenido = origen.read(entrada)
            if entrada.filename.startswith("xl/worksheets/"):
                contenido, n = re.subn(
                    rb'<dimension ref="[^"]*"', f'<dimension ref="{rango}"'.encode(), contenido
                )
                cambiadas += n
            destino.writestr(entrada, contenido, compress_type=zipfile.ZIP_DEFLATED)
    if not cambiadas:
        raise ValueError("el libro no declara ninguna dimensión")
    return salida.getvalue()


def _libro(cabecera: Sequence[str], hojas: Iterable[Iterable[Fila]]) -> bytes:
    libro = Workbook()
    libro.remove(libro.worksheets[0])
    for k, filas in enumerate(hojas, start=1):
        hoja = libro.create_sheet(f"sheet{k}")
        hoja.append(list(cabecera))
        for fila in filas:
            hoja.append(list(fila))
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
