"""Teléfono, WhatsApp y mapa de una parada calculados en la API (fase 3.2, D-10, regla 5; ADR-030 §5).

Funciones puras: sin base. Los teléfonos se guardan como solo dígitos (`recepcion/plantilla._telefono`), pero
la función limpia espacios, guiones y «+» por si acaso.
"""

import pytest

from app.modules.hojas_ruta.contacto import URL_MAPA, contacto, enlace_mapa


@pytest.mark.parametrize(
    ("telefono", "esperado"),
    [
        pytest.param("3001234567", ("+573001234567", "573001234567"), id="celular"),
        pytest.param("573001234567", ("+573001234567", "573001234567"), id="celular_con_indicativo"),
        pytest.param("300 123 4567", ("+573001234567", "573001234567"), id="celular_con_espacios"),
        pytest.param("300-123-4567", ("+573001234567", "573001234567"), id="celular_con_guiones"),
        pytest.param("+57 300 123 4567", ("+573001234567", "573001234567"), id="celular_con_mas"),
        pytest.param("6048281234", ("+576048281234", None), id="fijo"),
        pytest.param("576048281234", ("576048281234", None), id="fijo_con_indicativo_sin_whatsapp"),
        pytest.param("12345", ("12345", None), id="otro"),
        pytest.param("4001234567", ("4001234567", None), id="diez_digitos_que_no_son_celular"),
        pytest.param("5730012345", ("5730012345", None), id="indicativo_sin_diez_digitos"),
        pytest.param(None, (None, None), id="nulo"),
        pytest.param("", (None, None), id="vacio"),
        pytest.param(" - ", (None, None), id="sin_digitos"),
    ],
)
def test_contacto(telefono: str | None, esperado: tuple[str | None, str | None]) -> None:
    assert contacto(telefono) == esperado


@pytest.mark.parametrize(
    ("direccion", "municipio", "esperado"),
    [
        pytest.param(
            "Cra 100 # 20-30",
            "Apartadó",
            f"{URL_MAPA}Cra%20100%20%23%2020-30%2C%20Apartad%C3%B3%2C%20Antioquia",
            id="direccion_y_municipio",
        ),
        pytest.param("Calle 1", None, f"{URL_MAPA}Calle%201%2C%20Antioquia", id="sin_municipio"),
        pytest.param("  Calle 1  ", " Turbo ", f"{URL_MAPA}Calle%201%2C%20Turbo%2C%20Antioquia", id="limpia"),
        pytest.param(
            "Calle 1 & 2/3?x=1",
            "Necoclí",
            f"{URL_MAPA}Calle%201%20%26%202%2F3%3Fx%3D1%2C%20Necocl%C3%AD%2C%20Antioquia",
            id="caracteres_reservados",
        ),
        pytest.param(None, "Apartadó", None, id="sin_direccion"),
        pytest.param("", "Turbo", None, id="direccion_vacia"),
        pytest.param("   ", "Turbo", None, id="direccion_en_blanco"),
    ],
)
def test_enlace_mapa(direccion: str | None, municipio: str | None, esperado: str | None) -> None:
    assert enlace_mapa(direccion, municipio) == esperado


def test_url_mapa_es_busqueda_de_google_maps() -> None:
    assert URL_MAPA == "https://www.google.com/maps/search/?api=1&query="
