"""API de relaciones de llegada (D-01, D-03, D-04) y tarea `procesar_relacion` del worker.

Los endpoints usan `sesion_lucg` (transacción externa que se revierte): se sustituyen `sesion_dep` y
`sesion_importacion`; el Storage es `storage_falso` y `encolar_relacion` se reemplaza por un registro de
llamadas. Las pruebas del worker real confirman datos (app.eventos no admite DELETE): cuentas y referencias
únicas.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from procrastinate import JobContext
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import SessionLocal
from app.jobs import worker
from app.jobs.worker import FalloImportacion, encolar_relacion, procesar_relacion
from app.jobs.worker import app as worker_app
from app.modules.conectores.imile.columnas import MAX_BYTES, MIME_XLSX
from app.modules.recepcion import relaciones
from app.modules.recepcion import router as router_recepcion
from app.modules.recepcion.errores import RelacionNoEncontrada
from tests.conftest import StorageFalso
from tests.fabricas import crear_contrato, crear_cuenta, crear_usuario, fijar_contexto
from tests.recepcion.conftest import REGLAS_RELACION, fixture_bytes

URL = "/api/v1/relaciones"
PROBLEMA = "application/problem+json"
VALIDA = fixture_bytes("valida.xlsx")
CSV = fixture_bytes("excel_es_co.csv")


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def encolados(monkeypatch: pytest.MonkeyPatch, sesion_lucg: Session) -> list[tuple[uuid.UUID, bool]]:
    """Llamadas a encolar_relacion: (id, la relación ya existía en la base al encolar)."""
    llamadas: list[tuple[uuid.UUID, bool]] = []

    async def _encolar(relacion_id: uuid.UUID) -> None:
        existe = sesion_lucg.execute(
            text("select exists (select 1 from app.relaciones where id = :id)"), {"id": relacion_id}
        ).scalar_one()
        llamadas.append((relacion_id, existe))

    monkeypatch.setattr(router_recepcion, "encolar_relacion", _encolar)
    return llamadas


@pytest.fixture
def api(
    api_lectura: TestClient,
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    encolados: list[tuple[uuid.UUID, bool]],
) -> Iterator[TestClient]:
    from app.main import app

    def _sesion_importacion() -> Iterator[Session]:
        try:
            yield sesion_lucg
        finally:
            fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    app.dependency_overrides[router_recepcion.sesion_importacion] = _sesion_importacion
    try:
        yield api_lectura
    finally:
        app.dependency_overrides.pop(router_recepcion.sesion_importacion, None)


@pytest.fixture
def cabeceras(emitir_token: Callable[..., str], sesion_lucg: Session) -> Callable[..., dict[str, str]]:
    """Token con los roles dados e Idempotency-Key nueva (o la dada; None la omite)."""

    def _cabeceras(
        roles: list[str] | None = None,
        org_tipo: str = "lucg",
        org_id: uuid.UUID | None = None,
        clave: str | None = "",
    ) -> dict[str, str]:
        usuario = crear_usuario(sesion_lucg, roles or ["coordinador"], org_tipo=org_tipo, cuenta_id=org_id)
        h = {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}
        if clave is not None:
            h["Idempotency-Key"] = clave or str(uuid.uuid4())
        return h

    return _cabeceras


def _subir(
    api: TestClient,
    cuenta: uuid.UUID,
    headers: dict[str, str],
    datos: bytes = CSV,
    nombre: str = "relacion.csv",
    mime: str = "text/csv",
) -> Any:
    return api.post(
        URL,
        files={"archivo": (nombre, datos, mime)},
        data={"cuenta_id": str(cuenta), "fecha_anunciada": "2026-12-10"},
        headers=headers,
    )


def _problema(r: Any, status: int, codigo: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith(PROBLEMA)
    assert r.json()["title"] == codigo


# --- POST -----------------------------------------------------------------------------------------


def test_post_csv_202_importando_y_encola_despues_del_commit(
    api: TestClient,
    cuenta_directo: uuid.UUID,
    cabeceras: Callable[..., dict[str, str]],
    storage_falso: StorageFalso,
    encolados: list[tuple[uuid.UUID, bool]],
) -> None:
    r = _subir(api, cuenta_directo, cabeceras())

    assert r.status_code == 202, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "IMPORTANDO"
    assert cuerpo["formato"] == "CSV"
    assert cuerpo["fecha_anunciada"] == "2026-12-10"
    assert encolados == [(uuid.UUID(cuerpo["id"]), True)]
    assert list(storage_falso.values()) == [CSV]


def test_post_misma_clave_devuelve_la_misma_relacion(
    api: TestClient, cuenta_directo: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    h = cabeceras(clave=f"clave-{uuid.uuid4()}")
    primera = _subir(api, cuenta_directo, h)
    segunda = _subir(api, cuenta_directo, h)
    assert primera.status_code == segunda.status_code == 202
    assert primera.json()["id"] == segunda.json()["id"]


def test_post_sin_clave_400(
    api: TestClient, cuenta_directo: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    _problema(_subir(api, cuenta_directo, cabeceras(clave=None)), 400, "IDEMPOTENCY_KEY_REQUERIDA")


def test_post_pdf_422(
    api: TestClient,
    cuenta_directo: uuid.UUID,
    cabeceras: Callable[..., dict[str, str]],
    storage_falso: StorageFalso,
) -> None:
    r = _subir(
        api, cuenta_directo, cabeceras(), datos=b"%PDF-1.7", nombre="relacion.pdf", mime="application/pdf"
    )
    _problema(r, 422, "ARCHIVO_INVALIDO")
    assert len(storage_falso) == 0


def test_post_mas_de_10_mb_413_antes_de_parsear(
    api: TestClient, cuenta_directo: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    r = _subir(api, cuenta_directo, cabeceras(), datos=b"x" * (MAX_BYTES + 128 * 1024))
    _problema(r, 413, "ARCHIVO_DEMASIADO_GRANDE")


def test_post_cuenta_imile_409(
    api: TestClient,
    cuenta_imile: uuid.UUID,
    cabeceras: Callable[..., dict[str, str]],
    storage_falso: StorageFalso,
    encolados: list[tuple[uuid.UUID, bool]],
) -> None:
    r = _subir(api, cuenta_imile, cabeceras(), datos=VALIDA, nombre="relacion.xlsx", mime=MIME_XLSX)
    _problema(r, 409, "CUENTA_CON_CONECTOR")
    assert len(storage_falso) == 0
    assert encolados == []


def test_post_bodega_403_y_get_200(
    api: TestClient, cuenta_directo: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    h = cabeceras(["bodega"])
    assert _subir(api, cuenta_directo, h).status_code == 403
    assert api.get(URL, headers=h).status_code == 200
    assert api.get(f"{URL}/plantilla", headers=h).status_code == 200
    assert api.get(f"{URL}/cuentas", headers=h).status_code == 403


def test_get_externo_403(
    api: TestClient, cuenta_directo: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    h = cabeceras(["administrador"], org_tipo="cuenta", org_id=cuenta_directo)
    assert api.get(URL, headers=h).status_code == 403
    assert api.get(f"{URL}/{uuid.uuid4()}", headers=h).status_code == 403


# --- GET ------------------------------------------------------------------------------------------


def test_get_detalle_con_avance_y_filas(
    api: TestClient,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    cabeceras: Callable[..., dict[str, str]],
) -> None:
    h = cabeceras()
    subida = _subir(api, cuenta_directo, h, datos=VALIDA, nombre="relacion.xlsx", mime=MIME_XLSX)
    relacion_id = uuid.UUID(subida.json()["id"])
    relaciones.procesar_relacion(sesion_lucg, relacion_id)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    r = api.get(f"{URL}/{relacion_id}", params={"limite": 2}, headers=h)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "ABIERTA"
    assert cuerpo["avance"] == {"esperados": 6, "recibidos": 0, "faltantes": 6, "sobrantes": 0, "danados": 0}
    assert [f["fila"] for f in cuerpo["filas"]] == [2, 3]
    assert cuerpo["siguiente_fila"] == 4
    assert cuerpo["filas"][0]["referencia"] == "REL-0001"

    lista = api.get(URL, params={"cuenta_id": str(cuenta_directo), "estado": "ABIERTA"}, headers=h).json()
    assert [i["id"] for i in lista["items"]] == [str(relacion_id)]


def test_get_inexistente_404(api: TestClient, cabeceras: Callable[..., dict[str, str]]) -> None:
    _problema(api.get(f"{URL}/{uuid.uuid4()}", headers=cabeceras()), 404, "RELACION_NO_ENCONTRADA")


def test_get_plantilla_xlsx(api: TestClient, cabeceras: Callable[..., dict[str, str]]) -> None:
    r = api.get(f"{URL}/plantilla", headers=cabeceras())
    assert r.status_code == 200
    assert r.headers["content-type"].startswith(MIME_XLSX)
    assert r.content[:2] == b"PK"


def test_get_cuentas_sin_imile_ni_inactivas(
    api: TestClient,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    cuenta_imile: uuid.UUID,
    cabeceras: Callable[..., dict[str, str]],
) -> None:
    inactiva = crear_cuenta(sesion_lucg, tipo="OCASIONAL")
    sesion_lucg.execute(text("update app.cuentas set estado = 'INACTIVA' where id = :c"), {"c": inactiva})
    r = api.get(f"{URL}/cuentas", headers=cabeceras())
    assert r.status_code == 200, r.text
    ids = {c["id"] for c in r.json()}
    assert str(cuenta_directo) in ids
    assert str(cuenta_imile) not in ids
    assert str(inactiva) not in ids


# --- worker ---------------------------------------------------------------------------------------


def _contexto(intentos_previos: int) -> JobContext:
    return cast(JobContext, SimpleNamespace(job=SimpleNamespace(attempts=intentos_previos)))


@pytest.fixture
def confirmados(engine_admin: Engine) -> tuple[uuid.UUID, uuid.UUID]:
    """(cuenta DIRECTO con contrato, coordinador) confirmados de verdad: el job abre su propia sesión."""
    with Session(engine_admin) as s:
        cuenta = crear_cuenta(s, f"Cuenta worker {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
        crear_contrato(s, cuenta, REGLAS_RELACION)
        usuario = crear_usuario(s, ["coordinador"])
        s.commit()
    return cuenta, usuario


def _csv_unico() -> bytes:
    sufijo = uuid.uuid4().hex[:10].upper()
    filas = [
        "referencia;bultos;destinatario;telefono;direccion;municipio",
        f"WRK-{sufijo}-1;2;Destinatario Prueba 1;3000000001;Calle 1;Apartadó",
        f"WRK-{sufijo}-2;1;Destinatario Prueba 2;3000000002;Calle 2;Turbo",
    ]
    return ("\r\n".join(filas) + "\r\n").encode()


def test_tarea_procesa_la_relacion(
    storage_falso: StorageFalso, confirmados: tuple[uuid.UUID, uuid.UUID], engine_admin: Engine
) -> None:
    cuenta, usuario = confirmados
    with SessionLocal() as s:
        creada = relaciones.crear_relacion(
            s,
            principal=Principal(user_id=str(usuario), org_tipo="lucg", org_id=None, roles=["coordinador"]),
            cuenta_id=cuenta,
            datos=_csv_unico(),
            nombre_archivo="relacion.csv",
            formato="CSV",
            fecha_anunciada=date(2026, 12, 10),
            clave=None,
            ahora=datetime.now(UTC),
        )

    procesar_relacion.func(_contexto(0), relacion_id=str(creada.relacion.id))

    with engine_admin.connect() as con:
        rel = con.execute(
            text("select estado, envios_creados, filas_error from app.relaciones where id = :id"),
            {"id": creada.relacion.id},
        ).one()
        esperados = con.execute(
            text("select count(*) from app.relacion_bultos where relacion_id = :id"),
            {"id": creada.relacion.id},
        ).scalar_one()
    assert tuple(rel) == ("ABIERTA", 2, 0)
    assert esperados == 3


@pytest.fixture
def fallidas(monkeypatch: pytest.MonkeyPatch) -> list[tuple[uuid.UUID, str]]:
    registro: list[tuple[uuid.UUID, str]] = []
    monkeypatch.setattr(relaciones, "marcar_fallida", lambda _s, i, e: registro.append((i, e)))
    return registro


def test_tarea_con_error_no_reintentable_marca_fallida(
    monkeypatch: pytest.MonkeyPatch, fallidas: list[tuple[uuid.UUID, str]]
) -> None:
    def _fallar(_s: Session, _id: uuid.UUID) -> None:
        raise RelacionNoEncontrada()

    monkeypatch.setattr(relaciones, "procesar_relacion", _fallar)
    relacion_id = uuid.uuid4()

    with pytest.raises(FalloImportacion, match=r"^RELACION_NO_ENCONTRADA$"):
        procesar_relacion.func(_contexto(0), relacion_id=str(relacion_id))

    assert fallidas == [(relacion_id, "RELACION_NO_ENCONTRADA")]


def test_tarea_con_fallo_pasajero_reintenta_y_marca_fallida_al_final(
    monkeypatch: pytest.MonkeyPatch, fallidas: list[tuple[uuid.UUID, str]]
) -> None:
    from app.core.storage import StorageNoDisponible

    def _fallar(_s: Session, _id: uuid.UUID) -> None:
        raise StorageNoDisponible()

    monkeypatch.setattr(relaciones, "procesar_relacion", _fallar)
    relacion_id = uuid.uuid4()

    with pytest.raises(FalloImportacion) as exc:
        procesar_relacion.func(_contexto(0), relacion_id=str(relacion_id))
    assert exc.value.reintentable
    assert fallidas == []

    with pytest.raises(FalloImportacion):
        procesar_relacion.func(_contexto(worker.MAX_INTENTOS_IMPORTACION - 1), relacion_id=str(relacion_id))
    assert fallidas == [(relacion_id, "STORAGE_NO_DISPONIBLE")]


def _jobs(engine: Engine, lock: str) -> list[dict[str, Any]]:
    with engine.connect() as con:
        sql = "select id, status, attempts from procrastinate_jobs where queueing_lock = :l or lock = :l"
        return [dict(f) for f in con.execute(text(sql), {"l": lock}).mappings()]


async def test_encolar_relacion_dos_veces_deja_un_solo_job(engine_admin: Engine) -> None:
    inexistente = uuid.uuid4()

    async with worker_app.open_async():
        await encolar_relacion(inexistente)
        await encolar_relacion(inexistente)  # AlreadyEnqueued se ignora
        assert len(_jobs(engine_admin, f"relacion:{inexistente}")) == 1
        # El job no queda en cola: se procesa aquí (no existe: falla sin reintentos).
        await worker_app.run_worker_async(queues=["default"], wait=False)

    assert [(j["status"], j["attempts"]) for j in _jobs(engine_admin, f"relacion:{inexistente}")] == [
        ("failed", 1)
    ]
