"""El PDF del acta de devolución en el worker y su URL (fase 4.1, D-10; T-4.1-28, T-4.1-31).

La tarea corre con `SessionLocal` sustituida por `sesion_lucg` y `storage_falso`; nada queda en la base,
salvo en la prueba del encolado, que necesita un commit de verdad.
"""

import hashlib
import uuid
from collections.abc import Callable
from contextlib import nullcontext
from datetime import timedelta
from typing import Any

import httpx
import pytest
import sentry_sdk
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.db import SessionLocal
from app.jobs import worker
from app.jobs.worker import FalloImportacion
from app.jobs.worker import app as worker_app
from app.modules.devoluciones import consulta, lotes
from app.modules.devoluciones import router as router_devoluciones
from tests.conftest import StorageFalso
from tests.devoluciones.test_concurrencia import preparar
from tests.envios.conftest import Actores
from tests.fabricas_bodega import crear_envio_bultos
from tests.fabricas_devoluciones import sembrar_lote, sembrar_por_devolver
from tests.inventario.conftest import Cabeceras, principal
from tests.novedades.ayudas_consola import cuenta

URL = "/api/v1/devoluciones/lotes"
_LOTE = text("select cuenta_id, cerrado_en, pdf_ruta, pdf_sha256 from app.lotes_devolucion where id = :l")

Lote = Callable[..., uuid.UUID]


@pytest.fixture
def lote(sesion_lucg: Session, actores: Actores) -> Lote:
    """Lote de una cuenta nueva con un bulto, en `estado`."""

    def _lote(estado: str = "CERRADO") -> uuid.UUID:
        c = cuenta(sesion_lucg)
        e = crear_envio_bultos(sesion_lucg, c, n=1, actores=actores)
        sembrar_por_devolver(sesion_lucg, e.envio_id, actores["coordinador"])
        return sembrar_lote(sesion_lucg, c, e.bultos, estado, actor=actores["coordinador"])

    return _lote


@pytest.fixture
def en_worker(monkeypatch: pytest.MonkeyPatch, sesion_lucg: Session) -> None:
    monkeypatch.setattr(worker, "SessionLocal", lambda: nullcontext(sesion_lucg))


@pytest.fixture
def pedir(api: TestClient, cabeceras: Cabeceras) -> Callable[..., httpx.Response]:
    def _pedir(ruta: str, rol: str = "bodega") -> httpx.Response:
        r: httpx.Response = api.get(f"{URL}/{ruta}", headers=cabeceras(rol, None))
        return r

    return _pedir


def _fila(s: Session, lote_id: uuid.UUID) -> Any:
    return s.execute(_LOTE, {"l": lote_id}).one()


def test_procesar_sube_el_pdf_y_fija_ruta_y_huella_una_vez(
    sesion_lucg: Session, lote: Lote, en_worker: None, storage_falso: StorageFalso
) -> None:
    lote_id = lote()
    worker.procesar_lote_devolucion.func(lote_id=str(lote_id))

    fila = _fila(sesion_lucg, lote_id)
    assert fila.pdf_ruta == f"devoluciones/actas/{fila.cuenta_id}/{lote_id}.pdf"
    datos = storage_falso["actas", fila.pdf_ruta]
    assert datos.startswith(b"%PDF")
    assert fila.pdf_sha256 == hashlib.sha256(datos).hexdigest()

    storage_falso.clear()
    worker.procesar_lote_devolucion.func(lote_id=str(lote_id))
    assert not storage_falso  # ni sube de nuevo
    assert _fila(sesion_lucg, lote_id)[2:] == fila[2:]


def test_procesar_encola_las_notificaciones_pendientes_del_lote(
    sesion_lucg: Session,
    lote: Lote,
    en_worker: None,
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lote_id = lote()
    nid = sesion_lucg.execute(
        text(
            "insert into app.notificaciones (cuenta_id, lote_devolucion_id, destinatarios)"
            " select cuenta_id, id, array['a@cuenta.example.test'] from app.lotes_devolucion"
            " where id = :l returning id"
        ),
        {"l": lote_id},
    ).scalar_one()
    encoladas: list[uuid.UUID] = []
    monkeypatch.setattr(worker, "encolar_notificacion", encoladas.append)

    worker.procesar_lote_devolucion.func(lote_id=str(lote_id))

    assert encoladas == [nid]


@pytest.mark.parametrize("estado", ["ABIERTO", "ANULADO", None])
def test_procesar_un_lote_sin_acta_no_hace_nada(
    lote: Lote, en_worker: None, storage_falso: StorageFalso, estado: str | None
) -> None:
    lote_id = lote(estado) if estado else uuid.uuid4()
    worker.procesar_lote_devolucion.func(lote_id=str(lote_id))
    assert not storage_falso


def test_procesar_no_imprime_un_acta_que_no_coincide_con_su_huella(
    engine_admin: Engine, storage_falso: StorageFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    # El trigger no deja alterar el acta guardada: se altera el cálculo.
    e = preparar(engine_admin, envios=1, leidos=1)
    with SessionLocal() as s:
        lotes.cerrar_lote(s, principal(e.actores, "bodega"), lote_id=e.lote, clave=str(uuid.uuid4()))
        s.commit()
    monkeypatch.setattr(consulta, "huella", lambda _c: "0" * 64)
    avisos: list[str] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda m, **_kw: avisos.append(m))

    with pytest.raises(FalloImportacion, match="INTEGRIDAD_LOTE"):
        worker.procesar_lote_devolucion.func(lote_id=str(e.lote))

    assert not storage_falso
    assert avisos == ["devoluciones: huella de lote no coincide"]


def test_storage_caido_se_reintenta_y_no_fija_nada(
    sesion_lucg: Session, lote: Lote, en_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def caido(*_a: Any) -> None:
        raise storage.StorageNoDisponible()

    monkeypatch.setattr(storage, "subir", caido)
    lote_id = lote()

    with pytest.raises(FalloImportacion) as exc:
        worker.procesar_lote_devolucion.func(lote_id=str(lote_id))

    assert exc.value.codigo == "STORAGE_NO_DISPONIBLE" and exc.value.reintentable
    assert _fila(sesion_lucg, lote_id).pdf_sha256 is None


def test_el_periodico_encola_los_cerrados_sin_pdf(
    sesion_lucg: Session,
    lote: Lote,
    en_worker: None,
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cerrado, abierto = lote(), lote("ABIERTO")
    cerrado_en = _fila(sesion_lucg, cerrado).cerrado_en
    encolados: list[uuid.UUID] = []
    monkeypatch.setattr(worker, "encolar_lote_devolucion_sync", encolados.append)

    def pasada(despues: timedelta) -> None:
        encolados.clear()
        worker.reconciliar_lotes_devolucion.func(timestamp=int((cerrado_en + despues).timestamp()))

    pasada(timedelta(minutes=5))
    assert cerrado not in encolados  # recién cerrado: su job aún puede estar en curso
    pasada(timedelta(minutes=11))
    assert cerrado in encolados and abierto not in encolados

    worker.procesar_lote_devolucion.func(lote_id=str(cerrado))
    pasada(timedelta(hours=1))
    assert cerrado not in encolados


def test_periodico_registrado_cada_10_minutos() -> None:
    periodicas = {p.task.name: p for p in worker_app.periodic_registry.periodic_tasks.values()}
    assert periodicas["reconciliar_lotes_devolucion"].cron == "*/10 * * * *"
    assert worker.reconciliar_lotes_devolucion.queueing_lock == "reconciliar_lotes_devolucion"


async def test_encolar_dos_veces_deja_un_job(engine_admin: Engine) -> None:
    lote_id = uuid.uuid4()  # inexistente: el job es no-op
    lock = f"lote_devolucion:{lote_id}"

    async with worker_app.open_async():
        await worker.encolar_lote_devolucion(lote_id)
        await worker.encolar_lote_devolucion(lote_id)

    with engine_admin.connect() as con:
        sql = "select task_name from procrastinate_jobs where lock = :l"
        assert list(con.execute(text(sql), {"l": lock}).scalars()) == ["procesar_lote_devolucion"]


async def test_el_cierre_encola_despues_del_commit_y_al_reenviar_vuelve_a_encolar(
    engine_admin: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    e = preparar(engine_admin, envios=1, leidos=1)
    vistos: list[tuple[uuid.UUID, str]] = []

    async def encolar(lote_id: uuid.UUID) -> None:
        with engine_admin.connect() as con:  # otra sesión: solo ve lo confirmado
            sql = "select estado from app.lotes_devolucion where id = :l"
            vistos.append((lote_id, con.execute(text(sql), {"l": lote_id}).scalar_one()))

    monkeypatch.setattr(router_devoluciones, "encolar_lote_devolucion", encolar)
    clave = str(uuid.uuid4())
    for _ in range(2):
        with SessionLocal() as s:
            await router_devoluciones.cerrar_lote(e.lote, principal(e.actores, "bodega"), s, clave)

    assert vistos == [(e.lote, "CERRADO")] * 2


def test_la_url_del_pdf_y_pdf_listo(
    lote: Lote,
    en_worker: None,
    storage_falso: StorageFalso,
    pedir: Callable[..., httpx.Response],
) -> None:
    lote_id = lote()
    r = pedir(f"{lote_id}/pdf")
    assert (r.status_code, r.json()["title"]) == (409, "PDF_EN_PROCESO")
    assert pedir(str(lote_id)).json()["pdf_listo"] is False

    worker.procesar_lote_devolucion.func(lote_id=str(lote_id))

    r = pedir(f"{lote_id}/pdf")
    assert r.status_code == 200, r.text
    assert r.json()["expira_en_segundos"] == 300
    assert "/object/sign/actas/devoluciones/actas/" in r.json()["url"]
    assert pedir(str(lote_id)).json()["pdf_listo"] is True


@pytest.mark.parametrize("estado", ["ABIERTO", "ANULADO"])
def test_url_del_pdf_de_un_lote_sin_acta(
    lote: Lote, pedir: Callable[..., httpx.Response], estado: str
) -> None:
    r = pedir(f"{lote(estado)}/pdf")
    assert (r.status_code, r.json()["title"]) == (409, "LOTE_SIN_ACTA")


def test_url_del_pdf_de_un_lote_inexistente_y_sin_permiso(
    lote: Lote, pedir: Callable[..., httpx.Response]
) -> None:
    r = pedir(f"{uuid.uuid4()}/pdf")
    assert (r.status_code, r.json()["title"]) == (404, "LOTE_NO_ENCONTRADO")
    assert pedir(f"{lote()}/pdf", rol="repartidor").status_code == 403
