"""PDF de etiquetas LUCG 100×50 mm (D-09): tamaño, Code128 y QR leídos por zxing, texto, determinismo y CRC."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import pypdfium2 as pdfium
import pytest

from app.modules.etiquetas.codigo import codigo_etiqueta
from app.modules.etiquetas.errores import EtiquetaCrcNoDisponible
from app.modules.etiquetas.pdf import (
    CAMPOS_CRC,
    CAMPOS_CRC_POR_IDENTIFICAR,
    DatosEtiqueta,
    enmascarar_telefono,
    renderizar_etiquetas,
)
from tests.etiquetas.conftest import leer_etiquetas

CREADO = datetime(2026, 12, 11, 15, 30, tzinfo=UTC)
GUIA = "LUCG000000123"
MM_A_PT = 72 / 25.4

Fabrica = Callable[..., DatosEtiqueta]


def _tres(datos_etiqueta: Fabrica) -> list[DatosEtiqueta]:
    return [datos_etiqueta(codigo=codigo_etiqueta(GUIA, n), posicion=n, total=3) for n in (1, 2, 3)]


def _pdf(datos_etiqueta: Fabrica) -> bytes:
    return renderizar_etiquetas(_tres(datos_etiqueta), modalidad_legal="SUBCONTRATISTA", creado_en=CREADO)


def _textos(pdf: bytes) -> list[str]:
    doc = pdfium.PdfDocument(pdf)
    return [pagina.get_textpage().get_text_range() for pagina in doc]


def test_una_pagina_de_100x50_mm_por_bulto(datos_etiqueta: Fabrica) -> None:
    doc = pdfium.PdfDocument(_pdf(datos_etiqueta))
    assert len(doc) == 3
    for pagina in doc:
        ancho, alto = pagina.get_size()
        assert ancho == pytest.approx(100 * MM_A_PT, abs=0.01)
        assert alto == pytest.approx(50 * MM_A_PT, abs=0.01)


@pytest.mark.parametrize("dpi", [203, 300])
def test_zxing_lee_code128_y_qr_de_cada_bulto(datos_etiqueta: Fabrica, dpi: int) -> None:
    paginas = leer_etiquetas(_pdf(datos_etiqueta), dpi)
    assert len(paginas) == 3
    for n, leidos in enumerate(paginas, start=1):
        codigo = codigo_etiqueta(GUIA, n)
        assert leidos >= {("Code128", codigo), ("QRCode", codigo)}


def test_texto_de_la_etiqueta(datos_etiqueta: Fabrica) -> None:
    texto = _textos(_pdf(datos_etiqueta))[1]
    assert "bulto 2/3" in texto.lower()
    for esperado in (
        GUIA,
        "LUCG000000123-02",
        "Tienda Ejemplo",
        "Ana Pérez",
        "•••• 4567",
        "Calle 10 # 20-30",
        "Apartadó",
        "LUCG LOGISTICS S.A.S.",
        "900123456-7",
    ):
        assert esperado in texto


def test_nunca_imprime_el_telefono_completo(datos_etiqueta: Fabrica) -> None:
    for texto in _textos(_pdf(datos_etiqueta)):
        assert "3001234567" not in texto
        assert "300123" not in texto


def test_operador_sin_nit(datos_etiqueta: Fabrica) -> None:
    pdf = renderizar_etiquetas(
        [datos_etiqueta(operador_nit=None)], modalidad_legal="SUBCONTRATISTA", creado_en=CREADO
    )
    texto = _textos(pdf)[0]
    assert "LUCG LOGISTICS S.A.S." in texto
    assert "NIT" not in texto


def test_textos_largos_no_desbordan_la_etiqueta(datos_etiqueta: Fabrica) -> None:
    largo = "Dirección muy larga " * 20
    pdf = renderizar_etiquetas(
        [datos_etiqueta(direccion=largo, destinatario=largo, cuenta=largo)],
        modalidad_legal="SUBCONTRATISTA",
        creado_en=CREADO,
    )
    doc = pdfium.PdfDocument(pdf)
    assert len(doc) == 1
    assert leer_etiquetas(pdf)[0] >= {("Code128", "LUCG000000123-01"), ("QRCode", "LUCG000000123-01")}
    assert largo not in _textos(pdf)[0]


def test_mismas_entradas_mismos_bytes(datos_etiqueta: Fabrica) -> None:
    assert _pdf(datos_etiqueta) == _pdf(datos_etiqueta)


def test_servicio_propio_bloqueado(datos_etiqueta: Fabrica) -> None:
    with pytest.raises(EtiquetaCrcNoDisponible) as e:
        renderizar_etiquetas(_tres(datos_etiqueta), modalidad_legal="SERVICIO_PROPIO", creado_en=CREADO)
    assert e.value.codigo == "ETIQUETA_CRC_NO_DISPONIBLE"
    assert e.value.status == 409


def test_campos_crc_documentan_lo_que_falta() -> None:
    assert len(CAMPOS_CRC) == 9
    assert len(set(CAMPOS_CRC)) == 9
    assert len(CAMPOS_CRC) + CAMPOS_CRC_POR_IDENTIFICAR == 15


def test_subcontratista_genera_pdf(datos_etiqueta: Fabrica) -> None:
    assert _pdf(datos_etiqueta).startswith(b"%PDF")


def test_lista_vacia_es_error() -> None:
    with pytest.raises(ValueError):
        renderizar_etiquetas([], modalidad_legal="SUBCONTRATISTA", creado_en=CREADO)


@pytest.mark.parametrize(
    ("telefono", "mostrado"),
    [("3001234567", "•••• 4567"), ("+57 300 123 4567", "•••• 4567"), ("123", "••••")],
)
def test_enmascarar_telefono(telefono: str, mostrado: str) -> None:
    assert enmascarar_telefono(telefono) == mostrado
