"""Lector propio de los originales de IMILE (ADR-038 §1), portado de `scripts/imile_reconteo.py`.

No comparte reglas con el conector. Solo lee originales que ya pasaron por la importación (tope de 10 MB y
revisión del contenedor). Ningún error lleva valores de celdas. Por ahora, solo el archivo de entregas.
"""

from datetime import date, datetime, timedelta
from io import BytesIO
from typing import Any

from openpyxl import load_workbook

from app.modules.cruce.tipos import ArchivoLeido, FilaIlegible, Hecho, TipoArchivo
from app.modules.envios.plazos import BOGOTA

_EPOCA_EXCEL = datetime(1899, 12, 30)
_GUIA = "Waybill No."
_HORA = "Delivered time"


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
    """Guía recortada y en mayúsculas; un número entero se escribe sin «.0»."""
    if isinstance(valor, str):
        texto = valor.strip().upper()
    elif isinstance(valor, int | float) and not isinstance(valor, bool) and float(valor).is_integer():
        texto = str(int(valor))
    else:
        return None
    return texto or None


def leer(datos: bytes) -> ArchivoLeido:
    """Un hecho por guía (su hora más temprana) y las filas que no se pudieron leer, de todas las hojas con
    la cabecera de entregas. `ValueError` si ninguna hoja la tiene."""
    primera: dict[str, datetime] = {}
    ilegibles: list[FilaIlegible] = []
    filas = 0
    reconocido = False
    libro = load_workbook(BytesIO(datos), read_only=True, data_only=True)
    try:
        for hoja in libro.worksheets:
            # Un Excel con la dimensión mal escrita se lee a medias sin ningún error.
            hoja.reset_dimensions()
            celdas = hoja.iter_rows(values_only=True)
            cabecera = ["" if v is None else str(v).strip() for v in next(celdas, ())]
            if _GUIA not in cabecera or _HORA not in cabecera:
                continue
            reconocido = True
            columna_guia, columna_hora = cabecera.index(_GUIA), cabecera.index(_HORA)
            for numero, fila in enumerate(celdas, start=2):
                if all(v is None or (isinstance(v, str) and not v.strip()) for v in fila):
                    continue
                filas += 1
                guia = _guia(_celda(fila, columna_guia))
                hora = _hora(_celda(fila, columna_hora))
                if guia is None or hora is None:
                    motivo = "GUIA_ILEGIBLE" if guia is None else "HORA_ILEGIBLE"
                    ilegibles.append(FilaIlegible(numero, guia, motivo))
                elif guia not in primera or hora < primera[guia]:
                    primera[guia] = hora
    finally:
        libro.close()
    if not reconocido:
        raise ValueError("el libro no tiene una hoja de entregas")
    hechos = tuple(Hecho(TipoArchivo.ENTREGAS, g, h, _dia(h)) for g, h in primera.items())
    dias = [h.dia for h in hechos]
    return ArchivoLeido(
        TipoArchivo.ENTREGAS,
        filas,
        hechos,
        tuple(ilegibles),
        min(dias, default=None),
        max(dias, default=None),
    )


def _celda(fila: tuple[Any, ...], k: int) -> Any:
    return fila[k] if k < len(fila) else None


def _dia(hora: datetime) -> date:
    return hora.astimezone(BOGOTA).date()
