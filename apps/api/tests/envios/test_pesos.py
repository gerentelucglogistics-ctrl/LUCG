"""Lector único del peso (D-10 de 5.1; ADR-040): lo que se entiende y lo que se rechaza sin adivinar."""

from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest

from app.modules.envios.pesos import MAX_PESO_KG, PesoInvalido, leer_peso


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("4,5", "4.5"),
        ("4.5", "4.5"),
        (" 4,5 ", "4.5"),
        ("4,500", "4.5"),  # la coma siempre es decimal
        ("4.25", "4.25"),
        ("0.500", "0.5"),  # parte entera 0: no puede ser punto de miles
        ("0,001", "0.001"),
        ("7", "7"),
        ("1000", "1000"),
        ("1000,000", "1000"),
        (7, "7"),
        (4.5, "4.5"),
        (4.125, "4.125"),  # número nativo de Excel: no es ambiguo
        (6.300000000000001, "6.3"),  # ruido binario de una fórmula de Excel (4,1 + 2,2)
        (Decimal("4.5"), "4.5"),
        (Decimal("4.5000"), "4.5"),
    ],
)
def test_peso_valido(valor: Any, esperado: str) -> None:
    peso = leer_peso(valor)
    assert peso == Decimal(esperado)
    # Cabe en `envios.peso_kg`, numeric(10,3), también con ceros a la derecha.
    exponente = peso.as_tuple().exponent if peso is not None else None
    assert isinstance(exponente, int) and exponente >= -3


@pytest.mark.parametrize("valor", [None, "", "   "])
def test_sin_peso(valor: Any) -> None:
    assert leer_peso(valor) is None


@pytest.mark.parametrize(
    "valor",
    [
        "4.500",  # ¿4,5 kg o 4.500 kg? No se adivina
        "12.345",
        "1.000",
        "1.234,5",
        "1,234.5",
        "0",
        "0,000",
        "-1",
        "+1",
        "NaN",
        "Infinity",
        "1e2",
        "cuatro",
        "4,5 kg",
        "4,",
        "٤",  # cifra que no es ASCII
        "1000,001",
        "1001",
        "9" * 5000,
        "4,1234",
        "0.0001",
        0,
        -1,
        4500,
        True,
        4.1234,
        1000.001,
        1e300,
        float("nan"),
        float("inf"),
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("0.0001"),
        datetime(2026, 5, 4),  # Excel convierte «4.5» en una fecha
    ],
)
def test_peso_invalido(valor: Any) -> None:
    with pytest.raises(PesoInvalido) as e:
        leer_peso(valor)
    assert (e.value.status, e.value.codigo) == (422, "PESO_INVALIDO")


def test_maximo() -> None:
    assert Decimal(1000) == MAX_PESO_KG
