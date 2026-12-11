"""Ayudas de las pruebas de etiquetas: lector zxing (una sola implementación, la del script) y fábrica de datos."""

from __future__ import annotations

from typing import Any

import pytest
from leer_etiquetas import leer_etiquetas

from app.modules.etiquetas.pdf import DatosEtiqueta

__all__ = ["datos_etiqueta", "leer_etiquetas"]


def _datos(**cambios: Any) -> DatosEtiqueta:
    base: dict[str, Any] = {
        "codigo": "LUCG000000123-01",
        "posicion": 1,
        "total": 3,
        "guia_lucg": "LUCG000000123",
        "cuenta": "Tienda Ejemplo",
        "destinatario": "Ana Pérez",
        "telefono": "3001234567",
        "direccion": "Calle 10 # 20-30",
        "municipio": "Apartadó",
        "operador_razon_social": "LUCG LOGISTICS S.A.S.",
        "operador_nit": "900123456-7",
    }
    return DatosEtiqueta(**(base | cambios))


@pytest.fixture
def datos_etiqueta() -> Any:
    """Fábrica `datos_etiqueta(**cambios)` de un `DatosEtiqueta` válido."""
    return _datos
