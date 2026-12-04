"""API del importador IMILE (D-01, D-03): POST /importaciones/imile (202) y GET /importaciones/{id}.

Los endpoints usan `sesion_lucg` (transacción externa que se revierte): se sustituyen `sesion_dep` y
`sesion_importacion`. El Storage es `storage_falso` y `encolar_importacion` se reemplaza por un registro de
llamadas: nada queda en la base, en Storage ni en la cola.
"""

import asyncio
import uuid
from collections.abc import Callable, Iterator
from typing import Annotated, Any

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal, principal_actual
from app.core.db import sesion_dep
from app.modules.conectores.imile import router as router_imile
from app.modules.conectores.imile.columnas import MAX_BYTES
from app.modules.conectores.imile.servicio import crear_importacion, procesar_importacion
from tests.conectores.imile.conftest import fixture_bytes, hacer_libro
from tests.envios.conftest import crear_cuenta, fijar_contexto

URL = "/api/v1/importaciones/imile"
MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PROBLEMA = "application/problem+json"
ENTREGAS = fixture_bytes("entregas_dia.xlsx")


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def encolados(monkeypatch: pytest.MonkeyPatch, sesion_lucg: Session) -> list[tuple[uuid.UUID, bool]]:
    """Llamadas a encolar_importacion: (id, la importación ya existía en la base al encolar)."""
    llamadas: list[tuple[uuid.UUID, bool]] = []

    async def _encolar(importacion_id: uuid.UUID) -> None:
        existe = sesion_lucg.execute(
            text("select exists (select 1 from app.importaciones where id = :id)"), {"id": importacion_id}
        ).scalar_one()
        llamadas.append((importacion_id, existe))

    monkeypatch.setattr(router_imile, "encolar_importacion", _encolar)
    return llamadas


@pytest.fixture
def api(
    client: TestClient,
    sesion_lucg: Session,
    storage_falso: dict[str, bytes],
    encolados: list[tuple[uuid.UUID, bool]],
) -> Iterator[TestClient]:
    """Cliente cuyos endpoints usan `sesion_lucg` con el contexto de RLS del token."""
    from app.main import app

    def _sesion(p: Annotated[Principal, Depends(principal_actual)]) -> Iterator[Session]:
        fijar_contexto(sesion_lucg, p.org_tipo, uuid.UUID(p.org_id) if p.org_id else None, p.roles)
        try:
            yield sesion_lucg
        finally:
            fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    def _sesion_importacion() -> Iterator[Session]:
        try:
            yield sesion_lucg
        finally:
            fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    app.dependency_overrides[sesion_dep] = _sesion
    app.dependency_overrides[router_imile.sesion_importacion] = _sesion_importacion
    try:
        yield client
    finally:
        app.dependency_overrides.pop(sesion_dep, None)
        app.dependency_overrides.pop(router_imile.sesion_importacion, None)


@pytest.fixture
def cabeceras(emitir_token: Callable[..., str]) -> Callable[..., dict[str, str]]:
    """Cabeceras con token (org_tipo y roles dados) e Idempotency-Key nueva (o la dada; None la omite)."""

    def _cabeceras(
        roles: list[str] | None = None,
        org_tipo: str = "lucg",
        org_id: uuid.UUID | None = None,
        clave: str | None = "",
    ) -> dict[str, str]:
        meta: dict[str, Any] = {"org_tipo": org_tipo, "roles": roles or ["coordinador"]}
        if org_id is not None:
            meta["org_id"] = str(org_id)
        h = {"Authorization": f"Bearer {emitir_token(app_metadata=meta)}"}
        if clave is not None:
            h["Idempotency-Key"] = clave or str(uuid.uuid4())
        return h

    return _cabeceras


def _subir(
    api: TestClient,
    cuenta: uuid.UUID | str,
    headers: dict[str, str],
    datos: bytes = ENTREGAS,
    nombre: str = "entregas_dia.xlsx",
) -> Any:
    return api.post(
        URL, files={"archivo": (nombre, datos, MIME_XLSX)}, data={"cuenta_id": str(cuenta)}, headers=headers
    )


def _problema(r: Any, status: int, codigo: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith(PROBLEMA)
    assert r.json()["title"] == codigo


# --- POST -----------------------------------------------------------------------------------------


def test_post_202_pendiente_y_encola_despues_del_commit(
    api: TestClient,
    cuenta_imile: uuid.UUID,
    cabeceras: Callable[..., dict[str, str]],
    storage_falso: dict[str, bytes],
    encolados: list[tuple[uuid.UUID, bool]],
) -> None:
    r = _subir(api, cuenta_imile, cabeceras())

    assert r.status_code == 202, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "PENDIENTE"
    assert cuerpo["tipo"] == "ENTREGAS"
    assert cuerpo["origen"] == "API"
    assert cuerpo["nombre_archivo"] == "entregas_dia.xlsx"
    assert encolados == [(uuid.UUID(cuerpo["id"]), True)]
    assert list(storage_falso.values()) == [ENTREGAS]


def test_post_misma_clave_mismo_archivo_misma_respuesta(
    api: TestClient,
    cuenta_imile: uuid.UUID,
    cabeceras: Callable[..., dict[str, str]],
    encolados: list[tuple[uuid.UUID, bool]],
) -> None:
    h = cabeceras(clave=f"clave-{uuid.uuid4()}")
    primera = _subir(api, cuenta_imile, h)
    segunda = _subir(api, cuenta_imile, h)

    assert primera.status_code == segunda.status_code == 202
    assert segunda.json()["id"] == primera.json()["id"]
    # Sigue PENDIENTE: se encola de nuevo (inofensivo: lock y queueing_lock por importación).
    assert [i for i, _ in encolados] == [uuid.UUID(primera.json()["id"])] * 2


def test_post_misma_clave_otro_archivo_422(
    api: TestClient, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    h = cabeceras(clave=f"clave-{uuid.uuid4()}")
    assert _subir(api, cuenta_imile, h).status_code == 202
    _problema(
        _subir(api, cuenta_imile, h, datos=fixture_bytes("llegada.xlsx")), 422, "IDEMPOTENCY_KEY_REUTILIZADA"
    )


def test_post_sin_clave_400(
    api: TestClient, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    _problema(_subir(api, cuenta_imile, cabeceras(clave=None)), 400, "IDEMPOTENCY_KEY_REQUERIDA")


def test_post_cabecera_desconocida_422_sin_encolar_ni_subir(
    api: TestClient,
    cuenta_imile: uuid.UUID,
    cabeceras: Callable[..., dict[str, str]],
    storage_falso: dict[str, bytes],
    encolados: list[tuple[uuid.UUID, bool]],
) -> None:
    datos = hacer_libro(["Columna", "Otra"], [["dato-secreto-de-celda", 1]])
    r = _subir(api, cuenta_imile, cabeceras(), datos=datos, nombre="raro.xlsx")

    _problema(r, 422, "ARCHIVO_NO_RECONOCIDO")
    assert "dato-secreto-de-celda" not in r.text
    assert encolados == []
    assert storage_falso == {}


@pytest.mark.parametrize("nombre", ["entregas.csv", "entregas", "entregas.xlsx.exe"])
def test_post_extension_distinta_de_xlsx_422(
    api: TestClient,
    cuenta_imile: uuid.UUID,
    cabeceras: Callable[..., dict[str, str]],
    encolados: list[tuple[uuid.UUID, bool]],
    nombre: str,
) -> None:
    _problema(_subir(api, cuenta_imile, cabeceras(), nombre=nombre), 422, "ARCHIVO_INVALIDO")
    assert encolados == []


def test_post_extension_xlsx_en_mayusculas_se_acepta(
    api: TestClient, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    assert _subir(api, cuenta_imile, cabeceras(), nombre="ENTREGAS.XLSX").status_code == 202


def test_post_no_es_xlsx_422(
    api: TestClient, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    _problema(_subir(api, cuenta_imile, cabeceras(), datos=b"no soy un zip"), 422, "ARCHIVO_INVALIDO")


def test_post_cuenta_sin_contrato_409(
    api: TestClient, sesion_lucg: Session, cabeceras: Callable[..., dict[str, str]]
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    _problema(_subir(api, cuenta, cabeceras()), 409, "CUENTA_SIN_CONTRATO")


def test_post_cuenta_id_no_uuid_422(api: TestClient, cabeceras: Callable[..., dict[str, str]]) -> None:
    r = _subir(api, "no-es-uuid", cabeceras())
    assert r.status_code == 422, r.text


def test_post_respuesta_de_error_sin_clave_de_servicio(
    api: TestClient, sesion_lucg: Session, cabeceras: Callable[..., dict[str, str]]
) -> None:
    r = _subir(api, crear_cuenta(sesion_lucg), cabeceras())
    assert r.status_code == 409
    assert "clave-falsa-de-prueba" not in r.text


# --- tope de tamaño (T-01.2-33) -------------------------------------------------------------------


def test_tamano_contenido_mayor_que_el_maximo_413(
    api: TestClient,
    cuenta_imile: uuid.UUID,
    cabeceras: Callable[..., dict[str, str]],
    encolados: list[tuple[uuid.UUID, bool]],
) -> None:
    # Cabe en el margen multipart (pasa el tope temprano) y lo corta la lectura con tope.
    r = _subir(api, cuenta_imile, cabeceras(), datos=b"x" * (MAX_BYTES + 1))
    _problema(r, 413, "ARCHIVO_DEMASIADO_GRANDE")
    assert encolados == []


def test_tamano_content_length_excesivo_413_sin_leer_el_cuerpo(api: TestClient) -> None:
    from app.main import app

    leido = False
    respuesta: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        nonlocal leido
        leido = True
        raise AssertionError("no debía leerse el cuerpo")

    async def send(mensaje: dict[str, Any]) -> None:
        respuesta.append(mensaje)

    largo = router_imile.MAX_BYTES + router_imile.MARGEN_MULTIPART + 1
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": URL,
        "raw_path": URL.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [
            (b"host", b"testserver"),
            (b"content-type", b"multipart/form-data; boundary=x"),
            (b"content-length", str(largo).encode()),
        ],
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
    }
    asyncio.run(app(scope, receive, send))  # type: ignore[arg-type]

    assert respuesta[0]["status"] == 413
    assert b"ARCHIVO_DEMASIADO_GRANDE" in respuesta[1]["body"]
    assert not leido


def _post_sin_content_length(
    api: TestClient, cuenta: uuid.UUID, headers: dict[str, str], bloques: Iterator[bytes]
) -> Any:
    """POST multipart con el archivo en streaming (generador): httpx lo manda sin Content-Length."""
    frontera = "fronteraprueba"

    def cuerpo() -> Iterator[bytes]:
        yield (
            f'--{frontera}\r\nContent-Disposition: form-data; name="cuenta_id"\r\n\r\n{cuenta}\r\n'
            f'--{frontera}\r\nContent-Disposition: form-data; name="archivo"; filename="e.xlsx"\r\n'
            f"Content-Type: {MIME_XLSX}\r\n\r\n"
        ).encode()
        yield from bloques
        yield f"\r\n--{frontera}--\r\n".encode()

    h = headers | {"Content-Type": f"multipart/form-data; boundary={frontera}"}
    return api.post(URL, content=cuerpo(), headers=h)


def test_tamano_cuerpo_sin_content_length_413(
    api: TestClient, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    bloque = b"x" * (1024 * 1024)
    bloques = iter([bloque] * (MAX_BYTES // len(bloque) + 2))
    r = _post_sin_content_length(api, cuenta_imile, cabeceras(), bloques)
    assert "content-length" not in r.request.headers
    _problema(r, 413, "ARCHIVO_DEMASIADO_GRANDE")


def test_tamano_cuerpo_sin_content_length_bajo_el_tope_202(
    api: TestClient, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    r = _post_sin_content_length(api, cuenta_imile, cabeceras(), iter([ENTREGAS]))
    assert r.status_code == 202, r.text


def test_tamano_post_normal_sigue_dando_202(
    api: TestClient, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    assert _subir(api, cuenta_imile, cabeceras()).status_code == 202


# --- permisos (D-03) ------------------------------------------------------------------------------


@pytest.mark.parametrize("roles", [["superadministrador"], ["coordinador"]])
def test_permiso_internos_autorizados_202(
    api: TestClient, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]], roles: list[str]
) -> None:
    assert _subir(api, cuenta_imile, cabeceras(roles=roles)).status_code == 202


def test_permiso_repartidor_interno_403(
    api: TestClient, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    h = cabeceras(roles=["repartidor"])
    assert _subir(api, cuenta_imile, h).status_code == 403
    assert api.get(f"/api/v1/importaciones/{uuid.uuid4()}", headers=h).status_code == 403


def test_permiso_usuario_de_cuenta_403(
    api: TestClient, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    h = cabeceras(roles=["usuario_cuenta"], org_tipo="cuenta", org_id=cuenta_imile)
    assert _subir(api, cuenta_imile, h).status_code == 403
    assert api.get(f"/api/v1/importaciones/{uuid.uuid4()}", headers=h).status_code == 403


def test_permiso_sin_token_401(
    api: TestClient, cuenta_imile: uuid.UUID, encolados: list[tuple[uuid.UUID, bool]]
) -> None:
    assert _subir(api, cuenta_imile, {"Idempotency-Key": str(uuid.uuid4())}).status_code == 401
    assert api.get(f"/api/v1/importaciones/{uuid.uuid4()}").status_code == 401
    assert encolados == []


# --- reporte (GET) --------------------------------------------------------------------------------


def _importar_llegada(s: Session, cuenta: uuid.UUID) -> None:
    creada = crear_importacion(
        s,
        cuenta_id=cuenta,
        datos=fixture_bytes("llegada.xlsx"),
        nombre_archivo="llegada.xlsx",
        origen="CLI",
        principal=None,
        clave=None,
    )
    procesar_importacion(s, creada.importacion.id)


def test_reporte_completada_con_conteos_y_paginas(
    api: TestClient, sesion_lucg: Session, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    _importar_llegada(sesion_lucg, cuenta_imile)
    h = cabeceras()
    importacion_id = _subir(api, cuenta_imile, h).json()["id"]
    procesar_importacion(sesion_lucg, uuid.UUID(importacion_id))
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    r = api.get(f"/api/v1/importaciones/{importacion_id}", headers=h)
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["estado"] == "COMPLETADA"
    assert rep["filas_total"] == 13
    assert rep["conteos"]["aplicadas"] == 13
    assert rep["conteos"]["errores"] == 0
    assert len(rep["filas"]) == 13
    assert rep["siguiente_fila"] is None

    pagina = api.get(
        f"/api/v1/importaciones/{importacion_id}",
        params={"resultado": "aplicada", "limite": 5},
        headers=h,
    ).json()
    assert [f["resultado"] for f in pagina["filas"]] == ["aplicada"] * 5
    siguiente = pagina["siguiente_fila"]
    assert siguiente == pagina["filas"][-1]["fila"] + 1

    resto = api.get(
        f"/api/v1/importaciones/{importacion_id}", params={"desde_fila": siguiente, "limite": 500}, headers=h
    ).json()
    assert len(resto["filas"]) == 8
    assert resto["filas"][0]["fila"] == siguiente

    vacio = api.get(f"/api/v1/importaciones/{importacion_id}", params={"resultado": "error"}, headers=h)
    assert vacio.json()["filas"] == []


def test_reporte_inexistente_404(api: TestClient, cabeceras: Callable[..., dict[str, str]]) -> None:
    r = api.get(f"/api/v1/importaciones/{uuid.uuid4()}", headers=cabeceras())
    _problema(r, 404, "IMPORTACION_NO_ENCONTRADA")


@pytest.mark.parametrize("params", [{"limite": 0}, {"limite": 501}, {"desde_fila": 1}, {"resultado": "otra"}])
def test_reporte_parametros_invalidos_422(
    api: TestClient, cabeceras: Callable[..., dict[str, str]], params: dict[str, Any]
) -> None:
    r = api.get(f"/api/v1/importaciones/{uuid.uuid4()}", params=params, headers=cabeceras())
    assert r.status_code == 422, r.text


def test_sesion_importacion_abre_sesion_sin_transaccion() -> None:
    gen = router_imile.sesion_importacion()
    s = next(gen)
    assert isinstance(s, Session)
    assert not s.in_transaction()
    gen.close()
