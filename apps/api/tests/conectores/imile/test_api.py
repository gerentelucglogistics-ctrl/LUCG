"""API del importador IMILE (D-01, D-03): POST /importaciones/imile (202) y GET /importaciones/{id}.

Los endpoints usan `sesion_lucg` (transacción externa que se revierte): se sustituyen `sesion_dep` y
`sesion_importacion`. El Storage es `storage_falso` y `encolar_importacion` se reemplaza por un registro de
llamadas: nada queda en la base, en Storage ni en la cola.
"""

import asyncio
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conectores.imile import router as router_imile
from app.modules.conectores.imile.columnas import MAX_BYTES
from app.modules.conectores.imile.servicio import crear_importacion, procesar_importacion
from tests.conectores.imile.conftest import fixture_bytes, hacer_libro
from tests.fabricas import (
    crear_contrato,
    crear_cuenta,
    crear_cuenta_imile,
    crear_usuario,
    fijar_contexto,
    poner_estado_cuenta,
)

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
    api_lectura: TestClient,
    sesion_lucg: Session,
    storage_falso: dict[str, bytes],
    encolados: list[tuple[uuid.UUID, bool]],
) -> Iterator[TestClient]:
    """`api_lectura` (sesión de la prueba y usuarios de app.usuarios) más la sesión de la importación."""
    from app.main import app

    def _sesion_importacion() -> Iterator[Session]:
        try:
            yield sesion_lucg
        finally:
            fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    app.dependency_overrides[router_imile.sesion_importacion] = _sesion_importacion
    try:
        yield api_lectura
    finally:
        app.dependency_overrides.pop(router_imile.sesion_importacion, None)


@pytest.fixture
def cabeceras(emitir_token: Callable[..., str], sesion_lucg: Session) -> Callable[..., dict[str, str]]:
    """Cabeceras con token (org_tipo y roles dados) e Idempotency-Key nueva (o la dada; None la omite)."""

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
    cuenta = crear_cuenta(sesion_lucg, f"IMILE {uuid.uuid4().hex[:8]}")
    _problema(_subir(api, cuenta, cabeceras()), 409, "CUENTA_SIN_CONTRATO")


@pytest.mark.parametrize("con_contrato", [False, True])
def test_post_cuenta_sin_conector_409_sin_subir_ni_encolar(
    api: TestClient,
    sesion_lucg: Session,
    cabeceras: Callable[..., dict[str, str]],
    storage_falso: dict[str, bytes],
    encolados: list[tuple[uuid.UUID, bool]],
    con_contrato: bool,
) -> None:
    """El conector se comprueba antes que el contrato (D-05, D-14 de 3.5.1)."""
    cuenta = crear_cuenta(sesion_lucg)
    if con_contrato:
        crear_contrato(sesion_lucg, cuenta)

    _problema(_subir(api, cuenta, cabeceras()), 409, "CUENTA_SIN_CONECTOR")
    assert (storage_falso, encolados) == ({}, [])
    filas = sesion_lucg.execute(
        text("select count(*) from app.importaciones where cuenta_id = :c"), {"c": cuenta}
    ).scalar_one()
    assert filas == 0


def test_post_cuenta_sin_conector_inactiva_409_cuenta_inactiva(
    api: TestClient, sesion_lucg: Session, cabeceras: Callable[..., dict[str, str]]
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    poner_estado_cuenta(sesion_lucg, cuenta, "INACTIVA")
    _problema(_subir(api, cuenta, cabeceras()), 409, "CUENTA_INACTIVA")


def test_inactiva_importacion_nueva_409(
    api: TestClient,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    cabeceras: Callable[..., dict[str, str]],
    storage_falso: dict[str, bytes],
    encolados: list[tuple[uuid.UUID, bool]],
) -> None:
    poner_estado_cuenta(sesion_lucg, cuenta_imile, "INACTIVA")
    _problema(_subir(api, cuenta_imile, cabeceras()), 409, "CUENTA_INACTIVA")
    assert (storage_falso, encolados) == ({}, [])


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
    h = cabeceras(roles=["consulta"], org_tipo="cuenta", org_id=cuenta_imile)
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


# --- lista paginada (D-01.2 de 1.5) ---------------------------------------------------------------

LISTA = "/api/v1/importaciones"


def _insertar_importacion(
    s: Session, cuenta: uuid.UUID, *, tipo: str = "LLEGADA", estado: str = "COMPLETADA", hace_min: int = 0
) -> uuid.UUID:
    """Importación sembrada directo en la tabla, con `creado_en` explícito (now() es fijo)."""
    fila = s.execute(
        text(
            "insert into app.importaciones (cuenta_id, tipo, sha256, ruta_storage, origen, estado, creado_en)"
            " values (:c, :t, :sha, 'x/y.xlsx', 'CLI', :e, now() - make_interval(mins => :m)) returning id"
        ),
        {"c": cuenta, "t": tipo, "sha": uuid.uuid4().hex + uuid.uuid4().hex, "e": estado, "m": hace_min},
    ).scalar_one()
    return uuid.UUID(str(fila))


def test_lista_importaciones_pagina_orden_y_total(
    api: TestClient, sesion_lucg: Session, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    otra = crear_cuenta(sesion_lucg)
    ids = [_insertar_importacion(sesion_lucg, cuenta_imile, hace_min=m) for m in (30, 20, 10)]
    _insertar_importacion(sesion_lucg, otra)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    h = cabeceras()

    r = api.get(LISTA, params={"cuenta_id": str(cuenta_imile), "limite": 2}, headers=h)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["total"], cuerpo["posicion"], cuerpo["limite"]) == (3, 0, 2)
    assert [i["id"] for i in cuerpo["items"]] == [str(ids[2]), str(ids[1])]
    assert cuerpo["items"][0]["conteos"]["aplicadas"] == 0

    resto = api.get(
        LISTA, params={"cuenta_id": str(cuenta_imile), "posicion": 2, "limite": 2}, headers=h
    ).json()
    assert [i["id"] for i in resto["items"]] == [str(ids[0])]

    ajena = api.get(LISTA, params={"cuenta_id": str(otra)}, headers=h).json()
    assert ajena["total"] == 1


def test_lista_importaciones_filtros_tipo_y_estado(
    api: TestClient, sesion_lucg: Session, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    _insertar_importacion(sesion_lucg, cuenta_imile, tipo="LLEGADA", estado="COMPLETADA", hace_min=3)
    entregas = _insertar_importacion(sesion_lucg, cuenta_imile, tipo="ENTREGAS", estado="FALLIDA", hace_min=2)
    _insertar_importacion(sesion_lucg, cuenta_imile, tipo="ENTREGAS", estado="COMPLETADA", hace_min=1)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    h = cabeceras()
    base = {"cuenta_id": str(cuenta_imile)}

    por_tipo = api.get(LISTA, params={**base, "tipo": "ENTREGAS"}, headers=h).json()
    assert por_tipo["total"] == 2
    assert {i["tipo"] for i in por_tipo["items"]} == {"ENTREGAS"}

    por_estado = api.get(LISTA, params={**base, "estado": "COMPLETADA"}, headers=h).json()
    assert por_estado["total"] == 2

    ambos = api.get(LISTA, params={**base, "tipo": "ENTREGAS", "estado": "FALLIDA"}, headers=h).json()
    assert [i["id"] for i in ambos["items"]] == [str(entregas)]

    assert api.get(LISTA, params={**base, "tipo": "OTRO"}, headers=h).status_code == 422
    assert api.get(LISTA, params={**base, "estado": "OTRO"}, headers=h).status_code == 422


def test_lista_importaciones_vacia_y_parametros(
    api: TestClient, sesion_lucg: Session, cabeceras: Callable[..., dict[str, str]]
) -> None:
    vacia = crear_cuenta_imile(sesion_lucg)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    h = cabeceras()
    r = api.get(LISTA, params={"cuenta_id": str(vacia)}, headers=h).json()
    assert (r["total"], r["items"]) == (0, [])
    assert api.get(LISTA, headers=h).status_code == 422  # cuenta_id es obligatoria
    assert api.get(LISTA, params={"cuenta_id": str(vacia), "limite": 501}, headers=h).status_code == 422


def test_lista_importaciones_permisos(
    api: TestClient, cuenta_imile: uuid.UUID, cabeceras: Callable[..., dict[str, str]]
) -> None:
    params = {"cuenta_id": str(cuenta_imile)}
    assert api.get(LISTA, params=params).status_code == 401
    cuenta = cabeceras(roles=["consulta"], org_tipo="cuenta", org_id=cuenta_imile)
    assert api.get(LISTA, params=params, headers=cuenta).status_code == 403
    assert api.get(LISTA, params=params, headers=cabeceras(roles=["repartidor"])).status_code == 403
    assert api.get(LISTA, params=params, headers=cabeceras(roles=["superadministrador"])).status_code == 200
