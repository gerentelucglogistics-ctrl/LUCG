"""Tareas y periódicos del acta en el worker: procesar_acta, enviar_notificacion, aceptar_actas y
reintentar_notificaciones (D-11, D-12, D-13; T-2.3-58, T-2.3-59).

Las tareas corren con `SessionLocal` sustituida por `sesion_lucg` (cada commit libera un savepoint; nada queda
en la base), `storage_falso` y `correo_memoria`; el encolado se reemplaza por un registro de llamadas.
"""

import uuid
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest
import sentry_sdk
from procrastinate.jobs import Job
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core import storage
from app.core.correo import ProveedorCorreoNoDisponible, TransporteMemoria
from app.jobs import worker
from app.jobs.worker import FalloImportacion
from app.jobs.worker import app as worker_app
from app.modules.recepcion import actas, lecturas, notificaciones
from app.modules.recepcion.esquemas import ActaOut
from tests.conftest import StorageFalso
from tests.recepcion.conftest import fila_csv, importar_relacion, principal

HORA = datetime(2026, 12, 9, 14, 30, tzinfo=UTC)
CIERRE = datetime(2026, 12, 9, 18, 0, tzinfo=UTC)
#: Hora en que salió el correo del acta (T): el plazo vence a T + 24 h.
ENVIO = datetime(2026, 12, 9, 19, 0, tzinfo=UTC)
CORREO = "worker@cuenta.example.test"


@pytest.fixture
def sesion(monkeypatch: pytest.MonkeyPatch, sesion_lucg: Session) -> Session:
    """`SessionLocal` del worker = `sesion_lucg` (no se cierra al salir del `with`)."""
    monkeypatch.setattr(worker, "SessionLocal", lambda: nullcontext(sesion_lucg))
    return sesion_lucg


@pytest.fixture
def encolados(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    registro: list[uuid.UUID] = []

    def _encolar(nid: uuid.UUID) -> bool:
        registro.append(nid)
        return True

    monkeypatch.setattr(worker, "encolar_notificacion", _encolar)
    return registro


@pytest.fixture
def acta(
    sesion: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> ActaOut:
    """Acta 1 EMITIDA: A (A-1 recibido) y B (B#1 recibido, B#2 faltante); la cuenta tiene un correo."""
    sesion.execute(
        text("update app.cuentas set correos_notificacion = :c where id = :i"),
        {"c": [CORREO], "i": cuenta_directo},
    )
    relacion = importar_relacion(
        sesion, usuario_coordinador, cuenta_directo, fila_csv("A", 1, "A-1"), fila_csv("B", 2)
    )
    for codigo in ("A-1", "B#1"):
        lecturas.recibir(
            sesion,
            principal=principal(usuario_bodega),
            relacion_id=relacion.id,
            codigo=codigo,
            danado=None,
            hora_dispositivo=HORA,
        )
    acta = actas.cerrar(sesion, principal=principal(usuario_bodega), relacion_id=relacion.id, ahora=CIERRE)
    sesion.commit()
    return acta


def _notificaciones(s: Session, acta_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select id, estado, siguiente_intento_en from app.notificaciones where acta_id = :a order by id"
        ),
        {"a": acta_id},
    ).mappings()
    return [dict(f) for f in filas]


def _acta(s: Session, acta_id: uuid.UUID) -> dict[str, Any]:
    fila = s.execute(
        text("select estado, vence_en, pdf_sha256 from app.actas_recepcion where id = :a"), {"a": acta_id}
    ).mappings()
    return dict(fila.one())


def _job(intentos_previos: int) -> Job:
    return cast(Job, SimpleNamespace(attempts=intentos_previos))


def _error_con_datos() -> DBAPIError:
    return DBAPIError("select %(p)s", {"p": CORREO}, Exception("re_clave_secreta"))


def _sin_valores(fallo: FalloImportacion, codigo: str) -> None:
    assert (fallo.codigo, str(fallo)) == (codigo, codigo)
    assert fallo.__cause__ is None and fallo.__context__ is None
    assert CORREO not in repr(fallo) and "re_clave_secreta" not in repr(fallo)


# --- registro en procrastinate -------------------------------------------------------------------------


def test_tareas_y_periodicos_registrados() -> None:
    assert {"procesar_acta", "enviar_notificacion", "aceptar_actas", "reintentar_notificaciones"} <= set(
        worker_app.tasks
    )
    periodicas = {p.task.name: p for p in worker_app.periodic_registry.periodic_tasks.values()}
    for nombre in ("aceptar_actas", "reintentar_notificaciones"):
        assert periodicas[nombre].cron == "*/5 * * * *"
    assert worker.aceptar_actas.queueing_lock == "aceptar_actas"
    assert worker.reintentar_notificaciones.queueing_lock == "reintentar_notificaciones"


def test_proveedor_de_correo_caido_es_reintentable() -> None:
    assert worker.es_reintentable(ProveedorCorreoNoDisponible())
    estrategia = worker.enviar_notificacion.retry_strategy
    assert estrategia is not None
    assert estrategia.get_retry_exception(ProveedorCorreoNoDisponible(), _job(0)) is not None


# --- procesar_acta -------------------------------------------------------------------------------------


def test_procesar_acta_registra_cierres_pdf_y_encola_el_correo(
    sesion: Session, storage_falso: StorageFalso, acta: ActaOut, encolados: list[uuid.UUID]
) -> None:
    worker.procesar_acta.func(acta_id=str(acta.id))

    cierres = sesion.execute(
        text(
            "select count(*) from app.eventos where tipo = 'RECEPCION_CERRADA' and payload ->> 'acta_id' = :a"
        ),
        {"a": str(acta.id)},
    ).scalar_one()
    assert cierres == 2  # un RECEPCION_CERRADA por envío (A y B)
    assert _acta(sesion, acta.id)["pdf_sha256"] is not None
    assert encolados == [n["id"] for n in _notificaciones(sesion, acta.id)]


def test_storage_rechazado_no_se_reintenta() -> None:
    """ME-04: un PDF que Storage rechaza (p. ej. por tamaño) no se reintenta en bucle."""
    assert not worker.es_reintentable(storage.StorageRechazado())
    estrategia = worker.procesar_acta.retry_strategy
    assert estrategia is not None
    assert estrategia.get_retry_exception(storage.StorageRechazado(), _job(0)) is None


def test_reconciliar_actas_encola_las_que_quedaron_sin_procesar(
    sesion: Session, storage_falso: StorageFalso, acta: ActaOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ME-04: un encolado perdido o un job agotado no deja el acta sin PDF ni correo para siempre."""
    encoladas: list[uuid.UUID] = []

    def _encolar(acta_id: uuid.UUID) -> bool:
        encoladas.append(acta_id)
        return True

    monkeypatch.setattr(worker, "encolar_acta_sync", _encolar)
    worker.reconciliar_actas.func(timestamp=int((CIERRE + timedelta(minutes=5)).timestamp()))
    assert acta.id not in encoladas  # recién cerrada: su job aún puede estar en curso
    worker.reconciliar_actas.func(timestamp=int((CIERRE + timedelta(minutes=11)).timestamp()))
    assert acta.id in encoladas

    worker.procesar_acta.func(acta_id=str(acta.id))
    encoladas.clear()
    worker.reconciliar_actas.func(timestamp=int((CIERRE + timedelta(hours=1)).timestamp()))
    assert acta.id not in encoladas


def test_reconciliar_actas_registrado_cada_10_minutos() -> None:
    periodicas = {p.task.name: p for p in worker_app.periodic_registry.periodic_tasks.values()}
    assert periodicas["reconciliar_actas"].cron == "*/10 * * * *"
    assert worker.reconciliar_actas.queueing_lock == "reconciliar_actas"


def test_procesar_acta_falla_solo_con_el_codigo(monkeypatch: pytest.MonkeyPatch) -> None:
    def falla(_s: Session, _acta_id: uuid.UUID) -> list[uuid.UUID]:
        raise _error_con_datos()

    monkeypatch.setattr(actas, "procesar_acta", falla)
    with pytest.raises(FalloImportacion) as exc:
        worker.procesar_acta.func(acta_id=str(uuid.uuid4()))
    _sin_valores(exc.value, "DBAPIError")


def test_encadenar_notificaciones_no_falla(monkeypatch: pytest.MonkeyPatch) -> None:
    avisos: list[str] = []

    def encolar(_nid: uuid.UUID) -> bool:
        raise RuntimeError(CORREO)

    monkeypatch.setattr(worker, "encolar_notificacion", encolar)
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda m, **_kw: avisos.append(m))
    worker._encadenar_notificaciones([uuid.uuid4()])
    assert avisos == ["recepcion: no se pudo encolar el envío del acta (RuntimeError)"]


# --- enviar_notificacion -------------------------------------------------------------------------------


def test_enviar_notificacion_con_correo_memoria_la_deja_enviada_y_arranca_el_plazo(
    sesion: Session,
    storage_falso: StorageFalso,
    correo_memoria: TransporteMemoria,
    acta: ActaOut,
    encolados: list[uuid.UUID],
) -> None:
    worker.procesar_acta.func(acta_id=str(acta.id))
    [nid] = encolados

    worker.enviar_notificacion.func(notificacion_id=str(nid))

    assert [n["estado"] for n in _notificaciones(sesion, acta.id)] == ["ENVIADA"]
    assert _acta(sesion, acta.id)["vence_en"] is not None
    assert len(correo_memoria.enviados) == 1


def test_enviar_notificacion_inexistente_no_hace_nada(
    sesion: Session, correo_memoria: TransporteMemoria
) -> None:
    worker.enviar_notificacion.func(notificacion_id=str(uuid.uuid4()))
    assert correo_memoria.enviados == []


def test_enviar_notificacion_con_proveedor_caido_relanza_reintentable_sin_valores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def caido(*_a: Any, **_k: Any) -> str:
        raise ProveedorCorreoNoDisponible()

    monkeypatch.setattr(notificaciones, "enviar", caido)
    with pytest.raises(FalloImportacion) as exc:
        worker.enviar_notificacion.func(notificacion_id=str(uuid.uuid4()))
    _sin_valores(exc.value, "PROVEEDOR_CORREO_NO_DISPONIBLE")
    assert exc.value.reintentable


# --- periódicos ----------------------------------------------------------------------------------------


def _con_plazo(s: Session, acta_id: uuid.UUID) -> None:
    s.execute(
        text("update app.actas_recepcion set vence_en = :v where id = :a"),
        {"v": ENVIO + notificaciones.PLAZO_ACEPTACION, "a": acta_id},
    )
    s.commit()


def test_aceptar_actas_usa_la_hora_programada(sesion: Session, acta: ActaOut) -> None:
    _con_plazo(sesion, acta.id)
    antes = ENVIO + timedelta(hours=23, minutes=59)
    worker.aceptar_actas.func(timestamp=int(antes.timestamp()))
    assert _acta(sesion, acta.id)["estado"] == "EMITIDA"

    worker.aceptar_actas.func(timestamp=int((ENVIO + timedelta(hours=24)).timestamp()))
    assert _acta(sesion, acta.id)["estado"] == "ACEPTADA_TACITA"


def test_aceptar_actas_falla_solo_con_el_codigo(monkeypatch: pytest.MonkeyPatch) -> None:
    def falla(_s: Session, *, ahora: datetime) -> int:
        raise _error_con_datos()

    monkeypatch.setattr(actas, "aceptar_vencidas", falla)
    with pytest.raises(FalloImportacion) as exc:
        worker.aceptar_actas.func(timestamp=0)
    _sin_valores(exc.value, "DBAPIError")


def test_reintentar_notificaciones_encola_solo_las_vencidas(
    sesion: Session, acta: ActaOut, encolados: list[uuid.UUID]
) -> None:
    [n] = _notificaciones(sesion, acta.id)
    espera = ENVIO + timedelta(minutes=5)
    sesion.execute(
        text("update app.notificaciones set siguiente_intento_en = :t where id = :i"),
        {"t": espera, "i": n["id"]},
    )
    sesion.commit()

    worker.reintentar_notificaciones.func(timestamp=int(ENVIO.timestamp()))
    assert n["id"] not in encolados

    worker.reintentar_notificaciones.func(timestamp=int(espera.timestamp()))
    assert encolados.count(n["id"]) == 1


def test_reintentar_notificaciones_falla_solo_con_el_codigo(monkeypatch: pytest.MonkeyPatch) -> None:
    def falla(_s: Session, *, ahora: datetime) -> list[uuid.UUID]:
        raise _error_con_datos()

    monkeypatch.setattr(notificaciones, "reintentar_pendientes", falla)
    with pytest.raises(FalloImportacion) as exc:
        worker.reintentar_notificaciones.func(timestamp=0)
    _sin_valores(exc.value, "DBAPIError")


# --- encolado real (locks) -----------------------------------------------------------------------------


def _jobs(engine: Engine, lock: str) -> list[str]:
    with engine.connect() as con:
        sql = "select status from procrastinate_jobs where queueing_lock = :l or lock = :l order by id"
        return [str(f) for f in con.execute(text(sql), {"l": lock}).scalars()]


async def test_encolar_acta_y_notificacion_dos_veces_deja_un_job(engine_admin: Engine) -> None:
    acta_id, nid = uuid.uuid4(), uuid.uuid4()  # inexistentes: los jobs son no-op

    async with worker_app.open_async():
        await worker.encolar_acta(acta_id)
        await worker.encolar_acta(acta_id)  # AlreadyEnqueued se ignora
        assert await worker.encolar_notificacion_async(nid) is True
        assert await worker.encolar_notificacion_async(nid) is False
        assert len(_jobs(engine_admin, f"acta:{acta_id}")) == 1
        assert len(_jobs(engine_admin, f"notificacion:{nid}")) == 1
        await worker_app.run_worker_async(queues=["default"], wait=False)

    assert _jobs(engine_admin, f"acta:{acta_id}") == ["succeeded"]
    assert _jobs(engine_admin, f"notificacion:{nid}") == ["succeeded"]
