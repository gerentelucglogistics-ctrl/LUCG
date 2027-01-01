"""Capa pura de tarifas: fórmula del precio y elección del destino (D-01 a D-03, D-11, D-20, D-22).

Montos ficticios.
"""

import uuid
from decimal import Decimal

import pytest

from app.modules.tarifas.calculo import Destino, Valores, calcular, elegir_destino, general_de

TURBO = "05837"
APARTADO = "05045"
ZONA = uuid.UUID(int=0x2001)
OTRA_ZONA = uuid.UUID(int=0x2002)

VALORES = Valores(base=8000, kilos_incluidos=5, kilo_adicional=500, bulto_adicional=2000, devolucion=3000)
SIN_KILO = Valores(base=8000, kilos_incluidos=None, kilo_adicional=0, bulto_adicional=2000, devolucion=None)
# Con kilos incluidos pero en 0 el kilo adicional: el peso tampoco cuenta.
KILO_EN_CERO = Valores(base=8000, kilos_incluidos=5, kilo_adicional=0, bulto_adicional=0, devolucion=None)


def _destino(n: int, municipio: str | None = None, zona: uuid.UUID | None = None) -> Destino:
    return Destino(uuid.UUID(int=n), municipio, zona, VALORES)


TODOS = _destino(1)
MUNICIPIO = _destino(2, TURBO)
POR_ZONA = _destino(3, TURBO, ZONA)


@pytest.mark.parametrize(
    ("peso", "bultos", "kilos", "adicionales", "total"),
    [
        ("7.2", 2, 3, 1, 11500),
        ("5", 1, 0, 0, 8000),
        ("5.001", 1, 1, 0, 8500),
        ("7.0", 1, 2, 0, 9000),
        ("7.000", 1, 2, 0, 9000),
        ("0.5", 3, 0, 2, 12000),
        # Sin bultos registrados no se resta nada.
        ("5", 0, 0, 0, 8000),
    ],
)
def test_total_con_kilo_y_bulto_adicional(
    peso: str, bultos: int, kilos: int, adicionales: int, total: int
) -> None:
    d = calcular(VALORES, Decimal(peso), bultos)

    assert (d.kilos_adicionales, d.bultos_adicionales, d.total) == (kilos, adicionales, total)
    assert not d.sin_peso
    assert d.valores is VALORES
    assert type(d.total) is int


@pytest.mark.parametrize(
    ("valores", "sin_peso"),
    [(VALORES, True), (SIN_KILO, False), (KILO_EN_CERO, False)],
)
def test_sin_peso_cobra_el_base_y_marca_solo_si_hay_kilo_adicional(valores: Valores, sin_peso: bool) -> None:
    d = calcular(valores, None, 1)

    assert (d.total, d.kilos_adicionales, d.sin_peso) == (8000, 0, sin_peso)


@pytest.mark.parametrize("valores", [SIN_KILO, KILO_EN_CERO])
@pytest.mark.parametrize("peso", [None, "0.001", "5", "5.001", "999.999"])
def test_sin_kilo_adicional_el_peso_no_cambia_el_total(valores: Valores, peso: str | None) -> None:
    d = calcular(valores, None if peso is None else Decimal(peso), 1)

    assert (d.total, d.kilos_adicionales, d.sin_peso) == (8000, 0, False)


@pytest.mark.parametrize("devolucion", [None, 3000])
def test_la_devolucion_viaja_en_los_valores_y_no_suma(devolucion: int | None) -> None:
    valores = Valores(8000, 5, 500, 2000, devolucion)

    d = calcular(valores, Decimal("7.2"), 2)

    assert d.total == 11500
    assert d.valores.devolucion == devolucion


@pytest.mark.parametrize(
    ("destinos", "municipio", "zona", "esperado"),
    [
        ([TODOS, MUNICIPIO, POR_ZONA], TURBO, ZONA, POR_ZONA),
        ([POR_ZONA, MUNICIPIO, TODOS], TURBO, ZONA, POR_ZONA),
        ([TODOS, MUNICIPIO, POR_ZONA], TURBO, OTRA_ZONA, MUNICIPIO),
        ([TODOS, MUNICIPIO, POR_ZONA], TURBO, None, MUNICIPIO),
        ([TODOS, POR_ZONA], TURBO, OTRA_ZONA, TODOS),
        ([TODOS, MUNICIPIO, POR_ZONA], APARTADO, None, TODOS),
        ([TODOS], TURBO, ZONA, TODOS),
        # D-22: sin municipio.
        ([TODOS], None, None, TODOS),
        ([TODOS, MUNICIPIO], None, None, None),
        ([TODOS, POR_ZONA], None, None, None),
        ([TODOS, POR_ZONA], None, ZONA, None),
    ],
)
def test_elegir_destino(
    destinos: list[Destino], municipio: str | None, zona: uuid.UUID | None, esperado: Destino | None
) -> None:
    assert elegir_destino(destinos, municipio, zona) == esperado


@pytest.mark.parametrize("destinos", [[TODOS], [POR_ZONA, MUNICIPIO, TODOS]])
def test_general_de_devuelve_el_precio_de_todos_los_destinos(destinos: list[Destino]) -> None:
    assert general_de(destinos) == TODOS
