import logging
import uuid
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime

import procrastinate
import sentry_sdk
from procrastinate.exceptions import AlreadyEnqueued
from procrastinate.jobs import Job, JobDeferrer
from procrastinate.retry import RetryDecision
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.correo import ProveedorCorreoNoDisponible, transporte_configurado
from app.core.db import SessionLocal, conexion_caida, fijar_contexto
from app.core.errors import ErrorDominio
from app.core.observabilidad import iniciar_sentry
from app.modules.conectores.imile import calidad_servicio
from app.modules.conectores.imile.errores import StorageNoConfigurado, StorageNoDisponible
from app.modules.conectores.imile.servicio import COMPLETADAS, marcar_fallida, procesar_importacion
from app.modules.cruce import archivos as cruce_archivos
from app.modules.cruce import barrido, vigente
from app.modules.cruce import medicion as cruce
from app.modules.devoluciones import lotes as lotes_devolucion
from app.modules.envios.plazos import BOGOTA
from app.modules.liquidacion import cargos_servicio
from app.modules.recepcion import actas, notificaciones, relaciones
from app.modules.reportes import archivo, diario
from app.modules.reportes.errores import IntegridadReporte
from app.modules.tarifas import completar

_log = logging.getLogger(__name__)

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
    """Fallo pasajero de infraestructura: Storage caído o sin configurar, proveedor de correo caído, base
    caída o conexión perdida."""
    if isinstance(e, FalloImportacion):
        return e.reintentable
    pasajeros = StorageNoDisponible | StorageNoConfigurado | ProveedorCorreoNoDisponible
    return isinstance(e, pasajeros) or conexion_caida(e)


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
    de los días afectados (D-11) y la generación de cargos de su cuenta (D-03 de 1.4). La lectura de su
    original para el cruce (D-06 de 4.4) se encola también si queda FALLIDA. Un fallo al encolar no cambia
    el resultado de la importación (Pitfall 6).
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
        _encadenar_cruce(id_)  # también FALLIDA: el cruce compara todos los archivos (ADR-038 §1)
        return
    if not fallo.reintentable or context.job.attempts + 1 >= MAX_INTENTOS_IMPORTACION:
        with SessionLocal() as s2:
            marcar_fallida(s2, id_, fallo.codigo)
        _encadenar_cruce(id_)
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


# --- cruce diario (D-06 de 4.4, ADR-038) ------------------------------------------------------------------

#: Menor que la de las demás tareas (0): cargar dos meses no puede frenar importaciones ni correos.
PRIORIDAD_CRUCE = -10
#: Días que el barrido encola como mucho en cada vuelta.
DIAS_POR_VUELTA = 200


@app.task(
    name="leer_archivo_cruce",
    priority=PRIORIDAD_CRUCE,
    retry=_ReintentoImportacion(max_attempts=_REINTENTOS_CALIDAD, wait=_ESPERA_REINTENTO_S),
)
def leer_archivo_cruce(importacion_id: str) -> None:
    """Relee el original de la importación (`cruce.archivos.leer_archivo`) y, confirmado, encola la medición
    de cada día que afecta. Repetirlo no duplica nada. Un error sale solo con su código
    (`FalloImportacion`)."""
    id_ = uuid.UUID(importacion_id)

    def leer() -> None:
        with SessionLocal() as s:
            fijar_contexto(s, None)
            leido = cruce_archivos.leer_archivo(s, id_)
            s.commit()
        for dia in leido.dias:
            encolar_medicion(leido.cuenta_id, dia, f"ARCHIVO_{leido.tipo}")

    _, fallo = _sin_valores(leer)
    if fallo is not None:
        raise fallo


@app.task(
    name="medir_cruce",
    priority=PRIORIDAD_CRUCE,
    retry=_ReintentoImportacion(max_attempts=_REINTENTOS_CALIDAD, wait=_ESPERA_REINTENTO_S),
)
def medir_cruce(cuenta_id: str, dia: str, motivo: str) -> None:
    """Mide (cuenta, día de Bogotá) sobre una sola foto de la base. Sin cambios, no agrega medición. Un error
    sale solo con su código (`FalloImportacion`)."""

    def medir() -> None:
        with diario.sesion_de_foto() as s:
            cruce.medir_dia(s, uuid.UUID(cuenta_id), date.fromisoformat(dia), motivo=motivo)
        # Siempre, aunque la medición no cambie: un reintento recupera el logro que no se alcanzó a guardar.
        with SessionLocal() as s:
            fijar_contexto(s, None)
            cruce.guardar_logro(s, uuid.UUID(cuenta_id), midiendo=True)
            s.commit()

    _, fallo = _sin_valores(medir)
    if fallo is not None:
        raise fallo


def _medir_cruce_de(cuenta_id: uuid.UUID, dia: date) -> JobDeferrer:
    return medir_cruce.configure(
        lock=vigente.llave_cuenta(cuenta_id), queueing_lock=vigente.llave_dia(cuenta_id, dia)
    )


def encolar_medicion(cuenta_id: uuid.UUID, dia: date, motivo: str) -> bool:
    """Encola `medir_cruce`; True si encoló.

    Un día ya en cola no se duplica y de cada cuenta se mide un día a la vez. Síncrono, como
    `encolar_cargos`: solo para las tareas del worker; la API usa `encolar_medicion_async`.
    """
    try:
        _medir_cruce_de(cuenta_id, dia).defer(cuenta_id=str(cuenta_id), dia=dia.isoformat(), motivo=motivo)
    except AlreadyEnqueued:
        return False
    return True


async def encolar_medicion_async(cuenta_id: uuid.UUID, dia: date, motivo: str) -> bool:
    """`encolar_medicion` para la API (como `encolar_cargos_async`)."""
    try:
        await _medir_cruce_de(cuenta_id, dia).defer_async(
            cuenta_id=str(cuenta_id), dia=dia.isoformat(), motivo=motivo
        )
    except AlreadyEnqueued:
        return False
    return True


def _encadenar_cruce(importacion_id: uuid.UUID) -> None:
    """Encola la lectura del original para el cruce; nunca falla (Pitfall 6).

    Un error se reporta a Sentry solo con el nombre de su tipo; el periódico `revisar_cruces` lo repara.
    """
    k = f"cruce_archivo:{importacion_id}"
    try:
        leer_archivo_cruce.configure(lock=k, queueing_lock=k).defer(importacion_id=str(importacion_id))
    except AlreadyEnqueued:
        pass
    except Exception as e:
        sentry_sdk.capture_message(
            f"cruce: no se pudo encolar la lectura del original ({type(e).__name__})", level="warning"
        )


@app.periodic(cron="*/15 * * * *")
@app.task(name="revisar_cruces", queueing_lock="revisar_cruces")
def revisar_cruces(timestamp: int) -> int:
    """Reconciliación del cruce (`cruce.barrido`): encola los originales sin leer y los días por medir, a lo
    sumo `DIAS_POR_VUELTA`: ayer y luego los más antiguos. Devuelve cuántos dejó para la vuelta siguiente.
    La marca avanza después de encolar. Un error sale solo con su código (`FalloImportacion`).

    La hora es la PROGRAMADA del periódico: un día entra pasada su medianoche de Bogotá.
    """
    ahora = datetime.fromtimestamp(timestamp, UTC)

    def revisar() -> int:
        with SessionLocal() as s:
            importaciones = barrido.importaciones_por_leer(s, ahora)
            dias = barrido.dias_por_medir(s, ahora)
        for importacion_id in importaciones:
            _encadenar_cruce(importacion_id)
        tanda, resto = dias[:DIAS_POR_VUELTA], dias[DIAS_POR_VUELTA:]
        for p in tanda:
            encolar_medicion(p.cuenta_id, p.dia, p.motivo)
        with SessionLocal() as s:
            barrido.marcar(s, ahora, tanda, resto)
            s.commit()
        return len(resto)

    dejados, fallo = _sin_valores(revisar)
    if fallo is not None:
        raise fallo
    if dejados:
        _log.info("cruce: %s días quedan para la vuelta siguiente", dejados)
    return dejados or 0


# --- actas de recepción y su correo (D-11..D-13 de 2.3) ---------------------------------------------------


#: Reintentos (no ejecuciones) de procrastinate para los jobs del acta ante un fallo pasajero.
_REINTENTOS_ACTA = MAX_INTENTOS_IMPORTACION - 1


@app.task(
    name="procesar_acta",
    retry=_ReintentoImportacion(max_attempts=_REINTENTOS_ACTA, wait=_ESPERA_REINTENTO_S),
)
def procesar_acta(acta_id: str) -> None:
    """RECEPCION_CERRADA por envío y PDF del acta (`actas.procesar_acta`, reanudable); al terminar encola el
    envío de cada notificación PENDIENTE del acta. Un error sale solo con su código (`FalloImportacion`); el
    reintento retoma donde quedó (los cierres confirmados son duplicados y el PDF se fija una vez).
    """

    def procesar() -> list[uuid.UUID]:
        with SessionLocal() as s:
            return actas.procesar_acta(s, uuid.UUID(acta_id))

    pendientes, fallo = _sin_valores(procesar)
    if fallo is not None:
        raise fallo
    _encadenar_notificaciones(pendientes or [])


async def encolar_acta(acta_id: uuid.UUID) -> None:
    """Encola el job del acta; llamar después del commit (Pitfall 5). Encolar dos veces no duplica el job."""
    lock = f"acta:{acta_id}"
    try:
        await procesar_acta.configure(lock=lock, queueing_lock=lock).defer_async(acta_id=str(acta_id))
    except AlreadyEnqueued:
        pass


def encolar_acta_sync(acta_id: uuid.UUID) -> bool:
    """`encolar_acta` para las tareas del worker; True si encoló (una ya en cola no se duplica)."""
    lock = f"acta:{acta_id}"
    try:
        procesar_acta.configure(lock=lock, queueing_lock=lock).defer(acta_id=str(acta_id))
    except AlreadyEnqueued:
        return False
    return True


@app.periodic(cron="*/10 * * * *")
@app.task(name="reconciliar_actas", queueing_lock="reconciliar_actas")
def reconciliar_actas(timestamp: int) -> None:
    """Vuelve a encolar `procesar_acta` de las actas que siguen sin PDF (ME-04: un encolado perdido tras el
    commit del cierre o un job que agotó sus reintentos) o con cierres de envío pendientes (ME-07: quien
    cerró perdió el permiso). Un acta que Storage rechaza (STORAGE_RECHAZADO) o cuyo actor sigue sin permiso
    vuelve a avisar a Sentry en cada pasada: no queda en silencio."""
    ahora = datetime.fromtimestamp(timestamp, UTC)

    def pendientes() -> list[uuid.UUID]:
        with SessionLocal() as s:
            return actas.actas_sin_procesar(s, ahora=ahora)

    ids, fallo = _sin_valores(pendientes)
    if fallo is not None:
        raise fallo
    for acta_id in ids or []:
        encolar_acta_sync(acta_id)


@app.task(
    name="enviar_notificacion",
    retry=_ReintentoImportacion(max_attempts=_REINTENTOS_ACTA, wait=_ESPERA_REINTENTO_S),
)
def enviar_notificacion(notificacion_id: str) -> None:
    """Un intento de envío del correo del acta (`notificaciones.enviar`), con el transporte configurado.

    La hora real es el hecho del envío (arranca el plazo de 24 h), así que es el único punto del ciclo que lee
    el reloj. Los reintentos del proveedor los lleva la notificación (`siguiente_intento_en`) y los encola
    `reintentar_notificaciones`; aquí solo sale `FalloImportacion` con el código, nunca destinatarios ni
    claves.
    """

    def enviar() -> None:
        with SessionLocal() as s:
            notificaciones.enviar(
                s, uuid.UUID(notificacion_id), transporte=transporte_configurado(), ahora=datetime.now(UTC)
            )

    _, fallo = _sin_valores(enviar)
    if fallo is not None:
        raise fallo


def _enviar_notificacion_de(notificacion_id: uuid.UUID) -> JobDeferrer:
    k = f"notificacion:{notificacion_id}"
    return enviar_notificacion.configure(lock=k, queueing_lock=k)


def encolar_notificacion(notificacion_id: uuid.UUID) -> bool:
    """Encola el envío de la notificación; True si encoló (una ya en cola no se duplica). Síncrono, para las
    tareas del worker; la API usa `encolar_notificacion_async`."""
    try:
        _enviar_notificacion_de(notificacion_id).defer(notificacion_id=str(notificacion_id))
    except AlreadyEnqueued:
        return False
    return True


async def encolar_notificacion_async(notificacion_id: uuid.UUID) -> bool:
    """`encolar_notificacion` para la API (reenvío), en el bucle donde el lifespan abrió el pool."""
    try:
        await _enviar_notificacion_de(notificacion_id).defer_async(notificacion_id=str(notificacion_id))
    except AlreadyEnqueued:
        return False
    return True


def _encadenar_notificaciones(
    ids: Iterable[uuid.UUID], aviso: str = "recepcion: no se pudo encolar el envío del acta"
) -> None:
    """Encola el envío de cada notificación; nunca falla (Pitfall 6): `reintentar_notificaciones` repara un
    encolado perdido. Un error se reporta a Sentry con `aviso` (dice de qué es; por omisión, del acta) y el
    nombre de su tipo."""
    try:
        for nid in ids:
            encolar_notificacion(nid)
    except Exception as e:
        sentry_sdk.capture_message(f"{aviso} ({type(e).__name__})", level="warning")


@app.periodic(cron="*/5 * * * *")
@app.task(name="reintentar_notificaciones", queueing_lock="reintentar_notificaciones")
def reintentar_notificaciones(timestamp: int) -> None:
    """Encola el envío de las notificaciones PENDIENTE cuya espera ya pasó a la hora programada."""
    ahora = datetime.fromtimestamp(timestamp, UTC)

    def pendientes() -> list[uuid.UUID]:
        with SessionLocal() as s:
            return notificaciones.reintentar_pendientes(s, ahora=ahora)

    ids, fallo = _sin_valores(pendientes)
    if fallo is not None:
        raise fallo
    for nid in ids or []:
        encolar_notificacion(nid)


@app.periodic(cron="*/5 * * * *")
@app.task(name="aceptar_actas", queueing_lock="aceptar_actas")
def aceptar_actas(timestamp: int) -> None:
    """Aceptación tácita (D-12): las actas EMITIDA cuyo plazo venció a la hora PROGRAMADA del periódico (no la
    real, que es igual o posterior: nunca acepta antes de las 24 h). Un UPDATE idempotente."""
    ahora = datetime.fromtimestamp(timestamp, UTC)

    def aceptar() -> int:
        with SessionLocal() as s:
            return actas.aceptar_vencidas(s, ahora=ahora)

    _, fallo = _sin_valores(aceptar)
    if fallo is not None:
        raise fallo


# --- PDF del acta de devolución (D-10 de 4.1) ------------------------------------------------------------


@app.task(
    name="procesar_lote_devolucion",
    retry=_ReintentoImportacion(max_attempts=_REINTENTOS_ACTA, wait=_ESPERA_REINTENTO_S),
)
def procesar_lote_devolucion(lote_id: str) -> None:
    """PDF del acta del lote (`lotes.procesar_lote`, se fija una vez) y envío de cada notificación PENDIENTE
    del lote. Un error sale solo con su código (`FalloImportacion`)."""

    def procesar() -> list[uuid.UUID]:
        with SessionLocal() as s:
            return lotes_devolucion.procesar_lote(s, uuid.UUID(lote_id))

    pendientes, fallo = _sin_valores(procesar)
    if fallo is not None:
        raise fallo
    _encadenar_notificaciones(pendientes or [], "devoluciones: no se pudo encolar el envío del lote")


def _procesar_lote_de(lote_id: uuid.UUID) -> JobDeferrer:
    k = f"lote_devolucion:{lote_id}"
    return procesar_lote_devolucion.configure(lock=k, queueing_lock=k)


async def encolar_lote_devolucion(lote_id: uuid.UUID) -> None:
    """Encola el job del lote; llamar después del commit. Encolar dos veces no duplica el job."""
    try:
        await _procesar_lote_de(lote_id).defer_async(lote_id=str(lote_id))
    except AlreadyEnqueued:
        pass


def encolar_lote_devolucion_sync(lote_id: uuid.UUID) -> bool:
    """`encolar_lote_devolucion` para las tareas del worker; True si encoló (una ya en cola no se duplica)."""
    try:
        _procesar_lote_de(lote_id).defer(lote_id=str(lote_id))
    except AlreadyEnqueued:
        return False
    return True


@app.periodic(cron="*/10 * * * *")
@app.task(name="reconciliar_lotes_devolucion", queueing_lock="reconciliar_lotes_devolucion")
def reconciliar_lotes_devolucion(timestamp: int) -> None:
    """Vuelve a encolar `procesar_lote_devolucion` de los lotes cerrados que siguen sin PDF (T-4.1-31)."""
    ahora = datetime.fromtimestamp(timestamp, UTC)

    def pendientes() -> list[uuid.UUID]:
        with SessionLocal() as s:
            return lotes_devolucion.lotes_sin_pdf(s, ahora=ahora)

    ids, fallo = _sin_valores(pendientes)
    if fallo is not None:
        raise fallo
    for lote_id in ids or []:
        encolar_lote_devolucion_sync(lote_id)


# --- reporte diario (D-05, D-06, D-19 de 4.2, ADR-036) ---------------------------------------------------

#: Día de Bogotá en que este proceso ya avisó de los días que no se van a emitir.
_dia_avisado: date | None = None
#: Reportes que no coinciden con su huella: repetirlos no los arregla y este proceso no los vuelve a encolar.
_reportes_no_integros: set[uuid.UUID] = set()


@app.periodic(cron="*/10 * * * *")
@app.task(name="reconciliar_reportes_diarios", queueing_lock="reconciliar_reportes_diarios")
def reconciliar_reportes_diarios(timestamp: int) -> None:
    """Encola lo que falta del reporte diario: la emisión de cada (cuenta, día), desde las 07:00 de Bogotá, y
    el proceso de los reportes a medias (sin Excel o sin reconteo), a cualquier hora. El correo sin encolar lo
    repara `reintentar_notificaciones`.

    La hora es la PROGRAMADA del periódico. No es un cron de las 7:00 (D-06): barre la tabla, así un reinicio
    o un despliegue no pierden el día; la garantía de un reporte por cuenta y día la da la base.
    """
    ahora = datetime.fromtimestamp(timestamp, UTC)

    def revisar() -> tuple[list[tuple[uuid.UUID, date]], list[uuid.UUID]]:
        with SessionLocal() as s:
            fijar_contexto(s, None)
            emisiones = diario.por_emitir(s, ahora=ahora)
            a_medias = archivo.reportes_sin_excel(s, ahora=ahora) + diario.sin_reconteo(s, ahora=ahora)
            _avisar_dias_perdidos(s, ahora)
        return emisiones, list(dict.fromkeys(a_medias))

    hallado, fallo = _sin_valores(revisar)
    if fallo is not None:
        raise fallo
    emisiones, a_medias = hallado or ([], [])
    for cuenta, dia in emisiones:  # del día más viejo al más nuevo
        encolar_emision(cuenta, dia)
    for reporte_id in a_medias:
        if reporte_id not in _reportes_no_integros:
            encolar_reporte(reporte_id)


def _avisar_dias_perdidos(s: Session, ahora: datetime) -> None:
    """D-19: los últimos días de cuentas apagadas que ya pasaron el plazo de recuperación. Una vez por día de
    Bogotá y proceso, desde las 07:00, solo con el conteo."""
    global _dia_avisado
    local = ahora.astimezone(BOGOTA)
    if local.hour < diario.HORA_REPORTE or _dia_avisado == local.date():
        return
    if perdidos := diario.dias_perdidos(s, ahora=ahora):
        sentry_sdk.capture_message(
            f"reportes: días que ya no se van a emitir: {perdidos}",
            level="warning",
            fingerprint=["reportes-dias-perdidos"],
        )
        _dia_avisado = local.date()


@app.task(
    name="emitir_reporte_diario",
    retry=_ReintentoImportacion(max_attempts=_REINTENTOS_ACTA, wait=_ESPERA_REINTENTO_S),
)
def emitir_reporte_diario(cuenta_id: str, dia: str) -> None:
    """Congela el reporte de (cuenta, día) con la hora de la base y, confirmado, encola
    `procesar_reporte_diario`. Repetirlo no crea otro reporte ni otro correo. Un error sale solo con su código
    (`FalloImportacion`); una colisión con otra emisión es pasajera y se reintenta."""

    def emitir() -> None:
        with diario.sesion_de_foto() as s:
            emision = diario.emitir(
                s, uuid.UUID(cuenta_id), date.fromisoformat(dia), ahora=diario.hora_de_la_base(s)
            )
        if emision is not None:  # después del commit de la foto
            encolar_reporte(emision.reporte_id)

    _, fallo = _sin_valores(emitir)
    if fallo is not None:
        raise fallo


def encolar_emision(cuenta_id: uuid.UUID, dia: date) -> bool:
    """Encola `emitir_reporte_diario`; True si encoló.

    `queueing_lock` por cuenta y día: no se duplica. `lock` por cuenta: dos días de una cuenta nunca se
    emiten a la vez (chocarían en los eventos informados, un error que no se reintenta).
    """
    cuenta = f"reporte_diario:{cuenta_id}"
    try:
        emitir_reporte_diario.configure(lock=cuenta, queueing_lock=f"{cuenta}:{dia.isoformat()}").defer(
            cuenta_id=str(cuenta_id), dia=dia.isoformat()
        )
    except AlreadyEnqueued:
        return False
    return True


@app.task(
    name="procesar_reporte_diario",
    retry=_ReintentoImportacion(max_attempts=_REINTENTOS_ACTA, wait=_ESPERA_REINTENTO_S),
)
def procesar_reporte_diario(reporte_id: str) -> None:
    """Guarda el Excel del reporte (`archivo.procesar_reporte`), encola sus correos PENDIENTE y completa el
    reconteo si falta. Reanudable. Un error sale solo con su código (`FalloImportacion`)."""
    id_ = uuid.UUID(reporte_id)

    def procesar() -> list[uuid.UUID]:
        with SessionLocal() as s:
            return archivo.procesar_reporte(s, id_)

    def recontar() -> None:
        with diario.sesion_de_foto() as s:
            diario.recontar_pendiente(s, id_)

    pendientes, fallo = _sin_valores(procesar)
    if fallo is not None:
        if fallo.codigo == IntegridadReporte().codigo:  # `procesar_reporte` no avisa: se avisa aquí
            _reportes_no_integros.add(id_)
            sentry_sdk.capture_message(
                "reportes: el reporte no coincide con su huella",
                level="error",
                tags={"reporte_id": reporte_id},
            )
        raise fallo
    _encadenar_notificaciones(pendientes or [], "reportes: no se pudo encolar el envío del reporte")
    _, fallo = _sin_valores(recontar)
    if fallo is not None:
        raise fallo


def encolar_reporte(reporte_id: uuid.UUID) -> bool:
    """Encola `procesar_reporte_diario`; True si encoló (uno ya en cola no se duplica)."""
    k = f"procesar_reporte_diario:{reporte_id}"
    try:
        procesar_reporte_diario.configure(lock=k, queueing_lock=k).defer(reporte_id=str(reporte_id))
    except AlreadyEnqueued:
        return False
    return True


# --- precios que faltan (D-21 de 5.1, ADR-040 §10) ---------------------------------------------------------


@app.periodic(cron="*/10 * * * *")
@app.task(name="completar_precios", queueing_lock="completar_precios")
def completar_precios(timestamp: int) -> None:
    """Un lote de los envíos sin precio que ya lo pueden tener (`completar.completar`): los que creó o recibió
    la API anterior durante un despliegue. Así se completa prod, sin paso manual. Lo que quede, en la vuelta
    siguiente."""

    def completar_lote() -> int:
        with SessionLocal() as s:
            fijar_contexto(s, None)
            return completar.completar(s)

    _, fallo = _sin_valores(completar_lote)
    if fallo is not None:
        raise fallo


# Evidencias y demás jobs llegan con sus fases; el acta y su correo siguen ADR-024 y ADR-025.
