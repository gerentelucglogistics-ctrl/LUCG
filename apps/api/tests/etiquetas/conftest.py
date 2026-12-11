"""Ayudas de las pruebas de etiquetas: el lector zxing del script (una sola implementación), la fábrica y las
cuentas con contrato de subcontratista (operador responsable)."""

from __future__ import annotations

import json
import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from leer_etiquetas import leer_etiquetas
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.etiquetas.pdf import DatosEtiqueta
from tests.fabricas import crear_cuenta
from tests.recepcion.conftest import (  # noqa: F401 (fixtures reexportadas, sin copiar)
    REGLAS_RELACION,
    usuario_bodega,
    usuario_coordinador,
)

__all__ = ["crear_cuenta_etiquetas", "datos_etiqueta", "leer_etiquetas"]

OPERADOR = {"razon_social": "Operador Postal Prueba S.A.S.", "nit": "900000001-1"}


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


def crear_cuenta_etiquetas(
    s: Session, *, modalidad: str = "SUBCONTRATISTA", operador: dict[str, Any] | None = OPERADOR
) -> uuid.UUID:
    """Cuenta DIRECTO sin conector con contrato vigente (reglas de relación, modalidad y operador).

    No confirma."""
    cuenta = crear_cuenta(s, f"Tienda etiquetas {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    s.execute(text("select set_config('app.contratos_historia', 'on', true)"))
    s.execute(
        text(
            "insert into app.contratos"
            " (cuenta_id, vigente_desde, reglas, modalidad_legal, operador_responsable)"
            " values (:c, :d, cast(:r as jsonb), :m, cast(:o as jsonb))"
        ),
        {
            "c": cuenta,
            "d": date.today() - timedelta(days=30),
            "r": json.dumps(REGLAS_RELACION),
            "m": modalidad,
            "o": json.dumps(operador) if operador is not None else None,
        },
    )
    s.execute(text("select set_config('app.contratos_historia', 'off', true)"))
    return cuenta


@pytest.fixture
def cuenta_etiquetas(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta DIRECTO con contrato de subcontratista y operador responsable."""
    return crear_cuenta_etiquetas(sesion_lucg)
