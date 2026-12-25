"""API del reporte diario (fase 4.2, R52; ADR-036).

Todo el router exige `reportes.ver` (superadministrador y coordinador):
- `GET /reportes/diarios`: lo emitido, paginado, con filtros de cuenta, estado y reconteo.
- `GET /reportes/diarios/cuentas`: las cuentas que tienen algún reporte.
- `GET /reportes/diarios/{reporte_id}`: el detalle, con el reconteo y cada correo.
- `GET /reportes/diarios/{reporte_id}/excel`: URL firmada del Excel.

Reenviar exige, además, `reportes.reenviar`:
- `POST /reportes/diarios/{reporte_id}/notificacion` (`Idempotency-Key`): otro correo del mismo reporte.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated

import sentry_sdk
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, SessionLocal, fijar_contexto
from app.core.idempotency import ClaveIdempotencia, idempotente_sin_datos
from app.core.paginacion import Limite, Posicion
from app.jobs.worker import encolar_notificacion_async
from app.modules.recepcion import notificaciones
from app.modules.reportes import consulta_diarios
from app.modules.reportes.contenido import CuentaReporte
from app.modules.reportes.errores import ReporteNoEncontrado
from app.modules.reportes.esquemas_diarios import (
    EstadoReconteo,
    EstadoReporte,
    PaginaReportesDiarios,
    ReenvioReporteOut,
    ReporteDetalleOut,
    UrlExcelReporteOut,
)

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("reportes.ver")
_puede_reenviar = requiere_permiso("reportes.reenviar")

router = APIRouter(prefix="/reportes/diarios", tags=["reportes"], dependencies=[Depends(_puede_ver)])

LectorDep = Annotated[Principal, Depends(_puede_ver)]
ReenviadorDep = Annotated[Principal, Depends(_puede_reenviar)]

_BLOQUEAR = text("select 1 from app.reportes_diarios where id = :r for update")
_PENDIENTE = text(
    "select id from app.notificaciones where reporte_diario_id = :r and estado = 'PENDIENTE'"
    " order by creado_en, id limit 1"
)


def sesion_sin_transaccion() -> Iterator[Session]:
    """Sesión SIN transacción abierta: la ruta hace su propio commit y encola después de él."""
    with SessionLocal() as s:
        yield s


SesionSinTransaccion = Annotated[Session, Depends(sesion_sin_transaccion)]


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


def _reenviar_y_confirmar(
    s: Session, p: Principal, reporte_id: uuid.UUID, clave: str
) -> tuple[ReenvioReporteOut, bool]:
    """`(notificación, hay que encolarla)`; confirma.

    El reporte se bloquea antes de mirar la clave: dos peticiones a la vez se atienden una tras otra.
    """
    fijar_contexto(s, p)
    if s.execute(_BLOQUEAR, {"r": reporte_id}).first() is None:
        raise ReporteNoEncontrado()
    creadas: list[uuid.UUID] = []

    def _reenviar() -> ReenvioReporteOut:
        pendiente = s.execute(_PENDIENTE, {"r": reporte_id}).scalar_one_or_none()
        nid = notificaciones.reenviar_reporte(
            s, reporte_id, actor_id=uuid.UUID(p.user_id), ahora=datetime.now(UTC)
        )
        if nid != pendiente:
            creadas.append(nid)
        return ReenvioReporteOut(id=nid, reporte_id=reporte_id)

    hecho, _ = idempotente_sin_datos(
        s,
        ambito="reportes.diario.reenvio",
        clave=clave,
        cuerpo={"reporte_id": str(reporte_id)},
        ejecutar=_reenviar,
        releer=lambda i: ReenvioReporteOut(id=i, reporte_id=reporte_id),
    )
    s.commit()
    return hecho, hecho.id in creadas


@router.post(
    "/{reporte_id}/notificacion", response_model=ReenvioReporteOut, operation_id="reportes_diarios_reenviar"
)
async def reenviar(
    reporte_id: uuid.UUID, p: ReenviadorDep, s: SesionSinTransaccion, clave: ClaveIdempotencia
) -> ReenvioReporteOut:
    """Reenvía el correo, también el que ya salió: mismo contenido y Excel, a los destinatarios de hoy (404
    REPORTE_NO_ENCONTRADO; 409 REPORTE_SIN_CONTENIDO o SIN_DESTINATARIOS). Con uno pendiente lo devuelve sin
    crear otro. Confirma y DESPUÉS encola; la misma clave devuelve la misma sin encolar otra vez."""
    notificacion, nueva = await run_in_threadpool(_reenviar_y_confirmar, s, p, reporte_id, clave)
    if nueva:
        await _encolar(notificacion.id)
    return notificacion


async def _encolar(notificacion_id: uuid.UUID) -> None:
    """La notificación ya está confirmada: si la cola falla, `reintentar_notificaciones` la recoge."""
    try:
        await encolar_notificacion_async(notificacion_id)
    except Exception as e:
        sentry_sdk.capture_message(
            f"reportes: no se pudo encolar el reenvío ({type(e).__name__})",
            level="warning",
            tags={"notificacion_id": str(notificacion_id)},
        )
