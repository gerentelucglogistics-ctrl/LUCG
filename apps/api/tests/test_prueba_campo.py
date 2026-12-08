"""Contrato de la prueba de campo (fase 0.3, D-10/D-11) contra la base local."""

import importlib
import os
import re
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

RAIZ = Path(__file__).resolve().parents[3]
BASE = datetime(2026, 12, 3, 14, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def admin() -> Iterator[Engine]:
    engine = create_engine(os.environ["DATABASE_URL_ADMIN"])
    yield engine
    engine.dispose()


@pytest.fixture
def lotes_creados(admin: Engine) -> Iterator[list[str]]:
    """Ids de lotes que la prueba usó: al terminar se borran sus filas (y la idempotencia)."""
    ids: list[str] = []
    yield ids
    with admin.begin() as con:
        for lote in ids:
            con.execute(
                text(
                    "delete from app.prueba_campo_fotos where evento_id in"
                    " (select id from app.prueba_campo_eventos where lote_id = :l)"
                ),
                {"l": lote},
            )
            con.execute(text("delete from app.prueba_campo_eventos where lote_id = :l"), {"l": lote})
            con.execute(text("delete from app.idempotencia where clave like :c"), {"c": f"%{lote}%"})


@pytest.fixture
def cabeceras(
    emitir_token: Callable[..., str], usuario_confirmado: Callable[..., uuid.UUID]
) -> dict[str, str]:
    token = emitir_token(sub=str(usuario_confirmado(["repartidor"])))
    return {"Authorization": f"Bearer {token}"}


def _item(
    tipo: str = "ENTREGA", envio: str = "LUCG-PRUEBA-01", minuto: int = 0, **extra: Any
) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "tipo": tipo,
        "envio_ref": envio,
        "bulto_ref": None,
        "hora_dispositivo": (BASE + timedelta(minutes=minuto)).isoformat(),
        "payload": {},
        **extra,
    }


def _lote(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {"lote_id": str(uuid.uuid4()), "dispositivo_id": "tel-prueba", "items": items}


def _enviar(client: TestClient, cab: dict[str, str], lote: dict[str, Any], clave: str | None = None) -> Any:
    return client.post(
        "/api/v1/prueba-campo/eventos",
        json=lote,
        headers={**cab, "Idempotency-Key": clave or lote["lote_id"]},
    )


def _contar(admin: Engine, tabla: str) -> int:
    with admin.connect() as con:
        return int(con.execute(text(f"select count(*) from {tabla}")).scalar_one())  # noqa: S608


# --- ruta (D-11) ---


def test_ruta_exige_autenticacion_y_rol(
    client: TestClient, emitir_token: Callable[..., str], usuario_confirmado: Callable[..., uuid.UUID]
) -> None:
    assert client.get("/api/v1/prueba-campo/ruta").status_code == 401
    cuenta = emitir_token(sub=str(usuario_confirmado(["consulta"], org_tipo="cuenta")))
    assert (
        client.get("/api/v1/prueba-campo/ruta", headers={"Authorization": f"Bearer {cuenta}"}).status_code
        == 403
    )


@pytest.mark.parametrize(
    ("metodo", "url"),
    [
        ("POST", "/api/v1/prueba-campo/eventos"),
        ("POST", "/api/v1/prueba-campo/fotos/urls"),
        ("PATCH", "/api/v1/prueba-campo/fotos/00000000-0000-0000-0000-000000000000"),
    ],
)
def test_escrituras_exigen_autenticacion_y_rol(
    client: TestClient,
    emitir_token: Callable[..., str],
    usuario_confirmado: Callable[..., uuid.UUID],
    metodo: str,
    url: str,
) -> None:
    clave = {"Idempotency-Key": "k"}
    assert client.request(metodo, url, json={}, headers=clave).status_code == 401
    cuenta = emitir_token(sub=str(usuario_confirmado(["consulta"], org_tipo="cuenta")))
    r = client.request(metodo, url, json={}, headers={**clave, "Authorization": f"Bearer {cuenta}"})
    assert r.status_code == 403


def test_ruta_contenido(client: TestClient, cabeceras: dict[str, str]) -> None:
    r = client.get("/api/v1/prueba-campo/ruta", headers=cabeceras)
    assert r.status_code == 200
    ruta = r.json()
    paradas = ruta["paradas"]
    assert len(paradas) == 10
    assert sum(len(p["bultos"]) for p in paradas) == 12
    assert {p["envio_ref"]: p["recaudo"] for p in paradas if p["recaudo"]} == {
        "LUCG-PRUEBA-04": 85000,
        "LUCG-PRUEBA-08": 120000,
    }
    assert [b["bulto_ref"] for p in paradas for b in p["bultos"]][:3] == [
        "LUCG-PRUEBA-01-1",
        "LUCG-PRUEBA-02-1",
        "LUCG-PRUEBA-03-1",
    ]
    assert len(ruta["catalogos"]["causas_novedad"]) == 9
    assert len(ruta["catalogos"]["tipos_receptor"]) == 10


def _filas(md: str, seccion: str) -> list[list[str]]:
    bloque = md.split(f"### {seccion}", 1)[1].split("\n###", 1)[0]
    filas = [
        [c.strip() for c in linea.strip("|").split("|")]
        for linea in bloque.splitlines()
        if linea.startswith("|")
    ]
    return filas[2:]  # sin encabezado ni separador


def test_ruta_coincide_con_docs_dominio(client: TestClient, cabeceras: dict[str, str]) -> None:
    ruta = client.get("/api/v1/prueba-campo/ruta", headers=cabeceras).json()
    texto = (RAIZ / "docs/dominio/estados.md").read_text()
    filas = {
        c[0]: c
        for c in (
            [x.strip() for x in ln.strip("|").split("|")] for ln in texto.splitlines() if ln.startswith("| ")
        )
    }
    for p in ruta["paradas"]:
        fila = filas[p["estado_codigo"]]
        assert p["estado_nombre"] == fila[1]
        assert re.sub(r"\s+", "-", fila[4].lower()).startswith(p["grupo"])
    catalogos = (RAIZ / "docs/dominio/catalogos.md").read_text()
    causas = {f[0]: f for f in _filas(catalogos, "causas_novedad")}
    for c in ruta["catalogos"]["causas_novedad"]:
        assert causas[c["codigo"]][1] == c["nombre"]
    assert set(causas) == {c["codigo"] for c in ruta["catalogos"]["causas_novedad"]}
    receptores = {f[0]: f for f in _filas(catalogos, "tipos_receptor")}
    assert {c["codigo"]: c["nombre"] for c in ruta["catalogos"]["tipos_receptor"]} == {
        k: v[1] for k, v in receptores.items()
    }


# --- eventos (D-10) ---


def test_eventos_validaciones(client: TestClient, cabeceras: dict[str, str]) -> None:
    lote = _lote([_item()])
    sin_clave = client.post("/api/v1/prueba-campo/eventos", json=lote, headers=cabeceras)
    assert sin_clave.status_code == 400
    otra = _enviar(client, cabeceras, lote, clave=str(uuid.uuid4()))
    assert otra.status_code == 422
    assert otra.json()["title"] == "IDEMPOTENCY_KEY_DISTINTA_DEL_LOTE"

    muchos = _lote([_item(minuto=i) for i in range(51)])
    assert _enviar(client, cabeceras, muchos).status_code == 422

    desordenado = _lote([_item(minuto=5), _item(minuto=1)])
    r = _enviar(client, cabeceras, desordenado)
    assert r.status_code == 422
    assert r.json()["title"] == "LOTE_FUERA_DE_ORDEN"

    grande = _lote([_item(payload={"x": "a" * 9000})])
    assert _enviar(client, cabeceras, grande).status_code == 422


def test_commit_fallido_no_responde_aceptado(
    cabeceras: dict[str, str], monkeypatch: pytest.MonkeyPatch, lotes_creados: list[str]
) -> None:
    """El commit ocurre antes de enviar la respuesta: si falla, la PWA no recibe `aceptado` (no borra)."""
    from sqlalchemy.orm import SessionTransaction

    from app.main import app

    def _falla(self: SessionTransaction) -> None:
        raise RuntimeError("commit fallido")

    lote = _lote([_item()])
    lotes_creados.append(lote["lote_id"])
    with TestClient(app, raise_server_exceptions=False) as c, monkeypatch.context() as m:
        m.setattr(SessionTransaction, "commit", _falla)  # solo durante la petición: la limpieza sí confirma
        r = _enviar(c, cabeceras, lote)
    assert r.status_code == 500
    assert "aceptado" not in r.text


def test_payload_se_mide_en_bytes_utf8() -> None:
    """El límite cuenta los bytes UTF-8 que se guardan, no el JSON escapado en ASCII (6 bytes por «ñ»)."""
    from pydantic import ValidationError

    from app.modules.prueba_campo.esquemas import MAX_PAYLOAD_BYTES, ItemIn

    base = _item()
    # 3000 «ñ»: 6000 bytes en UTF-8 (cabe), 18000 escapada como ñ (no cabría).
    ItemIn.model_validate({**base, "payload": {"observacion": "ñ" * 3000}})
    with pytest.raises(ValidationError):
        ItemIn.model_validate({**base, "payload": {"observacion": "ñ" * (MAX_PAYLOAD_BYTES // 2)}})


def test_lote_valido_y_reenvios(
    client: TestClient, cabeceras: dict[str, str], admin: Engine, lotes_creados: list[str]
) -> None:
    items = [_item(minuto=0), _item("NOVEDAD", "LUCG-PRUEBA-02", 1), _item("ENTREGA", "LUCG-PRUEBA-03", 2)]
    lote = _lote(items)
    lotes_creados.append(lote["lote_id"])
    eventos_antes = _contar(admin, "app.eventos")
    filas_antes = _contar(admin, "app.prueba_campo_eventos")

    r1 = _enviar(client, cabeceras, lote)
    assert r1.status_code == 200
    assert [i["resultado"] for i in r1.json()["items"]] == ["aceptado"] * 3
    assert all(i["hora_servidor"] for i in r1.json()["items"])
    assert _contar(admin, "app.prueba_campo_eventos") == filas_antes + 3

    # misma clave: misma respuesta, sin filas nuevas
    r2 = _enviar(client, cabeceras, lote)
    assert r2.json() == r1.json()
    assert _contar(admin, "app.prueba_campo_eventos") == filas_antes + 3

    # mismos eventos con lote y clave nuevos: duplicados
    lote2 = {**lote, "lote_id": str(uuid.uuid4())}
    lotes_creados.append(lote2["lote_id"])
    r3 = _enviar(client, cabeceras, lote2)
    assert [i["resultado"] for i in r3.json()["items"]] == ["duplicado"] * 3
    assert _contar(admin, "app.prueba_campo_eventos") == filas_antes + 3

    # misma clave con otro cuerpo
    r4 = _enviar(client, cabeceras, {**lote, "dispositivo_id": "otro"}, clave=lote["lote_id"])
    assert r4.status_code == 422
    assert r4.json()["title"] == "IDEMPOTENCY_KEY_REUTILIZADA"

    assert _contar(admin, "app.eventos") == eventos_antes  # regla 3


def test_referencias_fuera_de_la_ruta(
    client: TestClient, cabeceras: dict[str, str], lotes_creados: list[str]
) -> None:
    items = [
        _item("ENTREGA", "NO-EXISTE", 0),
        _item("PASO_PRUEBA", "PRUEBA", 1),
        _item("CIERRE_RUTA", "RUTA", 2),
        _item("CIERRE_RUTA", "PRUEBA", 3),
        _item("PASO_PRUEBA", "RUTA", 4),
    ]
    lote = _lote(items)
    lotes_creados.append(lote["lote_id"])
    r = _enviar(client, cabeceras, lote).json()["items"]
    assert [i["resultado"] for i in r] == ["rechazado", "aceptado", "aceptado", "rechazado", "rechazado"]
    assert r[0]["motivo"] == "El envío no está en la ruta de prueba"
    assert r[0]["hora_servidor"] is None


# --- montaje por ambiente (T-00.3-15) ---


@pytest.mark.parametrize(
    ("env", "montado"), [("prod", False), ("staging", False), ("local", True), ("test", True), ("dev", True)]
)
def test_montaje_por_ambiente(monkeypatch: pytest.MonkeyPatch, env: str, montado: bool) -> None:
    from app.api.v1 import router as router_v1
    from app.core import config

    monkeypatch.setenv("APP_ENV", env)
    config.get_settings.cache_clear()
    try:
        recargado = importlib.reload(router_v1)
        app = FastAPI()
        app.include_router(recargado.api_v1)
        c = TestClient(app)
        assert c.get("/api/v1/prueba-campo/ruta").status_code == (401 if montado else 404)
        assert ("prueba-campo" in c.get("/openapi.json").text) is montado
    finally:
        monkeypatch.undo()
        config.get_settings.cache_clear()
        importlib.reload(router_v1)
