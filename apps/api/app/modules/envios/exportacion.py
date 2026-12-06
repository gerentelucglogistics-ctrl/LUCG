"""Exportación .xlsx de vencimientos con multa estimada, para discutir con IMILE (D-06, D-15 de 1.3).

- Horas en America/Bogota y sin zona: Excel no admite zona y openpyxl falla al guardar un datetime con
  tzinfo (Pitfall 3). Las cabeceras dicen «(hora de Bogotá)».
- Sin datos personales: solo guías, tipo, horas, retraso, multa, origen de novedad y código de municipio.
- Sin fórmulas desde los datos: un texto que empieza con `= + - @` se guarda como texto (T-01.3-22).
- Montos como `Decimal`; sin valor en el contrato la celda dice «por confirmar: gerencia» (D-06).
"""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook

from app.modules.envios.esquemas_seguimiento import AvisoDatosOut, MultaOut, VencimientoOut
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.vencimientos import LEYENDA_POR_CONFIRMAR

MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Tope de filas (T-01.3-24): más que esto se pide filtrar por fechas o tipo (422).
MAX_FILAS_XLSX = 50_000

CABECERA = (
    "Guía IMILE",
    "Guía LUCG",
    "Tipo (VENCIDO/TARDE)",
    "Llegada (hora de Bogotá)",
    "Fecha límite (hora de Bogotá)",
    "Entregado en (hora de Bogotá)",
    "Retraso (horas)",
    "Días de retraso",
    "Multa",
    "Origen de novedad",
    "Municipio",
)
_PREFIJOS_FORMULA = ("=", "+", "-", "@")

Celda = str | int | float | Decimal | datetime | None


def _hora(valor: datetime | None) -> datetime | None:
    return None if valor is None else valor.astimezone(BOGOTA).replace(tzinfo=None)


def _monto(estado: str, monto: Decimal | None) -> Decimal | str:
    return monto if estado == "CALCULADA" and monto is not None else LEYENDA_POR_CONFIRMAR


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
    ]


def vencimientos_xlsx(filas: Sequence[VencimientoOut], multa: MultaOut, aviso: AvisoDatosOut) -> bytes:
    """Libro con una hoja «vencimientos»: aviso (fila 1), multa total (fila 2), cabecera (fila 3) y datos."""
    libro = Workbook()
    hoja = libro.active
    assert hoja is not None
    hoja.title = "vencimientos"
    hoja.append(
        [
            "Calculado en (hora de Bogotá)",
            _hora(aviso.calculado_en),
            "Última entrega importada (hora de Bogotá)",
            _hora(aviso.ultima_entrega_importada),
            "Última importación de entregas (hora de Bogotá)",
            _hora(aviso.ultima_importacion_entregas),
        ]
    )
    hoja.append(
        ["Multa estimada", multa.estado, "Tipo", multa.tipo, "Total", _monto(multa.estado, multa.total)]
    )
    hoja.append(list(CABECERA))
    for v in filas:
        hoja.append(_fila(v))
    for fila in hoja.iter_rows():
        for celda in fila:
            if isinstance(celda.value, str) and celda.value.startswith(_PREFIJOS_FORMULA):
                celda.data_type = "s"
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
