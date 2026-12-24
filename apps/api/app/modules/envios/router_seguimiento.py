"""API de seguimiento: resumen, pendientes y vencimientos con multa (R24; D-01, D-15, D-16 de 1.3).

La lógica vive en `seguimiento.py`; el router solo valida los parámetros, toma `ahora = hora_actual()` y
lo inyecta al servicio (D-01: el cálculo nunca lee la hora en SQL). Prefijo propio `/seguimiento` y no
`/envios/...`, que tomaría «pendientes» como `{envio_id}` (Pitfall 8 de 1.1). Síncrono, como
`envios/router.py`.

Solo coordinador (o superadministrador) interno: un usuario de cuenta recibe 403 en 1.3 (D-16).
"""

from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, Response

from app.core.auth import requiere_permiso
from app.core.db import SesionDep
from app.core.paginacion import Limite, Posicion
from app.modules.cuentas.dependencias import CuentaImileDep
from app.modules.envios import exportacion, seguimiento
from app.modules.envios.esquemas_seguimiento import (
    PaginaPendientesOut,
    PaginaVencimientosOut,
    ResumenOut,
    TipoVencimiento,
)
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.vencimientos import Rango


def hora_actual() -> datetime:
    """Único punto que lee el reloj; los servicios reciben la hora inyectada (las pruebas la fijan)."""
    return datetime.now(UTC)


# Una sola instancia: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("seguimiento.ver")

router = APIRouter(prefix="/seguimiento", tags=["seguimiento"], dependencies=[Depends(_puede_ver)])


@router.get("/resumen", response_model=ResumenOut)
def resumen(
    cuenta_id: CuentaImileDep,
    s: SesionDep,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
) -> ResumenOut:
    """Conteos de pendientes por rango, vencidos, tarde, sin plazo y la multa total estimada."""
    return seguimiento.resumen(
        s, cuenta_id, ahora=hora_actual(), fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
    )


@router.get("/pendientes", response_model=PaginaPendientesOut)
def pendientes(
    cuenta_id: CuentaImileDep,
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
        ahora=hora_actual(),
        rango=rango,
        vencido=vencido,
        posicion=posicion,
        limite=limite,
    )


@router.get(
    "/vencimientos.xlsx", response_class=Response, responses={200: {"content": {exportacion.MIME_XLSX: {}}}}
)
def vencimientos_xlsx(
    cuenta_id: CuentaImileDep,
    s: SesionDep,
    tipo: TipoVencimiento | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
) -> Response:
    """Todos los vencimientos filtrados con la multa, en .xlsx (horas de Bogotá); 422 si superan el tope."""
    ahora = hora_actual()
    filas, multa = seguimiento.filas_vencimientos(
        s,
        cuenta_id,
        ahora=ahora,
        tipo=tipo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        max_filas=exportacion.MAX_FILAS_XLSX,
    )
    datos = exportacion.vencimientos_xlsx(filas, multa, seguimiento.aviso_datos(s, cuenta_id, ahora=ahora))
    # El nombre solo lleva la fecha de Bogotá: nunca datos del usuario en la cabecera (T-01.3-23).
    nombre = f"vencimientos-{ahora.astimezone(BOGOTA).date().isoformat()}.xlsx"
    return Response(
        content=datos,
        media_type=exportacion.MIME_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@router.get("/vencimientos", response_model=PaginaVencimientosOut)
def vencimientos(
    cuenta_id: CuentaImileDep,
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
        ahora=hora_actual(),
        tipo=tipo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        posicion=posicion,
        limite=limite,
    )
