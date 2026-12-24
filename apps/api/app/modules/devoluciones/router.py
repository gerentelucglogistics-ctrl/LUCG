"""API de devoluciones (fase 4.1, R50; ADR-035): la decisión del coordinador por envío.

Todo el router exige `devoluciones.ver`; las tres rutas de la decisión, además, `devoluciones.decidir`
(superadministrador y coordinador; T-4.1-09):
- `GET /devoluciones/envios/{envio_id}/propuesta`: qué bultos entrarían, motivo derivado y catálogo.
- `POST /devoluciones/envios/{envio_id}` (`Idempotency-Key`): el envío queda por devolver.
- `POST /devoluciones/envios/{envio_id}/cancelacion` (`Idempotency-Key`): cancela con motivo mientras el lote
  no se cierre.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, fijar_contexto
from app.core.idempotency import ClaveIdempotencia
from app.modules.devoluciones import decisiones
from app.modules.devoluciones.esquemas import (
    CancelarDevolucionIn,
    DevolucionOut,
    DevolverIn,
    PropuestaDevolucionOut,
)

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("devoluciones.ver")
_puede_decidir = requiere_permiso("devoluciones.decidir")

router = APIRouter(prefix="/devoluciones", tags=["devoluciones"], dependencies=[Depends(_puede_ver)])

DecisorDep = Annotated[Principal, Depends(_puede_decidir)]


@router.get(
    "/envios/{envio_id}/propuesta",
    response_model=PropuestaDevolucionOut,
    operation_id="devoluciones_propuesta",
)
def propuesta(envio_id: uuid.UUID, p: DecisorDep, s: SesionDep) -> PropuestaDevolucionOut:
    """Lo que pasaría al devolver el envío (404 ENVIO_NO_ENCONTRADO)."""
    fijar_contexto(s, p)
    return decisiones.proponer(s, envio_id)


@router.post("/envios/{envio_id}", response_model=DevolucionOut, operation_id="devoluciones_decidir")
def decidir(
    envio_id: uuid.UUID, datos: DevolverIn, p: DecisorDep, s: SesionDep, clave: ClaveIdempotencia
) -> DevolucionOut:
    """Deja el envío por devolver, sin eventos (409 NO_DEVOLVIBLE o YA_POR_DEVOLVER; 422 MOTIVO_REQUERIDO,
    MOTIVO_INVALIDO u OBSERVACION_REQUERIDA)."""
    return decisiones.decidir(s, p, envio_id=envio_id, datos=datos, clave=clave)


@router.post(
    "/envios/{envio_id}/cancelacion",
    response_model=DevolucionOut,
    operation_id="devoluciones_cancelar",
)
def cancelar(
    envio_id: uuid.UUID, datos: CancelarDevolucionIn, p: DecisorDep, s: SesionDep, clave: ClaveIdempotencia
) -> DevolucionOut:
    """Cancela la devolución y saca sus bultos del lote abierto (409 NO_POR_DEVOLVER)."""
    return decisiones.cancelar(s, p, envio_id=envio_id, motivo=datos.motivo, clave=clave)
