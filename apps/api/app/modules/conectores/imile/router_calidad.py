"""API de hallazgos de calidad IMILE (R25; D-14, D-15, D-16 de 1.3).

D-14: en 1.3 los hallazgos solo se detectan y se listan; no hay revisión ni descarte (ningún POST, PATCH,
PUT ni DELETE). La lógica vive en `calidad_servicio.listar_hallazgos`, que no acota `limite` ni
`posicion`: los valida este router.

Solo coordinador (o superadministrador) interno (D-16).
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.auth import requiere_permiso
from app.core.db import SesionDep
from app.core.paginacion import Limite, Posicion
from app.modules.conectores.imile.calidad import ControlCalidad
from app.modules.conectores.imile.calidad_servicio import listar_hallazgos
from app.modules.conectores.imile.esquemas_calidad import PaginaHallazgosOut
from app.modules.cuentas.dependencias import CuentaImileDep

# Una sola instancia: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("calidad.ver")

router = APIRouter(prefix="/calidad", tags=["calidad"], dependencies=[Depends(_puede_ver)])


@router.get("/hallazgos", response_model=PaginaHallazgosOut)
def hallazgos(
    cuenta_id: CuentaImileDep,
    s: SesionDep,
    control: ControlCalidad | None = None,
    dia: date | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    da: Annotated[str | None, Query(max_length=200)] = None,
    posicion: Posicion = 0,
    limite: Limite = 100,
) -> PaginaHallazgosOut:
    """Página de hallazgos (día, control, evento) con conteos por control; DA vacío = sin filtro."""
    return listar_hallazgos(
        s,
        cuenta_id,
        control=control,
        dia=dia,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        da=da,
        posicion=posicion,
        limite=limite,
    )
