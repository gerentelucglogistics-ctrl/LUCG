"""API del cruce diario (fase 4.4, ADR-038). Todo el router exige `cruce.ver` (superadministrador y
coordinador).

- `GET /cruce/avance`: los diez días seguidos de una cuenta con conector IMILE.
- `GET /cruce/dias`: cada día medido, con su resultado vigente y lo que hace con los días seguidos.
- `GET /cruce/dias/{dia}`: el detalle de un día, con su historial.
- `GET /cruce/dias/{dia}/diferencias`: las de su medición vigente, sin causa primero.
- `GET /cruce/causas`: el catálogo de causas activas.
"""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.paginacion import Limite, Posicion
from app.core.permisos import permisos_de
from app.modules.cruce import consulta
from app.modules.cruce.esquemas import (
    AvanceOut,
    CausaCruceOut,
    DetalleDiaOut,
    FiltroCausa,
    PaginaDiasCruce,
    PaginaDiferencias,
)
from app.modules.cruce.tipos import Resultado, Situacion
from app.modules.cuentas.dependencias import CuentaImileDep

# Una sola instancia: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("cruce.ver")
LectorDep = Annotated[Principal, Depends(_puede_ver)]

# El permiso va en el router: el 403 llega antes que el 409 de la cuenta.
router = APIRouter(prefix="/cruce", tags=["cruce"], dependencies=[Depends(_puede_ver)])

_SIN_CONECTOR: dict[int | str, dict[str, Any]] = {409: {"description": "CUENTA_SIN_CONECTOR"}}
_SIN_DIA: dict[int | str, dict[str, Any]] = {
    **_SIN_CONECTOR,
    404: {"description": "CRUCE_DIA_NO_ENCONTRADO"},
}


@router.get("/avance", response_model=AvanceOut, operation_id="cruce_avance", responses=_SIN_CONECTOR)
def avance(cuenta_id: CuentaImileDep, p: LectorDep, s: SesionDep) -> AvanceOut:
    return consulta.leer_avance(s, cuenta_id, permisos=permisos_de(p.roles))


@router.get("/dias", response_model=PaginaDiasCruce, operation_id="cruce_dias", responses=_SIN_CONECTOR)
def dias(
    cuenta_id: CuentaImileDep,
    s: SesionDep,
    resultado: Resultado | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaDiasCruce:
    """El día más reciente primero. El filtro no cambia el número de ningún día."""
    return consulta.listar_dias(s, cuenta_id, resultado=resultado, posicion=posicion, limite=limite)


@router.get("/dias/{dia}", response_model=DetalleDiaOut, operation_id="cruce_dia", responses=_SIN_DIA)
def detalle(dia: date, cuenta_id: CuentaImileDep, p: LectorDep, s: SesionDep) -> DetalleDiaOut:
    return consulta.leer_dia(s, cuenta_id, dia, permisos=permisos_de(p.roles))


@router.get(
    "/dias/{dia}/diferencias",
    response_model=PaginaDiferencias,
    operation_id="cruce_diferencias",
    responses=_SIN_DIA,
)
def diferencias(
    dia: date,
    cuenta_id: CuentaImileDep,
    p: LectorDep,
    s: SesionDep,
    situacion: Situacion | None = None,
    causa: FiltroCausa | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaDiferencias:
    return consulta.listar_diferencias(
        s,
        cuenta_id,
        dia,
        situacion=situacion,
        causa=causa,
        posicion=posicion,
        limite=limite,
        permisos=permisos_de(p.roles),
    )


@router.get("/causas", response_model=list[CausaCruceOut], operation_id="cruce_causas")
def causas(s: SesionDep) -> list[CausaCruceOut]:
    return consulta.listar_causas(s)
