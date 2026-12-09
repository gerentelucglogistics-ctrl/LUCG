import uuid
from collections.abc import Callable, Iterable
from datetime import date

import procrastinate
import sentry_sdk
from procrastinate.exceptions import AlreadyEnqueued
from procrastinate.jobs import Job, JobDeferrer
from procrastinate.retry import RetryDecision

from app.core.config import get_settings
from app.core.db import SessionLocal, conexion_caida
from app.core.errors import ErrorDominio
from app.core.observabilidad import iniciar_sentry
from app.modules.conectores.imile import calidad_servicio
from app.modules.conectores.imile.errores import StorageNoConfigurado, StorageNoDisponible
from app.modules.conectores.imile.servicio import COMPLETADAS, marcar_fallida, procesar_importacion
from app.modules.liquidacion import cargos_servicio
from app.modules.recepcion import relaciones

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


def _sin_valores[T](fn: Callable[[], T]) -> tuple[T | None, FalloImportacion | None]:
    """Ejecuta `fn`; un error vuelve como `FalloImportacion` con solo su código y la decisión de reintento.

    El llamador lo lanza fuera de este `except`: así no se encadena el original ni queda entre las variables
    del frame (puede traer `[parameters: ...]` de SQLAlchemy o valores en su mensaje).
    """
    try:
        return fn(), None
    except Exception as e:
        return None, FalloImportacion(_codigo(e), reintentable=es_reintentable(e))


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

    Terminada (COMPLETADA o COMPLETADA_CON_ERRORES, de llegada o de entregas), encola el recalculo de calidad
    de los días afectados (D-11) y la generación de cargos de su cuenta (D-03 de 1.4); un fallo al encolar
    no cambia el resultado de la importación (Pitfall 6).
    """
    id_ = uuid.UUID(importacion_id)

    def procesar() -> str:
        with SessionLocal() as s:
            return procesar_importacion(s, id_).estado

    estado, fallo = _sin_valores(procesar)
    if fallo is None:
        if estado in COMPLETADAS:
            _encadenar_calidad(id_)
            _encadenar_cargos(id_)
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


# --- relaciones de llegada (D-01 de 2.3, ADR-014) --------------------------------------------------------


@app.task(
    name="procesar_relacion",
    pass_context=True,
    retry=_ReintentoImportacion(
        max_attempts=MAX_INTENTOS_IMPORTACION - 1,
        wait=_ESPERA_REINTENTO_S,
    ),
)
def procesar_relacion(context: procrastinate.JobContext, relacion_id: str) -> None:
    """Procesa una relación IMPORTANDO (o la reanuda) hasta ABIERTA; misma política que la importación IMILE.

    Un fallo pasajero se reintenta; en el último intento, o ante un error no previsto, la relación queda
    FALLIDA con el código del error y se propaga un `FalloImportacion` sin valores.
    """
    id_ = uuid.UUID(relacion_id)

    def procesar() -> None:
        with SessionLocal() as s:
            relaciones.procesar_relacion(s, id_)

    _, fallo = _sin_valores(procesar)
    if fallo is None:
        return
    if not fallo.reintentable or context.job.attempts + 1 >= MAX_INTENTOS_IMPORTACION:
        with SessionLocal() as s2:
            relaciones.marcar_fallida(s2, id_, fallo.codigo)
    raise fallo


async def encolar_relacion(relacion_id: uuid.UUID) -> None:
    """Encola el procesamiento; llamar después del commit (Pitfall 5). Encolar dos veces no duplica el job."""
    lock = f"relacion:{relacion_id}"
    try:
        await procesar_relacion.configure(lock=lock, queueing_lock=lock).defer_async(
            relacion_id=str(relacion_id)
        )
    except AlreadyEnqueued:
        pass


@app.periodic(cron="*/10 * * * *")
@app.task(name="retry_stalled_jobs", queueing_lock="retry_stalled_jobs", pass_context=True)
async def retry_stalled_jobs(context: procrastinate.JobContext, timestamp: int) -> None:
    """Devuelve a la cola los jobs en doing de un worker que dejó de latir (receta de procrastinate)."""
    for job in await context.app.job_manager.get_stalled_jobs():
        await context.app.job_manager.retry_job(job)


# --- calidad IMILE (D-11 de 1.3, ADR-015) -----------------------------------------------------------------

#: Reintentos (no ejecuciones) de un recalculo de calidad ante un fallo pasajero de la base.
_REINTENTOS_CALIDAD = 2


@app.task(
    name="recalcular_calidad_imile",
    retry=_ReintentoImportacion(max_attempts=_REINTENTOS_CALIDAD, wait=_ESPERA_REINTENTO_S),
)
def recalcular_calidad_imile(cuenta_id: str, dia: str) -> None:
    """Reemplaza los hallazgos de calidad de (cuenta, día de Bogotá) con `recalcular_dia`.

    Como en la importación, solo sale `FalloImportacion` con el código (lanzado fuera del `except`, sin
    encadenar): reglas inválidas en el contrato → REGLAS_CONTRATO_INVALIDAS, sin reintento.
    """

    def recalcular() -> None:
        with SessionLocal() as s:
            calidad_servicio.recalcular_dia(s, uuid.UUID(cuenta_id), date.fromisoformat(dia))

    _, fallo = _sin_valores(recalcular)
    if fallo is not None:
        raise fallo


def encolar_recalculo(cuenta_id: uuid.UUID, dias: Iterable[date]) -> int:
    """Encola un `recalcular_calidad_imile` por día y devuelve cuántos encoló.

    `lock` y `queueing_lock` = `calidad:{cuenta}:{día}`: un día ya en cola no se duplica (AlreadyEnqueued se
    ignora) y dos recalculos del mismo día no corren a la vez. Uno por uno: un AlreadyEnqueued en un lote
    revertiría el lote entero. Síncrono: lo llaman tareas síncronas del worker (defer desde su hilo).
    """
    encolados = 0
    for dia in dias:
        k = f"calidad:{cuenta_id}:{dia.isoformat()}"
        try:
            recalcular_calidad_imile.configure(lock=k, queueing_lock=k).defer(
                cuenta_id=str(cuenta_id), dia=dia.isoformat()
            )
        except AlreadyEnqueued:
            continue
        encolados += 1
    return encolados


def _encadenar_calidad(importacion_id: uuid.UUID) -> None:
    """Encola el recalculo de los días que tocó la importación; nunca falla (Pitfall 6).

    Un error se reporta a Sentry solo con el nombre de su tipo; el periódico `revisar_calidad` repara el día.
    """
    try:
        with SessionLocal() as s:
            cuenta, dias = calidad_servicio.dias_afectados(s, importacion_id)
        encolar_recalculo(cuenta, dias)
    except Exception as e:
        sentry_sdk.capture_message(
            f"calidad: no se pudo encolar el recalculo ({type(e).__name__})", level="warning"
        )


@app.periodic(cron="*/15 * * * *")
@app.task(name="revisar_calidad", queueing_lock="revisar_calidad", pass_context=True)
def revisar_calidad(context: procrastinate.JobContext, timestamp: int) -> None:
    """Reconciliación de D-11: encola los (cuenta, día) cuyo cálculo falta o quedó desactualizado.

    `dias_por_revisar` compara la huella de los umbrales efectivos y la marca de agua de cada día (entregas,
    llegadas de esos envíos y su mayor hora_servidor) con lo registrado en `app.calculos_calidad` (ADR-015),
    así que repara un cambio de umbrales por SQL o migración, un encolado perdido tras una importación de
    entregas o de llegadas (una llegada tardía cambia MUNICIPIO_DISTINTO) y entregas nuevas en un día ya
    calculado. No recorre toda la historia: de cada cuenta mira los eventos con hora_servidor desde su marca
    más reciente menos `MARGEN_REVISION` (completa si no tiene cálculos o si cambiaron sus umbrales). Cuando
    2.1 agregue la edición de contratos, podrá llamar `encolar_recalculo` directamente. Un error sale solo con
    su código (`FalloImportacion`).
    """

    def revisar() -> None:
        with SessionLocal() as s:
            pendientes = calidad_servicio.dias_por_revisar(s)
        for cuenta, dias in pendientes.items():
            encolar_recalculo(cuenta, dias)

    _, fallo = _sin_valores(revisar)
    if fallo is not None:
        raise fallo


# --- cargos de liquidación (D-03 de 1.4, ADR-015) ---------------------------------------------------------


@app.task(
    name="generar_cargos",
    retry=_ReintentoImportacion(max_attempts=_REINTENTOS_CALIDAD, wait=_ESPERA_REINTENTO_S),
)
def generar_cargos(cuenta_id: str) -> None:
    """Genera los cargos que faltan de la cuenta con `generar_cargos_cuenta` (idempotente).

    Solo crea equivalencias PENDIENTE y cargos de DA confirmados con tarifa vigente; nunca reversa (las
    anulaciones son acciones de usuario, Pitfall 1). Un error sale solo con su código (`FalloImportacion`).
    """

    def generar() -> None:
        with SessionLocal() as s:
            cargos_servicio.generar_cargos_cuenta(s, uuid.UUID(cuenta_id))

    _, fallo = _sin_valores(generar)
    if fallo is not None:
        raise fallo


def _generar_cargos_de(cuenta_id: uuid.UUID) -> JobDeferrer:
    k = f"cargos:{cuenta_id}"
    return generar_cargos.configure(lock=k, queueing_lock=k)


def encolar_cargos(cuenta_id: uuid.UUID) -> bool:
    """Encola `generar_cargos` de la cuenta; True si encoló.

    `lock` y `queueing_lock` = `cargos:{cuenta}`: una cuenta ya en cola no se duplica (AlreadyEnqueued no es
    error) y dos generaciones de la misma cuenta no corren a la vez. Síncrono, como `encolar_recalculo`: solo
    para las tareas del worker; la API usa `encolar_cargos_async`.
    """
    try:
        _generar_cargos_de(cuenta_id).defer(cuenta_id=str(cuenta_id))
    except AlreadyEnqueued:
        return False
    return True


async def encolar_cargos_async(cuenta_id: uuid.UUID) -> bool:
    """`encolar_cargos` para la API: encola en el bucle donde el lifespan abrió el pool (como
    `encolar_importacion`). Un `defer` síncrono desde el hilo de una ruta usaría el pool desde otro bucle."""
    try:
        await _generar_cargos_de(cuenta_id).defer_async(cuenta_id=str(cuenta_id))
    except AlreadyEnqueued:
        return False
    return True


def _encadenar_cargos(importacion_id: uuid.UUID) -> None:
    """Encola la generación de cargos de la cuenta de la importación; nunca falla (Pitfall 6).

    Un error se reporta a Sentry solo con el nombre de su tipo; el periódico `reconciliar_cargos` lo repara.
    """
    try:
        with SessionLocal() as s:
            cuenta = calidad_servicio.cuenta_de_importacion(s, importacion_id)
        encolar_cargos(cuenta)
    except Exception as e:
        sentry_sdk.capture_message(
            f"liquidacion: no se pudo encolar la generación de cargos ({type(e).__name__})", level="warning"
        )


@app.periodic(cron="*/15 * * * *")
@app.task(name="reconciliar_cargos", queueing_lock="reconciliar_cargos", pass_context=True)
def reconciliar_cargos(context: procrastinate.JobContext, timestamp: int) -> None:
    """Reconciliación de D-03: encola `generar_cargos` de cada cuenta con entregas IMILE.

    Repara un encolado perdido tras una importación y genera los cargos que quedaron listos al confirmar una
    equivalencia o crear una tarifa. Job aparte de `revisar_calidad` para separar responsabilidades y fallos.
    Un error sale solo con su código (`FalloImportacion`).
    """

    def reconciliar() -> None:
        with SessionLocal() as s:
            cuentas = cargos_servicio.cuentas_por_reconciliar(s)
        for cuenta in cuentas:
            encolar_cargos(cuenta)

    _, fallo = _sin_valores(reconciliar)
    if fallo is not None:
        raise fallo


# --- actas de recepción y su correo (D-11..D-13 de 2.3) ---------------------------------------------------


async def encolar_acta(acta_id: uuid.UUID) -> None:
    """Encola el job del acta; llamar después del commit. (Se completa en la tarea 2 del plan 13.)"""
    raise NotImplementedError


async def encolar_notificacion_async(notificacion_id: uuid.UUID) -> bool:
    """Encola el envío de la notificación desde la API. (Se completa en la tarea 2 del plan 13.)"""
    raise NotImplementedError


# Fase 4+: procesar_evidencia, generar_acta, reporte_diario, notificar
