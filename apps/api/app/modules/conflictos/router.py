"""API de la bandeja de conflictos de la consola (fase 3.5, R43; D-04, D-06, D-07, D-09; ADR-034 §6).

- `GET /conflictos?estado=&hoja_ruta_id=&envio_id=` (`conflictos.ver`: superadministrador y coordinador):
  conflictos en un estado (ABIERTO por defecto), los más recientes primero.
- `GET /conflictos/resumen?hoja_ruta_id=&envio_id=`: cuántos abiertos (menú, hoja y envío). Va antes de
  `/{conflicto_id}` para que `resumen` no se lea como id.
- `GET /conflictos/{conflicto_id}`: el detalle con el documento solo enmascarado (D-07), las fotos firmadas
  (regla 6), los avisos por bulto y las acciones permitidas; 404 CONFLICTO_NO_ENCONTRADO.

Bodega, repartidor y cuentas no tienen `conflictos.ver` (D-04). Sin permiso de router: cada ruta declara el
suyo (`test_toda_ruta_declara_permiso`).
- `POST /conflictos/{conflicto_id}/resolucion` (`conflictos.resolver`: superadministrador y coordinador,
  `Idempotency-Key`): aplicar (solo ENTREGA) o descartar, con motivo, una sola vez (D-05..D-08). 404
  CONFLICTO_NO_ENCONTRADO; 409 CONFLICTO_RESUELTO, NO_APLICABLE o NADA_QUE_APLICAR; 422 sin motivo o clave
  reutilizada con otro cuerpo.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia
from app.modules.conflictos import consulta, resolucion
from app.modules.conflictos.esquemas import (
    ConflictoDetalleOut,
    ConflictoOut,
    EstadoConflicto,
    ResolucionConflictoIn,
    ResolucionConflictoOut,
    ResumenConflictosOut,
)

router = APIRouter(prefix="/conflictos", tags=["conflictos"])

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("conflictos.ver")
_puede_resolver = requiere_permiso("conflictos.resolver")
LectorDep = Annotated[Principal, Depends(_puede_ver)]
ResolutorDep = Annotated[Principal, Depends(_puede_resolver)]

#: Pitfall 8 (schemathesis): los status de error declarados en el OpenAPI.
_NO_ENCONTRADO: dict[int | str, dict[str, Any]] = {404: {"description": "CONFLICTO_NO_ENCONTRADO"}}
_RESOLUCION: dict[int | str, dict[str, Any]] = {
    **_NO_ENCONTRADO,
    409: {"description": "CONFLICTO_RESUELTO, NO_APLICABLE o NADA_QUE_APLICAR"},
    422: {"description": "Motivo vacío o Idempotency-Key reutilizada con otro cuerpo"},
}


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


@router.post(
    "/{conflicto_id}/resolucion",
    response_model=ResolucionConflictoOut,
    operation_id="conflictos_resolver",
    responses=_RESOLUCION,
)
def resolver(
    conflicto_id: uuid.UUID,
    datos: ResolucionConflictoIn,
    p: ResolutorDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> ResolucionConflictoOut:
    """Aplica o descarta el conflicto con motivo; reenviar con la misma clave y cuerpo no duplica."""
    return resolucion.resolver(s, p, conflicto_id, datos, clave)
