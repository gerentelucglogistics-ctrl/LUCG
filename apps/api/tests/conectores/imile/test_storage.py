"""Storage privado del original IMILE (regla 6) y esquemas del reporte."""

import os
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from app.core import storage as core_storage
from app.core.config import get_settings
from app.core.errors import ErrorDominio
from app.modules.conectores.imile import storage
from app.modules.conectores.imile.columnas import MIME_XLSX
from app.modules.conectores.imile.errores import (
    OriginalNoEncontrado,
    StorageNoConfigurado,
    StorageNoDisponible,
)
from app.modules.conectores.imile.esquemas import ConteosOut, ImportacionOut

SHA = "ab" * 32
CLAVE = "clave-secreta-de-prueba"


def _con_transporte(
    monkeypatch: pytest.MonkeyPatch, manejador: Callable[[httpx.Request], httpx.Response]
) -> None:
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", CLAVE)
    get_settings.cache_clear()
    # El cliente HTTP vive en el adaptador genérico (fase 2.3); IMILE delega en él.
    monkeypatch.setattr(core_storage, "_cliente", httpx.Client(transport=httpx.MockTransport(manejador)))


@pytest.fixture(autouse=True)
def _limpiar_settings() -> Any:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_ruta_original_usa_fecha_de_bogota() -> None:
    # 03:00 UTC del 2 de noviembre son las 22:00 del 1 de noviembre en Bogotá.
    ruta = storage.ruta_original(SHA, datetime(2026, 11, 2, 3, 0, tzinfo=UTC))
    assert ruta == f"imile/2026-11-01/{SHA}.xlsx"


def test_subir_envia_post_con_upsert_y_clave(monkeypatch: pytest.MonkeyPatch) -> None:
    vistas: list[httpx.Request] = []

    def manejador(r: httpx.Request) -> httpx.Response:
        vistas.append(r)
        r.read()
        return httpx.Response(200, json={"Key": "x"})

    _con_transporte(monkeypatch, manejador)
    storage.subir(f"imile/2026-11-01/{SHA}.xlsx", b"PK-datos")
    (r,) = vistas
    assert r.method == "POST"
    assert r.url.path == f"/storage/v1/object/importaciones/imile/2026-11-01/{SHA}.xlsx"
    assert r.headers["x-upsert"] == "true"
    assert r.headers["apikey"] == CLAVE
    assert r.headers["authorization"] == f"Bearer {CLAVE}"
    assert r.headers["content-type"].startswith("multipart/form-data")
    assert f"Content-Type: {MIME_XLSX}".encode() in r.content
    assert b"PK-datos" in r.content


def test_storage_falso_guarda_y_descarga(storage_falso: dict[str, bytes]) -> None:
    ruta = f"imile/2026-11-01/{SHA}.xlsx"
    storage.subir(ruta, b"\x00PK\r\n\r\nbinario")
    assert storage_falso[ruta] == b"\x00PK\r\n\r\nbinario"
    assert storage.descargar(ruta) == b"\x00PK\r\n\r\nbinario"


def test_descargar_devuelve_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    def manejador(r: httpx.Request) -> httpx.Response:
        assert r.method == "GET"
        assert r.url.path == "/storage/v1/object/importaciones/imile/x.xlsx"
        return httpx.Response(200, content=b"contenido")

    _con_transporte(monkeypatch, manejador)
    assert storage.descargar("imile/x.xlsx") == b"contenido"


@pytest.mark.parametrize(
    ("status", "cuerpo"),
    [(404, {}), (400, {"error": "not_found"}), (400, {"statusCode": "404", "error": "otro"})],
)
def test_descargar_no_existe(monkeypatch: pytest.MonkeyPatch, status: int, cuerpo: dict[str, Any]) -> None:
    _con_transporte(monkeypatch, lambda _r: httpx.Response(status, json=cuerpo))
    with pytest.raises(OriginalNoEncontrado):
        storage.descargar("imile/x.xlsx")


def _red_caida(_r: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("sin red")


@pytest.mark.parametrize(
    "manejador",
    [
        lambda _r: httpx.Response(500, json={}),
        lambda _r: httpx.Response(403, json={"error": "Forbidden"}),
        lambda _r: httpx.Response(400, content=b"no es json"),
        _red_caida,
    ],
)
@pytest.mark.parametrize("operacion", ["subir", "descargar"])
def test_fallos_de_storage_son_no_disponible(
    monkeypatch: pytest.MonkeyPatch, manejador: Callable[[httpx.Request], httpx.Response], operacion: str
) -> None:
    _con_transporte(monkeypatch, manejador)
    with pytest.raises(StorageNoDisponible) as e:
        if operacion == "subir":
            storage.subir("imile/x.xlsx", b"datos")
        else:
            storage.descargar("imile/x.xlsx")
    assert CLAVE not in str(e.value)
    assert CLAVE not in e.value.detalle
    assert e.value.__cause__ is None


@pytest.mark.parametrize("operacion", ["subir", "descargar"])
def test_sin_clave_no_configurado(monkeypatch: pytest.MonkeyPatch, operacion: str) -> None:
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(StorageNoConfigurado) as e:
        if operacion == "subir":
            storage.subir("imile/x.xlsx", b"datos")
        else:
            storage.descargar("imile/x.xlsx")
    assert e.value.status == 503


def test_storage_local_real_upsert_y_descarga(clave_servicio: str) -> None:
    datos = b"PK\x03\x04" + os.urandom(256)
    ruta = f"imile/pruebas/{uuid.uuid4().hex}.xlsx"
    storage.subir(ruta, datos)
    storage.subir(ruta, datos)  # D-04: el mismo archivo otra vez no falla (upsert)
    assert storage.descargar(ruta) == datos


def test_storage_local_real_objeto_ausente(clave_servicio: str) -> None:
    with pytest.raises(OriginalNoEncontrado):
        storage.descargar(f"imile/pruebas/{uuid.uuid4().hex}.xlsx")


def _importacion(**kw: Any) -> dict[str, Any]:
    datos: dict[str, Any] = {
        "id": uuid.uuid4(),
        "cuenta_id": uuid.uuid4(),
        "conector": "IMILE",
        "tipo": "LLEGADA",
        "sha256": SHA,
        "nombre_archivo": "llegada.xlsx",
        "origen": "API",
        "estado": "PENDIENTE",
        "filas_total": None,
        "conteos": ConteosOut(
            creadas=0,
            aplicadas=0,
            repetidas=0,
            conflictos=0,
            errores=0,
            sin_llegada_registrada=0,
            fuera_cobertura=0,
        ),
        "error": None,
        "creado_en": datetime.fromisoformat("2026-11-01T09:00:00-05:00"),
        "iniciado_en": None,
        "terminado_en": None,
    }
    datos.update(kw)
    return datos


def test_importacion_out_horas_en_utc() -> None:
    out = ImportacionOut.model_validate(_importacion())
    assert out.model_dump(mode="json")["creado_en"] == "2026-11-01T14:00:00Z"


@pytest.mark.parametrize(("campo", "valor"), [("estado", "TERMINADA"), ("origen", "WEB"), ("tipo", "OTRO")])
def test_importacion_out_valida_literales(campo: str, valor: str) -> None:
    with pytest.raises(ValidationError):
        ImportacionOut.model_validate(_importacion(**{campo: valor}))


def test_errores_de_storage_son_de_dominio() -> None:
    for e in (StorageNoConfigurado(), StorageNoDisponible(), OriginalNoEncontrado()):
        assert isinstance(e, ErrorDominio)
