"""Casos compartidos de normalización de lecturas Python/TS (D-12 de 3.2, regla 5; T-3.2-17).

`packages/domain/src/casos-lectura.json` es la única fuente de casos: aquí se comprueban contra
`normalizar_lectura` y en el teléfono contra su versión TS (plan 11): servidor y PWA resuelven igual.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from app.modules.etiquetas.codigo import MAX_LEIDO, normalizar_lectura

CASOS_LECTURA = Path(__file__).resolve().parents[4] / "packages" / "domain" / "src" / "casos-lectura.json"
CASOS: list[dict[str, Any]] = json.loads(CASOS_LECTURA.read_text(encoding="utf-8"))


def test_casos_suficientes_y_bien_formados() -> None:
    assert len(CASOS) >= 12
    for caso in CASOS:
        assert set(caso) == {"entrada", "salida", "nota"}
        assert all(isinstance(caso[k], str) for k in caso)
    assert any(len(c["entrada"]) > MAX_LEIDO for c in CASOS)  # la cadena larga está cubierta


@pytest.mark.parametrize("caso", CASOS, ids=[c["nota"] for c in CASOS])
def test_caso_compartido(caso: dict[str, Any]) -> None:
    assert normalizar_lectura(caso["entrada"]) == caso["salida"]


def test_ejemplos_del_plan() -> None:
    assert normalizar_lectura(" lucg000000123-01 ") == "LUCG000000123-01"
    assert normalizar_lectura("LUCG000000123'01") == "LUCG000000123-01"
    assert normalizar_lectura("CAJA-1 ") == "CAJA-1"
    larga = " " * MAX_LEIDO + "lucg000000123-01"
    assert normalizar_lectura(larga) == larga.strip()
