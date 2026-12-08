"""API de cuentas para la consola (D-01 de 1.5; hueco 2 de RESEARCH).

`GET /cuentas?conector=IMILE`: solo lectura; crear la cuenta IMILE de prod no es de este módulo.
Solo coordinador (o superadministrador) interno.
"""

from typing import Literal

from fastapi import APIRouter, Depends

from app.core.auth import requiere_permiso
from app.core.db import SesionDep
from app.modules.cuentas.esquemas import CuentaOut
from app.modules.cuentas.servicio import cuentas_con_conector

# Una sola instancia: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("cuentas.ver")

router = APIRouter(prefix="/cuentas", tags=["cuentas"], dependencies=[Depends(_puede_ver)])


@router.get("", response_model=list[CuentaOut])
def listar(conector: Literal["IMILE"], s: SesionDep) -> list[CuentaOut]:
    """Cuentas que usan el conector, con contrato vigente primero."""
    return cuentas_con_conector(s, conector)
