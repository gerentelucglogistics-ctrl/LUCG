"""Lectura endurecida de los Excel IMILE: detecta el tipo por cabecera y entrega las filas por nombre.

Capa pura (sin base de datos). Antes de abrir el libro se revisa el contenedor zip con topes de
tamaño, entradas y bytes descomprimidos declarados (`zipfile` nunca entrega más bytes que los
declarados, así que el tope vale aunque la cabecera mienta). El XML se parsea con defusedxml
(openpyxl la usa sola); sin ella el módulo no carga. Ningún mensaje de error incluye valores de celdas.
"""

import zipfile
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
from typing import Any
from xml.etree.ElementTree import ParseError

import openpyxl.xml
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.workbook.workbook import Workbook

from app.modules.conectores.imile.columnas import (
    CABECERA_ENTREGAS,
    CABECERA_LLEGADA,
    MAX_BYTES,
    MAX_DESCOMPRIMIDO,
    MAX_ENTRADAS_ZIP,
    MAX_FILAS,
    TipoArchivo,
)
from app.modules.conectores.imile.errores import (
    ArchivoDemasiadoGrande,
    ArchivoInvalido,
    ArchivoNoReconocido,
)

if not openpyxl.xml.DEFUSEDXML:  # falla cerrado: sin defusedxml, openpyxl acepta bombas XML
    raise RuntimeError("defusedxml es obligatoria para leer archivos IMILE")

_FIRMA_ZIP = b"PK\x03\x04"
_TIPOS_CONTENIDO = "[Content_Types].xml"
_NO_ES_XLSX = "el archivo no es un Excel .xlsx válido"
# Lo que openpyxl/zipfile/defusedxml lanzan ante un libro roto u hostil (DefusedXmlException es ValueError).
_ERRORES_LECTURA = (
    InvalidFileException,
    OSError,
    KeyError,
    ValueError,
    TypeError,
    IndexError,
    zipfile.BadZipFile,
    ParseError,
)

Fila = tuple[Any, ...]


@dataclass(frozen=True)
class FilaLeida:
    """Una fila de datos: número de fila de Excel (cabecera = 1) y valores por nombre de cabecera."""

    numero: int
    valores: Mapping[str, Any]


def validar_contenedor(datos: bytes) -> None:
    """Rechaza, sin descomprimir, lo que no es un .xlsx razonable (tamaño, firma, zip, entradas)."""
    if len(datos) > MAX_BYTES:
        raise ArchivoDemasiadoGrande(MAX_BYTES)
    if not datos.startswith(_FIRMA_ZIP):
        raise ArchivoInvalido(_NO_ES_XLSX)
    try:
        with zipfile.ZipFile(BytesIO(datos)) as z:
            entradas = z.infolist()
    except zipfile.BadZipFile:
        raise ArchivoInvalido(_NO_ES_XLSX) from None
    if len(entradas) > MAX_ENTRADAS_ZIP:
        raise ArchivoInvalido("el archivo tiene demasiadas partes internas")
    if sum(e.file_size for e in entradas) > MAX_DESCOMPRIMIDO:
        raise ArchivoInvalido("el archivo descomprimido supera el tamaño máximo")
    if not any(e.filename == _TIPOS_CONTENIDO for e in entradas):
        raise ArchivoInvalido(_NO_ES_XLSX)


def detectar(cabecera: Iterable[str]) -> TipoArchivo | None:
    """Tipo de archivo por cabecera (skill imile-conector); None si no se reconoce."""
    columnas = {c.strip() for c in cabecera}
    if CABECERA_LLEGADA <= columnas:
        return TipoArchivo.LLEGADA
    if CABECERA_ENTREGAS <= columnas:
        return TipoArchivo.ENTREGAS
    return None


def tipo_de(datos: bytes) -> TipoArchivo:
    """Valida el contenedor y detecta el tipo leyendo solo las cabeceras."""
    with _libro(datos) as wb:
        return _hoja_reconocida(wb)[0]


def leer(datos: bytes) -> tuple[TipoArchivo, list[FilaLeida]]:
    """Valida, detecta y devuelve las filas no vacías de la primera hoja reconocida."""
    with _libro(datos) as wb:
        tipo, cabecera, filas = _hoja_reconocida(wb)
        leidas: list[FilaLeida] = []
        for numero, fila in enumerate(filas, start=2):
            if _vacia(fila):
                continue
            if len(leidas) == MAX_FILAS:
                raise ArchivoInvalido(f"el archivo supera el máximo de {MAX_FILAS} filas")
            valores = {c: (fila[i] if i < len(fila) else None) for i, c in enumerate(cabecera) if c}
            leidas.append(FilaLeida(numero, valores))
        return tipo, leidas


@contextmanager
def _libro(datos: bytes) -> Iterator[Workbook]:
    """Abre el libro en solo lectura sin evaluar fórmulas; traduce los errores de lectura y lo cierra."""
    validar_contenedor(datos)
    wb: Workbook | None = None
    try:
        wb = load_workbook(BytesIO(datos), read_only=True, data_only=True)
        yield wb
    except _ERRORES_LECTURA:
        raise ArchivoInvalido(_NO_ES_XLSX) from None
    finally:
        if wb is not None:
            wb.close()


def _hoja_reconocida(wb: Workbook) -> tuple[TipoArchivo, list[str], Iterator[Fila]]:
    """Primera hoja cuya cabecera se reconoce: (tipo, cabecera sin espacios, iterador de filas)."""
    for ws in wb.worksheets:
        filas: Iterator[Fila] = ws.iter_rows(values_only=True)
        cabecera = ["" if v is None else str(v).strip() for v in next(filas, ())]
        tipo = detectar(cabecera)
        if tipo is not None:
            return tipo, cabecera, filas
    raise ArchivoNoReconocido()


def _vacia(fila: Fila) -> bool:
    return all(v is None or (isinstance(v, str) and not v.strip()) for v in fila)
