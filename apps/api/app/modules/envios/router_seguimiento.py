"""API de seguimiento: resumen, pendientes y vencimientos con multa (R24; D-01, D-15, D-16 de 1.3).

La lógica vive en `seguimiento.py`; el router solo valida los parámetros, toma `ahora = datetime.now(UTC)` y
lo inyecta al servicio (D-01: el cálculo nunca lee la hora en SQL). Prefijo propio `/seguimiento` y no
`/envios/...`, que tomaría «pendientes» como `{envio_id}` (Pitfall 8 de 1.1). Síncrono, como
`envios/router.py`.

Solo coordinador (o superadministrador) interno: un usuario de cuenta recibe 403 en 1.3 (D-16).
"""

import uuid
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.auth import requiere_rol
from app.core.db import SesionDep
from app.modules.envios import seguimiento
from app.modules.envios.esquemas_seguimiento import (
    PaginaPendientesOut,
    PaginaVencimientosOut,
    ResumenOut,
    TipoVencimiento,
)
from app.modules.envios.vencimientos import Rango

# Una sola instancia: FastAPI la resuelve una vez por petición.
_coordinador = requiere_rol("coordinador")

router = APIRouter(prefix="/seguimiento", tags=["seguimiento"], dependencies=[Depends(_coordinador)])

Posicion = Annotated[int, Query(ge=0)]
Limite = Annotated[int, Query(ge=1, le=500)]


@router.get("/resumen", response_model=ResumenOut)
def resumen(
    cuenta_id: uuid.UUID,
    s: SesionDep,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
) -> ResumenOut:
    """Conteos de pendientes por rango, vencidos, tarde, sin plazo y la multa total estimada."""
    return seguimiento.resumen(
        s, cuenta_id, ahora=datetime.now(UTC), fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
    )


@router.get("/pendientes", response_model=PaginaPendientesOut)
def pendientes(
    cuenta_id: uuid.UUID,
    s: SesionDep,
    rango: Rango | None = None,
    vencido: bool | None = None,
    posicion: Posicion = 0,
    limite: Limite = 100,
) -> PaginaPendientesOut:
    """Página de pendientes ordenados por llegada, con filtros de rango de antigüedad y vencido."""
    return seguimiento.pendientes(
        s,
        cuenta_id,
        ahora=datetime.now(UTC),
        rango=rango,
        vencido=vencido,
        posicion=posicion,
        limite=limite,
    )


@router.get("/vencimientos", response_model=PaginaVencimientosOut)
def vencimientos(
    cuenta_id: uuid.UUID,
    s: SesionDep,
    tipo: TipoVencimiento | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    posicion: Posicion = 0,
    limite: Limite = 100,
) -> PaginaVencimientosOut:
    """Página de vencidos y entregados tarde con retraso y multa; la multa total es del conjunto filtrado."""
    return seguimiento.vencimientos(
        s,
        cuenta_id,
        ahora=datetime.now(UTC),
        tipo=tipo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        posicion=posicion,
        limite=limite,
    )
