"""Fixtures del módulo recepcion (fase 2.3): cuentas sin conector y usuarios internos.

Todo vive en la transacción de `sesion_lucg` (rollback al terminar). `storage_falso` y `correo_memoria` vienen
del conftest raíz y se piden directamente en cada prueba. Las fixtures de la plantilla (`FIXTURES`,
`fixture_bytes`) son funciones normales para importar desde las pruebas.
"""

import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from tests.fabricas import crear_actor, crear_contrato, crear_cuenta

FIXTURES = Path(__file__).parents[1] / "fixtures" / "relaciones"
#: Reglas del contrato de las cuentas de relación: plazo en días con corte a fin de día y recaudo permitido.
REGLAS_RELACION: dict[str, Any] = {"plazo_dias": 2, "plazo_corte": "fin_de_dia", "recaudo_permitido": True}


def fixture_bytes(nombre: str) -> bytes:
    """Bytes de una fixture sintética de tests/fixtures/relaciones (p. ej. `valida.xlsx`)."""
    return (FIXTURES / nombre).read_bytes()


def crear_cuenta_relacion(s: Session, tipo: str = "DIRECTO") -> uuid.UUID:
    """Cuenta ACTIVA sin conector (DIRECTO u OCASIONAL) con contrato vigente `REGLAS_RELACION`.

    No confirma."""
    cuenta = crear_cuenta(s, f"Cuenta {tipo.lower()} {uuid.uuid4().hex[:8]}", tipo=tipo)
    crear_contrato(s, cuenta, REGLAS_RELACION)
    return cuenta


@pytest.fixture
def cuenta_directo(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta DIRECTO ACTIVA con contrato vigente (plazo en días, recaudo permitido)."""
    return crear_cuenta_relacion(sesion_lucg, "DIRECTO")


@pytest.fixture
def cuenta_ocasional(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta OCASIONAL ACTIVA con contrato vigente (plazo en días, recaudo permitido)."""
    return crear_cuenta_relacion(sesion_lucg, "OCASIONAL")


@pytest.fixture
def usuario_bodega(sesion_lucg: Session) -> uuid.UUID:
    return crear_actor(sesion_lucg, "bodega")


@pytest.fixture
def usuario_coordinador(sesion_lucg: Session) -> uuid.UUID:
    return crear_actor(sesion_lucg, "coordinador")


@pytest.fixture
def usuario_superadmin(sesion_lucg: Session) -> uuid.UUID:
    return crear_actor(sesion_lucg, "superadministrador")
