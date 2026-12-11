"""PDF de etiquetas LUCG (D-09): una página de 100 x 50 mm por bulto con Code128 y QR del mismo código.

Capa pura (sin base ni sesión). Los códigos se dibujan como vectores con `pdf.rect`: el ancho del módulo
del Code128 es exacto (X = 0,375 mm, 3 puntos de una térmica de 203 dpi; 0,25 mm no se lee, Pitfall 7).
Determinista: la fecha de creación es `creado_en`, así el mismo contenido da los mismos bytes. El teléfono
llega completo y se enmascara aquí, así ninguna ruta puede imprimirlo entero (T-2.4-09). La variante de
servicio propio (guía CRC, HP-05) está bloqueada hasta cerrar sus campos con abogado (ADR-027 §10).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import segno
from barcode import Code128
from fpdf import FPDF, ViewerPreferences

from app.modules.etiquetas.errores import EtiquetaCrcNoDisponible
from app.modules.recepcion.pdf import FAMILIA, FUENTES

ANCHO_MM, ALTO_MM = 100.0, 50.0
MARGEN_MM = 3.0
X_MM = 0.375
SILENCIO = 10  # módulos de zona de silencio a cada lado del Code128
ALTO_BARRAS_MM = 12.0
LADO_QR_MM = 24.0
_Y_BARRAS_MM = 31.0
_ALTO_RENGLON_MM = 3.0
_NEGRO = (0, 0, 0)  # la térmica imprime solo negro: sin grises ni colores

CAMPOS_CRC: tuple[str, ...] = (
    "remitente",
    "destinatario",
    "contenido",
    "fecha_hora_admision",
    "peso",
    "valor_declarado",
    "identificador",
    "codigo_barras",
    "canales_pqr",
)
# HP-05 nombra 9 de los 15 campos («entre otros»); los 6 restantes se cierran con abogado en la fila HP-05 de
# docs/legal/riesgos.md antes de activar SERVICIO_PROPIO (ADR-027 §10); peso máximo = parámetro del
# contrato, HP-04.
CAMPOS_CRC_POR_IDENTIFICAR = 6


@dataclass(frozen=True)
class DatosEtiqueta:
    """Lo que se imprime de un bulto; `telefono` llega completo y el renderizador lo enmascara."""

    codigo: str
    posicion: int
    total: int
    guia_lucg: str
    cuenta: str
    destinatario: str
    telefono: str
    direccion: str
    municipio: str
    operador_razon_social: str
    operador_nit: str | None


def enmascarar_telefono(telefono: str) -> str:
    """«•••• 4567»: solo los últimos 4 dígitos; con menos de 4 dígitos, solo «••••»."""
    digitos = re.sub(r"\D", "", telefono)
    return f"•••• {digitos[-4:]}" if len(digitos) >= 4 else "••••"


def _dibujar_code128(pdf: FPDF, texto: str, y: float) -> None:
    """Code128 centrado en la página, con zona de silencio, en módulos de X_MM."""
    modulos: str = Code128(texto).build()[0]  # «1»/«0» con checksum, STOP y barra final
    x = (ANCHO_MM - (len(modulos) + 2 * SILENCIO) * X_MM) / 2 + SILENCIO * X_MM
    for barra in re.finditer("1+", modulos):
        pdf.rect(x + barra.start() * X_MM, y, len(barra.group()) * X_MM, ALTO_BARRAS_MM, style="F")


def _dibujar_qr(pdf: FPDF, texto: str, x: float, y: float) -> None:
    filas = list(segno.make_qr(texto).matrix_iter(border=4))
    m = LADO_QR_MM / len(filas)
    for r, fila in enumerate(filas):
        for c, oscuro in enumerate(fila):
            if oscuro:
                pdf.rect(x + c * m, y + r * m, m, m, style="F")


def _recortar(pdf: FPDF, texto: str, ancho: float) -> str:
    """`texto` en una línea que cabe en `ancho` mm con la fuente actual; si no cabe, termina en «…»."""
    texto = " ".join(texto.split())
    if pdf.get_string_width(texto) <= ancho:
        return texto
    while texto and pdf.get_string_width(texto + "…") > ancho:
        texto = texto[:-1]
    return texto.rstrip() + "…"


def _renglon(pdf: FPDF, texto: str, ancho: float, *, negrita: bool = False, tamano: float = 7) -> None:
    pdf.set_font(FAMILIA, style="B" if negrita else "", size=tamano)
    pdf.cell(ancho, _ALTO_RENGLON_MM, _recortar(pdf, texto, ancho), new_x="LMARGIN", new_y="NEXT")


def _pagina(pdf: FPDF, e: DatosEtiqueta) -> None:
    pdf.add_page()
    x_qr = ANCHO_MM - MARGEN_MM - LADO_QR_MM
    ancho_texto = x_qr - MARGEN_MM - 1
    pdf.set_xy(MARGEN_MM, MARGEN_MM)

    pdf.set_font(FAMILIA, style="B", size=12)
    pdf.cell(ancho_texto, 5, f"Bulto {e.posicion}/{e.total}", new_x="LMARGIN", new_y="NEXT")
    _renglon(pdf, f"Guía {e.guia_lucg}", ancho_texto, negrita=True, tamano=8)
    _renglon(pdf, e.cuenta, ancho_texto)
    _renglon(pdf, f"{e.destinatario} · {enmascarar_telefono(e.telefono)}", ancho_texto, negrita=True)
    _renglon(pdf, e.direccion, ancho_texto)
    _renglon(pdf, e.municipio, ancho_texto)
    nit = f" (NIT {e.operador_nit})" if e.operador_nit else ""
    _renglon(pdf, f"Operador: {e.operador_razon_social}{nit}", ancho_texto)

    _dibujar_qr(pdf, e.codigo, x_qr, MARGEN_MM)
    _dibujar_code128(pdf, e.codigo, _Y_BARRAS_MM)
    pdf.set_xy(0, _Y_BARRAS_MM + ALTO_BARRAS_MM + 0.5)
    pdf.set_font(FAMILIA, style="B", size=10)
    pdf.cell(ANCHO_MM, 4.5, e.codigo, align="C")


def renderizar_etiquetas(
    etiquetas: Sequence[DatosEtiqueta], *, modalidad_legal: str, creado_en: datetime
) -> bytes:
    """Bytes del PDF (`%PDF...`), una página por bulto en el orden dado.

    SERVICIO_PROPIO lanza `EtiquetaCrcNoDisponible` (409); una lista vacía es ValueError (el servicio nunca
    la pide).
    """
    if modalidad_legal == "SERVICIO_PROPIO":
        raise EtiquetaCrcNoDisponible
    if not etiquetas:
        raise ValueError("No hay etiquetas que imprimir")

    pdf = FPDF(unit="mm", format=(ANCHO_MM, ALTO_MM))
    pdf.set_auto_page_break(False)
    pdf.set_margins(MARGEN_MM, MARGEN_MM, MARGEN_MM)
    pdf.set_creation_date(creado_en)
    pdf.set_creator("LUCG Plataforma")
    pdf.set_title("Etiquetas LUCG")
    pdf.viewer_preferences = ViewerPreferences(print_scaling="None")  # «tamaño real» (Pitfall 10)
    pdf.add_font(FAMILIA, style="", fname=FUENTES / "Inter-Regular.ttf")
    pdf.add_font(FAMILIA, style="B", fname=FUENTES / "Inter-Bold.ttf")
    pdf.set_fill_color(*_NEGRO)
    pdf.set_text_color(*_NEGRO)
    for e in etiquetas:
        _pagina(pdf, e)
    return bytes(pdf.output())
