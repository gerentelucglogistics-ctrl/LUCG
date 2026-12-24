"""PDF del acta de recepción (D-11, D-13) con fpdf2: Python puro, Inter TTF embebida (Unicode completo).

Determinista: la fecha de creación es `cerrada_en` (no la hora actual), así que el mismo contenido da
los mismos bytes al reprocesar. Sin fotos (se marca «Sí» por renglón) ni datos de la persona que recibe
el envío. Imprime la huella del contenido completa para cotejarla con el acta congelada.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from fpdf import FPDF
from fpdf.fonts import FontFace

from app.modules.envios.plazos import BOGOTA
from app.modules.recepcion.contenido import ContenidoActa, Renglon

FUENTES = Path(__file__).parent / "fuentes"
FAMILIA = "inter"

# Colores de packages/ui/src/tokens.css (navy-900, ink, muted, navy-50).
_NAVY = (0x01, 0x1C, 0x52)
_TINTA = (0x0B, 0x17, 0x33)
_TENUE = (0x55, 0x60, 0x7A)
_FONDO_CABECERA = (0xF3, 0xF6, 0xFB)
CABECERA_TABLA = FontFace(emphasis="BOLD", color=_NAVY, fill_color=_FONDO_CABECERA)

_TIPOS_ACTA = {"PRINCIPAL": "principal", "COMPLEMENTARIA": "complementaria"}
_TIPOS_RENGLON = {"RECIBIDO": "Recibido", "FALTANTE": "Faltante", "SOBRANTE": "Sobrante", "DANADO": "Dañado"}
_COLUMNAS = ("Tipo", "Referencia", "Bulto", "Causa / origen", "Observación", "Foto")
_ANCHOS = (14, 22, 22, 18, 36, 8)  # fracciones del ancho útil

AVISO_ACEPTACION = (
    "Esta acta se entiende aceptada si no se objeta dentro de las 24 horas siguientes a su notificación. "
    "Para objetarla, responda el correo con el que la recibió e indique los renglones y el motivo."
)


class _Acta(FPDF):
    def footer(self) -> None:
        self.set_y(-12)
        self.set_font(FAMILIA, size=7)
        self.set_text_color(*_TENUE)
        self.cell(0, 6, f"LUCG LOGISTICS · Página {self.page_no()} de {{nb}}", align="C")


def _causa_origen(r: Renglon) -> str:
    return " / ".join(v for v in (r.causa, r.origen) if v)


def _observacion(r: Renglon) -> str:
    """La observación; el sobrante convertido en envío (D-02) antepone su guía LUCG, sin columnas nuevas."""
    guia = f"Guía {r.guia_lucg}" if r.guia_lucg else None
    return " · ".join(v for v in (guia, r.observacion) if v)


def _fila(r: Renglon) -> tuple[str, ...]:
    return (
        _TIPOS_RENGLON[r.tipo],
        r.referencia or "",
        r.codigo_bulto or "",
        _causa_origen(r),
        _observacion(r),
        "Sí" if r.foto else "",
    )


def dato(pdf: FPDF, etiqueta: str, valor: str) -> None:
    pdf.set_font(FAMILIA, style="B", size=9)
    pdf.cell(38, 5.5, etiqueta)
    pdf.set_font(FAMILIA, size=9)
    pdf.multi_cell(0, 5.5, valor, new_x="LMARGIN", new_y="NEXT")


def nuevo_documento(titulo: str, subtitulo: str, fecha: datetime) -> FPDF:
    """A4 con la primera página, las fuentes, el pie y el encabezado de un acta. `fecha` es la de creación del
    archivo (la del cierre): con ella el mismo contenido da los mismos bytes."""
    pdf = _Acta(format="A4")
    pdf.set_creation_date(fecha)
    pdf.set_creator("LUCG Plataforma")
    pdf.set_title(titulo)
    pdf.add_font(FAMILIA, style="", fname=FUENTES / "Inter-Regular.ttf")
    pdf.add_font(FAMILIA, style="B", fname=FUENTES / "Inter-Bold.ttf")
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    pdf.set_font(FAMILIA, style="B", size=16)
    pdf.set_text_color(*_NAVY)
    pdf.cell(0, 9, titulo, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(FAMILIA, size=10)
    pdf.set_text_color(*_TENUE)
    pdf.cell(0, 6, subtitulo, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_text_color(*_TINTA)
    return pdf


def imprimir_huella(pdf: FPDF, huella: str) -> None:
    pdf.set_font(FAMILIA, style="B", size=7)
    pdf.cell(0, 4, "Huella del contenido (sha256)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(FAMILIA, size=7)
    pdf.cell(0, 4, huella, new_x="LMARGIN", new_y="NEXT")


def renderizar_acta(contenido: Mapping[str, Any], huella: str) -> bytes:
    """Bytes del PDF del acta (`%PDF...`); `huella` es la del contenido canónico, no la del PDF."""
    c = ContenidoActa.model_validate(contenido)
    cerrada_local = c.acta.cerrada_en.astimezone(BOGOTA)

    pdf = nuevo_documento(
        f"Acta de recepción n.º {c.acta.numero}",
        f"Acta {_TIPOS_ACTA[c.acta.tipo]} · LUCG LOGISTICS",
        c.acta.cerrada_en,
    )

    dato(pdf, "Cuenta", c.cuenta.nombre)
    dato(pdf, "Relación de llegada", c.relacion.nombre_archivo)
    dato(pdf, "Fecha anunciada", c.relacion.fecha_anunciada.strftime("%d/%m/%Y"))
    dato(pdf, "Cerrada", cerrada_local.strftime("%d/%m/%Y %H:%M") + " (hora de Colombia)")
    pdf.ln(3)

    t = c.totales
    pdf.set_font(FAMILIA, size=9)
    with pdf.table(headings_style=CABECERA_TABLA, text_align="CENTER", line_height=6) as tabla:
        for fila in (
            ("Esperados", "Recibidos", "Faltantes", "Sobrantes", "Dañados"),
            tuple(str(n) for n in (t.esperados, t.recibidos, t.faltantes, t.sobrantes, t.danados)),
        ):
            r = tabla.row()
            for celda in fila:
                r.cell(celda)
    pdf.ln(4)

    pdf.set_font(FAMILIA, size=8)
    with pdf.table(col_widths=_ANCHOS, headings_style=CABECERA_TABLA, line_height=5) as tabla:
        for fila in (_COLUMNAS, *(_fila(r) for r in c.renglones)):
            r = tabla.row()
            for celda in fila:
                r.cell(celda)
    pdf.ln(5)

    pdf.set_font(FAMILIA, size=9)
    pdf.multi_cell(0, 5, AVISO_ACEPTACION, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    imprimir_huella(pdf, huella)
    return bytes(pdf.output())
