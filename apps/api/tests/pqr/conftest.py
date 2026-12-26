"""Fixtures de PQR (fase 4.3, ADR-037): sesión `lucg_api` que se revierte, actores y cuenta directa de
`tests/inventario/conftest.py`; `cuenta_imile` (la de un aliado) viene del conftest raíz. `registrar` llama al
servicio como el coordinador, con el «hoy» fijo `HOY` para no depender del reloj."""

import uuid
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.pqr import servicio
from app.modules.pqr.esquemas import PqrIn, PqrOut
from tests.envios.conftest import Actores
from tests.fabricas_bodega import crear_envio_bultos
from tests.inventario.conftest import (  # noqa: F401 (fixtures de pytest)
    actores,
    coordinador,
    cuenta_directo,
    sesion_lucg,
)

#: Quien presenta la PQR en las pruebas: no puede aparecer fuera de `app.pqr`.
NOMBRE = "Zoraida Quintanamarca"
TELEFONO = "3009998877"
DESCRIPCION = "Descripción irrepetible de Quintanamarca"
#: Jueves 17 dic 2026: diez días después de la recepción por defecto.
HOY = date(2026, 12, 17)

Registrar = Callable[..., PqrOut]


def cuerpo_pqr(actores_: Actores, **campos: Any) -> dict[str, Any]:
    """Cuerpo válido de una petición sin envío ni cuenta, recibida el 7 dic 2026; `campos` lo pisa."""
    responsable: uuid.UUID = actores_["coordinador"]
    return {
        "clase": "PETICION",
        "descripcion": DESCRIPCION,
        "nombre": NOMBRE,
        "relacion": "DESTINATARIO",
        "telefono": TELEFONO,
        "recibida_en": "2026-12-07",
        "canal": "TELEFONO",
        "responsable_id": str(responsable),
        **campos,
    }


@pytest.fixture
def registrar(sesion_lucg: Session, actores: Actores, coordinador: Principal) -> Registrar:  # noqa: F811
    """Registra una PQR; `campos` pisa el cuerpo por defecto."""

    def _registrar(clave: str | None = None, hoy: date = HOY, **campos: Any) -> PqrOut:
        datos = PqrIn.model_validate(cuerpo_pqr(actores, **campos))
        return servicio.registrar(sesion_lucg, coordinador, datos, clave or str(uuid.uuid4()), hoy=hoy)

    return _registrar


@pytest.fixture
def pqr_sin_cuenta(registrar: Registrar) -> PqrOut:
    return registrar(clase="CONSULTA_DATOS", relacion="OTRA")


@pytest.fixture
def pqr_con_cuenta(registrar: Registrar, cuenta_directo: uuid.UUID) -> PqrOut:  # noqa: F811
    return registrar(cuenta_id=str(cuenta_directo), relacion="CUENTA")


@pytest.fixture
def pqr_de_aliado(
    registrar: Registrar,
    sesion_lucg: Session,  # noqa: F811
    actores: Actores,  # noqa: F811
    cuenta_imile: uuid.UUID,
) -> PqrOut:
    """Reclamo por daño sobre un envío de dos bultos de un aliado."""
    envio = crear_envio_bultos(sesion_lucg, cuenta_imile, n=2, actores=actores)
    return registrar(
        clase="RECLAMO", motivo_reclamo="DANO", valor_declarado="120000", envio_id=str(envio.envio_id)
    )
