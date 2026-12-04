import uuid

import procrastinate
from procrastinate.exceptions import AlreadyEnqueued
from procrastinate.jobs import Job
from procrastinate.retry import RetryDecision

from app.core.config import get_settings
from app.core.db import SessionLocal, conexion_caida
from app.core.errors import ErrorDominio
from app.core.observabilidad import iniciar_sentry
from app.modules.conectores.imile.errores import StorageNoConfigurado, StorageNoDisponible
from app.modules.conectores.imile.servicio import marcar_fallida, procesar_importacion

# Pitfall 8: el worker no importa app.main; inicializa Sentry por su cuenta (mismo init restrictivo).
iniciar_sentry()

# Cola de trabajos sobre PostgreSQL (ADR-005). Arranque: `procrastinate --app app.jobs.worker.app worker`
# Pool chico (1 a 3 conexiones) para no agotar el pooler de sesión de Supabase.
app = procrastinate.App(
    connector=procrastinate.PsycopgConnector(
        conninfo=get_settings().database_url.replace("+psycopg", ""),
        min_size=1,
        max_size=3,
    )
)


@app.task(name="ping", retry=1)
def ping() -> str:
    return "pong"


@app.periodic(cron="*/5 * * * *")
@app.task(name="latido")
def latido(timestamp: int) -> None:
    """Latido del worker cada 5 minutos: queda registrado en procrastinate_jobs (D-08)."""


# --- importaciones IMILE (D-01, ADR-014) --------------------------------------------------------------

#: Ejecuciones en total de un job de importación (la primera y dos reintentos).
MAX_INTENTOS_IMPORTACION = 3
_ESPERA_REINTENTO_S = 10


class FalloImportacion(Exception):
    """Lo único que sale del job hacia procrastinate y Sentry: el código del error, sin valores.

    La excepción original puede traer `[parameters: ...]` de SQLAlchemy (nombres, coordenadas) o valores en
    su mensaje; por eso no se propaga ni se encadena. `reintentable` conserva la decisión de reintento.
    """

    def __init__(self, codigo: str, *, reintentable: bool) -> None:
        super().__init__(codigo)
        self.codigo = codigo
        self.reintentable = reintentable


def es_reintentable(e: BaseException) -> bool:
    """Fallo pasajero de infraestructura: Storage caído o sin configurar, base caída o conexión perdida."""
    if isinstance(e, FalloImportacion):
        return e.reintentable
    return isinstance(e, StorageNoDisponible | StorageNoConfigurado) or conexion_caida(e)


class _ReintentoImportacion(procrastinate.RetryStrategy):
    """RetryStrategy filtrada solo por `es_reintentable` (sin `retry_exceptions`: None reintenta todo).

    `max_attempts` de procrastinate cuenta reintentos, no ejecuciones: MAX_INTENTOS_IMPORTACION - 1.
    """

    def get_retry_decision(self, *, exception: BaseException, job: Job) -> RetryDecision | None:
        if not es_reintentable(exception):
            return None
        return super().get_retry_decision(exception=exception, job=job)


def _codigo(e: BaseException) -> str:
    return e.codigo if isinstance(e, ErrorDominio) else type(e).__name__


@app.task(
    name="procesar_importacion_imile",
    pass_context=True,
    retry=_ReintentoImportacion(
        max_attempts=MAX_INTENTOS_IMPORTACION - 1,
        wait=_ESPERA_REINTENTO_S,
    ),
)
def procesar_importacion_imile(context: procrastinate.JobContext, importacion_id: str) -> None:
    """Procesa una importación PENDIENTE (o reanuda una PROCESANDO) hasta su estado final.

    Un fallo pasajero se reintenta; en el último intento, o ante un error no previsto, la importación queda
    FALLIDA con el código del error. Se propaga un `FalloImportacion` con solo el código (el job queda
    failed y Sentry lo recibe sin valores); se lanza fuera del `except` para no encadenar el original ni
    dejarlo entre las variables del frame.
    """
    id_ = uuid.UUID(importacion_id)
    fallo: FalloImportacion | None = None
    try:
        with SessionLocal() as s:
            procesar_importacion(s, id_)
    except Exception as e:
        fallo = FalloImportacion(_codigo(e), reintentable=es_reintentable(e))
    if fallo is None:
        return
    if not fallo.reintentable or context.job.attempts + 1 >= MAX_INTENTOS_IMPORTACION:
        with SessionLocal() as s2:
            marcar_fallida(s2, id_, fallo.codigo)
    raise fallo


async def encolar_importacion(importacion_id: uuid.UUID) -> None:
    """Encola el procesamiento; llamar después del commit (Pitfall 5). Encolar dos veces no duplica el job."""
    lock = f"importacion:{importacion_id}"
    try:
        await procesar_importacion_imile.configure(lock=lock, queueing_lock=lock).defer_async(
            importacion_id=str(importacion_id)
        )
    except AlreadyEnqueued:
        pass


@app.periodic(cron="*/10 * * * *")
@app.task(name="retry_stalled_jobs", queueing_lock="retry_stalled_jobs", pass_context=True)
async def retry_stalled_jobs(context: procrastinate.JobContext, timestamp: int) -> None:
    """Devuelve a la cola los jobs en doing de un worker que dejó de latir (receta de procrastinate)."""
    for job in await context.app.job_manager.get_stalled_jobs():
        await context.app.job_manager.retry_job(job)


# Fase 1.3+: procesar_evidencia, generar_acta, reporte_diario, calcular_vencimientos, notificar
