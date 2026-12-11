"""Código de etiqueta LUCG derivado (D-06, D-07): generación, lectura y reserva del patrón. Sin base."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.modules.etiquetas.codigo import (
    ANCHO_POSICION,
    MAX_POSICION,
    codigo_etiqueta,
    codigo_mostrado,
    es_codigo_reservado,
    leer_etiqueta,
)
from app.modules.recepcion import plantilla

GUIA = "LUCG000000123"


def test_codigo_etiqueta_rellena_la_posicion_a_dos_digitos() -> None:
    assert codigo_etiqueta(GUIA, 2) == "LUCG000000123-02"
    assert codigo_etiqueta(GUIA, 99) == "LUCG000000123-99"


@pytest.mark.parametrize(("guia", "posicion"), [(GUIA, 0), (GUIA, 100), (GUIA, -1), ("LUCG00000123", 1),
                                                ("lucg000000123", 1), ("IMILE000000123", 1)])
def test_codigo_etiqueta_rechaza_entradas_fuera_de_rango(guia: str, posicion: int) -> None:
    with pytest.raises(ValueError):
        codigo_etiqueta(guia, posicion)


@given(numero=st.integers(min_value=0, max_value=10**9 - 1), posicion=st.integers(min_value=1, max_value=99))
def test_leer_invierte_codigo_etiqueta(numero: int, posicion: int) -> None:
    guia = f"LUCG{numero:09d}"
    assert leer_etiqueta(codigo_etiqueta(guia, posicion)) == (guia, posicion)


def test_leer_normaliza_mayusculas_y_espacios() -> None:
    assert leer_etiqueta(" lucg000000123-02 ") == (GUIA, 2)


def test_leer_cambia_apostrofo_del_lector_hid_por_guion() -> None:
    assert leer_etiqueta("LUCG000000123'02") == (GUIA, 2)
    assert leer_etiqueta(" lucg000000123'02\t") == (GUIA, 2)


@pytest.mark.parametrize(
    "valor",
    [
        "LUCG000000123-00",
        "LUCG000000123-100",
        "LUCG00000123-02",
        "LUCG0000001234-02",
        "LUCG000000123-02X",
        "LUCG000000123'0'2",
        "CAJA-0001",
        "CAJA'0001",
        "LUCG000000123",
        "",
        "LUCG000000123-02" + " " * 200,
        "X" * 201,
    ],
)
def test_leer_devuelve_none_si_no_calza(valor: str) -> None:
    assert leer_etiqueta(valor) is None


def test_es_codigo_reservado_usa_la_misma_definicion() -> None:
    for valor in ("LUCG000000123-02", " lucg000000123'02", "CAJA-0001", "LUCG000000123-00"):
        assert es_codigo_reservado(valor) is (leer_etiqueta(valor) is not None)
    assert es_codigo_reservado("LUCG000000123-02")
    assert not es_codigo_reservado("CAJA-0001")


def test_codigo_mostrado_de_captura_usa_la_etiqueta() -> None:
    assert codigo_mostrado("REF#2", de_captura=True, guia=GUIA, posicion=2) == "LUCG000000123-02"
    assert codigo_mostrado("REF#2", de_captura=False, guia=GUIA, posicion=2) == "REF#2"


def test_paridad_con_max_bultos_de_la_plantilla() -> None:
    assert 10**ANCHO_POSICION - 1 >= plantilla.MAX_BULTOS
    assert plantilla.MAX_BULTOS == MAX_POSICION
