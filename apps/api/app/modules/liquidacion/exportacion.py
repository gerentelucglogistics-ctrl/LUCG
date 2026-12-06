"""Exportable de liquidación para el contador, en .xlsx y .csv (fase 1.4; D-11, D-18, PR-02, PR-05).

- Fila 1: cabecera exacta de 10 columnas; una fila por cargo PAGO_ENTREGA (reversos con cantidad -1 y
  valor negativo), con fecha y semana ISO por fila para el documento soporte semanal (PR-02, PR-05).
- Sin retención ni ICA (6.4): la plataforma entrega datos brutos; el contador calcula lo tributario.
- Sin documento las dos columnas salen vacías y no se bloquea (D-11).
- Sin fórmulas desde los datos: un texto que empieza con `= + - @` sale como texto en el .xlsx y con
  prefijo `'` en el .csv (T-01.4-29). Tope de filas igual al de 1.3 (T-01.4-30). Se genera a demanda.
"""

import csv
import io
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from openpyxl import Workbook
from openpyxl.cell import Cell, WriteOnlyCell
from openpyxl.worksheet._write_only import WriteOnlyWorksheet

from app.modules.envios.errores import ExportacionDemasiadoGrande
from app.modules.envios.exportacion import MAX_FILAS_XLSX, MIME_XLSX
from app.modules.envios.plazos import BOGOTA
from app.modules.liquidacion.periodos import FilaExportable

__all__ = [
    "CABECERA_EXPORTABLE",
    "MIME_CSV",
    "MIME_XLSX",
    "exportable_csv",
    "exportable_xlsx",
]

CABECERA_EXPORTABLE = (
    "tipo_documento",
    "numero_documento",
    "repartidor",
    "periodo",
    "fecha_entrega",
    "semana_iso",
    "municipio",
    "cantidad",
    "valor_unitario",
    "valor_bruto",
)
MIME_CSV = "text/csv; charset=utf-8"
_PREFIJOS_FORMULA = ("=", "+", "-", "@")

Celda = str | int | Decimal | datetime | None


def _celda(hoja: WriteOnlyWorksheet, valor: object) -> object | Cell:
    """El valor tal cual, salvo un texto con prefijo de fórmula: celda forzada a texto (copiado de
    envios/exportacion.py)."""
    if not (isinstance(valor, str) and valor.startswith(_PREFIJOS_FORMULA)):
        return valor
    celda = WriteOnlyCell(hoja, value=valor)
    celda.data_type = "s"
    return celda


def _verificar_tope(filas: Sequence[FilaExportable]) -> None:
    if len(filas) > MAX_FILAS_XLSX:
        raise ExportacionDemasiadoGrande()


def _valores(f: FilaExportable) -> list[object]:
    return [
        f.tipo_documento,
        f.numero_documento,
        f.repartidor,
        f.periodo,
        f.fecha_entrega,
        f.semana_iso,
        f.municipio,
        f.cantidad,
        f.valor_unitario,
        f.valor_bruto,
    ]


def exportable_xlsx(
    filas: Sequence[FilaExportable],
    *,
    periodo: str,
    estado: Literal["BORRADOR", "CERRADO"],
    huella: str | None,
    generado_en: datetime,
) -> bytes:
    """Hoja «liquidacion» con la cabecera en la fila 1 y hoja «resumen» (periodo, estado, huella)."""
    _verificar_tope(filas)
    libro = Workbook(write_only=True)
    hoja = libro.create_sheet("liquidacion")
    hoja.append(list(CABECERA_EXPORTABLE))
    for f in filas:
        hoja.append([_celda(hoja, v) for v in _valores(f)])
    datos = libro.create_sheet("resumen")
    generado = generado_en.astimezone(BOGOTA).replace(tzinfo=None)
    datos.append(["periodo", periodo])
    datos.append(["estado", estado])
    datos.append(["huella", huella])
    datos.append(["generado_en (hora de Bogotá)", generado])
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _texto_csv(valor: object) -> str:
    """Texto de la celda; solo un texto libre que parece fórmula lleva el prefijo `'` (no los números)."""
    if valor is None:
        return ""
    if isinstance(valor, str):
        return "'" + valor if valor.startswith(_PREFIJOS_FORMULA) else valor
    if isinstance(valor, Decimal):
        return f"{valor:.2f}"
    return valor.isoformat() if isinstance(valor, date) else str(valor)


def exportable_csv(filas: Sequence[FilaExportable]) -> bytes:
    """UTF-8 con BOM (Excel), separador coma, montos con punto y dos decimales, fechas ISO."""
    _verificar_tope(filas)
    salida = io.StringIO()
    escritor = csv.writer(salida, lineterminator="\r\n")
    escritor.writerow(CABECERA_EXPORTABLE)
    for f in filas:
        escritor.writerow([_texto_csv(v) for v in _valores(f)])
    return salida.getvalue().encode("utf-8-sig")
