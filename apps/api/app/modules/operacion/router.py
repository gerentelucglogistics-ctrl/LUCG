"""API del tablero «Operación» y de los indicadores (fase 4.3, R53; D-09 y D-13; ADR-037 §9, §10).

Solo lectura, sin permiso común al router:
- `operacion.ver`: `GET /operacion/resumen`, `/pendientes` y `/contador` (el número del menú).
- `indicadores.ver`: `GET /operacion/indicadores` y `/indicadores/excel`.

Los dos son del superadministrador y del coordinador; los servicios no comprueban permisos.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.paginacion import Limite, Posicion
from app.modules.envios.exportacion import MIME_XLSX
from app.modules.operacion import consulta
from app.modules.operacion.esquemas import (
    Asignacion,
    ContadorOperacionOut,
    GrupoPendiente,
    IndicadoresOut,
    PaginaPendientesOperacionOut,
    PlazoPendientes,
    ResumenOperacionOut,
)
from app.modules.operacion.exportacion import libro_indicadores, nombre_archivo
from app.modules.operacion.reporte_indicadores import indicadores
from app.modules.operacion.resumen import resumen

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_operar = requiere_permiso("operacion.ver")
_puede_medir = requiere_permiso("indicadores.ver")

router = APIRouter(prefix="/operacion", tags=["operacion"])

OperadorDep = Annotated[Principal, Depends(_puede_operar)]
MedidorDep = Annotated[Principal, Depends(_puede_medir)]


def hora_actual() -> datetime:
    """El reloj de estas rutas; las pruebas lo reemplazan."""
    return datetime.now(UTC)


AhoraDep = Annotated[datetime, Depends(hora_actual)]

#: Los status de error declarados en el OpenAPI (schemathesis).
_DEL_SEMAFORO: dict[int | str, dict[str, Any]] = {409: {"description": "REGLAS_CONTRATO_INVALIDAS"}}
_DEL_RANGO = "RANGO_INVALIDO, RANGO_MUY_LARGO, FECHA_FUTURA o entrada inválida"


@router.get(
    "/resumen", response_model=ResumenOperacionOut, operation_id="operacion_resumen", responses=_DEL_SEMAFORO
)
def ver_resumen(
    p: OperadorDep, s: SesionDep, ahora: AhoraDep, cuenta_id: uuid.UUID | None = None
) -> ResumenOperacionOut:
    """Las cifras del tablero, de todas las cuentas o de una."""
    return resumen(s, p, cuenta_id=cuenta_id, ahora=ahora)


@router.get(
    "/pendientes",
    response_model=PaginaPendientesOperacionOut,
    operation_id="operacion_pendientes",
    responses=_DEL_SEMAFORO,
)
def ver_pendientes(
    p: OperadorDep,
    s: SesionDep,
    ahora: AhoraDep,
    cuenta_id: uuid.UUID | None = None,
    plazo: PlazoPendientes = "por_atender",
    grupo: GrupoPendiente | None = None,
    asignacion: Asignacion | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaPendientesOperacionOut:
    """Envíos sin terminar, los de plazo más próximo primero."""
    return consulta.pendientes(
        s,
        p,
        cuenta_id=cuenta_id,
        plazo=plazo,
        grupo=grupo,
        asignacion=asignacion,
        posicion=posicion,
        limite=limite,
        ahora=ahora,
    )


@router.get(
    "/contador",
    response_model=ContadorOperacionOut,
    operation_id="operacion_contador",
    responses=_DEL_SEMAFORO,
)
def ver_contador(p: OperadorDep, s: SesionDep, ahora: AhoraDep) -> ContadorOperacionOut:
    """El total de «Por atender» de todas las cuentas."""
    return consulta.contador(s, p, ahora=ahora)


@router.get(
    "/indicadores",
    response_model=IndicadoresOut,
    operation_id="operacion_indicadores",
    responses={422: {"description": _DEL_RANGO}},
)
def ver_indicadores(
    p: MedidorDep,
    s: SesionDep,
    ahora: AhoraDep,
    desde: date,
    hasta: date,
    cuenta_id: uuid.UUID | None = None,
) -> IndicadoresOut:
    """Las tres tablas del rango (días de Bogotá, con los dos extremos)."""
    return indicadores(s, p, desde=desde, hasta=hasta, cuenta_id=cuenta_id, ahora=ahora)


@router.get(
    "/indicadores/excel",
    response_class=Response,
    responses={
        200: {"content": {MIME_XLSX: {}}},
        422: {"description": f"{_DEL_RANGO}, o EXPORTACION_DEMASIADO_GRANDE"},
    },
    operation_id="operacion_indicadores_excel",
)
def excel_de_indicadores(
    p: MedidorDep,
    s: SesionDep,
    ahora: AhoraDep,
    desde: date,
    hasta: date,
    cuenta_id: uuid.UUID | None = None,
) -> Response:
    """Las mismas cifras de `/indicadores` en .xlsx; no se guarda en ninguna caché (T-4.3-40)."""
    datos = indicadores(s, p, desde=desde, hasta=hasta, cuenta_id=cuenta_id, ahora=ahora)
    return Response(
        content=libro_indicadores(datos),
        media_type=MIME_XLSX,
        headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo(desde, hasta)}"',
            "Cache-Control": "no-store",
        },
    )
