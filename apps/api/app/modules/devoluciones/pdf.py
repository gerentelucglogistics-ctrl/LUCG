"""PDF del acta de devolución (fase 4.1, D-10; ADR-035 §5), con la forma del acta de recepción.

Determinista y solo desde el contenido congelado: la fecha de creación es `cerrada_en`. No promete ninguna
aceptación: el acta se prueba con la firma, así que termina con el espacio para firmar.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fpdf import FPDF

from app.modules.devoluciones.contenido import ContenidoActaDevolucion
from app.modules.envios.plazos import BOGOTA
from app.modules.recepcion.pdf import CABECERA_TABLA, FAMILIA, dato, imprimir_huella, nuevo_documento

_COLUMNAS = ("Guía", "Referencia", "Bulto", "Motivo")
_ANCHOS = (20, 24, 24, 32)  # fracciones del ancho útil
_FIRMAS = ("Recibido por (nombre)", "Firma", "Fecha", "Observaciones")
_ALTO_FIRMA = 11
#: Totales, huella y firmas van en la misma página: si no caben, pasan juntos a la siguiente.
_ALTO_CIERRE = 12 + 4 + 8 + 3 + _ALTO_FIRMA * len(_FIRMAS)


def _firmas(pdf: FPDF) -> None:
    pdf.set_font(FAMILIA, size=9)
    for etiqueta in _FIRMAS:
        pdf.cell(45, _ALTO_FIRMA, etiqueta)
        y = pdf.get_y() + _ALTO_FIRMA - 2
        pdf.line(pdf.get_x(), y, pdf.w - pdf.r_margin, y)
        pdf.ln(_ALTO_FIRMA)


def renderizar_acta_devolucion(contenido: Mapping[str, Any], huella: str) -> bytes:
    """Bytes del PDF del acta (`%PDF...`); `huella` es la del contenido canónico, no la del PDF."""
    c = ContenidoActaDevolucion.model_validate(contenido)
    pdf = nuevo_documento(f"Acta de devolución n.º {c.numero}", "LUCG LOGISTICS", c.cerrada_en)

    dato(pdf, "Cuenta", c.cuenta.nombre)
    dato(pdf, "Lote", str(c.numero))
    dato(pdf, "Cerrado", c.cerrada_en.astimezone(BOGOTA).strftime("%d/%m/%Y %H:%M") + " (hora de Colombia)")
    pdf.ln(3)

    pdf.set_font(FAMILIA, size=8)
    with pdf.table(col_widths=_ANCHOS, headings_style=CABECERA_TABLA, line_height=5) as tabla:
        tabla.row(_COLUMNAS)
        for r in c.renglones:
            tabla.row((r.guia, r.referencia or "", r.bulto, f"{r.motivo} · CRC: {r.motivo_crc}"))
    pdf.ln(4)

    if pdf.will_page_break(_ALTO_CIERRE):
        pdf.add_page()
    pdf.set_font(FAMILIA, size=9)
    with pdf.table(headings_style=CABECERA_TABLA, text_align="CENTER", line_height=6) as tabla:
        tabla.row(("Envíos", "Bultos"))
        tabla.row((str(c.totales.envios), str(c.totales.bultos)))
    pdf.ln(4)
    imprimir_huella(pdf, huella)
    pdf.ln(3)
    _firmas(pdf)
    return bytes(pdf.output())
