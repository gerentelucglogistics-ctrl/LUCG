"""El cruce se mide solo (fase 4.4, D-06 y D-07; ADR-038 §4).

La cola es de memoria: se ejecutan las mismas tareas que encola el worker, con los mismos argumentos. El
barrido se limita a la cuenta de la prueba para no depender de lo que haya en la base local.
"""

import json
import uuid
from collections.abc import Iterator
from contextlib import nullcontext
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
import sentry_sdk
from procrastinate.testing import InMemoryConnector
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.jobs import worker
from app.jobs.worker import FalloImportacion
from app.modules.conectores.imile.errores import StorageNoDisponible
from app.modules.cruce import archivos, barrido
from app.modules.envios.estados import TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.reportes import diario
from tests.conectores.imile.conftest import importar_bytes
from tests.conftest import StorageFalso
from tests.cruce import libros
from tests.cruce.conftest import Importar, guia_unica, mediciones
from tests.envios.conftest import (
    Actores,
    crear_actores,
    datos_envio,
    de_usuario,
    hoja_de,
    payload_bodega,
    payload_rutas,
    registrar_salida_prueba,
    zona_de_catalogo,
)
from tests.reportes.conftest import registrar_en
from tests.reportes.test_calculo_diario import Envio

HOY = datetime.now(BOGOTA).date()
#: Un día ya pasado; `ahora` de la prueba es el reloj real.
D = HOY - timedelta(days=5)


def mediodia(dia: date) -> datetime:
    return datetime.combine(dia, time(12), BOGOTA)


def dias_desde(dia: date, hasta: date | None = None) -> list[date]:
    hasta = hasta or HOY - timedelta(days=1)
    return [dia + timedelta(days=k) for k in range((hasta - dia).days + 1)]


class Cola:
    """La cola de memoria: qué quedó pendiente y cómo correrlo."""

    def __init__(self, conector: InMemoryConnector) -> None:
        self.conector = conector
        self.tareas = {t.name: t for t in (worker.leer_archivo_cruce, worker.medir_cruce)}

    def pendientes(self, tarea: str | None = None) -> list[dict[str, Any]]:
        return [
            j
            for j in self.conector.jobs.values()
            if j["status"] == "todo" and tarea in (None, j["task_name"])
        ]

    def dias(self) -> list[date]:
        return sorted(date.fromisoformat(j["args"]["dia"]) for j in self.pendientes("medir_cruce"))

    def correr(self) -> None:
        while pendientes := self.pendientes():
            for job in pendientes:
                job["status"] = "succeeded"
                self.tareas[job["task_name"]].func(**job["args"])


@pytest.fixture
def cola(monkeypatch: pytest.MonkeyPatch, sesion_lucg: Session, cuenta_imile: uuid.UUID) -> Iterator[Cola]:
    monkeypatch.setattr(worker, "SessionLocal", lambda: nullcontext(sesion_lucg))
    monkeypatch.setattr(diario, "sesion_de_foto", lambda: nullcontext(sesion_lucg))
    monkeypatch.setattr(barrido, "cuentas_con_conector", lambda _s: [cuenta_imile])
    conector = InMemoryConnector()
    with worker.app.replace_connector(conector):
        yield Cola(conector)


def revisar(ahora: datetime | None = None) -> int:
    return worker.revisar_cruces.func(timestamp=int((ahora or datetime.now(UTC)).timestamp()))


def motivos(s: Session, cuenta: uuid.UUID) -> list[tuple[date, int, str]]:
    sql = text(
        "select dia, numero, motivo from app.cruce_mediciones where cuenta_id = :c order by dia, numero"
    )
    return [tuple(f) for f in s.execute(sql, {"c": cuenta})]


def intentos(s: Session, importacion: uuid.UUID) -> int:
    sql = text("select count(*) from app.cruce_archivos where importacion_id = :i")
    return s.execute(sql, {"i": importacion}).scalar_one()


@pytest.fixture
def actores(sesion_lucg: Session) -> Actores:
    return crear_actores(sesion_lucg)


def envio_de(s: Session, actores: Actores, cuenta: uuid.UUID, hecho: datetime) -> Envio:
    """Un envío creado y recibido a la hora `hecho`, registrado ahora."""
    registrado = diario.hora_de_la_base(s) + timedelta(seconds=1)
    r = registrar_en(
        s,
        de_usuario(actores, TipoEvento.ENVIO_CREADO),
        hecho_en=hecho,
        registrado_en=registrado,
        envio_nuevo=datos_envio(cuenta, guia_unica()),
    )
    envio = Envio(s, actores, r.envio_id, "", {})
    envio.registrar(TipoEvento.RECEPCION_ESCANEO, registrado + timedelta(seconds=1), hecho=hecho)
    return envio


def salir_a_ruta(s: Session, actores: Actores, envio: Envio, hecho: datetime) -> None:
    """La salida a ruta del día de `hecho`, registrada ahora."""
    hoja = hoja_de(s, actores["repartidor"])
    zona = zona_de_catalogo(s)
    registrado = diario.hora_de_la_base(s) + timedelta(seconds=10)
    tipos = (
        TipoEvento.CLASIFICADO,
        TipoEvento.ASIGNADO,
        TipoEvento.CUSTODIA_REPARTIDOR,
        TipoEvento.RUTA_INICIADA,
    )
    for k, tipo in enumerate(tipos, start=1):
        if tipo is TipoEvento.RUTA_INICIADA:
            registrar_salida_prueba(s, hoja)
        payload = payload_bodega(tipo, zona) | payload_rutas(tipo, hoja)
        minutos = timedelta(minutes=k)
        envio.registrar(tipo, registrado + timedelta(seconds=k), hecho=hecho + minutos, payload=payload)


# --- el encadenado -------------------------------------------------------------------------------------


@pytest.mark.parametrize("camino", ["excepcion", "retorno_normal"])
def test_una_importacion_fallida_encola_la_lectura(
    cola: Cola, monkeypatch: pytest.MonkeyPatch, camino: str
) -> None:
    importacion = uuid.uuid4()
    marcadas: list[uuid.UUID] = []

    def procesar(_s: Session, _id: uuid.UUID) -> Any:
        if camino == "excepcion":
            raise ValueError("Juan Perez 3001234567")

        class Fallida:
            estado = "FALLIDA"

        return Fallida()

    monkeypatch.setattr(worker, "procesar_importacion", procesar)
    monkeypatch.setattr(worker, "marcar_fallida", lambda _s, i, _e: marcadas.append(i))
    contexto: Any = type("C", (), {"job": type("J", (), {"attempts": 0})})

    if camino == "excepcion":
        with pytest.raises(FalloImportacion):
            worker.procesar_importacion_imile.func(contexto, importacion_id=str(importacion))
        assert marcadas == [importacion]
    else:
        worker.procesar_importacion_imile.func(contexto, importacion_id=str(importacion))

    (job,) = cola.pendientes("leer_archivo_cruce")
    assert job["args"] == {"importacion_id": str(importacion)}


def test_un_reintento_pendiente_no_encola(cola: Cola, monkeypatch: pytest.MonkeyPatch) -> None:
    def procesar(_s: Session, _id: uuid.UUID) -> None:
        raise StorageNoDisponible()

    monkeypatch.setattr(worker, "procesar_importacion", procesar)
    contexto: Any = type("C", (), {"job": type("J", (), {"attempts": 0})})

    with pytest.raises(FalloImportacion):
        worker.procesar_importacion_imile.func(contexto, importacion_id=str(uuid.uuid4()))

    assert cola.pendientes() == []


def test_tres_archivos_del_mismo_dia_dejan_una_medicion_pendiente_por_dia(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar, cola: Cola
) -> None:
    for _ in range(3):
        imp = importar(cuenta_imile, [(guia_unica(), D)])
        worker.leer_archivo_cruce.func(importacion_id=str(imp.id))

    assert cola.dias() == dias_desde(D)
    assert {(j["lock"], j["priority"]) for j in cola.pendientes("medir_cruce")} == {
        (f"cruce:{cuenta_imile}", worker.PRIORIDAD_CRUCE)
    }


def test_con_una_importacion_y_un_cruce_pendientes_se_toma_primero_la_importacion(
    engine_admin: Engine,
) -> None:
    """Con la función real de la cola, en una transacción que se revierte."""
    assert worker.PRIORIDAD_CRUCE < worker.procesar_importacion_imile.priority
    assert worker.leer_archivo_cruce.priority == worker.medir_cruce.priority == worker.PRIORIDAD_CRUCE
    fila = text("insert into procrastinate_jobs (queue_name, task_name, priority) values (:q, :t, :p)")
    nombre = f"p-{uuid.uuid4().hex[:12]}"
    with engine_admin.connect() as con:
        transaccion = con.begin()
        for tarea in (worker.medir_cruce, worker.leer_archivo_cruce, worker.procesar_importacion_imile):
            con.execute(fila, {"q": nombre, "t": tarea.name, "p": tarea.priority})
        trabajador = con.execute(text("select * from procrastinate_register_worker_v1()")).scalar_one()
        primero = con.execute(
            text("select task_name from procrastinate_fetch_job_v2(array[:q]::varchar[], :w)"),
            {"q": nombre, "w": trabajador},
        ).scalar_one()
        transaccion.rollback()

    assert primero == "procesar_importacion_imile"


# --- el barrido ----------------------------------------------------------------------------------------


def test_periodico_registrado_cada_15_minutos() -> None:
    periodicas = {p.task.name: p for p in worker.app.periodic_registry.periodic_tasks.values()}
    assert periodicas["revisar_cruces"].cron == "*/15 * * * *"
    assert worker.revisar_cruces.queueing_lock == "revisar_cruces"


def test_un_encolado_perdido_lo_recoge_el_barrido_y_la_segunda_vuelta_no_encola_nada(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar, cola: Cola
) -> None:
    imp = importar(cuenta_imile, [(guia_unica(), D)])  # sin encadenar: se perdió

    revisar()

    assert [j["args"]["importacion_id"] for j in cola.pendientes("leer_archivo_cruce")] == [str(imp.id)]
    cola.correr()
    assert [m[0] for m in mediciones(sesion_lucg, cuenta_imile)] == dias_desde(D)

    revisar()  # recoge lo que registró la importación y fija las marcas
    cola.correr()
    antes = len(cola.conector.jobs)
    assert revisar() == 0
    assert revisar() == 0
    assert len(cola.conector.jobs) == antes


def test_dos_vueltas_con_la_cola_sin_atender_no_repiten_trabajos(
    cuenta_imile: uuid.UUID, importar: Importar, cola: Cola
) -> None:
    importar(cuenta_imile, [(guia_unica(), D)])

    revisar()
    antes = len(cola.conector.jobs)
    revisar()

    assert len(cola.conector.jobs) == antes


def test_una_entrega_sincronizada_tarde_vuelve_a_medir_su_dia(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, actores: Actores, cola: Cola
) -> None:
    envio = envio_de(sesion_lucg, actores, cuenta_imile, mediodia(D))
    salir_a_ruta(sesion_lucg, actores, envio, mediodia(D))
    revisar()
    assert cola.dias() == dias_desde(D)
    cola.correr()
    assert motivos(sesion_lucg, cuenta_imile)[0] == (D, 1, "PRIMERA")
    antes = len(cola.conector.jobs)
    revisar()
    assert len(cola.conector.jobs) == antes

    # Sincronizada días después: la entrega fue el día D.
    registrado = diario.hora_de_la_base(sesion_lucg) + timedelta(minutes=1)
    envio.intento(TipoEvento.INTENTO_EXITOSO, registrado, hecho=mediodia(D) + timedelta(hours=1))
    revisar()

    assert cola.dias() == dias_desde(D)
    assert {j["args"]["motivo"] for j in cola.pendientes()} == {"EVENTO_TARDIO"}
    cola.correr()
    assert (D, 2, "EVENTO_TARDIO") in motivos(sesion_lucg, cuenta_imile)
    antes = len(cola.conector.jobs)
    revisar()
    assert len(cola.conector.jobs) == antes


def fallo(s: Session, tarea: str, llave: str, args: dict[str, str]) -> None:
    """Un trabajo de la cola que agotó sus reintentos."""
    sql = text(
        "insert into public.procrastinate_jobs (queue_name, task_name, queueing_lock, args, status)"
        " values ('default', :t, :l, cast(:a as jsonb), 'failed')"
    )
    s.execute(sql, {"t": tarea, "l": llave, "a": json.dumps(args)})


def medido_y_quieto(cola: Cola) -> datetime:
    """Atiende la cola hasta que el barrido no encola nada; devuelve la hora de la última vuelta."""
    ahora = datetime.now(UTC)
    revisar(ahora)
    cola.correr()
    revisar(ahora)
    cola.correr()
    assert revisar(ahora) == 0
    assert cola.pendientes() == []
    return ahora


def test_una_medicion_que_agoto_sus_reintentos_se_repite_una_vez_por_hora(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, actores: Actores, cola: Cola
) -> None:
    s = sesion_lucg
    envio_de(s, actores, cuenta_imile, mediodia(D))
    ahora = medido_y_quieto(cola)
    llave = f"cruce:{cuenta_imile}:{D.isoformat()}"
    args = {"cuenta_id": str(cuenta_imile), "dia": D.isoformat(), "motivo": "EVENTO_TARDIO"}
    fallo(s, "medir_cruce", llave, args)

    revisar(ahora + timedelta(minutes=15))
    assert cola.dias() == []
    revisar(ahora + timedelta(hours=1, minutes=5))
    assert cola.dias() == [D]
    cola.correr()
    revisar(ahora + timedelta(hours=1, minutes=20))
    assert cola.dias() == []

    # Otro trabajo del mismo día, ya terminado, cierra el fallo.
    fallo(s, "medir_cruce", llave, args)
    s.execute(
        text(
            "update public.procrastinate_jobs set status = 'succeeded' where id ="
            " (select max(id) from public.procrastinate_jobs where queueing_lock = :l)"
        ),
        {"l": llave},
    )
    revisar(ahora + timedelta(hours=5))
    assert cola.dias() == []


def test_un_archivo_leido_cuyo_trabajo_fallo_vuelve_a_encolar_sus_dias(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar, cola: Cola
) -> None:
    imp = importar(cuenta_imile, [(guia_unica(), D)])
    medido_y_quieto(cola)
    fallo(sesion_lucg, "leer_archivo_cruce", f"cruce_archivo:{imp.id}", {"importacion_id": str(imp.id)})

    revisar()

    assert [j["args"]["importacion_id"] for j in cola.pendientes("leer_archivo_cruce")] == [str(imp.id)]


def test_un_reconteo_pendiente_desde_el_inicio_se_repite_solo(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    actores: Actores,
    cola: Cola,
) -> None:
    s = sesion_lucg
    envio_de(s, actores, cuenta_imile, mediodia(D))
    ahora = medido_y_quieto(cola)
    s.execute(
        text(
            "insert into app.cruce_mediciones (cuenta_id, dia, numero, huella, motivo, resultado, contenido,"
            " diferencias) values (:c, :d, 9, repeat('9', 64), 'MANUAL', 'EN_ESPERA',"
            ' \'{"reconteo": "PENDIENTE", "en_espera": true}\', 0)'
        ),
        {"c": cuenta_imile, "d": D},
    )
    s.execute(
        text("insert into app.cruce_inicios (cuenta_id, dia, actor_id) values (:c, :d, :a)"),
        {"c": cuenta_imile, "d": D, "a": actores["repartidor"]},
    )

    revisar(ahora + timedelta(minutes=15))
    assert cola.dias() == []
    revisar(ahora + timedelta(hours=1, minutes=5))
    assert cola.dias() == [D]


def test_con_tope_ayer_va_primero_y_lo_atrasado_sigue_del_mas_antiguo(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    actores: Actores,
    cola: Cola,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(worker, "DIAS_POR_VUELTA", 2)
    envio_de(sesion_lucg, actores, cuenta_imile, mediodia(D))
    todos = dias_desde(D)
    assert len(todos) == 5

    for tanda, quedan in [([todos[0], todos[-1]], 3), (todos[1:3], 1), (todos[3:4], 0)]:
        assert revisar() == quedan
        assert cola.dias() == tanda
        cola.correr()

    revisar()
    assert cola.dias() == []


def test_un_original_no_encontrado_se_vuelve_a_buscar_una_vez_al_dia_y_hasta_cinco(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    importar: Importar,
    storage_falso: StorageFalso,
    cola: Cola,
) -> None:
    imp = importar(cuenta_imile, [(guia_unica(), D)])
    storage_falso.clear()
    worker.leer_archivo_cruce.func(importacion_id=str(imp.id))
    assert intentos(sesion_lucg, imp.id) == 1
    ahora = datetime.now(UTC)

    revisar(ahora)
    assert cola.pendientes("leer_archivo_cruce") == []

    for dias in range(1, 8):
        revisar(ahora + timedelta(days=dias))
        cola.correr()

    assert intentos(sesion_lucg, imp.id) == archivos.MAX_INTENTOS
    assert barrido.importaciones_por_leer(sesion_lucg, ahora + timedelta(days=30)) == []


def test_sin_horas_legibles_el_dia_de_la_carga_se_mide_despues_de_medianoche(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: StorageFalso, cola: Cola
) -> None:
    imp = importar_bytes(sesion_lucg, cuenta_imile, libros.entregas([(guia_unica(), "ayer por la tarde")]))
    carga = diario.hora_de_la_base(sesion_lucg).astimezone(BOGOTA).date()
    worker.leer_archivo_cruce.func(importacion_id=str(imp.id))
    assert cola.dias() == []
    antes = datetime.combine(carga, time(23, 59), BOGOTA)

    assert barrido.dias_por_medir(sesion_lucg, antes) == []
    despues = barrido.dias_por_medir(sesion_lucg, antes + timedelta(minutes=2))

    assert [(p.cuenta_id, p.dia) for p in despues] == [(cuenta_imile, carga)]


def test_un_fallo_del_barrido_sale_solo_con_su_tipo(cola: Cola, monkeypatch: pytest.MonkeyPatch) -> None:
    def falla(*_a: Any) -> None:
        raise RuntimeError("Juan Perez 3001234567")

    monkeypatch.setattr(barrido, "dias_por_medir", falla)
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda *_a, **_kw: None)

    with pytest.raises(FalloImportacion, match=r"^RuntimeError$") as err:
        revisar()

    assert err.value.__context__ is None
