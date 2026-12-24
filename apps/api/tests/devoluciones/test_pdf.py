"""PDF del acta de devolución (fase 4.1, D-10; ADR-035 §5; T-4.1-30). Capa pura: sin base ni red."""

import uuid
from typing import Any

import pypdfium2 as pdfium
import pytest

from app.modules.devoluciones.contenido import ContenidoActaDevolucion
from app.modules.devoluciones.pdf import renderizar_acta_devolucion
from app.modules.recepcion.contenido import huella

FIRMAS = ("Recibido por (nombre)", "Firma", "Fecha", "Observaciones")
ENCABEZADOS = "Guía Referencia Bulto Motivo"


def contenido_acta(n: int = 3, **renglon: Any) -> dict[str, Any]:
    """Contenido canónico con `n` bultos, uno por envío; `renglon` cambia campos de todos."""
    renglones = [
        {
            "guia": f"LUCG{i:06d}",
            "referencia": f"REF-{i:04d}",
            "bulto": f"BULTO-{i:04d}",
            "motivo": "Rechazado",
            "motivo_crc": "Rehusado",
        }
        | renglon
        for i in range(n)
    ]
    return ContenidoActaDevolucion.model_validate(
        {
            "numero": 7,
            "cuenta": {"id": str(uuid.UUID(int=1)), "nombre": "Cuenta Ñandú S.A.S."},
            "cerrada_en": "2026-12-24T20:30:00Z",
            "totales": {"envios": n, "bultos": n},
            "renglones": renglones,
        }
    ).model_dump(mode="json")


def paginas(datos: bytes) -> list[str]:
    """Texto de cada página, con los espacios y saltos de línea reducidos a uno."""
    documento = pdfium.PdfDocument(datos)
    try:
        return [" ".join(pagina.get_textpage().get_text_range().split()) for pagina in documento]
    finally:
        documento.close()


def _pdf(c: dict[str, Any]) -> list[str]:
    return paginas(renderizar_acta_devolucion(c, huella(c)))


def test_mismo_contenido_mismos_bytes() -> None:
    c = contenido_acta()
    primero = renderizar_acta_devolucion(c, huella(c))
    assert primero.startswith(b"%PDF")
    assert renderizar_acta_devolucion(c, huella(c)) == primero


def test_imprime_datos_totales_huella_y_espacio_para_firmar() -> None:
    c = contenido_acta()
    texto = " ".join(_pdf(c))
    esperado = (
        "Acta de devolución n.º 7",
        "Cuenta Ñandú S.A.S.",
        "24/12/2026 15:30",  # 20:30 UTC en America/Bogota
        ENCABEZADOS,
        "LUCG000002",
        "REF-0002",
        "BULTO-0002",
        "Rechazado · CRC: Rehusado",
        "Envíos Bultos 3 3",
        huella(c),
        *FIRMAS,
    )
    for buscado in esperado:
        assert buscado in texto, buscado


def test_no_promete_aceptacion() -> None:
    texto = " ".join(_pdf(contenido_acta())).lower()
    assert "24 horas" not in texto
    assert "aceptad" not in texto


def test_referencia_nula_queda_en_blanco() -> None:
    texto = " ".join(_pdf(contenido_acta(2, referencia=None)))
    assert "LUCG000001 BULTO-0001" in texto
    assert "None" not in texto


def test_200_renglones_de_varias_lineas_no_se_cortan_y_repiten_la_cabecera() -> None:
    largo = "Motivo que ocupa varias lineas de la columna " * 2
    c = contenido_acta(200)
    for i, r in enumerate(c["renglones"]):
        r["motivo"] = f"ini{i:04d} {largo}"
        r["motivo_crc"] = f"fin{i:04d}"
    hojas = _pdf(c)
    assert len(hojas) > 3
    for i in range(200):
        [hoja] = [h for h in hojas if f"ini{i:04d}" in h]
        assert f"fin{i:04d}" in hoja and f"LUCG{i:06d}" in hoja, i
    for hoja in hojas:
        if "BULTO-" in hoja:
            assert ENCABEZADOS in hoja


@pytest.mark.parametrize("n", range(24, 50))
def test_el_espacio_para_firmar_no_se_parte(n: int) -> None:
    c = contenido_acta(n)
    [hoja] = [h for h in _pdf(c) if FIRMAS[0] in h]
    for buscado in ("Envíos Bultos", huella(c), *FIRMAS):
        assert buscado in hoja, buscado


def test_con_el_tope_de_500_bultos_salen_todos() -> None:
    texto = " ".join(_pdf(contenido_acta(500)))
    assert all(f"BULTO-{i:04d}" in texto for i in range(500))
    assert "Envíos Bultos 500 500" in texto
