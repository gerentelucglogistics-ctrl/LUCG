"""Storage genérico de Supabase (regla 6): subir, descargar y URL firmada de lectura (fase 2.3)."""

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest

from app.core import storage
from app.core.config import get_settings
from app.core.errors import ErrorDominio

CLAVE = "clave-secreta-de-prueba"
URL = "http://127.0.0.1:55321"


@pytest.fixture(autouse=True)
def _limpiar_settings() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _con_transporte(
    monkeypatch: pytest.MonkeyPatch, manejador: Callable[[httpx.Request], httpx.Response]
) -> None:
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", CLAVE)
    get_settings.cache_clear()
    monkeypatch.setattr(storage, "_cliente", httpx.Client(transport=httpx.MockTransport(manejador)))


def _red_caida(_r: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("sin red")


def test_subir_con_bucket_mime_upsert_y_clave(monkeypatch: pytest.MonkeyPatch) -> None:
    vistas: list[httpx.Request] = []

    def manejador(r: httpx.Request) -> httpx.Response:
        vistas.append(r)
        r.read()
        return httpx.Response(200, json={"Key": "x"})

    _con_transporte(monkeypatch, manejador)
    storage.subir("evidencias", "recepcion/c/abc.jpg", b"\xff\xd8jpeg", "image/jpeg")
    (r,) = vistas
    assert r.method == "POST"
    assert r.url.path == "/storage/v1/object/evidencias/recepcion/c/abc.jpg"
    assert r.headers["x-upsert"] == "true"
    assert r.headers["apikey"] == CLAVE
    assert r.headers["authorization"] == f"Bearer {CLAVE}"
    assert b"Content-Type: image/jpeg" in r.content
    assert b'filename="abc.jpg"' in r.content
    assert b"\xff\xd8jpeg" in r.content


def test_descargar_devuelve_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    def manejador(r: httpx.Request) -> httpx.Response:
        assert r.method == "GET"
        assert r.url.path == "/storage/v1/object/actas/actas/c/a.pdf"
        return httpx.Response(200, content=b"%PDF")

    _con_transporte(monkeypatch, manejador)
    assert storage.descargar("actas", "actas/c/a.pdf") == b"%PDF"


@pytest.mark.parametrize(
    ("status", "cuerpo"),
    [(404, {}), (400, {"error": "not_found"}), (400, {"statusCode": "404", "error": "otro"})],
)
def test_descargar_objeto_inexistente(
    monkeypatch: pytest.MonkeyPatch, status: int, cuerpo: dict[str, Any]
) -> None:
    _con_transporte(monkeypatch, lambda _r: httpx.Response(status, json=cuerpo))
    with pytest.raises(storage.ObjetoNoEncontrado) as e:
        storage.descargar("evidencias", "recepcion/c/x.jpg")
    assert e.value.status == 404
    assert e.value.codigo == "OBJETO_NO_ENCONTRADO"


@pytest.mark.parametrize(
    ("status", "cuerpo", "esperado"),
    [
        (200, {"name": "a.pdf"}, True),
        (404, {}, False),
        (400, {"statusCode": "404", "error": "not_found"}, False),
    ],
)
def test_existe_pregunta_por_los_metadatos_sin_descargar(
    monkeypatch: pytest.MonkeyPatch, status: int, cuerpo: dict[str, Any], esperado: bool
) -> None:
    vistas: list[httpx.Request] = []

    def manejador(r: httpx.Request) -> httpx.Response:
        vistas.append(r)
        return httpx.Response(status, json=cuerpo)

    _con_transporte(monkeypatch, manejador)
    assert storage.existe("actas", "actas/c/a.pdf") is esperado
    assert [(r.method, r.url.path) for r in vistas] == [
        ("GET", "/storage/v1/object/info/actas/actas/c/a.pdf")
    ]


def test_firmar_lectura_devuelve_url_absoluta(monkeypatch: pytest.MonkeyPatch) -> None:
    vistas: list[httpx.Request] = []

    def manejador(r: httpx.Request) -> httpx.Response:
        vistas.append(r)
        return httpx.Response(200, json={"signedURL": "/object/sign/actas/actas/c/a.pdf?token=tok123"})

    _con_transporte(monkeypatch, manejador)
    url = storage.firmar_lectura("actas", "actas/c/a.pdf", 300)
    assert url == f"{URL}/storage/v1/object/sign/actas/actas/c/a.pdf?token=tok123"
    (r,) = vistas
    assert r.method == "POST"
    assert r.url.path == "/storage/v1/object/sign/actas/actas/c/a.pdf"
    assert r.headers["authorization"] == f"Bearer {CLAVE}"
    assert r.read() == b'{"expiresIn":300}'


@pytest.mark.parametrize("segundos", [0, -5])
def test_firmar_lectura_exige_segundos_positivos(monkeypatch: pytest.MonkeyPatch, segundos: int) -> None:
    _con_transporte(monkeypatch, lambda _r: httpx.Response(200, json={"signedURL": "/x"}))
    with pytest.raises(ValueError):
        storage.firmar_lectura("actas", "actas/c/a.pdf", segundos)


@pytest.mark.parametrize(
    "manejador",
    [
        lambda _r: httpx.Response(500, json={}),
        lambda _r: httpx.Response(403, json={"error": "Forbidden"}),
        lambda _r: httpx.Response(400, content=b"no es json"),
        lambda _r: httpx.Response(200, json={"otro": "campo"}),
        lambda _r: httpx.Response(200, content=b"no es json"),
        _red_caida,
    ],
)
def test_firmar_lectura_fallos_son_no_disponible(
    monkeypatch: pytest.MonkeyPatch, manejador: Callable[[httpx.Request], httpx.Response]
) -> None:
    _con_transporte(monkeypatch, manejador)
    with pytest.raises(storage.StorageNoDisponible) as e:
        storage.firmar_lectura("actas", "actas/c/a.pdf", 300)
    assert e.value.status == 503
    assert CLAVE not in str(e.value)
    assert e.value.__cause__ is None


@pytest.mark.parametrize(
    "manejador",
    [
        lambda _r: httpx.Response(500, json={}),
        lambda _r: httpx.Response(403, json={"error": "Forbidden"}),
        _red_caida,
    ],
)
@pytest.mark.parametrize("operacion", ["subir", "descargar", "existe"])
def test_fallos_de_red_o_servidor_son_no_disponible(
    monkeypatch: pytest.MonkeyPatch, manejador: Callable[[httpx.Request], httpx.Response], operacion: str
) -> None:
    _con_transporte(monkeypatch, manejador)
    with pytest.raises(storage.StorageNoDisponible) as e:
        if operacion == "subir":
            storage.subir("evidencias", "r/x.jpg", b"d", "image/jpeg")
        elif operacion == "existe":
            storage.existe("evidencias", "r/x.jpg")
        else:
            storage.descargar("evidencias", "r/x.jpg")
    assert CLAVE not in e.value.detalle
    assert e.value.__cause__ is None


@pytest.mark.parametrize(
    ("status", "cuerpo"),
    [
        (400, {"statusCode": "413", "error": "Payload too large"}),
        (400, {"error": "invalid_mime_type"}),
        (413, {"error": "Payload too large"}),
        (415, {}),
        (422, {}),
    ],
)
def test_subir_rechazado_por_tamano_o_tipo_es_definitivo(
    monkeypatch: pytest.MonkeyPatch, status: int, cuerpo: dict[str, Any]
) -> None:
    """ME-04: un objeto que Storage rechaza (tamaño, tipo) no se arregla reintentando."""
    _con_transporte(monkeypatch, lambda _r: httpx.Response(status, json=cuerpo))
    with pytest.raises(storage.StorageRechazado) as e:
        storage.subir("actas", "c/a.pdf", b"%PDF", "application/pdf")
    assert (e.value.codigo, e.value.status) == ("STORAGE_RECHAZADO", 502)
    assert CLAVE not in e.value.detalle
    assert e.value.__cause__ is None


@pytest.mark.parametrize("operacion", ["subir", "descargar", "firmar_lectura"])
def test_sin_clave_no_configurado(monkeypatch: pytest.MonkeyPatch, operacion: str) -> None:
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(storage.StorageNoConfigurado) as e:
        if operacion == "subir":
            storage.subir("evidencias", "r/x.jpg", b"d", "image/jpeg")
        elif operacion == "descargar":
            storage.descargar("evidencias", "r/x.jpg")
        else:
            storage.firmar_lectura("actas", "a.pdf", 300)
    assert e.value.status == 503


def test_errores_son_de_dominio_con_codigos_estables() -> None:
    codigos = {
        type(e).__name__: (e.codigo, e.status)
        for e in (storage.StorageNoConfigurado(), storage.StorageNoDisponible(), storage.ObjetoNoEncontrado())
    }
    assert codigos == {
        "StorageNoConfigurado": ("STORAGE_NO_CONFIGURADO", 503),
        "StorageNoDisponible": ("STORAGE_NO_DISPONIBLE", 503),
        "ObjetoNoEncontrado": ("OBJETO_NO_ENCONTRADO", 404),
    }
    errores = (storage.StorageNoConfigurado, storage.StorageNoDisponible, storage.ObjetoNoEncontrado)
    assert all(issubclass(c, ErrorDominio) for c in errores)


def test_imile_reexporta_los_mismos_errores() -> None:
    from app.modules.conectores.imile import errores

    assert errores.StorageNoConfigurado is storage.StorageNoConfigurado
    assert errores.StorageNoDisponible is storage.StorageNoDisponible


def test_storage_falso_por_bucket_y_ruta(storage_falso: Any) -> None:
    storage.subir("actas", "actas/c/a.pdf", b"%PDF-1", "application/pdf")
    storage.subir("importaciones", "imile/x.xlsx", b"PK", "application/octet-stream")
    assert storage_falso["actas", "actas/c/a.pdf"] == b"%PDF-1"
    # Las pruebas de IMILE siguen leyendo el bucket de importaciones solo por ruta.
    assert storage_falso["imile/x.xlsx"] == b"PK"
    assert storage.descargar("actas", "actas/c/a.pdf") == b"%PDF-1"
    storage_falso["evidencias", "r/foto.jpg"] = b"jpg"
    assert storage.descargar("evidencias", "r/foto.jpg") == b"jpg"
    with pytest.raises(storage.ObjetoNoEncontrado):
        storage.descargar("actas", "imile/x.xlsx")
    url = storage.firmar_lectura("actas", "actas/c/a.pdf", 300)
    assert url.startswith(f"{URL}/storage/v1/object/sign/actas/actas/c/a.pdf?token=")
    assert url == storage.firmar_lectura("actas", "actas/c/a.pdf", 300)  # determinista


def test_storage_local_real_firma_y_lee(clave_servicio: str) -> None:
    ruta = f"pruebas/{uuid.uuid4().hex}.pdf"
    bucket = get_settings().storage_bucket_actas
    storage.subir(bucket, ruta, b"%PDF-1.4 prueba", "application/pdf")
    assert storage.descargar(bucket, ruta) == b"%PDF-1.4 prueba"
    assert storage.existe(bucket, ruta) is True
    assert storage.existe(bucket, f"pruebas/{uuid.uuid4().hex}.pdf") is False
    url = storage.firmar_lectura(bucket, ruta, 60)
    assert url.startswith(str(get_settings().supabase_url).rstrip("/"))
    assert "token=" in url
    with httpx.Client(timeout=10) as c:
        assert c.get(url).content == b"%PDF-1.4 prueba"
