"""Job `procesar_importacion_imile`: reintentos, FALLIDA en el último intento, locks y jobs atascados (D-01).

Las pruebas con el worker real confirman datos de verdad (app.eventos no admite DELETE): cuentas y guías
únicas.
"""

import uuid
from datetime import date
from types import SimpleNamespace
from typing import Any, cast

import pytest
from procrastinate import JobContext
from procrastinate.jobs import Job
from procrastinate.utils import sync_to_async
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.jobs import worker
from app.jobs.worker import FalloImportacion, encolar_importacion, procesar_importacion_imile
from app.jobs.worker import app as worker_app
from app.modules.conectores.imile import lectura, servicio
from app.modules.conectores.imile.columnas import EN_GUIA, EN_HORA, LL_GUIA
from app.modules.conectores.imile.errores import (
    ImportacionNoEncontrada,
    StorageNoConfigurado,
    StorageNoDisponible,
)
from tests.conectores.imile.conftest import (
    DATO_PERSONAL,
    error_de_base,
    fixture_bytes,
    hacer_libro,
    importar_fixture,
    libro_de,
    valores_fila,
)
from tests.fabricas import versionar_reglas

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


# --- calidad: recalculo encolado tras la importación (D-11, Pitfall 6) ----------------------------------

DIA = date(2026, 11, 4)


def _lock_calidad(cuenta: uuid.UUID, dia: date = DIA) -> str:
    return f"calidad:{cuenta}:{dia.isoformat()}"


def _jobs_calidad(engine: Engine, cuenta: uuid.UUID, dia: date = DIA) -> list[dict[str, Any]]:
    with engine.connect() as con:
        sql = (
            "select id, status, task_name from procrastinate_jobs where queueing_lock = :l or lock = :l"
            " order by id"
        )
        return [dict(f) for f in con.execute(text(sql), {"l": _lock_calidad(cuenta, dia)}).mappings()]


def _calculo(engine: Engine, cuenta: uuid.UUID, dia: date = DIA) -> dict[str, Any] | None:
    with engine.connect() as con:
        sql = "select entregas, hallazgos from app.calculos_calidad where cuenta_id = :c and dia = :d"
        fila = con.execute(text(sql), {"c": cuenta, "d": dia}).mappings().one_or_none()
        return None if fila is None else dict(fila)


def _crear_con(cuenta: uuid.UUID, datos: bytes) -> uuid.UUID:
    with SessionLocal() as s:
        creada = servicio.crear_importacion(
            s,
            cuenta_id=cuenta,
            datos=datos,
            nombre_archivo="archivo.xlsx",
            origen="CLI",
            principal=None,
            clave=None,
        )
    return creada.importacion.id


def _entregas_con_una_fila_mala() -> bytes:
    _, filas = lectura.leer(fixture_bytes("entregas_dia.xlsx"))
    cabecera = list(filas[0].valores)
    datos = [[f.valores.get(c) for c in cabecera] for f in filas]
    datos[-1][cabecera.index(EN_HORA)] = "ayer por la tarde"
    return hacer_libro(cabecera, datos)


def _reglas_invalidas(engine: Engine, cuenta: uuid.UUID) -> None:
    reglas = {"controles_calidad": {"MISMO_PUNTO": {"radio_m": -5}}}
    with Session(engine) as s:
        versionar_reglas(s, cuenta, reglas)
        s.commit()


async def test_calidad_encolar_no_duplica_el_dia(cuenta_confirmada: uuid.UUID, engine_admin: Engine) -> None:
    otro = date(2026, 11, 5)
    async with worker_app.open_async():
        # Como en el worker: la función síncrona corre en un hilo con la app abierta.
        assert await sync_to_async(worker.encolar_recalculo, cuenta_confirmada, [DIA, otro]) == 2
        assert await sync_to_async(worker.encolar_recalculo, cuenta_confirmada, [DIA, otro]) == 0
        for dia in (DIA, otro):
            jobs = _jobs_calidad(engine_admin, cuenta_confirmada, dia)
            assert [(j["status"], j["task_name"]) for j in jobs] == [("todo", "recalcular_calidad_imile")]
        await worker_app.run_worker_async(queues=["default"], wait=False)

    for dia in (DIA, otro):
        assert [j["status"] for j in _jobs_calidad(engine_admin, cuenta_confirmada, dia)] == ["succeeded"]


async def test_calidad_worker_recalcula_el_dia(
    cuenta_confirmada: uuid.UUID, engine_admin: Engine, storage_falso: dict[str, bytes]
) -> None:
    with SessionLocal() as s:
        importar_fixture(s, cuenta_confirmada, "entregas_dia.xlsx")  # procesada en el acto: sin encadenado
    assert _jobs_calidad(engine_admin, cuenta_confirmada) == []

    async with worker_app.open_async():
        await sync_to_async(worker.encolar_recalculo, cuenta_confirmada, [DIA])
        await worker_app.run_worker_async(queues=["default"], wait=False)

    assert [j["status"] for j in _jobs_calidad(engine_admin, cuenta_confirmada)] == ["succeeded"]
    calculo = _calculo(engine_admin, cuenta_confirmada)
    assert calculo is not None
    assert calculo["entregas"] > 0
    assert calculo["hallazgos"] > 0
    with engine_admin.connect() as con:
        sql = "select count(*) from app.hallazgos_calidad where cuenta_id = :c and dia = :d"
        n = con.execute(text(sql), {"c": cuenta_confirmada, "d": DIA}).scalar_one()
    assert n == calculo["hallazgos"]


def _llegada_de_entregas(n: int) -> bytes:
    """Llegada de `n` filas con las guías de las primeras `n` entregas del día (llegada tardía)."""
    filas = []
    for i in range(n):
        fila = valores_fila("llegada.xlsx", i)
        fila[LL_GUIA] = valores_fila("entregas_dia.xlsx", i)[EN_GUIA]
        filas.append(fila)
    return libro_de("llegada.xlsx", filas)


async def test_calidad_encadenado_tras_entregas_y_llegada(
    cuenta_confirmada: uuid.UUID, engine_admin: Engine, storage_falso: dict[str, bytes]
) -> None:
    entregas = _crear_con(cuenta_confirmada, fixture_bytes("entregas_dia.xlsx"))
    async with worker_app.open_async():
        await encolar_importacion(entregas)
        await worker_app.run_worker_async(queues=["default"], wait=False)

    assert _importacion(engine_admin, entregas)["estado"] == "COMPLETADA"
    tras_entregas = [(j["status"], j["task_name"]) for j in _jobs_calidad(engine_admin, cuenta_confirmada)]
    assert tras_entregas == [("succeeded", "recalcular_calidad_imile")]
    assert _calculo(engine_admin, cuenta_confirmada) is not None

    # Llegada tardía sobre envíos ya entregados (cambia MUNICIPIO_DISTINTO): encola otra vez el mismo día.
    llegada = _crear_con(cuenta_confirmada, _llegada_de_entregas(2))
    async with worker_app.open_async():
        await encolar_importacion(llegada)
        await worker_app.run_worker_async(queues=["default"], wait=False)

    assert _importacion(engine_admin, llegada)["estado"] in {"COMPLETADA", "COMPLETADA_CON_ERRORES"}
    tras_llegada = _jobs_calidad(engine_admin, cuenta_confirmada)
    assert [j["status"] for j in tras_llegada] == ["succeeded", "succeeded"]


async def test_calidad_encadenado_con_errores_y_sin_duplicar(
    cuenta_confirmada: uuid.UUID, engine_admin: Engine, storage_falso: dict[str, bytes]
) -> None:
    importacion_id = _crear_con(cuenta_confirmada, _entregas_con_una_fila_mala())
    async with worker_app.open_async():
        # La tarea corre en un hilo, como en el worker; la cola no se procesa todavía.
        await sync_to_async(procesar_importacion_imile.func, _contexto(0), importacion_id=str(importacion_id))
        assert _importacion(engine_admin, importacion_id)["estado"] == "COMPLETADA_CON_ERRORES"
        assert [j["status"] for j in _jobs_calidad(engine_admin, cuenta_confirmada)] == ["todo"]
        assert _calculo(engine_admin, cuenta_confirmada) is None  # encola, no recalcula en línea
        await sync_to_async(worker._encadenar_calidad, importacion_id)  # el mismo día otra vez
        assert [j["status"] for j in _jobs_calidad(engine_admin, cuenta_confirmada)] == ["todo"]
        await worker_app.run_worker_async(queues=["default"], wait=False)

    assert [j["status"] for j in _jobs_calidad(engine_admin, cuenta_confirmada)] == ["succeeded"]
    assert _calculo(engine_admin, cuenta_confirmada) is not None


def test_calidad_encolado_falla_no_tumba_la_importacion(
    cuenta_confirmada: uuid.UUID,
    engine_admin: Engine,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    avisos: list[tuple[str, dict[str, Any]]] = []

    def encolar(_cuenta: uuid.UUID, _dias: Any) -> int:
        raise RuntimeError("Juana Pérez 7.88,-76.62")

    monkeypatch.setattr(worker, "encolar_recalculo", encolar)
    monkeypatch.setattr(worker, "encolar_cargos", lambda _c: True)  # el de cargos tiene su propia prueba
    monkeypatch.setattr(worker, "_encadenar_cruce", lambda _i: None)
    monkeypatch.setattr(worker.sentry_sdk, "capture_message", lambda m, **kw: avisos.append((m, kw)))
    importacion_id = _crear_con(cuenta_confirmada, fixture_bytes("entregas_dia.xlsx"))

    procesar_importacion_imile.func(_contexto(0), importacion_id=str(importacion_id))

    assert _importacion(engine_admin, importacion_id)["estado"] == "COMPLETADA"
    assert avisos == [("calidad: no se pudo encolar el recalculo (RuntimeError)", {"level": "warning"})]


def test_calidad_falla_job_solo_con_el_codigo(cuenta_confirmada: uuid.UUID, engine_admin: Engine) -> None:
    _reglas_invalidas(engine_admin, cuenta_confirmada)

    with pytest.raises(FalloImportacion) as exc:
        worker.recalcular_calidad_imile.func(cuenta_id=str(cuenta_confirmada), dia=DIA.isoformat())

    assert exc.value.codigo == "REGLAS_CONTRATO_INVALIDAS"
    assert str(exc.value) == "REGLAS_CONTRATO_INVALIDAS"
    assert not exc.value.reintentable
    assert exc.value.__cause__ is None
    assert exc.value.__context__ is None
    estrategia = worker.recalcular_calidad_imile.retry_strategy
    assert estrategia is not None
    assert estrategia.get_retry_exception(exc.value, _job(0)) is None


# --- calidad: periódico de reconciliación (D-11) ------------------------------------------------------------

_CONTEXTO_PERIODICO = cast(JobContext, SimpleNamespace(job=SimpleNamespace(attempts=0)))


def test_revisar_calidad_es_periodica() -> None:
    periodicas = {p.task.name: p for p in worker_app.periodic_registry.periodic_tasks.values()}
    assert periodicas["revisar_calidad"].cron == "*/15 * * * *"
    assert worker.revisar_calidad.queueing_lock == "revisar_calidad"


async def _revisar() -> None:
    await sync_to_async(worker.revisar_calidad.func, _CONTEXTO_PERIODICO, timestamp=0)


async def test_revisar_encola_sin_calculo_y_tras_cambiar_umbrales(
    cuenta_confirmada: uuid.UUID, engine_admin: Engine, storage_falso: dict[str, bytes]
) -> None:
    """La base es compartida: revisar_calidad también encola días de otras cuentas; solo se mira esta."""
    with SessionLocal() as s:
        importar_fixture(s, cuenta_confirmada, "entregas_dia.xlsx")  # en el acto: sin encadenado ni cálculo

    async with worker_app.open_async():
        await _revisar()  # sin cálculo → encola
        assert len(_jobs_calidad(engine_admin, cuenta_confirmada)) == 1
        await worker_app.run_worker_async(queues=["default"], wait=False)
        assert [j["status"] for j in _jobs_calidad(engine_admin, cuenta_confirmada)] == ["succeeded"]
        assert _calculo(engine_admin, cuenta_confirmada) is not None

        await _revisar()  # al día: no encola
        assert len(_jobs_calidad(engine_admin, cuenta_confirmada)) == 1

        # Cambio de umbral por SQL: la huella cambia y el día vuelve a encolarse sin intervención.
        reglas = {"controles_calidad": {"RAFAGA": {"min_segundos": 90}}}
        with Session(engine_admin) as s:
            versionar_reglas(s, cuenta_confirmada, reglas)
            s.commit()
        await _revisar()
        assert len(_jobs_calidad(engine_admin, cuenta_confirmada)) == 2
        await worker_app.run_worker_async(queues=["default"], wait=False)

    assert [j["status"] for j in _jobs_calidad(engine_admin, cuenta_confirmada)] == ["succeeded", "succeeded"]


def test_revisar_falla_solo_con_el_codigo(monkeypatch: pytest.MonkeyPatch) -> None:
    def falla(_s: Session) -> dict[uuid.UUID, list[date]]:
        raise DBAPIError("select %(p)s", {"p": "Juana Pérez 7.88,-76.62"}, Exception("restricción"))

    monkeypatch.setattr(worker.calidad_servicio, "dias_por_revisar", falla)

    with pytest.raises(FalloImportacion) as exc:
        worker.revisar_calidad.func(_CONTEXTO_PERIODICO, timestamp=0)

    assert str(exc.value) == "DBAPIError"
    assert "Juana" not in repr(exc.value)
    assert exc.value.__cause__ is None
    assert exc.value.__context__ is None


def test_revisar_encola_por_cuenta(monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    por_cuenta = {a: [DIA, date(2026, 11, 5)], b: [DIA]}
    encolados: list[tuple[uuid.UUID, list[date]]] = []
    monkeypatch.setattr(worker.calidad_servicio, "dias_por_revisar", lambda _s: por_cuenta)
    monkeypatch.setattr(worker, "encolar_recalculo", lambda c, d: encolados.append((c, list(d))) or len(d))

    worker.revisar_calidad.func(_CONTEXTO_PERIODICO, timestamp=0)

    assert encolados == [(a, [DIA, date(2026, 11, 5)]), (b, [DIA])]


# --- cargos: generación encolada tras la importación y reconciliación periódica (D-03 de 1.4) --------------
# Cuenta propia sin repartidores ni equivalencias confirmadas: el job solo crea equivalencias PENDIENTE de
# esa cuenta; nunca repartidores, tarifas, periodos ni cargos.


def _jobs_cargos(engine: Engine, cuenta: uuid.UUID) -> list[dict[str, Any]]:
    with engine.connect() as con:
        sql = (
            "select id, status, task_name, args from procrastinate_jobs"
            " where queueing_lock = :l or lock = :l order by id"
        )
        return [dict(f) for f in con.execute(text(sql), {"l": f"cargos:{cuenta}"}).mappings()]


def _equivalencias(engine: Engine, cuenta: uuid.UUID) -> list[dict[str, Any]]:
    with engine.connect() as con:
        sql = "select repartidor_id, confirmado from app.equivalencias_repartidor where cuenta_id = :c"
        return [dict(f) for f in con.execute(text(sql), {"c": cuenta}).mappings()]


def _cargos(engine: Engine, cuenta: uuid.UUID) -> int:
    with engine.connect() as con:
        sql = "select count(*) from app.cargos where cuenta_id = :c"
        return int(con.execute(text(sql), {"c": cuenta}).scalar_one())


def test_cargos_tareas_registradas_y_reconciliar_periodica() -> None:
    periodicas = {p.task.name: p for p in worker_app.periodic_registry.periodic_tasks.values()}
    assert periodicas["reconciliar_cargos"].cron == "*/15 * * * *"
    assert worker.reconciliar_cargos.queueing_lock == "reconciliar_cargos"
    assert "generar_cargos" in worker_app.tasks
    estrategia = worker.generar_cargos.retry_strategy
    assert estrategia is not None
    assert estrategia.get_retry_exception(StorageNoDisponible(), _job(0)) is not None


async def test_cargos_encolar_no_duplica_la_cuenta(
    cuenta_confirmada: uuid.UUID, engine_admin: Engine
) -> None:
    async with worker_app.open_async():
        assert await sync_to_async(worker.encolar_cargos, cuenta_confirmada) is True
        assert await sync_to_async(worker.encolar_cargos, cuenta_confirmada) is False  # AlreadyEnqueued
        jobs = _jobs_cargos(engine_admin, cuenta_confirmada)
        assert [(j["status"], j["task_name"]) for j in jobs] == [("todo", "generar_cargos")]
        assert jobs[0]["args"] == {"cuenta_id": str(cuenta_confirmada)}
        await worker_app.run_worker_async(queues=["default"], wait=False)

    assert [j["status"] for j in _jobs_cargos(engine_admin, cuenta_confirmada)] == ["succeeded"]


async def test_cargos_encadenado_tras_la_importacion_crea_pendientes(
    cuenta_confirmada: uuid.UUID, engine_admin: Engine, storage_falso: dict[str, bytes]
) -> None:
    entregas = _crear_con(cuenta_confirmada, fixture_bytes("entregas_dia.xlsx"))
    async with worker_app.open_async():
        await encolar_importacion(entregas)
        await worker_app.run_worker_async(queues=["default"], wait=False)

    assert _importacion(engine_admin, entregas)["estado"] == "COMPLETADA"
    jobs = _jobs_cargos(engine_admin, cuenta_confirmada)
    assert [(j["status"], j["task_name"]) for j in jobs] == [("succeeded", "generar_cargos")]
    equivalencias = _equivalencias(engine_admin, cuenta_confirmada)
    assert equivalencias  # los DA del archivo quedan PENDIENTE
    assert all(not e["confirmado"] and e["repartidor_id"] is None for e in equivalencias)
    assert _cargos(engine_admin, cuenta_confirmada) == 0  # sin equivalencia confirmada no hay cargo


def test_cargos_encolado_falla_no_tumba_la_importacion(
    cuenta_confirmada: uuid.UUID,
    engine_admin: Engine,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    avisos: list[tuple[str, dict[str, Any]]] = []

    def encolar(_cuenta: uuid.UUID) -> bool:
        raise RuntimeError("Juana Pérez 7.88,-76.62")

    monkeypatch.setattr(worker, "encolar_recalculo", lambda _c, _d: 0)
    monkeypatch.setattr(worker, "encolar_cargos", encolar)
    monkeypatch.setattr(worker, "_encadenar_cruce", lambda _i: None)
    monkeypatch.setattr(worker.sentry_sdk, "capture_message", lambda m, **kw: avisos.append((m, kw)))
    importacion_id = _crear_con(cuenta_confirmada, fixture_bytes("entregas_dia.xlsx"))

    procesar_importacion_imile.func(_contexto(0), importacion_id=str(importacion_id))

    assert _importacion(engine_admin, importacion_id)["estado"] == "COMPLETADA"
    assert avisos == [
        ("liquidacion: no se pudo encolar la generación de cargos (RuntimeError)", {"level": "warning"})
    ]


def test_cargos_reconciliar_encola_cada_cuenta(monkeypatch: pytest.MonkeyPatch) -> None:
    cuentas = [uuid.uuid4(), uuid.uuid4()]
    encoladas: list[uuid.UUID] = []
    monkeypatch.setattr(worker.cargos_servicio, "cuentas_por_reconciliar", lambda _s: cuentas)
    monkeypatch.setattr(worker, "encolar_cargos", lambda c: encoladas.append(c) or True)

    worker.reconciliar_cargos.func(_CONTEXTO_PERIODICO, timestamp=0)

    assert encoladas == cuentas


async def test_cargos_reconciliar_repara_un_encolado_perdido(
    cuenta_confirmada: uuid.UUID, engine_admin: Engine, storage_falso: dict[str, bytes]
) -> None:
    """La base es compartida: reconciliar_cargos también encola otras cuentas; solo se mira esta."""
    with SessionLocal() as s:
        importar_fixture(s, cuenta_confirmada, "entregas_dia.xlsx")  # en el acto: sin encadenado
    assert _jobs_cargos(engine_admin, cuenta_confirmada) == []
    assert _equivalencias(engine_admin, cuenta_confirmada) == []

    async with worker_app.open_async():
        await sync_to_async(worker.reconciliar_cargos.func, _CONTEXTO_PERIODICO, timestamp=0)
        assert [j["status"] for j in _jobs_cargos(engine_admin, cuenta_confirmada)] == ["todo"]
        await worker_app.run_worker_async(queues=["default"], wait=False)

    assert [j["status"] for j in _jobs_cargos(engine_admin, cuenta_confirmada)] == ["succeeded"]
    assert _equivalencias(engine_admin, cuenta_confirmada)


def test_cargos_error_de_base_sale_solo_con_el_codigo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker.cargos_servicio, "generar_cargos_cuenta", error_de_base)

    with pytest.raises(FalloImportacion) as exc:
        worker.generar_cargos.func(cuenta_id=str(uuid.uuid4()))

    assert str(exc.value) == "OperationalError"
    assert exc.value.reintentable
    assert DATO_PERSONAL not in repr(exc.value)
    assert exc.value.__cause__ is None
    assert exc.value.__context__ is None


def test_cargos_reconciliar_falla_solo_con_el_codigo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker.cargos_servicio, "cuentas_por_reconciliar", error_de_base)

    with pytest.raises(FalloImportacion) as exc:
        worker.reconciliar_cargos.func(_CONTEXTO_PERIODICO, timestamp=0)

    assert str(exc.value) == "OperationalError"
    assert DATO_PERSONAL not in repr(exc.value)
    assert exc.value.__cause__ is None
