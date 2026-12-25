"""El lote de devolución en .xlsx (fase 4.1, D-17): con él se registran las guías en IMILE.

Sale del acta congelada, así que no difiere del PDF y no lleva datos personales. La referencia de devolución
del aliado no es del acta (se puede cambiar después del cierre) y va en la hoja «Lote». Cada celda pasa por
`celda_segura` (T-4.1-29) y las horas van en Bogotá, sin zona.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook

from app.modules.devoluciones.contenido import ContenidoActaDevolucion
from app.modules.envios.exportacion import celda_segura
from app.modules.envios.plazos import BOGOTA

CABECERA = (
    "Lote",
    "Guía LUCG",
    "Referencia",
    "Bulto",
    "Motivo",
    "Motivo CRC",
    "Cerrado (hora de Bogotá)",
)

Celda = str | int | datetime | None


def _bogota(hora: datetime) -> datetime:
    return hora.astimezone(BOGOTA).replace(tzinfo=None)


def libro_lote(contenido: Mapping[str, Any], *, referencia_aliado: str | None, generado: datetime) -> bytes:
    """Hoja «Bultos» (una fila por bulto, en el orden del acta) y hoja «Lote» (sus datos)."""
    c = ContenidoActaDevolucion.model_validate(contenido)
    cerrado = _bogota(c.cerrada_en)
    libro = Workbook(write_only=True)
    bultos = libro.create_sheet("Bultos")
    lote = libro.create_sheet("Lote")

    def agregar(hoja: Any, valores: Sequence[Celda]) -> None:
        hoja.append([celda_segura(hoja, v) for v in valores])

    agregar(bultos, CABECERA)
    for r in c.renglones:
        agregar(bultos, [c.numero, r.guia, r.referencia, r.bulto, r.motivo, r.motivo_crc, cerrado])
    for fila in (
        ("Lote", c.numero),
        ("Cuenta", c.cuenta.nombre),
        ("Referencia de devolución", referencia_aliado),
        ("Cerrado (hora de Bogotá)", cerrado),
        ("Bultos", c.totales.bultos),
        ("Generado (hora de Bogotá)", _bogota(generado)),
    ):
        agregar(lote, fila)
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
