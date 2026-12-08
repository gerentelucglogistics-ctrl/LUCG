"""API de lectura de envíos (D-16, D-08; R10, R11). Sin escrituras por HTTP en 1.1.

Cualquier usuario autenticado (interno o de cuenta) puede consultar; la RLS de la sesión decide qué ve.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.modules.envios.consulta import obtener_envio
from app.modules.envios.errores import ReferenciaNoEncontrada
from app.modules.envios.esquemas import EnvioOut, ResolucionOut
from app.modules.envios.resolver import resolver_referencia

# Una sola instancia: FastAPI la resuelve una vez por petición. Exige el token (401) y el permiso (403);
# SesionDep fija con el principal el contexto de RLS, que decide qué ve cada uno.
_puede_ver = requiere_permiso("envios.ver")

router = APIRouter(prefix="/envios", tags=["envios"], dependencies=[Depends(_puede_ver)])


# Declarada ANTES de /{envio_id}: si no, «resolver» se tomaría como un id (Pitfall 8).
@router.get("/resolver", response_model=ResolucionOut)
def resolver(
    # Sin max_length: el resolvedor recorta (el escáner agrega «\n») y LUEGO mide (ReferenciaInvalida, 422).
    ref: Annotated[str, Query(min_length=1)],
    s: SesionDep,
    cuenta_id: uuid.UUID | None = None,
) -> ResolucionOut:
    """Resuelve una referencia escaneada: 200 ENCONTRADO o AMBIGUO; 404 si no hay coincidencias (D-08)."""
    r = resolver_referencia(s, ref, cuenta_id)
    if r.resultado == "NO_ENCONTRADO":
        raise ReferenciaNoEncontrada
    return ResolucionOut.model_validate(r)


@router.get("/{envio_id}", response_model=EnvioOut)
def detalle(envio_id: uuid.UUID, s: SesionDep, p: Annotated[Principal, Depends(_puede_ver)]) -> EnvioOut:
    """Envío con bultos, referencias y eventos en orden (hora_servidor, id); 404 si no es visible.

    Un usuario de cuenta recibe la vista reducida: sin ids internos de actor, dispositivo, ubicación ni
    custodia, y sin la clave `_servidor` del payload (los campos van en null; mismo esquema).
    """
    return EnvioOut.model_validate(obtener_envio(s, envio_id, interno=p.org_tipo == "lucg"))
