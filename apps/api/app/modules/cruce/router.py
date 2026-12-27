"""API del cruce diario (fase 4.4, ADR-038). Todo el router exige `cruce.ver` (superadministrador y
coordinador).

- `GET /cruce/dias`: cada día medido de una cuenta con conector IMILE, con su resultado vigente.
"""

from fastapi import APIRouter, Depends

from app.core.auth import requiere_permiso
from app.core.db import SesionDep
from app.core.paginacion import Limite, Posicion
from app.modules.cruce import consulta
from app.modules.cruce.esquemas import PaginaDiasCruce
from app.modules.cuentas.dependencias import CuentaImileDep

# El permiso va en el router: el 403 llega antes que el 409 de la cuenta.
router = APIRouter(prefix="/cruce", tags=["cruce"], dependencies=[Depends(requiere_permiso("cruce.ver"))])


@router.get(
    "/dias",
    response_model=PaginaDiasCruce,
    operation_id="cruce_dias",
    responses={409: {"description": "CUENTA_SIN_CONECTOR"}},
)
def dias(
    cuenta_id: CuentaImileDep, s: SesionDep, posicion: Posicion = 0, limite: Limite = 50
) -> PaginaDiasCruce:
    """El día más reciente primero."""
    return consulta.listar_dias(s, cuenta_id, posicion=posicion, limite=limite)
