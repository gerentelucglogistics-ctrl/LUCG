"""Mes destino de los facturables y límites del mes (D-10, D-15 de 4.2, ADR-036). Pruebas sin base."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.modules.envios.plazos import BOGOTA
from app.modules.liquidacion.calculo import periodo_siguiente
from app.modules.reportes.meses import MES_VALIDO, mes_de, mes_del_hecho, mes_destino, ultimo_dia


@pytest.mark.parametrize(
    ("hecho", "confirmados", "destino"),
    [
        ("2040-11", set(), "2040-11"),
        ("2040-11", {"2040-11"}, "2040-12"),
        # Diciembre confirmado y noviembre vacío sin confirmar: no se vuelve atrás.
        ("2040-11", {"2040-12"}, "2041-01"),
        ("2040-02", {"2040-01", "2040-03"}, "2040-04"),
        ("2040-05", {"2040-01", "2040-03"}, "2040-05"),
    ],
)
def test_mes_destino(hecho: str, confirmados: set[str], destino: str) -> None:
    assert mes_destino(hecho, confirmados) == destino


@pytest.mark.parametrize(
    "hora",
    [datetime(2040, 11, 30, 23, 59, tzinfo=BOGOTA), datetime(2040, 12, 1, 4, 59, tzinfo=UTC)],
)
def test_el_mes_es_el_de_bogota(hora: datetime) -> None:
    assert mes_de(hora) == "2040-11"


def test_ultimo_dia_del_mes() -> None:
    assert (ultimo_dia("2040-02"), ultimo_dia("2099-12")) == (date(2040, 2, 29), date(2099, 12, 31))


@pytest.mark.parametrize("periodo", ["9999-12", "2026-13", "2019-01", "2026-00", "2026-1", "2026-11\n"])
def test_meses_no_validos(periodo: str) -> None:
    assert MES_VALIDO.fullmatch(periodo) is None


def test_el_ultimo_mes_valido_tiene_siguiente() -> None:
    assert MES_VALIDO.fullmatch("2099-12")
    assert periodo_siguiente("2099-12") == "2100-01"


@pytest.mark.parametrize(
    ("hecho", "mes"),
    [
        (datetime(2020, 1, 1, tzinfo=BOGOTA), "2020-01"),
        (datetime(2019, 12, 31, 23, 59, tzinfo=BOGOTA), None),
        (datetime(2040, 11, 30, 23, 59, tzinfo=BOGOTA), "2040-11"),  # posterior al registro, mismo mes
        (datetime(2040, 12, 1, tzinfo=BOGOTA), None),
    ],
)
def test_el_mes_de_un_hecho_que_no_es_creible_es_none(hecho: datetime, mes: str | None) -> None:
    assert mes_del_hecho(hecho, datetime(2040, 11, 15, tzinfo=BOGOTA)) == mes


@pytest.mark.parametrize(("minutos", "mes"), [(10, "2040-12"), (11, None)])
def test_un_telefono_algo_adelantado_a_fin_de_mes_es_creible(minutos: int, mes: str | None) -> None:
    """El servidor acepta la hora del teléfono con ese margen: la entrega no puede quedar sin cobrar."""
    registrado = datetime(2040, 11, 30, 23, 59, tzinfo=BOGOTA)
    assert mes_del_hecho(registrado + timedelta(minutes=minutos), registrado) == mes
