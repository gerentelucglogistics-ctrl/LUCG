"""PDF del conteo de inventario (D-13) con fpdf2 e Inter, con el mismo estilo del acta de recepción.

Determinista: la fecha de creación es `cerrado_en` (no la hora actual), así que el mismo contenido da los
mismos bytes. Sin datos de la persona que recibe el envío: solo lo que trae `ContenidoConteo`. Imprime la
huella del contenido completa para cotejarla con el conteo congelado.
"""

from __future__ import annotations

from fpdf import FPDF
from fpdf.fonts import FontFace

from app.modules.envios.plazos import BOGOTA
from app.modules.inventario.contenido import GRUPOS, ContenidoConteo, GrupoConteo, RenglonConteo
from app.modules.recepcion.pdf import _FONDO_CABECERA, _NAVY, _TENUE, _TINTA, FAMILIA, FUENTES

TITULOS: dict[GrupoConteo, str] = {
    "PRESENTE": "Presentes",
    "NO_ENCONTRADO": "No encontrados",
    "FUERA_DE_INVENTARIO": "Encontrados fuera de inventario",
    "MOVIDO": "Se movieron durante el conteo",
    "NO_IDENTIFICADO": "No identificados",
    "FUERA_DEL_FILTRO": "Presentes fuera del filtro",
}
_COLUMNAS_BULTO = ("Cuenta", "Guía", "Bulto", "Estado", "Custodia", "Zona")
_ANCHOS_BULTO = (20, 18, 22, 18, 12, 14)  # fracciones del ancho útil
#: Qué cuenta el lógico (D-07, ADR-028 §6: el grupo «En inventario» de GRUPO_PANEL) y qué no (LO-07).
ALCANCE_LOGICO = "Recibidos, con diferencia, disponibles y retenidos con custodia de esta bodega"
FUERA_DEL_LOGICO = "Devueltos a bodega ni asignados"
_COLUMNAS_CODIGO = ("Código leído", "Veces")
_ANCHOS_CODIGO = (80, 20)


class _Conteo(FPDF):
    def footer(self) -> None:
        self.set_y(-12)
        self.set_font(FAMILIA, size=7)
        self.set_text_color(*_TENUE)
        self.cell(0, 6, f"LUCG LOGISTICS · Página {self.page_no()} de {{nb}}", align="C")


def _fila_bulto(r: RenglonConteo) -> tuple[str, ...]:
    return (
        r.cuenta or "",
        r.guia_lucg or "",
        r.codigo_mostrado or "",
        r.estado or "",
        r.custodia_tipo or "",
        r.zona or "",
    )


def _dato(pdf: FPDF, etiqueta: str, valor: str) -> None:
    pdf.set_font(FAMILIA, style="B", size=9)
    pdf.cell(38, 5.5, etiqueta)
    pdf.set_font(FAMILIA, size=9)
    pdf.multi_cell(0, 5.5, valor, new_x="LMARGIN", new_y="NEXT")


def _tabla(pdf: FPDF, anchos: tuple[int, ...], filas: list[tuple[str, ...]], cabecera: FontFace) -> None:
    with pdf.table(col_widths=anchos, headings_style=cabecera, line_height=5) as tabla:
        for fila in filas:
            r = tabla.row()
            for celda in fila:
                r.cell(celda)


def renderizar_conteo(contenido: ContenidoConteo, huella: str) -> bytes:
    """Bytes del PDF del conteo (`%PDF...`); `huella` es la del contenido canónico, no la del PDF."""
    c = contenido.conteo
    cabecera = FontFace(emphasis="BOLD", color=_NAVY, fill_color=_FONDO_CABECERA)
    titulo = f"Conteo de inventario n.º {c.numero}"

    pdf = _Conteo(format="A4")
    pdf.set_creation_date(c.cerrado_en)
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
    pdf.cell(0, 6, "Inventario físico contra lógico · LUCG LOGISTICS", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_text_color(*_TINTA)

    formato = "%d/%m/%Y %H:%M"
    _dato(pdf, "Bodega", c.bodega_nombre)
    _dato(pdf, "Filtro", " · ".join(v for v in (c.filtro_cuenta, c.filtro_zona) if v) or "Toda la bodega")
    _dato(pdf, "Lógico", ALCANCE_LOGICO)
    _dato(pdf, "No incluye", FUERA_DEL_LOGICO)
    abierto = c.abierto_en.astimezone(BOGOTA).strftime(formato)
    cerrado = c.cerrado_en.astimezone(BOGOTA).strftime(formato)
    _dato(pdf, "Abierto", f"{abierto} por {c.abierto_por_nombre or '—'}")
    _dato(pdf, "Cerrado", f"{cerrado} por {c.cerrado_por_nombre or '—'} (hora de Colombia)")
    pdf.ln(3)

    pdf.set_font(FAMILIA, size=9)
    totales = [(TITULOS[g], str(contenido.totales.get(g, 0))) for g in GRUPOS]
    _tabla(pdf, (70, 30), [("Grupo", "Cantidad"), *totales], cabecera)

    for grupo in GRUPOS:
        renglones = [r for r in contenido.renglones if r.grupo == grupo]
        if not renglones:
            continue
        pdf.ln(4)
        pdf.set_font(FAMILIA, style="B", size=11)
        pdf.set_text_color(*_NAVY)
        pdf.cell(0, 7, f"{TITULOS[grupo]} ({len(renglones)})", new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(*_TINTA)
        pdf.set_font(FAMILIA, size=8)
        if grupo == "NO_IDENTIFICADO":
            filas = [(r.codigo_leido or "", str(r.veces or 0)) for r in renglones]
            _tabla(pdf, _ANCHOS_CODIGO, [_COLUMNAS_CODIGO, *filas], cabecera)
        else:
            _tabla(pdf, _ANCHOS_BULTO, [_COLUMNAS_BULTO, *(_fila_bulto(r) for r in renglones)], cabecera)

    pdf.ln(5)
    pdf.set_font(FAMILIA, style="B", size=7)
    pdf.cell(0, 4, "Huella del contenido (sha256)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(FAMILIA, size=7)
    pdf.cell(0, 4, huella, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
