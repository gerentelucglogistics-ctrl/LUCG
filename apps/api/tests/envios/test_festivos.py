"""Calendario de festivos de Colombia y días hábiles (D-17 de 4.3).

Las listas se comparan completas: dos festivos pueden caer el mismo día (2025), así que el número de fechas
de un año no es fijo.
"""

from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.modules.envios.festivos import es_habil, festivos, habiles_entre, sumar_habiles


def _fechas(anio: int, *meses_dias: str) -> set[date]:
    return {date.fromisoformat(f"{anio}-{md}") for md in meses_dias}


def test_festivos_2026_con_el_13_de_julio() -> None:
    assert festivos(2026) == _fechas(
        2026,
        "01-01", "01-12", "03-23", "04-02", "04-03", "05-01", "05-18", "06-08", "06-15", "06-29",
        "07-13", "07-20", "08-07", "08-17", "10-12", "11-02", "11-16", "12-08", "12-25",
    )  # fmt: skip


def test_festivos_2025_con_dos_el_30_de_junio_y_sin_chiquinquira() -> None:
    # San Pedro y Sagrado Corazón caen el mismo lunes: 18 festivos en 17 fechas. El 9 de julio rige desde 2026.
    assert festivos(2025) == _fechas(
        2025,
        "01-01", "01-06", "03-24", "04-17", "04-18", "05-01", "06-02", "06-23", "06-30",
        "07-20", "08-07", "08-18", "10-13", "11-03", "11-17", "12-08", "12-25",
    )  # fmt: skip


@pytest.mark.parametrize(
    ("dia", "habil"),
    [
        (date(2026, 12, 7), True),  # lunes
        (date(2026, 12, 5), False),  # sábado
        (date(2026, 12, 6), False),  # domingo
        (date(2026, 12, 8), False),  # festivo en martes
        (date(2026, 7, 13), False),
    ],
)
def test_es_habil(dia: date, habil: bool) -> None:
    assert es_habil(dia) is habil


def test_sumar_habiles_salta_fin_de_semana_y_festivo() -> None:
    assert sumar_habiles(date(2026, 12, 4), 2) == date(2026, 12, 9)


@pytest.mark.parametrize(
    ("desde", "esperado"),
    [(date(2026, 12, 8), date(2026, 12, 9)), (date(2026, 12, 7), date(2026, 12, 7))],
)
def test_sumar_cero_habiles_da_el_mismo_dia_o_el_habil_siguiente(desde: date, esperado: date) -> None:
    assert sumar_habiles(desde, 0) == esperado


def test_sumar_habiles_negativos_es_error() -> None:
    with pytest.raises(ValueError):
        sumar_habiles(date(2026, 12, 4), -1)


def test_habiles_entre_cuenta_despues_de_a_hasta_b() -> None:
    viernes, miercoles = date(2026, 12, 4), date(2026, 12, 9)
    assert habiles_entre(viernes, miercoles) == 2
    assert habiles_entre(miercoles, viernes) == -2
    assert habiles_entre(viernes, viernes) == 0
    assert habiles_entre(viernes, date(2026, 12, 8)) == 1  # el lunes 7


@given(st.dates(min_value=date(2020, 1, 1), max_value=date(2040, 12, 31)), st.integers(1, 40))
def test_habiles_entre_es_la_inversa_de_sumar_habiles(dia: date, n: int) -> None:
    assert habiles_entre(dia, sumar_habiles(dia, n)) == n


@pytest.mark.parametrize("desde", [date.max, date.max - timedelta(days=1)])
def test_sumar_habiles_en_el_borde_de_date_es_value_error(desde: date) -> None:
    with pytest.raises(ValueError):
        sumar_habiles(desde, 5)


def test_calendario_en_los_extremos_de_date() -> None:
    assert festivos(date.min.year) and festivos(date.max.year)
    assert sumar_habiles(date.min, 1) > date.min
    assert habiles_entre(date.max - timedelta(days=7), date.max) == 5
