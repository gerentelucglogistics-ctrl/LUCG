"""Reenviar cualquier escritura de la PQR no la repite (regla 4)."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.pqr import movimientos, servicio
from app.modules.pqr.esquemas import (
    CorreccionIn,
    NotaIn,
    PqrIn,
    PqrOut,
    ReaperturaIn,
    ResponsableIn,
    RespuestaIn,
)
from tests.envios.conftest import Actores
from tests.inventario.conftest import error_dominio
from tests.pqr.conftest import HOY, Registrar, cuerpo_pqr

#: Escritura → (función, su entrada con `marca` distinta en cada cuerpo, si va sobre una PQR ya cerrada).
ESCRITURAS: dict[str, tuple[Callable[..., PqrOut], Callable[[PqrOut, Actores, str], Any], bool]] = {
    "nota": (movimientos.anotar, lambda p, a, marca: NotaIn(texto=marca), False),
    "responsable": (
        movimientos.cambiar_responsable,
        lambda p, a, marca: ResponsableIn(
            responsable_id=a["coordinador"], version=p.version + (marca == "otro")
        ),
        False,
    ),
    "correccion": (
        movimientos.corregir,
        lambda p, a, marca: CorreccionIn(
            version=p.version, motivo=f"Se digitó mal: {marca}", clase="QUEJA", fecha=p.inicio_plazo
        ),
        False,
    ),
    "respuesta": (
        movimientos.responder,
        lambda p, a, marca: RespuestaIn(version=p.version, texto=marca, fecha=HOY, canal="CORREO"),
        False,
    ),
    "reapertura": (
        movimientos.reabrir,
        lambda p, a, marca: ReaperturaIn(version=p.version, texto=marca, fecha=HOY),
        True,
    ),
}


def _movimientos(s: Session, pqr_id: uuid.UUID) -> int:
    total: int = s.execute(
        text("select count(*) from app.pqr_movimientos where pqr_id = :p"), {"p": pqr_id}
    ).scalar_one()
    return total


def test_reenviar_el_registro(sesion_lucg: Session, coordinador: Principal, actores: Actores) -> None:
    datos = PqrIn.model_validate(cuerpo_pqr(actores))
    clave = str(uuid.uuid4())
    primera, segunda = (servicio.registrar(sesion_lucg, coordinador, datos, clave, hoy=HOY) for _ in range(2))
    assert segunda == primera
    assert _movimientos(sesion_lucg, primera.id) == 1
    otro = datos.model_copy(update={"canal": "CORREO"})
    with error_dominio("IDEMPOTENCY_KEY_REUTILIZADA", 422):
        servicio.registrar(sesion_lucg, coordinador, otro, clave, hoy=HOY)


@pytest.mark.parametrize("escritura", ESCRITURAS)
def test_reenviar_una_escritura(
    registrar: Registrar,
    sesion_lucg: Session,
    coordinador: Principal,
    actores: Actores,
    escritura: str,
) -> None:
    escribir, entrada, cerrada = ESCRITURAS[escritura]
    p = registrar()
    if cerrada:
        respuesta = RespuestaIn(version=p.version, texto="Respuesta", fecha=HOY, canal="CORREO")
        p = movimientos.responder(sesion_lucg, coordinador, p.id, respuesta, str(uuid.uuid4()), hoy=HOY)
    datos, clave = entrada(p, actores, "uno"), str(uuid.uuid4())
    antes = _movimientos(sesion_lucg, p.id)

    primera = escribir(sesion_lucg, coordinador, p.id, datos, clave, hoy=HOY)
    # La entrada lleva la versión vieja y el estado ya cambió: el reenvío no falla por eso.
    segunda = escribir(sesion_lucg, coordinador, p.id, datos, clave, hoy=HOY)

    assert segunda.model_dump(exclude={"envio"}) == primera.model_dump(exclude={"envio"})
    assert _movimientos(sesion_lucg, p.id) == antes + 1
    assert segunda.version == p.version + 1
    with error_dominio("IDEMPOTENCY_KEY_REUTILIZADA", 422):
        escribir(sesion_lucg, coordinador, p.id, entrada(p, actores, "otro"), clave, hoy=HOY)


def test_la_misma_clave_en_otra_pqr(
    registrar: Registrar, sesion_lucg: Session, coordinador: Principal
) -> None:
    p, otra = registrar(), registrar()
    clave = str(uuid.uuid4())
    movimientos.anotar(sesion_lucg, coordinador, p.id, NotaIn(texto="Nota"), clave, hoy=HOY)
    with error_dominio("IDEMPOTENCY_KEY_REUTILIZADA", 422):
        movimientos.anotar(sesion_lucg, coordinador, otra.id, NotaIn(texto="Nota"), clave, hoy=HOY)
