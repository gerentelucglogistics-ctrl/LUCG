"""API de lectura de envíos (D-16, D-08; R10, R11). Sin escrituras por HTTP en 1.1.

Cualquier usuario autenticado (interno o de cuenta) puede consultar; la RLS de la sesión decide qué ve.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.auth import principal_actual
from app.core.db import SesionDep
from app.core.errors import ErrorDominio
from app.modules.envios.consulta import obtener_envio
from app.modules.envios.esquemas import MAX_REFERENCIA, EnvioOut, ResolucionOut
from app.modules.envios.resolver import resolver_referencia

# principal_actual exige el token (401); SesionDep fija con él el contexto de RLS.
router = APIRouter(prefix="/envios", tags=["envios"], dependencies=[Depends(principal_actual)])


# Declarada ANTES de /{envio_id}: si no, «resolver» se tomaría como un id (Pitfall 8).
@router.get("/resolver", response_model=ResolucionOut)
def resolver(
    ref: Annotated[str, Query(min_length=1, max_length=MAX_REFERENCIA)],
    s: SesionDep,
    cuenta_id: uuid.UUID | None = None,
) -> ResolucionOut:
    """Resuelve una referencia escaneada: 200 ENCONTRADO o AMBIGUO; 404 si no hay coincidencias (D-08)."""
    r = resolver_referencia(s, ref, cuenta_id)
    if r.resultado == "NO_ENCONTRADO":
        raise ErrorDominio("REFERENCIA_NO_ENCONTRADA", "No hay envíos con esa referencia.", status=404)
    return ResolucionOut.model_validate(r)


@router.get("/{envio_id}", response_model=EnvioOut)
def detalle(envio_id: uuid.UUID, s: SesionDep) -> EnvioOut:
    """Envío con bultos, referencias y eventos en orden (hora_servidor, id); 404 si no es visible."""
    return EnvioOut.model_validate(obtener_envio(s, envio_id))
