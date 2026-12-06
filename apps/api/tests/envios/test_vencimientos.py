"""Capa pura de vencimientos: rangos, antigüedad, vencimiento, retraso, días iniciados y multa (R24).

Las propiedades (hypothesis, justificada en el plan 03 de 1.1) cubren lo que una tabla de ejemplos no agota:
que los rangos particionan todos los enteros >= 0 (D-05) y que los días iniciados son el techo del retraso
sobre 24 h para cualquier duración (D-07). Solo corren sobre funciones puras, sin fixtures de base
(Pitfall 9).
"""

from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from app.modules.envios.plazos import BOGOTA
from app.modules.envios.vencimientos import (
    RANGOS,
    dias_antiguedad,
    dias_iniciados,
    es_vencido,
    rango_de,
    retraso,
)

LIMITE = datetime(2026, 11, 3, 23, 59, tzinfo=BOGOTA)


# --- rangos ---


@pytest.mark.parametrize(
    ("dias", "esperado"),
    [(0, "0"), (1, "1"), (2, "2"), (3, "3-5"), (4, "3-5"), (5, "3-5"), (6, "6+"), (400, "6+")],
)
def test_rango_por_dias(dias: int, esperado: str) -> None:
    assert rango_de(dias) == esperado


def test_rango_negativo_se_rechaza() -> None:
    with pytest.raises(ValueError, match="negativos"):
        rango_de(-1)


@given(st.integers(min_value=0, max_value=10_000))
@example(0)
@example(5)
@example(6)
def test_rango_particiona_y_coincide(dias: int) -> None:
    contienen = [e for e, lo, hi in RANGOS if dias >= lo and (hi is None or dias <= hi)]
    assert contienen == [rango_de(dias)]


# --- antigüedad ---


def test_antiguedad_en_dias_calendario() -> None:
    llegada = datetime(2026, 11, 1, 8, 0, tzinfo=BOGOTA)
    ahora = datetime(2026, 11, 5, 12, 0, tzinfo=BOGOTA)
    assert dias_antiguedad(llegada, ahora) == 4
    assert rango_de(dias_antiguedad(llegada, ahora)) == "3-5"


def test_antiguedad_usa_el_dia_de_bogota_no_el_utc() -> None:
    llegada = datetime(2026, 11, 2, 4, 30, tzinfo=UTC)  # 01-nov 23:30 en Bogotá
    ahora = datetime(2026, 11, 2, 0, 10, tzinfo=BOGOTA)  # 05:10 UTC del mismo día UTC
    assert dias_antiguedad(llegada, ahora) == 1


def test_antiguedad_misma_fecha_es_cero() -> None:
    llegada = datetime(2026, 11, 1, 0, 5, tzinfo=BOGOTA)
    assert dias_antiguedad(llegada, datetime(2026, 11, 1, 23, 55, tzinfo=BOGOTA)) == 0


def test_antiguedad_llegada_futura_es_negativa() -> None:
    llegada = datetime(2026, 11, 3, 8, 0, tzinfo=BOGOTA)
    assert dias_antiguedad(llegada, datetime(2026, 11, 1, 8, 0, tzinfo=BOGOTA)) == -2


@pytest.mark.parametrize("cual", ["llegada", "ahora"])
def test_antiguedad_naive_se_rechaza(cual: str) -> None:
    aware = datetime(2026, 11, 1, 8, 0, tzinfo=BOGOTA)
    naive = datetime(2026, 11, 1, 8, 0)
    args = (naive, aware) if cual == "llegada" else (aware, naive)
    with pytest.raises(ValueError, match="zona horaria"):
        dias_antiguedad(*args)


# --- vencido ---


def test_vencido_en_el_limite_exacto_no() -> None:
    assert es_vencido(LIMITE, LIMITE) is False


def test_vencido_un_segundo_despues() -> None:
    assert es_vencido(LIMITE, LIMITE + timedelta(seconds=1)) is True


def test_vencido_antes_del_limite_no() -> None:
    assert es_vencido(LIMITE, LIMITE - timedelta(hours=3)) is False


def test_vencido_sin_fecha_limite_no() -> None:
    assert es_vencido(None, datetime(2030, 1, 1, tzinfo=UTC)) is False


def test_vencido_compara_instantes_en_zonas_distintas() -> None:
    assert es_vencido(LIMITE, LIMITE.astimezone(UTC) + timedelta(seconds=1)) is True


# --- retraso ---


def test_retraso_es_referencia_menos_limite() -> None:
    assert retraso(LIMITE, LIMITE + timedelta(hours=5)) == timedelta(hours=5)


def test_retraso_no_depende_de_la_zona() -> None:
    ref = datetime(2026, 11, 4, 10, 0, tzinfo=BOGOTA)
    assert retraso(LIMITE, ref) == retraso(LIMITE.astimezone(UTC), ref.astimezone(UTC))


def test_retraso_borde_23_59_30_cuenta_un_dia() -> None:
    # Pitfall 1: el corte es 23:59:00, una entrega a las 23:59:30 llega 30 s tarde.
    r = retraso(LIMITE, LIMITE + timedelta(seconds=30))
    assert r == timedelta(seconds=30)
    assert dias_iniciados(r) == 1


# --- días iniciados ---


@pytest.mark.parametrize(
    ("r", "esperado"),
    [
        (timedelta(0), 0),
        (timedelta(seconds=-1), 0),
        (timedelta(days=-3), 0),
        (timedelta(microseconds=1), 1),
        (timedelta(minutes=1), 1),
        (timedelta(hours=24), 1),
        (timedelta(hours=24, seconds=1), 2),
        (timedelta(hours=24, microseconds=1), 2),
        (timedelta(hours=48), 2),
    ],
)
def test_dias_iniciados_bordes(r: timedelta, esperado: int) -> None:
    assert dias_iniciados(r) == esperado


@given(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=400)))
@example(timedelta(days=1))
@example(timedelta(days=1, seconds=1))
def test_dias_iniciados_es_el_techo(r: timedelta) -> None:
    d = dias_iniciados(r)
    assert d >= 1
    assert (d - 1) * 86_400 < r.total_seconds() <= d * 86_400
