"""calcular_fecha_limite: reglas del contrato, día de Bogotá, resultado en UTC (regla 7; D-12)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.modules.envios.plazos import BOGOTA, calcular_fecha_limite

REGLAS_2_DIAS = {"plazo_dias": 2, "plazo_corte": "fin_de_dia", "plazo_habiles": False}


def test_martes_10_vence_jueves_23_59_bogota() -> None:
    llegada = datetime(2026, 12, 1, 10, 0, tzinfo=BOGOTA)  # martes
    r = calcular_fecha_limite(llegada, REGLAS_2_DIAS)
    assert r == datetime(2026, 12, 3, 23, 59, tzinfo=BOGOTA)
    assert r == datetime(2026, 12, 4, 4, 59, tzinfo=UTC)
    assert r is not None and r.utcoffset() == timedelta(0)


def test_cuenta_desde_la_fecha_de_bogota_no_la_utc() -> None:
    llegada = datetime(2026, 12, 2, 4, 30, tzinfo=UTC)  # martes 23:30 en Bogotá, miércoles en UTC
    assert calcular_fecha_limite(llegada, REGLAS_2_DIAS) == datetime(2026, 12, 4, 4, 59, tzinfo=UTC)


def test_corte_por_horas_suma_plazo_por_24h() -> None:
    llegada = datetime(2026, 12, 1, 10, 0, tzinfo=BOGOTA)
    r = calcular_fecha_limite(llegada, {"plazo_dias": 2, "plazo_corte": "horas"})
    assert r == llegada + timedelta(hours=48)
    assert r is not None and r.utcoffset() == timedelta(0)


def test_corte_por_defecto_es_fin_de_dia() -> None:
    llegada = datetime(2026, 12, 1, 10, 0, tzinfo=BOGOTA)
    assert calcular_fecha_limite(llegada, {"plazo_dias": 2}) == datetime(2026, 12, 3, 23, 59, tzinfo=BOGOTA)


def test_dias_habiles_saltan_fin_de_semana() -> None:
    llegada = datetime(2026, 12, 4, 15, 0, tzinfo=BOGOTA)  # viernes
    reglas = {"plazo_dias": 2, "plazo_corte": "fin_de_dia", "plazo_habiles": True}
    # El martes 8 es festivo: vence el miércoles.
    assert calcular_fecha_limite(llegada, reglas) == datetime(2026, 12, 9, 23, 59, tzinfo=BOGOTA)


def test_dias_habiles_desde_sabado() -> None:
    llegada = datetime(2026, 12, 5, 9, 0, tzinfo=BOGOTA)  # sábado
    reglas = {"plazo_dias": 1, "plazo_habiles": True}
    assert calcular_fecha_limite(llegada, reglas) == datetime(2026, 12, 7, 23, 59, tzinfo=BOGOTA)  # lunes


@pytest.mark.parametrize("reglas", [{}, {"plazo_corte": "fin_de_dia"}, {"plazo_dias": None}])
def test_sin_plazo_devuelve_none(reglas: dict[str, object]) -> None:
    assert calcular_fecha_limite(datetime(2026, 12, 1, 10, 0, tzinfo=BOGOTA), reglas) is None


def test_llegada_sin_zona_es_error() -> None:
    with pytest.raises(ValueError, match="zona"):
        calcular_fecha_limite(datetime(2026, 12, 1, 10, 0), REGLAS_2_DIAS)


def test_corte_desconocido_es_error() -> None:
    with pytest.raises(ValueError, match="plazo_corte"):
        calcular_fecha_limite(datetime(2026, 12, 1, tzinfo=BOGOTA), {**REGLAS_2_DIAS, "plazo_corte": "x"})


def test_cero_dias_habiles_en_fin_de_semana_vence_el_lunes() -> None:
    llegada = datetime(2026, 12, 5, 9, 0, tzinfo=BOGOTA)  # sábado
    reglas = {"plazo_dias": 0, "plazo_habiles": True}
    assert calcular_fecha_limite(llegada, reglas) == datetime(2026, 12, 7, 23, 59, tzinfo=BOGOTA)


@pytest.mark.parametrize(
    "reglas",
    [
        {"plazo_dias": -1},
        {"plazo_dias": 1.5},
        {"plazo_dias": "2"},
        {"plazo_dias": True},
        {"plazo_dias": 2, "plazo_habiles": "false"},
        {"plazo_dias": 2, "plazo_corte": "horas", "plazo_habiles": True},
    ],
)
def test_reglas_mal_tipadas_son_error(reglas: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        calcular_fecha_limite(datetime(2026, 12, 1, 10, 0, tzinfo=BOGOTA), reglas)


def test_cero_dias_habiles_con_llegada_en_festivo_vence_el_habil_siguiente() -> None:
    llegada = datetime(2026, 12, 8, 9, 0, tzinfo=BOGOTA)  # festivo
    reglas = {"plazo_dias": 0, "plazo_habiles": True}
    assert calcular_fecha_limite(llegada, reglas) == datetime(2026, 12, 9, 23, 59, tzinfo=BOGOTA)


@pytest.mark.parametrize(
    ("llegada", "reglas"),
    [
        (datetime(9999, 12, 31, 12, 0, tzinfo=UTC), {"plazo_dias": 2}),
        (datetime(9999, 12, 31, 12, 0, tzinfo=UTC), {"plazo_dias": 2, "plazo_habiles": True}),
        (datetime(9999, 12, 31, 12, 0, tzinfo=UTC), {"plazo_dias": 0}),
        (datetime(1, 1, 1, 0, 0, tzinfo=UTC), {"plazo_dias": 2}),
        (datetime(9999, 12, 31, 12, 0, tzinfo=UTC), {"plazo_dias": 2, "plazo_corte": "horas"}),
    ],
)
def test_fechas_extremas_son_value_error(llegada: datetime, reglas: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        calcular_fecha_limite(llegada, reglas)
