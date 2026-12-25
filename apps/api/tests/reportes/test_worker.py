"""El reporte diario en el worker (D-05, D-06, D-07, D-19 de 4.2, ADR-036; T-4.2-39, T-4.2-40).

La hora entra por `timestamp` y `hora_de_la_base` se reemplaza: los días son de 2040. Casi todo corre en la
transacción de `sesion_lucg` y se revierte; lo que necesita un commit de verdad usa `cuenta_confirmada`, que
deja la cuenta INACTIVA. Las listas se comparan solo con las cuentas y reportes de la prueba. Los jobs que
quedan en la cola de verdad son inocuos (cuenta inexistente en un día pasado).
"""

import uuid
from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
import sentry_sdk
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.jobs import worker
from app.jobs.worker import FalloImportacion
from app.jobs.worker import app as worker_app
from app.modules.devoluciones import lotes
from app.modules.recepcion import actas
from app.modules.reportes import archivo, diario
from tests.conftest import StorageFalso
from tests.envios.conftest import Actores
from tests.reportes.conftest import CORREO_REPORTE, DIA, ahora_de
from tests.reportes.test_calculo_diario import crear, hora
from tests.reportes.test_diario import APAGADO, INICIO, cuenta_de, emitir_dia, fila, filas_de

_REPORTES = text("select id from app.reportes_diarios where cuenta_id = :c")
_CORREOS = text("update app.cuentas set correos_notificacion = array[:e] where id = :c")
_NOTIFICACIONES = text("select id from app.notificaciones where reporte_diario_id = :r")


def marca(t: datetime) -> int:
    return int(t.timestamp())


def reconciliar(t: datetime) -> None:
    worker.reconciliar_reportes_diarios.func(timestamp=marca(t))


@pytest.fixture(autouse=True)
def _memoria_del_proceso(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lo que el worker recuerda entre pasadas empieza vacío en cada prueba."""
    monkeypatch.setattr(worker, "_dia_avisado", None)
    monkeypatch.setattr(worker, "_reportes_no_integros", set())


@pytest.fixture
def en_worker(monkeypatch: pytest.MonkeyPatch, sesion_lucg: Session) -> None:
    """Las dos clases de sesión del job son la de la prueba: nada queda en la base."""
    monkeypatch.setattr(worker, "SessionLocal", lambda: nullcontext(sesion_lucg))
    monkeypatch.setattr(diario, "sesion_de_foto", lambda: nullcontext(sesion_lucg))
    monkeypatch.setattr(diario, "hora_de_la_base", lambda _s: ahora_de(DIA))


@pytest.fixture
def encolado(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    """Lo que el worker habría puesto en la cola, por clase de trabajo."""
    cola: dict[str, list[Any]] = {"emisiones": [], "reportes": [], "correos": []}
    monkeypatch.setattr(worker, "encolar_emision", lambda c, d: cola["emisiones"].append((c, d)))
    monkeypatch.setattr(worker, "encolar_reporte", cola["reportes"].append)
    monkeypatch.setattr(worker, "encolar_notificacion", cola["correos"].append)
    return cola


@pytest.fixture
def avisos(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, Any]]]:
    vistos: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda m, **kw: vistos.append((m, kw)))
    return vistos


def emisiones_de(cola: dict[str, list[Any]], *cuentas: uuid.UUID) -> list[tuple[uuid.UUID, date]]:
    return [(c, d) for c, d in cola["emisiones"] if c in cuentas]


def con_envio(s: Session, actores: Actores, cuenta: uuid.UUID) -> None:
    """Un envío recibido y pendiente: el reporte de `DIA` tiene contenido."""
    crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))


def reportes_de(s: Session, cuenta: uuid.UUID) -> list[uuid.UUID]:
    return list(s.execute(_REPORTES, {"c": cuenta}).scalars())


def notificaciones_de(s: Session, reporte: uuid.UUID) -> list[uuid.UUID]:
    return list(s.execute(_NOTIFICACIONES, {"r": reporte}).scalars())


def emitir_sin_reconteo(s: Session, cuenta: uuid.UUID, monkeypatch: pytest.MonkeyPatch) -> uuid.UUID:
    def falla(*_a: Any, **_kw: Any) -> None:
        raise RuntimeError

    with monkeypatch.context() as m:
        m.setattr(diario, "recontar", falla)
        return emitir_dia(s, cuenta).reporte_id


# --- el periódico --------------------------------------------------------------------------------------


def test_periodico_registrado_cada_10_minutos() -> None:
    periodicas = {p.task.name: p for p in worker_app.periodic_registry.periodic_tasks.values()}
    assert periodicas["reconciliar_reportes_diarios"].cron == "*/10 * * * *"
    assert worker.reconciliar_reportes_diarios.queueing_lock == "reconciliar_reportes_diarios"


def test_sale_desde_las_siete_y_despues_solo_lo_que_falta(
    sesion_lucg: Session, en_worker: None, encolado: dict[str, list[Any]]
) -> None:
    s = sesion_lucg
    una = cuenta_de(s, (INICIO, None, True))
    otra = cuenta_de(s, (INICIO, None, True))
    apagada = cuenta_de(s, (INICIO, None, False))

    reconciliar(hora(1, 6, 50))
    assert emisiones_de(encolado, una, otra, apagada) == []

    reconciliar(hora(1, 7))
    assert sorted(emisiones_de(encolado, una, otra, apagada)) == sorted([(una, DIA), (otra, DIA)])

    emitir_dia(s, una)
    encolado["emisiones"].clear()
    reconciliar(hora(1, 9))
    assert emisiones_de(encolado, una, otra, apagada) == [(otra, DIA)]


def test_el_ultimo_dia_de_una_cuenta_apagada_se_encola_antes_que_los_de_ayer(
    sesion_lucg: Session, en_worker: None, encolado: dict[str, list[Any]]
) -> None:
    s = sesion_lucg
    apagada = cuenta_de(s, *APAGADO)
    activa = cuenta_de(s, (INICIO, None, True))

    reconciliar(hora(2, 7))

    ayer = DIA + timedelta(days=1)
    assert emisiones_de(encolado, apagada, activa) == [(apagada, DIA), (activa, ayer)]


def test_antes_de_las_siete_repara_lo_que_quedo_a_medias(
    sesion_lucg: Session,
    actores: Actores,
    en_worker: None,
    encolado: dict[str, list[Any]],
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    sin_excel = cuenta_de(s, (INICIO, None, True))
    con_envio(s, actores, sin_excel)
    a = emitir_dia(s, sin_excel).reporte_id
    b = emitir_sin_reconteo(s, cuenta_de(s, (INICIO, None, True)), monkeypatch)  # sin contenido
    completo = emitir_dia(s, cuenta_de(s, (INICIO, None, True))).reporte_id

    reconciliar(hora(2, 6, 50))

    assert [r for r in encolado["reportes"] if r in (a, b, completo)] == [a, b]


def test_un_reporte_sin_excel_ni_reconteo_se_encola_una_vez(
    sesion_lucg: Session,
    actores: Actores,
    en_worker: None,
    encolado: dict[str, list[Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))
    con_envio(s, actores, cuenta)
    reporte = emitir_sin_reconteo(s, cuenta, monkeypatch)

    reconciliar(hora(2, 7))

    assert encolado["reportes"].count(reporte) == 1


def test_lo_que_ya_no_sale_avisa_una_vez_por_dia_y_solo_con_el_conteo(
    en_worker: None,
    encolado: dict[str, list[Any]],
    avisos: list[tuple[str, dict[str, Any]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    perdidos = [0]
    monkeypatch.setattr(diario, "dias_perdidos", lambda _s, *, ahora: perdidos[0])

    reconciliar(hora(1, 7))
    assert avisos == []

    perdidos[0] = 3
    for h in (7, 9, 23):
        reconciliar(hora(1, h))
    aviso = (
        "reportes: días que ya no se van a emitir: 3",
        {"level": "warning", "fingerprint": ["reportes-dias-perdidos"]},
    )
    assert avisos == [aviso]

    reconciliar(hora(2, 6, 50))  # antes de las 07:00 no avisa
    assert avisos == [aviso]
    reconciliar(hora(2, 7))
    assert avisos == [aviso] * 2


def test_un_error_del_barrido_sale_sin_valores(en_worker: None, monkeypatch: pytest.MonkeyPatch) -> None:
    def falla(_s: Session, *, ahora: datetime) -> None:
        raise RuntimeError("reporte-diario@example.com")

    monkeypatch.setattr(diario, "por_emitir", falla)

    with pytest.raises(FalloImportacion) as exc:
        reconciliar(hora(1, 7))

    assert str(exc.value) == "RuntimeError" and exc.value.__context__ is None


# --- la cola -------------------------------------------------------------------------------------------


def test_encolar_la_emision_no_duplica_y_bloquea_por_cuenta(engine_admin: Engine) -> None:
    cuenta = uuid.uuid4()  # inexistente: si otra prueba corre la cola, el job es no-op
    dia, otro = date(2020, 1, 1), date(2020, 1, 2)

    with worker_app.open():
        assert worker.encolar_emision(cuenta, dia) is True
        assert worker.encolar_emision(cuenta, dia) is False
        assert worker.encolar_emision(cuenta, otro) is True

    sql = (
        "select lock, queueing_lock from procrastinate_jobs where task_name = 'emitir_reporte_diario'"
        " and args->>'cuenta_id' = :c order by id"
    )
    with engine_admin.connect() as con:
        filas = con.execute(text(sql), {"c": str(cuenta)}).all()
    k = f"reporte_diario:{cuenta}"
    assert [tuple(f) for f in filas] == [(k, f"{k}:2020-01-01"), (k, f"{k}:2020-01-02")]


def test_encolar_el_reporte_no_duplica(engine_admin: Engine) -> None:
    reporte = uuid.uuid4()

    with worker_app.open():
        assert worker.encolar_reporte(reporte) is True
        assert worker.encolar_reporte(reporte) is False

    k = f"procesar_reporte_diario:{reporte}"
    with engine_admin.connect() as con:
        sql = "select task_name from procrastinate_jobs where lock = :l"
        assert list(con.execute(text(sql), {"l": k}).scalars()) == ["procesar_reporte_diario"]


# --- emitir --------------------------------------------------------------------------------------------


def test_hora_de_la_base_es_la_de_la_base() -> None:
    margen = timedelta(minutes=5)  # los relojes de la base y de la prueba pueden diferir
    with diario.sesion_de_foto() as s:
        hora_base = diario.hora_de_la_base(s)
    assert datetime.now(UTC) - margen < hora_base < datetime.now(UTC) + margen


def test_emitir_confirma_antes_de_encolar_y_repetirlo_no_crea_otro(
    engine_admin: Engine,
    cuenta_confirmada: Callable[..., uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cuenta = cuenta_confirmada()
    monkeypatch.setattr(diario, "hora_de_la_base", lambda _s: ahora_de(DIA))
    vistos: list[tuple[uuid.UUID, int]] = []

    def encolar(reporte: uuid.UUID) -> None:
        with Session(engine_admin) as otra:  # otra sesión: solo ve lo confirmado
            vistos.append((reporte, filas_de(otra, cuenta)))

    monkeypatch.setattr(worker, "encolar_reporte", encolar)

    for _ in range(2):
        worker.emitir_reporte_diario.func(cuenta_id=str(cuenta), dia=DIA.isoformat())

    assert len(vistos) == 2 and vistos[0] == vistos[1] and vistos[0][1] == 1


def test_repetir_la_emision_no_crea_otro_reporte_ni_otro_correo(
    sesion_lucg: Session, actores: Actores, en_worker: None, encolado: dict[str, list[Any]]
) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))
    con_envio(s, actores, cuenta)

    for _ in range(2):
        worker.emitir_reporte_diario.func(cuenta_id=str(cuenta), dia=DIA.isoformat())

    (reporte,) = reportes_de(s, cuenta)
    assert len(notificaciones_de(s, reporte)) == 1
    assert encolado["reportes"] == [reporte] * 2


def test_una_cuenta_sin_reporte_ese_dia_no_encola_nada(
    sesion_lucg: Session, en_worker: None, encolado: dict[str, list[Any]]
) -> None:
    cuenta = cuenta_de(sesion_lucg, (INICIO, None, False))

    worker.emitir_reporte_diario.func(cuenta_id=str(cuenta), dia=DIA.isoformat())

    assert filas_de(sesion_lucg, cuenta) == 0 and encolado["reportes"] == []


def test_el_fallo_de_una_cuenta_sale_sin_valores_y_no_impide_las_demas(
    sesion_lucg: Session,
    en_worker: None,
    encolado: dict[str, list[Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    mala = cuenta_de(s, (INICIO, None, True))
    buena = cuenta_de(s, (INICIO, None, True))
    real = diario.emitir

    def emitir(s: Session, cuenta: uuid.UUID, dia: date, *, ahora: datetime) -> Any:
        if cuenta == mala:
            raise RuntimeError("reporte-diario@example.com")
        return real(s, cuenta, dia, ahora=ahora)

    monkeypatch.setattr(diario, "emitir", emitir)

    with pytest.raises(FalloImportacion) as exc:
        worker.emitir_reporte_diario.func(cuenta_id=str(mala), dia=DIA.isoformat())
    worker.emitir_reporte_diario.func(cuenta_id=str(buena), dia=DIA.isoformat())

    assert str(exc.value) == "RuntimeError" and exc.value.__context__ is None
    assert not exc.value.reintentable
    assert (filas_de(s, mala), filas_de(s, buena)) == (0, 1)


def test_un_error_de_serializacion_se_reintenta(en_worker: None, monkeypatch: pytest.MonkeyPatch) -> None:
    def choca(*_a: Any, **_kw: Any) -> None:
        raise OperationalError("insert", {}, Exception("could not serialize access"))

    monkeypatch.setattr(diario, "emitir", choca)

    with pytest.raises(FalloImportacion) as exc:
        worker.emitir_reporte_diario.func(cuenta_id=str(uuid.uuid4()), dia=DIA.isoformat())

    assert exc.value.reintentable and exc.value.codigo == "OperationalError"
    for tarea in (worker.emitir_reporte_diario, worker.procesar_reporte_diario):
        assert tarea.retry_strategy.max_attempts == worker.MAX_INTENTOS_IMPORTACION - 1


# --- procesar ------------------------------------------------------------------------------------------


def test_procesar_guarda_el_excel_completa_el_reconteo_y_encola_el_correo(
    sesion_lucg: Session,
    actores: Actores,
    en_worker: None,
    encolado: dict[str, list[Any]],
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))
    s.execute(_CORREOS, {"c": cuenta, "e": CORREO_REPORTE})
    con_envio(s, actores, cuenta)
    reporte = emitir_sin_reconteo(s, cuenta, monkeypatch)

    worker.procesar_reporte_diario.func(reporte_id=str(reporte))

    f = fila(s, reporte)
    assert f["xlsx_sha256"] is not None and ("reportes", f["xlsx_ruta"]) in storage_falso
    assert f["reconteo"]["estado"] == "COINCIDE"
    assert encolado["correos"] == notificaciones_de(s, reporte)


def test_un_reporte_que_no_coincide_con_su_huella_avisa_y_no_se_vuelve_a_encolar(
    sesion_lucg: Session,
    actores: Actores,
    en_worker: None,
    encolado: dict[str, list[Any]],
    avisos: list[tuple[str, dict[str, Any]]],
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))
    con_envio(s, actores, cuenta)
    reporte = emitir_dia(s, cuenta).reporte_id
    # El trigger no deja alterar el contenido guardado: se altera el cálculo.
    monkeypatch.setattr(archivo, "huella", lambda _c: "0" * 64)
    avisos.clear()

    with pytest.raises(FalloImportacion, match="INTEGRIDAD_REPORTE") as exc:
        worker.procesar_reporte_diario.func(reporte_id=str(reporte))
    reconciliar(hora(2, 6, 50))

    assert not exc.value.reintentable
    assert avisos == [
        (
            "reportes: el reporte no coincide con su huella",
            {"level": "error", "tags": {"reporte_id": str(reporte)}},
        )
    ]
    assert not storage_falso and encolado["correos"] == []
    assert reporte not in encolado["reportes"]


@pytest.mark.parametrize(
    ("tarea", "modulo", "funcion", "mensaje"),
    [
        (worker.procesar_acta, actas, "procesar_acta", "recepcion: no se pudo encolar el envío del acta"),
        (
            worker.procesar_lote_devolucion,
            lotes,
            "procesar_lote",
            "devoluciones: no se pudo encolar el envío del lote",
        ),
        (
            worker.procesar_reporte_diario,
            archivo,
            "procesar_reporte",
            "reportes: no se pudo encolar el envío del reporte",
        ),
    ],
)
def test_el_aviso_de_encolado_dice_el_origen(
    tarea: Any,
    modulo: Any,
    funcion: str,
    mensaje: str,
    en_worker: None,
    avisos: list[tuple[str, dict[str, Any]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def cola_caida(_id: uuid.UUID) -> None:
        raise RuntimeError("cola")

    monkeypatch.setattr(modulo, funcion, lambda _s, _id: [uuid.uuid4()])
    monkeypatch.setattr(diario, "recontar_pendiente", lambda _s, _id: None)
    monkeypatch.setattr(worker, "encolar_notificacion", cola_caida)

    tarea.func(str(uuid.uuid4()))

    assert [m for m, _ in avisos] == [f"{mensaje} (RuntimeError)"]
