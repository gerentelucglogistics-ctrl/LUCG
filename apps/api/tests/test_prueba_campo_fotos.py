"""URL firmadas de fotos y confirmación (D-12) contra Storage local."""

import os
import subprocess
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

RAIZ = Path(__file__).resolve().parents[3]
# JPEG mínimo (SOI + APP0 + EOI): Storage valida el Content-Type declarado, no el contenido.
JPEG = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffd9")


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def clave_servicio(monkeypatch: pytest.MonkeyPatch) -> str:
    from app.core.config import get_settings

    clave = os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not clave:
        salida = subprocess.run(
            ["supabase", "status", "-o", "env"],  # noqa: S607
            cwd=RAIZ,
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        valores = {k: v.strip('"') for k, _, v in (ln.partition("=") for ln in salida.splitlines())}
        clave = valores.get("SERVICE_ROLE_KEY") or valores.get("SECRET_KEY") or ""
    if not clave:
        pytest.fail("No hay SUPABASE_SERVICE_KEY ni `supabase status` disponible: levanta Supabase local.")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", clave)
    get_settings.cache_clear()
    yield_clave = clave
    return yield_clave


@pytest.fixture(autouse=True)
def _limpiar_settings() -> Iterator[None]:
    from app.core.config import get_settings

    yield
    get_settings.cache_clear()


@pytest.fixture
def admin() -> Iterator[Engine]:
    engine = create_engine(os.environ["DATABASE_URL_ADMIN"])
    yield engine
    engine.dispose()


@pytest.fixture
def cabeceras(emitir_token: Callable[..., str]) -> dict[str, str]:
    token = emitir_token(app_metadata={"org_tipo": "lucg", "roles": ["repartidor"]})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def evento(client: TestClient, cabeceras: dict[str, str], admin: Engine) -> Iterator[str]:
    lote_id = str(uuid.uuid4())
    evento_id = str(uuid.uuid4())
    cuerpo = {
        "lote_id": lote_id,
        "dispositivo_id": "tel-fotos",
        "items": [
            {
                "id": evento_id,
                "tipo": "ENTREGA",
                "envio_ref": "LUCG-PRUEBA-01",
                "bulto_ref": None,
                "hora_dispositivo": datetime(2026, 12, 3, 14, 0, tzinfo=UTC).isoformat(),
                "payload": {},
            }
        ],
    }
    r = client.post(
        "/api/v1/prueba-campo/eventos", json=cuerpo, headers={**cabeceras, "Idempotency-Key": lote_id}
    )
    assert r.status_code == 200
    yield evento_id
    with admin.begin() as con:
        con.execute(text("delete from app.prueba_campo_fotos where evento_id = :e"), {"e": evento_id})
        con.execute(text("delete from app.prueba_campo_eventos where lote_id = :l"), {"l": lote_id})
        con.execute(text("delete from app.idempotencia where clave like :c"), {"c": f"%{lote_id}%"})


def _pedir(
    client: TestClient, cab: dict[str, str], fotos: list[dict[str, Any]], clave: str | None = None
) -> Any:
    return client.post(
        "/api/v1/prueba-campo/fotos/urls",
        json={"fotos": fotos},
        headers={**cab, "Idempotency-Key": clave or str(uuid.uuid4())},
    )


def _confirmar(client: TestClient, cab: dict[str, str], foto_id: str) -> Any:
    return client.patch(
        f"/api/v1/prueba-campo/fotos/{foto_id}", headers={**cab, "Idempotency-Key": str(uuid.uuid4())}
    )


def test_flujo_completo_firma_subida_y_confirmacion(
    client: TestClient, cabeceras: dict[str, str], evento: str, clave_servicio: str, admin: Engine
) -> None:
    from app.core.config import get_settings

    foto_id = str(uuid.uuid4())
    r = _pedir(client, cabeceras, [{"id": foto_id, "evento_id": evento, "bytes": len(JPEG)}])
    assert r.status_code == 200
    foto = r.json()["fotos"][0]
    assert foto["estado"] == "PENDIENTE"
    prefijo = f"{str(get_settings().supabase_url).rstrip('/')}/storage/v1/object/upload/sign/prueba-campo/"
    assert foto["url"].startswith(prefijo)
    assert f"/{evento}/{foto_id}.jpg?token=" in foto["url"]
    assert clave_servicio not in r.text

    # confirmar antes de subir: 409
    previa = _confirmar(client, cabeceras, foto_id)
    assert previa.status_code == 409
    assert previa.json()["title"] == "FOTO_NO_SUBIDA"

    # subida directa con la URL firmada
    put = httpx.put(foto["url"], content=JPEG, headers={"Content-Type": "image/jpeg"}, timeout=10)
    assert put.status_code == 200

    ok = _confirmar(client, cabeceras, foto_id)
    assert ok.status_code == 200
    assert ok.json() == {"id": foto_id, "estado": "SUBIDA", "bytes": len(JPEG)}

    # pedir de nuevo una foto ya subida: SUBIDA sin url
    otra = _pedir(client, cabeceras, [{"id": foto_id, "evento_id": evento, "bytes": len(JPEG)}]).json()
    assert otra["fotos"][0] == {"id": foto_id, "estado": "SUBIDA", "url": None, "motivo": None}

    with admin.connect() as con:
        estado = con.execute(
            text("select estado from app.prueba_campo_fotos where id = :i"), {"i": foto_id}
        ).scalar_one()
    assert estado == "SUBIDA"


def test_evento_inexistente_se_rechaza(
    client: TestClient, cabeceras: dict[str, str], clave_servicio: str
) -> None:
    r = _pedir(client, cabeceras, [{"id": str(uuid.uuid4()), "evento_id": str(uuid.uuid4()), "bytes": 100}])
    assert r.status_code == 200
    foto = r.json()["fotos"][0]
    assert foto["estado"] == "rechazada"
    assert foto["url"] is None
    assert foto["motivo"]


def test_url_firmada_rechaza_cuerpo_grande(
    client: TestClient, cabeceras: dict[str, str], evento: str, clave_servicio: str
) -> None:
    foto = _pedir(client, cabeceras, [{"id": str(uuid.uuid4()), "evento_id": evento, "bytes": 1000}]).json()[
        "fotos"
    ][0]
    put = httpx.put(
        foto["url"], content=b"\xff" * 600_000, headers={"Content-Type": "image/jpeg"}, timeout=20
    )
    assert 400 <= put.status_code < 500


def test_validaciones_de_entrada(client: TestClient, cabeceras: dict[str, str], evento: str) -> None:
    base = {"id": str(uuid.uuid4()), "evento_id": evento}
    assert _pedir(client, cabeceras, [{**base, "bytes": 307201}]).status_code == 422
    assert _pedir(client, cabeceras, []).status_code == 422
    sin_clave = client.post(
        "/api/v1/prueba-campo/fotos/urls", json={"fotos": [{**base, "bytes": 10}]}, headers=cabeceras
    )
    assert sin_clave.status_code == 400


def test_el_cliente_no_elige_la_ruta(
    client: TestClient, cabeceras: dict[str, str], evento: str, clave_servicio: str
) -> None:
    foto_id = str(uuid.uuid4())
    r = _pedir(client, cabeceras, [{"id": foto_id, "evento_id": evento, "bytes": 10, "ruta": "../../x.jpg"}])
    url = r.json()["fotos"][0]["url"]
    assert ".." not in url.split("?")[0]
    assert f"/{evento}/{foto_id}.jpg" in url


def test_sin_clave_de_servicio_responde_503(
    client: TestClient, cabeceras: dict[str, str], evento: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "")
    get_settings.cache_clear()
    r = _pedir(client, cabeceras, [{"id": str(uuid.uuid4()), "evento_id": evento, "bytes": 10}])
    assert r.status_code == 503
    assert r.json()["title"] == "STORAGE_NO_CONFIGURADO"


def test_confirmar_foto_inexistente(client: TestClient, cabeceras: dict[str, str]) -> None:
    assert _confirmar(client, cabeceras, str(uuid.uuid4())).status_code == 404


def test_misma_clave_firma_de_nuevo_sin_cachear(
    client: TestClient, cabeceras: dict[str, str], evento: str, clave_servicio: str, admin: Engine
) -> None:
    """/fotos/urls no guarda la respuesta: las URL firmadas caducan antes que la idempotencia."""
    clave = str(uuid.uuid4())
    foto = [{"id": str(uuid.uuid4()), "evento_id": evento, "bytes": 10}]
    primera = _pedir(client, cabeceras, foto, clave)
    segunda = _pedir(client, cabeceras, foto, clave)
    assert primera.status_code == segunda.status_code == 200
    assert segunda.json()["fotos"][0]["estado"] == "PENDIENTE"
    assert segunda.json()["fotos"][0]["url"]
    with admin.connect() as con:
        guardadas = con.execute(
            text("select count(*) from app.idempotencia where clave like :c"), {"c": f"%{clave}"}
        ).scalar_one()
        filas = con.execute(
            text("select count(*) from app.prueba_campo_fotos where id = :i"), {"i": foto[0]["id"]}
        ).scalar_one()
    assert guardadas == 0
    assert filas == 1


def _storage_falso(monkeypatch: pytest.MonkeyPatch, status: int, cuerpo: dict[str, Any]) -> Any:
    from app.modules.prueba_campo import storage

    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "clave-falsa")
    transporte = httpx.MockTransport(lambda _r: httpx.Response(status, json=cuerpo))
    monkeypatch.setattr(storage, "_cliente", httpx.Client(transport=transporte))
    return storage


@pytest.mark.parametrize(
    ("status", "cuerpo", "esperado"),
    [
        (404, {}, None),
        (400, {"statusCode": "404", "error": "not_found", "message": "Object not found"}, None),
        (200, {"size": 42}, 42),
    ],
)
def test_info_objeto_no_existe(
    monkeypatch: pytest.MonkeyPatch, status: int, cuerpo: dict[str, Any], esperado: int | None
) -> None:
    storage = _storage_falso(monkeypatch, status, cuerpo)
    assert storage.info_objeto("2026-12-03/a/b.jpg") == esperado


@pytest.mark.parametrize(
    ("status", "cuerpo"),
    [
        (401, {"error": "Unauthorized"}),
        (403, {"error": "Forbidden"}),
        (400, {"error": "InvalidJWT"}),
        (500, {}),
    ],
)
def test_info_objeto_error_de_storage_503(
    monkeypatch: pytest.MonkeyPatch, status: int, cuerpo: dict[str, Any]
) -> None:
    from app.core.errors import ErrorDominio

    storage = _storage_falso(monkeypatch, status, cuerpo)
    with pytest.raises(ErrorDominio) as e:
        storage.info_objeto("2026-12-03/a/b.jpg")
    assert e.value.codigo == "STORAGE_NO_DISPONIBLE"
    assert e.value.status == 503


def test_foto_de_evento_ajeno_se_rechaza(
    client: TestClient, evento: str, clave_servicio: str, emitir_token: Callable[..., str], admin: Engine
) -> None:
    """Otro repartidor no puede pedir URL para fotos de un evento que no registró."""
    otro = {
        "Authorization": "Bearer " + emitir_token(app_metadata={"org_tipo": "lucg", "roles": ["repartidor"]}),
    }
    foto_id = str(uuid.uuid4())
    r = _pedir(client, otro, [{"id": foto_id, "evento_id": evento, "bytes": 10}])
    assert r.status_code == 200
    foto = r.json()["fotos"][0]
    assert foto["estado"] == "rechazada"
    assert foto["url"] is None
    assert foto["motivo"]
    with admin.connect() as con:
        filas = con.execute(
            text("select count(*) from app.prueba_campo_fotos where id = :i"), {"i": foto_id}
        ).scalar_one()
    assert filas == 0


def test_foto_existente_con_otro_evento_se_rechaza(
    client: TestClient,
    cabeceras: dict[str, str],
    evento: str,
    clave_servicio: str,
    admin: Engine,
) -> None:
    """Un id de foto ya ligado a otro evento no se firma con la ruta del primero."""
    foto_id = str(uuid.uuid4())
    primera = _pedir(client, cabeceras, [{"id": foto_id, "evento_id": evento, "bytes": 10}]).json()
    assert primera["fotos"][0]["estado"] == "PENDIENTE"

    # segundo evento del mismo repartidor
    lote_id, otro_evento = str(uuid.uuid4()), str(uuid.uuid4())
    item = {
        "id": otro_evento,
        "tipo": "ENTREGA",
        "envio_ref": "LUCG-PRUEBA-02",
        "bulto_ref": None,
        "hora_dispositivo": datetime(2026, 12, 3, 15, 0, tzinfo=UTC).isoformat(),
        "payload": {},
    }
    cuerpo = {"lote_id": lote_id, "dispositivo_id": "tel-fotos", "items": [item]}
    r = client.post(
        "/api/v1/prueba-campo/eventos", json=cuerpo, headers={**cabeceras, "Idempotency-Key": lote_id}
    )
    assert r.status_code == 200
    try:
        segunda = _pedir(client, cabeceras, [{"id": foto_id, "evento_id": otro_evento, "bytes": 10}])
        foto = segunda.json()["fotos"][0]
        assert foto["estado"] == "rechazada"
        assert foto["url"] is None
        assert foto["motivo"]
    finally:
        with admin.begin() as con:
            con.execute(text("delete from app.prueba_campo_eventos where lote_id = :l"), {"l": lote_id})
            con.execute(text("delete from app.idempotencia where clave like :c"), {"c": f"%{lote_id}%"})


def test_resubir_tras_confirmacion_fallida_no_queda_bloqueada(
    client: TestClient, cabeceras: dict[str, str], evento: str, clave_servicio: str
) -> None:
    """El PUT llegó pero el PATCH no: la siguiente sincronización firma y sube de nuevo sin `Duplicate`."""
    foto_id = str(uuid.uuid4())
    pedido = [{"id": foto_id, "evento_id": evento, "bytes": len(JPEG)}]
    primera = _pedir(client, cabeceras, pedido).json()["fotos"][0]
    put1 = httpx.put(primera["url"], content=JPEG, headers={"Content-Type": "image/jpeg"}, timeout=10)
    assert put1.status_code == 200

    segunda = _pedir(client, cabeceras, pedido).json()["fotos"][0]
    assert segunda["estado"] == "PENDIENTE"
    put2 = httpx.put(segunda["url"], content=JPEG, headers={"Content-Type": "image/jpeg"}, timeout=10)
    assert put2.status_code == 200

    ok = _confirmar(client, cabeceras, foto_id)
    assert ok.status_code == 200
    assert ok.json()["estado"] == "SUBIDA"
