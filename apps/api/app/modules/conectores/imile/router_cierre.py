"""API del cierre de mes IMILE (fase 1.5; D-06..D-10, ADR-018).

Un solo rol (D-10): coordinador o superadministrador interno; usuarios de cuenta y repartidores reciben 403.
Ninguna regla aquí: `cierre_mes` verifica, calcula, congela y audita. El router fija el actor
(`principal.user_id`, R14; `cerrar_mes` lo valida contra `app.usuarios`) y lee el reloj en el mismo punto que
la liquidación (`liquidacion.router.hora_actual`). Los bloqueos de D-09 los decide la API bajo el candado del
cierre, nunca la pantalla (P-01.5-07).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.modules.conectores.imile import cierre_mes, exportacion_cierre
from app.modules.conectores.imile.esquemas_cierre import (
    CierreMesOut,
    ReporteCierreImileOut,
    VerificacionCierreOut,
)
from app.modules.cuentas.dependencias import CuentaImileDep
from app.modules.liquidacion import router as liquidacion
from app.modules.liquidacion.router import Periodo, descarga

# Una sola instancia: FastAPI la resuelve una vez por petición aunque la usen el router y las rutas.
puede_cerrar = requiere_permiso("liquidacion.cerrar")
PrincipalDep = Annotated[Principal, Depends(puede_cerrar)]

router = APIRouter(prefix="/cierres/imile", tags=["cierres"], dependencies=[Depends(puede_cerrar)])


# Orden: las rutas con sufijo antes que `/{periodo}` sola (como envios/router.py).


@router.get("/{periodo}/verificacion", response_model=VerificacionCierreOut)
def verificacion(periodo: Periodo, s: SesionDep) -> VerificacionCierreOut:
    """Verificación previa: los mismos ítems con los que el POST decide el 409, para todas las cuentas."""
    return cierre_mes.verificar(s, periodo, ahora=liquidacion.hora_actual())


@router.get(
    "/{periodo}/reporte.xlsx",
    response_class=Response,
    responses={200: {"content": {exportacion_cierre.MIME_XLSX: {}}}},
)
def reporte_xlsx(periodo: Periodo, cuenta_id: CuentaImileDep, s: SesionDep) -> Response:
    """El reporte de la cuenta en .xlsx, desde lo mismo que GET /{periodo}; «-borrador» si sigue abierto."""
    ahora = liquidacion.hora_actual()
    r = cierre_mes.obtener_reporte(s, periodo, cuenta_id, ahora=ahora)
    datos = exportacion_cierre.libro_reporte(r, generado_en=ahora)
    return descarga(datos, exportacion_cierre.MIME_XLSX, exportacion_cierre.nombre_archivo(periodo, r.estado))


@router.get("/{periodo}", response_model=ReporteCierreImileOut)
def reporte(periodo: Periodo, cuenta_id: CuentaImileDep, s: SesionDep) -> ReporteCierreImileOut:
    """Reporte IMILE de la cuenta: BORRADOR al corte si el periodo está abierto; CERRADO desde lo congelado
    (huella verificada), nunca recalculado."""
    return cierre_mes.obtener_reporte(s, periodo, cuenta_id, ahora=liquidacion.hora_actual())


@router.post("/{periodo}/cerrar", response_model=CierreMesOut)
def cerrar(periodo: Periodo, p: PrincipalDep, s: SesionDep) -> CierreMesOut:
    """Cierra el mes para todas las cuentas: congela la liquidación y el reporte IMILE de cada cuenta.

    409 CIERRE_BLOQUEADO (con `extra.bloqueos`) si la verificación previa tiene un bloqueo; cerrar de nuevo
    devuelve lo congelado.
    """
    return cierre_mes.cerrar_mes(s, periodo, actor_id=uuid.UUID(p.user_id), ahora=liquidacion.hora_actual())
