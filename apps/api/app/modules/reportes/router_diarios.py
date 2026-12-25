"""API del reporte diario (fase 4.2, R52; ADR-036).

Todo el router exige `reportes.ver` (superadministrador y coordinador):
- `GET /reportes/diarios`: lo emitido, paginado, con filtros de cuenta, estado y reconteo.
- `GET /reportes/diarios/cuentas`: las cuentas que tienen algún reporte.
- `GET /reportes/diarios/{reporte_id}`: el detalle, con el reconteo y cada correo.
- `GET /reportes/diarios/{reporte_id}/excel`: URL firmada del Excel.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, fijar_contexto
from app.core.paginacion import Limite, Posicion
from app.modules.reportes import consulta_diarios
from app.modules.reportes.contenido import CuentaReporte
from app.modules.reportes.esquemas_diarios import (
    EstadoReconteo,
    EstadoReporte,
    PaginaReportesDiarios,
    ReporteDetalleOut,
    UrlExcelReporteOut,
)

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("reportes.ver")

router = APIRouter(prefix="/reportes/diarios", tags=["reportes"], dependencies=[Depends(_puede_ver)])

LectorDep = Annotated[Principal, Depends(_puede_ver)]


@router.get("", response_model=PaginaReportesDiarios, operation_id="reportes_diarios_lista")
def lista(
    p: LectorDep,
    s: SesionDep,
    cuenta_id: uuid.UUID | None = None,
    estado: EstadoReporte | None = None,
    reconteo: EstadoReconteo | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaReportesDiarios:
    """El día más reciente primero."""
    fijar_contexto(s, p)
    return consulta_diarios.listar(
        s, cuenta_id=cuenta_id, estado=estado, reconteo=reconteo, posicion=posicion, limite=limite
    )


# Antes de /{reporte_id}: que `cuentas` no se lea como un id.
@router.get("/cuentas", response_model=list[CuentaReporte], operation_id="reportes_diarios_cuentas")
def cuentas(p: LectorDep, s: SesionDep) -> list[CuentaReporte]:
    """Cuentas con algún reporte, por nombre."""
    fijar_contexto(s, p)
    return consulta_diarios.cuentas_con_reporte(s)


@router.get("/{reporte_id}", response_model=ReporteDetalleOut, operation_id="reportes_diarios_detalle")
def detalle(reporte_id: uuid.UUID, p: LectorDep, s: SesionDep) -> ReporteDetalleOut:
    """El reporte (404 REPORTE_NO_ENCONTRADO; 500 INTEGRIDAD_REPORTE)."""
    fijar_contexto(s, p)
    return consulta_diarios.detalle(s, reporte_id)


@router.get("/{reporte_id}/excel", response_model=UrlExcelReporteOut, operation_id="reportes_diarios_excel")
def excel(reporte_id: uuid.UUID, p: LectorDep, s: SesionDep) -> UrlExcelReporteOut:
    """URL firmada (300 s) del Excel (404 REPORTE_NO_ENCONTRADO; 409 REPORTE_SIN_CONTENIDO o
    EXCEL_EN_PROCESO; 500 INTEGRIDAD_REPORTE)."""
    fijar_contexto(s, p)
    return consulta_diarios.url_excel(s, reporte_id)
