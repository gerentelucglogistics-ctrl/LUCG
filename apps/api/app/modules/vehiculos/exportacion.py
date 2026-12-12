"""Relación de vehículos en .xlsx (fase 3.1, D-18, HP-03).

- Una hoja «vehiculos»: fila de generación (hora de Bogotá, sin zona: Pitfall 3), cabecera y un vehículo
  por fila.
- Sin fórmulas desde los datos: cada celda pasa por `celda_segura` (T-3.1-26); un nombre de conductor que
  empieza con `=` queda como texto.
- Fechas como `date` (sin zona). Los únicos datos personales son los nombres de los conductores autorizados y
  del propietario, que HP-03 pide.
"""

from collections.abc import Iterable, Sequence
from datetime import date, datetime
from io import BytesIO

from openpyxl import Workbook

from app.modules.envios.exportacion import celda_segura
from app.modules.envios.plazos import BOGOTA
from app.modules.vehiculos.esquemas import VehiculoOut

CABECERA = (
    "Placa",
    "Tipo",
    "Propietario",
    "SOAT vence",
    "Estado SOAT",
    "RTM vence",
    "Estado RTM",
    "Categoría requerida",
    "Conductores autorizados",
    "Estado",
)
SEPARADOR_CONDUCTORES = " · "

Celda = str | int | date | datetime | None


def _propietario(v: VehiculoOut) -> str:
    if v.propietario_tipo == "LUCG" or not v.propietario_nombre:
        return v.propietario_tipo
    return f"{v.propietario_tipo}: {v.propietario_nombre}"


def _fila(v: VehiculoOut) -> list[Celda]:
    return [
        v.placa,
        v.tipo,
        _propietario(v),
        v.soat_vence,
        v.soat_estado,
        v.rtm_vence,
        v.rtm_estado,
        v.categoria_licencia_requerida,
        SEPARADOR_CONDUCTORES.join(c.nombre for c in v.conductores),
        "ACTIVO" if v.activo else "INACTIVO",
    ]


def relacion_xlsx(filas: Iterable[VehiculoOut], generado: datetime) -> bytes:
    """Libro en modo `write_only` (una sola pasada): generación (fila 1), cabecera (fila 2) y vehículos."""
    libro = Workbook(write_only=True)
    hoja = libro.create_sheet("vehiculos")

    def agregar(valores: Sequence[Celda]) -> None:
        hoja.append([celda_segura(hoja, v) for v in valores])

    agregar(["Generado (hora de Bogotá)", generado.astimezone(BOGOTA).replace(tzinfo=None)])
    agregar(CABECERA)
    for v in filas:
        agregar(_fila(v))
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
