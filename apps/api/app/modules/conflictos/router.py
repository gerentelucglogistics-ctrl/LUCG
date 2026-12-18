"""API de la bandeja de conflictos de la consola (fase 3.5, R43; D-04, D-06, D-07, D-09; ADR-034 §6).

- `GET /conflictos?estado=&hoja_ruta_id=&envio_id=` (`conflictos.ver`: superadministrador y coordinador):
  conflictos en un estado (ABIERTO por defecto), los más recientes primero.
- `GET /conflictos/resumen?hoja_ruta_id=&envio_id=`: cuántos abiertos (menú, hoja y envío). Va antes de
  `/{conflicto_id}` para que `resumen` no se lea como id.
- `GET /conflictos/{conflicto_id}`: el detalle con el documento solo enmascarado (D-07), las fotos firmadas
  (regla 6), los avisos por bulto y las acciones permitidas; 404 CONFLICTO_NO_ENCONTRADO.

Bodega, repartidor y cuentas no tienen `conflictos.ver` (D-04). Sin permiso de router: cada ruta declara el
suyo (`test_toda_ruta_declara_permiso`). La resolución (`POST /{conflicto_id}/resolucion`) es del plan 09.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.modules.conflictos import consulta
from app.modules.conflictos.esquemas import (
    ConflictoDetalleOut,
    ConflictoOut,
    EstadoConflicto,
    ResumenConflictosOut,
)

router = APIRouter(prefix="/conflictos", tags=["conflictos"])

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("conflictos.ver")
LectorDep = Annotated[Principal, Depends(_puede_ver)]

#: Pitfall 8 (schemathesis): los status de error declarados en el OpenAPI.
_NO_ENCONTRADO: dict[int | str, dict[str, Any]] = {404: {"description": "CONFLICTO_NO_ENCONTRADO"}}


@router.get("", response_model=list[ConflictoOut], operation_id="conflictos_listar")
def listar(
    p: LectorDep,
    s: SesionDep,
    estado: EstadoConflicto = "ABIERTO",
    hoja_ruta_id: uuid.UUID | None = None,
    envio_id: uuid.UUID | None = None,
) -> list[ConflictoOut]:
    """Conflictos en `estado` (ABIERTO por defecto) de la hoja o del envío si se piden."""
    return consulta.listar(s, p, estado=estado, hoja_ruta_id=hoja_ruta_id, envio_id=envio_id)


@router.get("/resumen", response_model=ResumenConflictosOut, operation_id="conflictos_resumen")
def resumen(
    p: LectorDep, s: SesionDep, hoja_ruta_id: uuid.UUID | None = None, envio_id: uuid.UUID | None = None
) -> ResumenConflictosOut:
    """Cuántos conflictos abiertos hay (de la hoja o del envío si se piden)."""
    return consulta.resumen(s, p, hoja_ruta_id=hoja_ruta_id, envio_id=envio_id)


@router.get(
    "/{conflicto_id}",
    response_model=ConflictoDetalleOut,
    operation_id="conflictos_detalle",
    responses=_NO_ENCONTRADO,
)
def detalle(conflicto_id: uuid.UUID, p: LectorDep, s: SesionDep) -> ConflictoDetalleOut:
    """El conflicto con lo que reportó el teléfono, fotos firmadas, avisos y acciones; 404 si no existe."""
    return consulta.detalle(s, p, conflicto_id)
