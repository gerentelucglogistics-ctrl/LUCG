"""Formato común de los libros de reportes (fase 4.2, UI-SPEC superficie 2). Pruebas sin base."""

from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from app.modules.envios.errores import ExportacionDemasiadoGrande
from app.modules.envios.exportacion import MAX_FILAS_XLSX
from app.modules.reportes.libro import PESOS, Celda, Columna, agregar_hoja, hoja_datos, texto_limpio

COLUMNAS = (Columna("Guía LUCG", 16), Columna("Hecho (hora de Bogotá)", 22))


def _releer(libro: Workbook) -> Workbook:
    salida = BytesIO()
    libro.save(salida)
    return load_workbook(BytesIO(salida.getvalue()))


def _detalle(filas: Sequence[Sequence[Celda]], columnas: Sequence[Columna] = COLUMNAS) -> Workbook:
    libro = Workbook(write_only=True)
    agregar_hoja(libro, "Detalle", columnas, filas, "Sin filas.")
    return _releer(libro)


def test_encabezado_fila_fija_filtro_y_anchos() -> None:
    hoja = _detalle([["LUCG-1", None]])["Detalle"]

    assert [c.value for c in hoja[1]] == ["Guía LUCG", "Hecho (hora de Bogotá)"]
    assert all(c.font.bold for c in hoja[1])
    assert not hoja["A2"].font.bold
    assert hoja.freeze_panes == "A2"
    assert hoja.auto_filter.ref == "A1:B1"
    assert [hoja.column_dimensions[c].width for c in "AB"] == [16, 22]


def test_horas_en_bogota_fechas_vacios_y_ceros() -> None:
    columnas = [Columna(t, 12) for t in ("Hora", "Día", "Nada", "Cero")]

    hoja = _detalle([[datetime(2040, 3, 13, 2, 30, tzinfo=UTC), date(2040, 3, 12), None, 0]], columnas)[
        "Detalle"
    ]

    assert (hoja["A2"].value, hoja["A2"].number_format) == (datetime(2040, 3, 12, 21, 30), "yyyy-mm-dd hh:mm")
    assert hoja["A2"].is_date
    assert (hoja["B2"].value, hoja["B2"].number_format) == (datetime(2040, 3, 12), "yyyy-mm-dd")
    assert hoja["B2"].is_date
    assert hoja["C2"].value is None
    assert hoja["D2"].value == 0 and hoja["D2"].data_type == "n"


def test_el_formato_de_la_columna_manda_sobre_el_del_tipo() -> None:
    columnas = [Columna("Día", 12, "yyyy-mm-dd")]

    hoja = _detalle([[datetime(2040, 3, 13, 2, 30, tzinfo=UTC)]], columnas)["Detalle"]

    assert hoja["A2"].number_format == "yyyy-mm-dd"


def test_un_decimal_queda_numero_con_el_formato_que_pida_su_valor() -> None:
    columnas = [Columna("Fracción", 12, lambda v: "0%" if v == 1 else "0.0%"), Columna("Nada", 12, "0%")]

    hoja = _detalle([[Decimal("0.952"), None], [Decimal("1"), None]], columnas)["Detalle"]

    assert (hoja["A2"].value, hoja["A2"].data_type, hoja["A2"].number_format) == (0.952, "n", "0.0%")
    assert (hoja["A3"].value, hoja["A3"].number_format) == (1, "0%")
    assert hoja["B2"].value is None


@pytest.mark.parametrize(
    "texto",
    ["=1+1", "+57 300", "-2+3", "@SUM(A1)", "\t=1+1", "\n=1+1", "\r=1+1", "\x00=1+1"],
)
def test_ningun_texto_se_vuelve_formula(texto: str) -> None:
    libro = Workbook(write_only=True)
    agregar_hoja(libro, "Detalle", [Columna(texto, 12)], [[texto]], "Sin filas.")
    hoja_datos(libro, "Datos", [(texto, texto)])

    leido = _releer(libro)

    for celda in (
        leido["Detalle"]["A1"],
        leido["Detalle"]["A2"],
        leido["Datos"]["A1"],
        leido["Datos"]["B1"],
    ):
        assert celda.data_type == "s", (texto, celda)
        assert str(celda.value).lstrip("\t\r\n")[0] in "=+-@", (texto, celda)


def test_los_caracteres_que_tumbarian_el_libro_se_quitan() -> None:
    sucio = "RE\x00F\x0b-\x1f\ud8001\ufffe\uffff"
    assert texto_limpio(sucio) == "REF-1"
    assert texto_limpio("a\tb\nc Ñ") == "a\tb\nc Ñ"

    libro = Workbook(write_only=True)
    agregar_hoja(libro, "Detalle", [Columna("Referencia", 12)], [[sucio]], "Sin filas.")
    hoja_datos(libro, "Datos", [("Cuenta", sucio)])
    leido = _releer(libro)

    assert leido["Detalle"]["A2"].value == "REF-1"
    assert leido["Datos"]["B1"].value == "REF-1"


def test_una_hoja_sin_filas_lleva_el_encabezado_y_el_texto() -> None:
    hoja = _detalle([])["Detalle"]

    assert list(hoja.iter_rows(values_only=True)) == [
        ("Guía LUCG", "Hecho (hora de Bogotá)"),
        ("Sin filas.", None),
    ]


def test_mas_filas_que_el_tope_se_rechaza() -> None:
    libro = Workbook(write_only=True)

    with pytest.raises(ExportacionDemasiadoGrande):
        agregar_hoja(libro, "Detalle", [Columna("N", 8)], ([n] for n in range(MAX_FILAS_XLSX + 1)), "")


def test_un_par_puede_llevar_el_formato_de_su_valor() -> None:
    libro = Workbook(write_only=True)
    hoja_datos(libro, "Datos", [("Total", 1234000, PESOS), ("Sin valor", None, PESOS), ("Envíos", 3)])

    hoja = _releer(libro)["Datos"]

    assert (hoja["B1"].value, hoja["B1"].data_type, hoja["B1"].number_format) == (1234000, "n", PESOS)
    assert hoja["B2"].value is None
    assert (hoja["B3"].value, hoja["B3"].number_format) == (3, "General")


def test_la_hoja_de_datos_son_pares_sin_encabezado() -> None:
    libro = Workbook(write_only=True)
    hoja_datos(libro, "Datos", [("Cuenta", "Una"), ("Total", 0), ("Nota final.", None)])

    hoja = _releer(libro)["Datos"]

    assert list(hoja.iter_rows(values_only=True)) == [("Cuenta", "Una"), ("Total", 0), ("Nota final.", None)]
    assert all(hoja.column_dimensions[c].width > 20 for c in "AB")
