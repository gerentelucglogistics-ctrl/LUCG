"""`POST /api/v1/sync/eventos` (fase 3.2, R43; D-02, D-13; ADR-030 §3).

Permiso `sync.eventos` (superadministrador y repartidor), declarado antes del teléfono para que el 403 por
permiso llegue primero. El teléfono de la sesión debe estar registrado (sin fila → 403
DISPOSITIVO_NO_REGISTRADO); a diferencia de `/hojas-ruta/mia*`, el REVOCADO pasa y el servicio decide por
ítem (D-02). `Idempotency-Key` obligatoria e igual a `lote_id`.

Cabecera opcional `X-Cola-Restante` (fase 3.4, D-11; ADR-033 §10): ítems de la cola del teléfono que no
viajan en este lote (entero 0..10000; fuera de rango → 422 del lote). Va en cabecera para no cambiar el
contrato publicado de `LoteSyncIn`; es solo un aviso para el cierre de ruta.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia
from app.modules.dispositivos.dependencias import TelefonoParaSyncDep
from app.modules.sync import servicio
from app.modules.sync.esquemas import LoteSyncIn, LoteSyncOut

router = APIRouter(prefix="/sync", tags=["sync"])

_sincroniza = requiere_permiso("sync.eventos")
SincronizaDep = Annotated[Principal, Depends(_sincroniza)]


@router.post("/eventos", response_model=LoteSyncOut, operation_id="sync_eventos")
def eventos(
    lote: LoteSyncIn,
    p: SincronizaDep,
    telefono: TelefonoParaSyncDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
    cola_restante: Annotated[int | None, Header(alias="X-Cola-Restante", ge=0, le=10_000)] = None,
) -> LoteSyncOut:
    """Sube un lote de la cola del teléfono; responde por ítem en el orden recibido."""
    return LoteSyncOut.model_validate(
        servicio.registrar_lote(s, p, telefono, clave, lote, cola_restante=cola_restante)
    )
