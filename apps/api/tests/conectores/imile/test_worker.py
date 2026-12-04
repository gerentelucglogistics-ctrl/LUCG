"""Job `procesar_importacion_imile`: reintentos, FALLIDA en el último intento, locks y jobs atascados (D-01).

Las pruebas con el worker real confirman datos de verdad (app.eventos no admite DELETE): cuentas y guías
únicas.
"""

import uuid
from types import SimpleNamespace
from typing import Any, cast

import pytest
from procrastinate import JobContext
from procrastinate.jobs import Job
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.jobs import worker
from app.jobs.worker import FalloImportacion, encolar_importacion, procesar_importacion_imile
from app.jobs.worker import app as worker_app
from app.modules.conectores.imile import lectura, servicio
from app.modules.conectores.imile.columnas import LL_GUIA
from app.modules.conectores.imile.errores import (
    ImportacionNoEncontrada,
    StorageNoConfigurado,
    StorageNoDisponible,
)
from tests.conectores.imile.conftest import fixture_bytes, hacer_libro

# --- con base y worker reales -------------------------------------------------------------------------


def _libro_llegada_unico(n: int) -> bytes:
    """`n` filas de la fixture de llegada con guías únicas (no chocan con lo ya confirmado en la base)."""
    _, filas = lectura.leer(fixture_bytes("llegada.xlsx"))
    cabecera = list(filas[0].valores)
    datos = []
    for fila in filas[:n]:
        valores = dict(fila.valores)
        valores[LL_GUIA] = f"WRK{uuid.uuid4().hex[:12].upper()}"
        datos.append([valores.get(c) for c in cabecera])
    return hacer_libro(cabecera, datos)


def _crear(cuenta: uuid.UUID, filas: int = 2) -> uuid.UUID:
    with SessionLocal() as s:
        creada = servicio.crear_importacion(
            s,
            cuenta_id=cuenta,
            datos=_libro_llegada_unico(filas),
            nombre_archivo="llegada.xlsx",
            origen="CLI",
            principal=None,
            clave=None,
        )
    assert creada.encolar is True
    return creada.importacion.id


def _importacion(engine: Engine, importacion_id: uuid.UUID) -> dict[str, Any]:
    with engine.connect() as con:
        fila = con.execute(
            text("select * from app.importaciones where id = :id"), {"id": importacion_id}
        ).mappings()
        return dict(fila.one())


def _jobs(engine: Engine, lock: str) -> list[dict[str, Any]]:
    with engine.connect() as con:
        sql = "select id, status, attempts from procrastinate_jobs where queueing_lock = :l or lock = :l"
        return [dict(f) for f in con.execute(text(sql), {"l": lock}).mappings()]


async def test_worker_procesa_la_importacion_hasta_completada(
    clave_servicio: str, cuenta_confirmada: uuid.UUID, engine_admin: Engine
) -> None:
    importacion_id = _crear(cuenta_confirmada)

    async with worker_app.open_async():
        await encolar_importacion(importacion_id)
        await worker_app.run_worker_async(queues=["default"], wait=False)

    jobs = _jobs(engine_admin, f"importacion:{importacion_id}")
    assert [j["status"] for j in jobs] == ["succeeded"]
    imp = _importacion(engine_admin, importacion_id)
    assert imp["estado"] == "COMPLETADA"
    assert imp["creadas"] == 2
    assert imp["filas_total"] == 2


async def test_encolar_dos_veces_deja_un_solo_job(
    clave_servicio: str, cuenta_confirmada: uuid.UUID, engine_admin: Engine
) -> None:
    importacion_id = _crear(cuenta_confirmada, filas=1)

    async with worker_app.open_async():
        await encolar_importacion(importacion_id)
        await encolar_importacion(importacion_id)  # AlreadyEnqueued se ignora
        assert len(_jobs(engine_admin, f"importacion:{importacion_id}")) == 1
        # El job no queda en cola: se procesa aquí.
        await worker_app.run_worker_async(queues=["default"], wait=False)

    assert [j["status"] for j in _jobs(engine_admin, f"importacion:{importacion_id}")] == ["succeeded"]
    assert _importacion(engine_admin, importacion_id)["estado"] == "COMPLETADA"


async def test_importacion_inexistente_falla_sin_reintentos(engine_admin: Engine) -> None:
    inexistente = uuid.uuid4()

    async with worker_app.open_async():
        await encolar_importacion(inexistente)
        await worker_app.run_worker_async(queues=["default"], wait=False)

    jobs = _jobs(engine_admin, f"importacion:{inexistente}")
    assert [(j["status"], j["attempts"]) for j in jobs] == [("failed", 1)]


# --- unitarias: decisión de reintento y FALLIDA ---------------------------------------------------------


def _contexto(intentos_previos: int) -> JobContext:
    return cast(JobContext, SimpleNamespace(job=SimpleNamespace(attempts=intentos_previos)))


@pytest.fixture
def llamadas(monkeypatch: pytest.MonkeyPatch) -> list[tuple[uuid.UUID, str]]:
    registro: list[tuple[uuid.UUID, str]] = []
    monkeypatch.setattr(worker, "marcar_fallida", lambda _s, i, e: registro.append((i, e)))
    return registro


def _fallar_con(monkeypatch: pytest.MonkeyPatch, error: BaseException) -> None:
    def procesar(_s: Session, _id: uuid.UUID) -> None:
        raise error

    monkeypatch.setattr(worker, "procesar_importacion", procesar)


def test_ultimo_intento_marca_fallida_y_propaga(
    monkeypatch: pytest.MonkeyPatch, llamadas: list[tuple[uuid.UUID, str]]
) -> None:
    _fallar_con(monkeypatch, StorageNoDisponible())
    importacion_id = uuid.uuid4()
    ultimo = worker.MAX_INTENTOS_IMPORTACION - 1

    with pytest.raises(FalloImportacion, match=r"^STORAGE_NO_DISPONIBLE$"):
        procesar_importacion_imile.func(_contexto(ultimo), importacion_id=str(importacion_id))

    assert llamadas == [(importacion_id, "STORAGE_NO_DISPONIBLE")]


@pytest.mark.parametrize("intentos_previos", range(worker.MAX_INTENTOS_IMPORTACION - 1))
def test_intento_intermedio_propaga_sin_marcar_fallida(
    monkeypatch: pytest.MonkeyPatch, llamadas: list[tuple[uuid.UUID, str]], intentos_previos: int
) -> None:
    _fallar_con(monkeypatch, OperationalError("select 1", {}, Exception("caida")))

    with pytest.raises(FalloImportacion) as exc:
        procesar_importacion_imile.func(_contexto(intentos_previos), importacion_id=str(uuid.uuid4()))

    assert llamadas == []
    # Lo que ve procrastinate sigue siendo reintentable.
    estrategia = procesar_importacion_imile.retry_strategy
    assert estrategia is not None
    assert estrategia.get_retry_exception(exc.value, _job(intentos_previos)) is not None


def test_error_no_previsto_marca_fallida_en_el_primer_intento(
    monkeypatch: pytest.MonkeyPatch, llamadas: list[tuple[uuid.UUID, str]]
) -> None:
    _fallar_con(monkeypatch, ValueError("inesperado"))
    importacion_id = uuid.uuid4()

    with pytest.raises(FalloImportacion, match=r"^ValueError$"):
        procesar_importacion_imile.func(_contexto(0), importacion_id=str(importacion_id))

    assert llamadas == [(importacion_id, "ValueError")]


def test_la_excepcion_propagada_no_lleva_valores_ni_encadena_el_original(
    monkeypatch: pytest.MonkeyPatch, llamadas: list[tuple[uuid.UUID, str]]
) -> None:
    """Pasa a Sentry: ni `[parameters: ...]` de SQLAlchemy ni el original como causa o contexto."""
    original = DBAPIError(
        "insert into app.eventos values (%(p)s)", {"p": "Juana Pérez 7.88,-76.62"}, Exception("restricción")
    )
    _fallar_con(monkeypatch, original)

    with pytest.raises(FalloImportacion) as exc:
        procesar_importacion_imile.func(_contexto(0), importacion_id=str(uuid.uuid4()))

    assert str(exc.value) == "DBAPIError"
    assert exc.value.__cause__ is None
    assert exc.value.__context__ is None
    assert "Juana" not in repr(exc.value)
    assert not exc.value.reintentable
    assert len(llamadas) == 1


def test_importacion_no_encontrada_no_se_reintenta(
    monkeypatch: pytest.MonkeyPatch, llamadas: list[tuple[uuid.UUID, str]]
) -> None:
    _fallar_con(monkeypatch, ImportacionNoEncontrada())
    importacion_id = uuid.uuid4()

    with pytest.raises(FalloImportacion, match=r"^IMPORTACION_NO_ENCONTRADA$"):
        procesar_importacion_imile.func(_contexto(0), importacion_id=str(importacion_id))

    assert llamadas == [(importacion_id, "IMPORTACION_NO_ENCONTRADA")]


def _job(intentos_previos: int) -> Job:
    return cast(Job, SimpleNamespace(attempts=intentos_previos))


_INVALIDADA = DBAPIError("select 1", {}, Exception("conexión perdida"), connection_invalidated=True)


@pytest.mark.parametrize(
    ("error", "reintenta"),
    [
        (StorageNoDisponible(), True),
        (StorageNoConfigurado(), True),
        (OperationalError("select 1", {}, Exception("caida")), True),
        (_INVALIDADA, True),
        (DBAPIError("select 1", {}, Exception("restricción")), False),
        (ImportacionNoEncontrada(), False),
        (ValueError("x"), False),
        (FalloImportacion("STORAGE_NO_DISPONIBLE", reintentable=True), True),
        (FalloImportacion("ValueError", reintentable=False), False),
    ],
)
def test_estrategia_de_reintento(error: BaseException, reintenta: bool) -> None:
    estrategia = procesar_importacion_imile.retry_strategy
    assert estrategia is not None
    assert worker.es_reintentable(error) is reintenta
    assert (estrategia.get_retry_exception(error, _job(0)) is not None) is reintenta


def test_reintenta_hasta_el_maximo_de_intentos() -> None:
    estrategia = procesar_importacion_imile.retry_strategy
    assert estrategia is not None
    error = StorageNoDisponible()
    decisiones = [
        estrategia.get_retry_exception(error, _job(n)) is not None
        for n in range(worker.MAX_INTENTOS_IMPORTACION)
    ]
    # Ejecuciones 1 y 2 reintentan; la 3.ª (la última) no: ahí la tarea ya marcó FALLIDA.
    assert decisiones == [True] * (worker.MAX_INTENTOS_IMPORTACION - 1) + [False]


# --- jobs atascados ---------------------------------------------------------------------------------------


def test_retry_stalled_jobs_es_periodica() -> None:
    periodicas = {p.task.name: p for p in worker_app.periodic_registry.periodic_tasks.values()}
    assert periodicas["retry_stalled_jobs"].cron == "*/10 * * * *"
    assert worker.retry_stalled_jobs.queueing_lock == "retry_stalled_jobs"


async def test_retry_stalled_jobs_reintenta_los_atascados() -> None:
    atascados = [object(), object()]
    reintentados: list[object] = []

    async def get_stalled_jobs() -> list[object]:
        return atascados

    async def retry_job(job: object) -> None:
        reintentados.append(job)

    gestor = SimpleNamespace(get_stalled_jobs=get_stalled_jobs, retry_job=retry_job)
    contexto = cast(JobContext, SimpleNamespace(app=SimpleNamespace(job_manager=gestor)))
    await worker.retry_stalled_jobs.func(contexto, timestamp=0)
    assert reintentados == atascados
