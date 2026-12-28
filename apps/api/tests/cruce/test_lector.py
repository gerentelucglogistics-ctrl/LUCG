"""Lector propio de los dos archivos de IMILE (fase 4.4, ADR-038 §1)."""

from datetime import date, datetime, timedelta
from io import BytesIO
from typing import Any

import pytest
from openpyxl import Workbook

from app.modules.cruce import lector
from app.modules.cruce.tipos import FilaIlegible, TipoArchivoCruce
from app.modules.envios.plazos import BOGOTA
from tests.cruce import libros

#: 2026-10-05 14:30:15 en serial de Excel.
_HORA = datetime(2026, 10, 5, 14, 30, 15)
_SERIAL = (_HORA - datetime(1899, 12, 30)) / timedelta(days=1)


@pytest.mark.parametrize("celda", [_HORA, "2026-10-05 14:30:15", " 2026-10-05 14:30:15 ", _SERIAL], ids=repr)
@pytest.mark.parametrize("libro", [libros.llegada, libros.entregas], ids=["llegada", "entregas"])
def test_la_hora_como_fecha_texto_o_serial_es_el_mismo_instante_de_bogota(libro: Any, celda: Any) -> None:
    (hecho,) = lector.leer(libro([("A1", celda)])).hechos

    assert hecho.hora == _HORA.replace(tzinfo=BOGOTA)
    assert hecho.dia == date(2026, 10, 5)


@pytest.mark.parametrize(
    ("celda", "guia"),
    [
        ("  abc123 ", "ABC123"),
        (6012345678901, "6012345678901"),
        (6012345678901.0, "6012345678901"),
        ("X" * 200, "X" * 200),  # más larga que la que admite el importador: se cuenta igual
    ],
)
def test_la_guia_se_normaliza_como_la_de_la_plataforma(celda: Any, guia: str) -> None:
    (hecho,) = lector.leer(libros.entregas([(celda, _HORA)])).hechos

    assert hecho.guia == guia


def test_una_celda_mas_larga_que_una_guia_es_ilegible() -> None:
    leido = lector.leer(libros.entregas([("X" * 201, _HORA)]))

    assert leido.hechos == ()
    assert [(i.fila, i.guia, i.motivo) for i in leido.ilegibles] == [(2, None, "GUIA_ILEGIBLE")]


def test_la_medianoche_separa_los_dias() -> None:
    leido = lector.leer(libros.entregas([("A", "2026-10-05 23:59:59"), ("B", "2026-10-06 00:00:00")]))

    assert [(h.guia, h.dia) for h in leido.hechos] == [("A", date(2026, 10, 5)), ("B", date(2026, 10, 6))]
    assert (leido.tipo, leido.primer_dia, leido.ultimo_dia) == (
        TipoArchivoCruce.ENTREGAS,
        date(2026, 10, 5),
        date(2026, 10, 6),
    )


def test_llegada_toma_la_hora_mas_temprana_y_no_cuenta_otros_escaneos_como_ilegibles() -> None:
    leido = lector.leer(
        libros.llegada(
            [
                ("A", "2026-10-06 09:00:00"),
                ("A", "2026-10-05 09:00:00", " LLEGAR "),
                ("A", "2026-10-04 09:00:00", "Salir"),
                ("B", "no es una hora", "Salir"),
                (None, None, None),
                ("", "  ", ""),
            ]
        )
    )

    assert leido.tipo is TipoArchivoCruce.LLEGADA
    assert leido.filas == 4  # las otras dos son vacías
    assert [(h.tipo, h.guia, h.dia) for h in leido.hechos] == [
        (TipoArchivoCruce.LLEGADA, "A", date(2026, 10, 5))
    ]
    assert leido.ilegibles == ()
    assert (leido.primer_dia, leido.ultimo_dia) == (date(2026, 10, 5), date(2026, 10, 6))


def test_el_rango_llega_hasta_la_ultima_fila_aunque_repita_una_guia() -> None:
    leido = lector.leer(libros.entregas([("A", "2026-10-05 09:00:00"), ("A", "2026-10-09 09:00:00")]))

    assert [h.dia for h in leido.hechos] == [date(2026, 10, 5)]
    assert leido.ultimo_dia == date(2026, 10, 9)


def test_lee_todas_las_hojas_con_la_cabecera_del_archivo() -> None:
    leido = lector.leer(libros.entregas([("A", _HORA)], [("B", _HORA), ("C", "?")]))

    assert [h.guia for h in leido.hechos] == ["A", "B"]
    assert leido.filas == 3


def test_un_libro_sin_ninguna_hora_legible_deja_todas_sus_filas_como_ilegibles() -> None:
    leido = lector.leer(
        libros.entregas([("A", "ayer"), ("B", None), (None, _HORA), (1.5, "x"), ("C", True), ("D", 0.5)])
    )

    assert leido.hechos == ()
    assert (leido.filas, leido.primer_dia, leido.ultimo_dia) == (6, None, None)
    assert leido.ilegibles == (
        FilaIlegible(2, "A", "HORA_ILEGIBLE"),
        FilaIlegible(3, "B", "HORA_ILEGIBLE"),
        FilaIlegible(4, None, "GUIA_ILEGIBLE"),
        FilaIlegible(5, None, "GUIA_ILEGIBLE"),
        FilaIlegible(6, "C", "HORA_ILEGIBLE"),
        FilaIlegible(7, "D", "HORA_ILEGIBLE"),  # un serial de 1899 no es una hora de IMILE
    )


def test_una_hora_futura_es_ilegible_y_no_estira_el_rango() -> None:
    leido = lector.leer(libros.entregas([("A", _HORA), ("B", "2099-01-01 10:00:00")]))

    assert [i.guia for i in leido.ilegibles] == ["B"]
    assert leido.ultimo_dia == date(2026, 10, 5)


def test_la_dimension_mal_escrita_no_recorta_filas() -> None:
    datos = libros.entregas([(f"G{i}", "2026-10-05 10:00:00") for i in range(18_001)])

    leido = lector.leer(libros.con_dimension_falsa(datos, "A1:AF101"))

    assert leido.filas == len(leido.hechos) == 18_001


def test_mas_filas_que_el_tope(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lector, "MAX_FILAS", 2)
    lector.leer(libros.entregas([("A", _HORA), ("B", _HORA)]))

    with pytest.raises(lector.DemasiadasFilas):
        lector.leer(libros.entregas([("A", _HORA), ("B", _HORA)], [("C", _HORA)]))


def test_un_salto_enorme_de_filas_vacias_tiene_tope(monkeypatch: pytest.MonkeyPatch) -> None:
    libro = Workbook()
    hoja = libro.active
    assert hoja is not None
    hoja.append(("Waybill No.", "Delivered time"))
    hoja.cell(row=500, column=1, value="A")
    hoja.cell(row=500, column=2, value=_HORA)
    datos = BytesIO()
    libro.save(datos)
    assert lector.leer(datos.getvalue()).filas == 1

    monkeypatch.setattr(lector, "MAX_RECORRIDAS", 100)
    with pytest.raises(lector.DemasiadasFilas):
        lector.leer(datos.getvalue())


@pytest.mark.parametrize(
    "datos",
    [
        b"esto no es un libro",
        b"PK\x03\x04roto",
        libros._libro(("Otra", "Cabecera"), [[("a", "b")]]),
        libros._libro(("Waybill Number", "Scan Type"), [[("a", "Llegar")]]),  # sin la columna de hora
    ],
    ids=["texto", "zip-roto", "cabecera-ajena", "sin-hora"],
)
def test_un_libro_roto_o_sin_cabecera_conocida(datos: bytes) -> None:
    with pytest.raises(lector.LibroIlegible):
        lector.leer(datos)
