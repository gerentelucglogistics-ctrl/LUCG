from typing import Annotated

from fastapi import APIRouter, Depends, Path
from procrastinate.exceptions import NoResult
from pydantic import BaseModel

from app.core.auth import requiere_permiso
from app.core.errors import ErrorDominio
from app.core.paginacion import MAX_BIGINT
from app.jobs.worker import app as worker_app
from app.jobs.worker import ping

# Todo el router exige superadministrador: ninguna ruta de diagnóstico queda abierta (T-0.1-13).
router = APIRouter(
    prefix="/diagnostico",
    tags=["diagnostico"],
    dependencies=[Depends(requiere_permiso("sistema.diagnostico"))],
)


class JobOut(BaseModel):
    job_id: int


class EstadoJobOut(BaseModel):
    job_id: int
    estado: str


@router.post("/ping")
async def encolar_ping() -> JobOut:
    """Encola la tarea `ping` para comprobar que el worker procesa trabajos (D-14)."""
    job_id = await ping.defer_async()
    return JobOut(job_id=job_id)


@router.get("/jobs/{job_id}", responses={404: {"description": "TRABAJO_NO_ENCONTRADO"}})
async def estado_job(job_id: Annotated[int, Path(ge=1, le=MAX_BIGINT)]) -> EstadoJobOut:
    try:
        estado = await worker_app.job_manager.get_job_status_async(job_id)
    except NoResult as e:
        # Solo `NoResult`: el resto de errores de la cola (p. ej. base caída) sigue siendo 500.
        raise ErrorDominio("TRABAJO_NO_ENCONTRADO", "El trabajo no existe.", status=404) from e
    return EstadoJobOut(job_id=job_id, estado=estado.value)


@router.post("/error")
async def error_de_prueba() -> None:
    """Excepción no manejada a propósito: debe llegar a Sentry (D-15)."""
    raise RuntimeError("Error de prueba Sentry (diagnóstico)")
