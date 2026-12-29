"""Formato común de los libros de reportes (fase 4.2, UI-SPEC superficie 2).

El libro va en modo `write_only` (`nuevo_libro`, o `Workbook(write_only=True)`) y sale a una
cuenta externa: ningún texto se vuelve fórmula (T-4.2-21) ni lleva caracteres que impidan generarlo
(T-4.2-22). Las horas llegan con zona y se escriben como fecha de Excel en Bogotá.
"""

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.cell import Cell, WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet._write_only import WriteOnlyWorksheet

from app.modules.envios.errores import ExportacionDemasiadoGrande
from app.modules.envios.exportacion import MAX_FILAS_XLSX, celda_segura
from app.modules.envios.plazos import BOGOTA

FECHA_HORA = "yyyy-mm-dd hh:mm"
FECHA = "yyyy-mm-dd"
#: Pesos enteros: el número se puede sumar; el separador de miles lo pone el idioma de quien abre.
PESOS = '"$" #,##0'
# openpyxl no rechaza estos, pero tampoco caben en el XML del archivo.
_FUERA_DE_XML = re.compile("[\ud800-\udfff\ufffe\uffff]")
_NEGRITA = Font(bold=True)
# Anchos de una hoja «dato y valor».
_ANCHOS_DATOS = (36, 60)

Celda = str | int | Decimal | date | None
#: Dato, valor y, si hace falta, el formato de Excel del valor.
Par = tuple[str, Celda] | tuple[str, Celda, str]


@dataclass(frozen=True)
class Columna:
    titulo: str
    ancho: float
    #: Formato de Excel de la columna (fijo o según cada valor); sin él, el que pida cada valor.
    formato: str | Callable[[Celda], str] | None = None


def nuevo_libro() -> Workbook:
    return Workbook(write_only=True)


def bytes_de(libro: Workbook) -> bytes:
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


def texto_limpio(valor: str) -> str:
    """El texto sin los caracteres de control que impiden generar el libro."""
    return _FUERA_DE_XML.sub("", ILLEGAL_CHARACTERS_RE.sub("", valor))


def _celda(
    hoja: WriteOnlyWorksheet, valor: Celda, formato: str | Callable[[Celda], str] | None = None
) -> Celda | Cell:
    if isinstance(valor, str):
        texto = texto_limpio(valor)
        # El salto de línea inicial también abre fórmulas y `celda_segura` no lo cubre.
        if not texto.startswith("\n"):
            return celda_segura(hoja, texto)
        celda = WriteOnlyCell(hoja, value=texto)
        celda.data_type = "s"
        return celda
    if callable(formato):
        formato = None if valor is None else formato(valor)
    if isinstance(valor, datetime):
        valor = valor.astimezone(BOGOTA).replace(tzinfo=None)
        formato = formato or FECHA_HORA
    elif isinstance(valor, date):
        formato = formato or FECHA
    if valor is None or formato is None:
        return valor
    celda = WriteOnlyCell(hoja, value=valor)
    celda.number_format = formato
    return celda


def _nueva_hoja(libro: Workbook, nombre: str, anchos: Iterable[float]) -> Any:
    """En `write_only` los anchos van antes de la primera fila."""
    hoja = libro.create_sheet(nombre)
    for i, ancho in enumerate(anchos, start=1):
        hoja.column_dimensions[get_column_letter(i)].width = ancho
    return hoja


def agregar_hoja(
    libro: Workbook,
    nombre: str,
    columnas: Sequence[Columna],
    filas: Iterable[Sequence[Celda]],
    vacia: str,
) -> None:
    """Hoja de detalle: encabezado fijo y filtrable, una fila por elemento; sin filas, `vacia` en A2."""
    filas = list(filas)
    if len(filas) > MAX_FILAS_XLSX:
        raise ExportacionDemasiadoGrande
    hoja = _nueva_hoja(libro, nombre, (c.ancho for c in columnas))
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = f"A1:{get_column_letter(len(columnas))}1"

    encabezado = []
    for columna in columnas:
        celda = WriteOnlyCell(hoja, value=texto_limpio(columna.titulo))
        celda.data_type = "s"
        celda.font = _NEGRITA
        encabezado.append(celda)
    hoja.append(encabezado)

    for fila in filas:
        hoja.append([_celda(hoja, v, c.formato) for v, c in zip(fila, columnas, strict=True)])
    if not filas:
        hoja.append([_celda(hoja, vacia)])


def hoja_datos(libro: Workbook, nombre: str, pares: Iterable[Par]) -> None:
    """Hoja de datos del documento: dos columnas, dato y valor, sin encabezado."""
    hoja = _nueva_hoja(libro, nombre, _ANCHOS_DATOS)
    for etiqueta, valor, *formato in pares:
        hoja.append([_celda(hoja, etiqueta), _celda(hoja, valor, *formato)])
