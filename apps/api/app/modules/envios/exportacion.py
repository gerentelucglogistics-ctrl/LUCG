"""Exportación .xlsx de vencimientos con multa estimada, para discutir con IMILE (D-06, D-15 de 1.3).

- Horas en America/Bogota y sin zona: Excel no admite zona y openpyxl falla al guardar un datetime con
  tzinfo (Pitfall 3). Las cabeceras dicen «(hora de Bogotá)».
- Sin datos personales: solo guías, tipo, horas, retraso, multa, origen de novedad, código de municipio y
  número del lote de devolución.
- Sin fórmulas desde los datos: un texto que empieza con `= + - @` se guarda como texto (T-01.3-22).
- Montos como `Decimal`; sin valor en el contrato la celda dice «por confirmar: gerencia» (D-06).
"""

from collections.abc import Iterable, Sequence
from datetime import datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell import Cell, WriteOnlyCell
from openpyxl.worksheet._write_only import WriteOnlyWorksheet

from app.modules.envios.esquemas_seguimiento import AvisoDatosOut, MultaOut, VencimientoOut
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.vencimientos import LEYENDA_POR_CONFIRMAR

MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Tope de filas (T-01.3-24): más que esto se pide filtrar por fechas o tipo (422).
MAX_FILAS_XLSX = 50_000

CABECERA = (
    "Guía IMILE",
    "Guía LUCG",
    "Tipo (VENCIDO/VENCIDO_EN_DEVOLUCION/TARDE)",
    "Llegada (hora de Bogotá)",
    "Fecha límite (hora de Bogotá)",
    "Entregado en (hora de Bogotá)",
    "Retraso (horas)",
    "Días de retraso",
    "Multa",
    "Origen de novedad",
    "Municipio",
    "Lote de devolución",
)
# Prefijos con los que una hoja de cálculo interpreta un texto como fórmula (T-01.3-22); TAB y CR según OWASP
# (IN-02 de la revisión de 3.1).
PREFIJOS_FORMULA = ("=", "+", "-", "@", "\t", "\r")

Celda = str | int | float | Decimal | datetime | None


def _hora(valor: datetime | None) -> datetime | None:
    return None if valor is None else valor.astimezone(BOGOTA).replace(tzinfo=None)


def _monto(estado: str, monto: Decimal | None) -> Decimal | str:
    return monto if estado == "CALCULADA" and monto is not None else LEYENDA_POR_CONFIRMAR


def celda_segura[T](hoja: WriteOnlyWorksheet, valor: T) -> T | Cell:
    """El valor tal cual, salvo un texto con prefijo de fórmula: celda forzada a texto (T-01.3-22)."""
    if not (isinstance(valor, str) and valor.startswith(PREFIJOS_FORMULA)):
        return valor
    celda = WriteOnlyCell(hoja, value=valor)
    celda.data_type = "s"
    return celda


def _fila(v: VencimientoOut) -> list[Celda]:
    return [
        v.guia,
        v.guia_lucg,
        v.tipo,
        _hora(v.llegada),
        _hora(v.fecha_limite),
        _hora(v.entregado_en),
        v.retraso_horas,
        v.dias_retraso,
        _monto(v.multa_estado, v.multa_monto),
        v.origen_novedad,
        v.municipio_codigo,
        v.lote_numero,
    ]


def vencimientos_xlsx(filas: Iterable[VencimientoOut], multa: MultaOut, aviso: AvisoDatosOut) -> bytes:
    """Libro con una hoja «vencimientos»: aviso (fila 1), multa total (fila 2), cabecera (fila 3) y datos.

    Modo `write_only` (en flujo, una sola pasada): un texto que parece fórmula va como celda de texto.
    """
    libro = Workbook(write_only=True)
    hoja = libro.create_sheet("vencimientos")

    def agregar(valores: Sequence[Celda]) -> None:
        hoja.append([celda_segura(hoja, v) for v in valores])

    agregar(
        [
            "Calculado en (hora de Bogotá)",
            _hora(aviso.calculado_en),
            "Última entrega importada (hora de Bogotá)",
            _hora(aviso.ultima_entrega_importada),
            "Última importación de entregas (hora de Bogotá)",
            _hora(aviso.ultima_importacion_entregas),
        ]
    )
    agregar(["Multa estimada", multa.estado, "Tipo", multa.tipo, "Total", _monto(multa.estado, multa.total)])
    agregar(CABECERA)
    for v in filas:
        agregar(_fila(v))
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
