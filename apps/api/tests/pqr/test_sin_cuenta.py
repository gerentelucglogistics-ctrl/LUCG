"""PQR sin cuenta (excepción a la regla 1, ADR-037 §2): se registra, se lee y solo la ve LUCG."""

import uuid

import pytest
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.pqr import consulta
from app.modules.pqr.esquemas import PqrOut
from tests.fabricas import crear_actor
from tests.inventario.conftest import error_dominio


def test_se_guarda_sin_cuenta(pqr_sin_cuenta: PqrOut) -> None:
    p = pqr_sin_cuenta
    assert (p.cuenta_id, p.cuenta_nombre, p.responde_aliado, p.envio) == (None, None, False, None)
    assert [m.tipo for m in p.movimientos] == ["REGISTRO"]


def test_con_cuenta_directa(pqr_con_cuenta: PqrOut, cuenta_directo: uuid.UUID) -> None:
    assert (pqr_con_cuenta.cuenta_id, pqr_con_cuenta.responde_aliado) == (cuenta_directo, False)
    assert pqr_con_cuenta.cuenta_nombre is not None


@pytest.mark.parametrize("cuenta", ["sin", "con"])
def test_un_contexto_externo_no_la_ve(
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    request: pytest.FixtureRequest,
    cuenta: str,
) -> None:
    pqr: PqrOut = request.getfixturevalue(f"pqr_{cuenta}_cuenta")
    usuario = crear_actor(sesion_lucg, "administrador", cuenta_id=cuenta_directo)
    externo = Principal(
        user_id=str(usuario), org_tipo="cuenta", org_id=str(cuenta_directo), roles=["administrador"]
    )
    fijar_contexto(sesion_lucg, externo)
    with error_dominio("PQR_NO_ENCONTRADA", 404):
        consulta.detalle(sesion_lucg, externo, pqr.id)
