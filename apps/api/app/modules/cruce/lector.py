"""Lector propio de los originales de IMILE, llegada y entregas (ADR-038 §1), portado de
`scripts/imile_reconteo.py`.

No comparte reglas con el conector. Solo lee originales que ya pasaron por la importación (tope de 10 MB y
revisión del contenedor). Ningún error lleva valores de celdas.
"""

import re
import unicodedata
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from io import BytesIO
from typing import Any, Final

from openpyxl import load_workbook

from app.modules.cruce.tipos import MAX_GUIA, ArchivoLeido, FilaIlegible, Hecho, TipoArchivoCruce
from app.modules.envios.plazos import BOGOTA

#: Filas de datos que se leen de un libro, sumando sus hojas (T-4.4-16).
MAX_FILAS: Final = 200_000
#: Filas que se recorren, también las vacías: dos hojas de Excel completas. openpyxl rellena los saltos: un
#: libro de pocos KB con una celda en la fila 30.000.000 ocuparía el worker (T-4.4-16).
MAX_RECORRIDAS: Final = 2 * 1_048_576

_EPOCA_EXCEL = datetime(1899, 12, 30)
# Antes no había archivos que cruzar: una hora anterior es una celda mal leída y estiraría el rango años.
_PRIMERA_HORA = datetime(2020, 1, 1, tzinfo=BOGOTA)
#: (columna de la guía, columna de la hora, otra columna que identifica el archivo).
_CABECERAS = {
    TipoArchivoCruce.LLEGADA: ("Waybill Number", "Scan Time", "Scan Type"),
    TipoArchivoCruce.ENTREGAS: ("Waybill No.", "Delivered time", None),
}
_ESCANEO_LLEGADA = "llegar"

Fila = tuple[Any, ...]


class LibroIlegible(ValueError):
    """El libro está roto o ninguna hoja tiene una cabecera conocida."""


class DemasiadasFilas(ValueError):
    """El libro supera `MAX_FILAS` o `MAX_RECORRIDAS`."""


def leer(datos: bytes) -> ArchivoLeido:
    """El tipo sale de la primera hoja con una cabecera conocida y se leen todas las hojas con esa cabecera.

    Un hecho por guía (su hora más temprana). El rango cubre todas las horas legibles. En la llegada, una
    fila con otro `Scan Type` cuenta en `filas` y no es ilegible; una fila vacía no cuenta.
    """
    tipo: TipoArchivoCruce | None = None
    primera: dict[str, datetime] = {}
    ilegibles: list[FilaIlegible] = []
    dias: set[date] = set()
    filas = recorridas = 0
    limite = datetime.now(BOGOTA) + timedelta(days=1)
    for cabecera, celdas in _hojas(datos):
        propio = _tipo_de(cabecera)
        tipo = tipo or propio
        if tipo is None or propio is not tipo:
            continue
        nombre_guia, nombre_hora, _ = _CABECERAS[tipo]
        columna_guia, columna_hora = cabecera.index(nombre_guia), cabecera.index(nombre_hora)
        columna_escaneo = cabecera.index("Scan Type") if tipo is TipoArchivoCruce.LLEGADA else None
        for numero, fila in enumerate(celdas, start=2):
            recorridas += 1
            if recorridas > MAX_RECORRIDAS:
                raise DemasiadasFilas("el libro tiene demasiadas filas vacías")
            if all(v is None or (isinstance(v, str) and not v.strip()) for v in fila):
                continue
            filas += 1
            if filas > MAX_FILAS:
                raise DemasiadasFilas("el libro tiene demasiadas filas")
            if columna_escaneo is not None and _normalizar(_celda(fila, columna_escaneo)) != _ESCANEO_LLEGADA:
                continue
            guia = _guia(_celda(fila, columna_guia))
            hora = _hora(_celda(fila, columna_hora))
            if hora is not None and not _PRIMERA_HORA <= hora <= limite:
                hora = None
            if guia is None or hora is None:
                motivo = "GUIA_ILEGIBLE" if guia is None else "HORA_ILEGIBLE"
                ilegibles.append(FilaIlegible(numero, guia, motivo))
                continue
            dias.add(_dia(hora))
            if guia not in primera or hora < primera[guia]:
                primera[guia] = hora
    if tipo is None:
        raise LibroIlegible("el libro no tiene una hoja de llegada ni de entregas")
    return ArchivoLeido(
        tipo,
        filas,
        tuple(Hecho(tipo, g, h, _dia(h)) for g, h in primera.items()),
        tuple(ilegibles),
        min(dias, default=None),
        max(dias, default=None),
    )


def _hojas(datos: bytes) -> Iterator[tuple[list[str], Iterator[Fila]]]:
    """(cabecera, filas de datos) de cada hoja. Todo error de openpyxl sale como `LibroIlegible`."""
    try:
        libro = load_workbook(BytesIO(datos), read_only=True, data_only=True)
    except Exception:  # openpyxl, zipfile y el XML fallan con tipos muy distintos
        raise LibroIlegible("el libro no se puede abrir") from None
    try:
        for hoja in libro.worksheets:
            # Un Excel con la dimensión mal escrita se lee a medias sin ningún error.
            hoja.reset_dimensions()
            celdas = _filas(hoja.iter_rows(values_only=True))
            yield ["" if v is None else str(v).strip() for v in next(celdas, ())], celdas
    finally:
        libro.close()


def _filas(celdas: Iterator[Fila]) -> Iterator[Fila]:
    try:
        yield from celdas
    except Exception:  # el XML de una hoja se lee a medida que se recorre
        raise LibroIlegible("una hoja del libro no se puede leer") from None


def _tipo_de(cabecera: list[str]) -> TipoArchivoCruce | None:
    columnas = set(cabecera)
    return next(
        (t for t, nombres in _CABECERAS.items() if {n for n in nombres if n} <= columnas),
        None,
    )


def _hora(valor: object) -> datetime | None:
    """Celda de hora (datetime, texto o serial de Excel) -> datetime en Bogotá; ilegible -> None."""
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else valor.replace(tzinfo=BOGOTA)
    if isinstance(valor, bool):
        return None
    try:
        if isinstance(valor, int | float):
            local = _EPOCA_EXCEL + timedelta(days=float(valor), microseconds=500_000)
            return local.replace(microsecond=0, tzinfo=BOGOTA)
        if isinstance(valor, str):
            return datetime.strptime(valor.strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=BOGOTA)
    except (ValueError, OverflowError):
        return None
    return None


def _guia(valor: object) -> str | None:
    """Guía recortada y en mayúsculas; un número entero se escribe sin «.0». Vacía o de más de
    `MAX_GUIA` caracteres, None."""
    if isinstance(valor, str):
        texto = valor.strip().upper()
    elif isinstance(valor, int | float) and not isinstance(valor, bool) and float(valor).is_integer():
        texto = str(int(valor))
    else:
        return None
    return texto if 1 <= len(texto) <= MAX_GUIA else None


def _normalizar(valor: object) -> str:
    """Sin acentos, espacios simples y en minúsculas."""
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    sin_acentos = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sin_acentos).strip().lower()


def _celda(fila: Fila, k: int) -> Any:
    return fila[k] if k < len(fila) else None


def _dia(hora: datetime) -> date:
    return hora.astimezone(BOGOTA).date()
