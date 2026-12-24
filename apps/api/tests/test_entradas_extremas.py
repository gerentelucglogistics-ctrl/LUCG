"""Entradas que daban 500 (fase 3.5.2, D-06): texto que Postgres no acepta.

NUL y sustituto suelto responden 422 `TEXTO_INVALIDO` sin reflejar lo enviado; cualquier otro `DataError` o
`UnicodeEncodeError` sigue en 500 y llega a Sentry.
"""

import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import psycopg
import pytest
import sentry_sdk
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from app.core.errors import registrar_manejadores
from app.modules.envios.estados import EstadoOperativo
from tests.dispositivos.conftest import actores, cabeceras_telefono, principal_de, telefono_registrado
from tests.entregas.conftest import EntregaLista, FabricaEntrega, en_poder, entrega_lista, registrar_salida
from tests.fabricas_bodega import crear_envio_bultos
from tests.sync.conftest import URL as URL_SYNC
from tests.sync.conftest import (
    contexto,
    cuenta_directo,
    enviar,
    hoja_a,
    item_json,
    lote,
    operacion,
    resultados,
)
from tests.vehiculos.conftest import api, cabeceras, sesion_lucg, sesiones_por_rol, vehiculo_a, vehiculo_b

__all__ = [
    "actores",
    "api",
    "cabeceras",
    "cabeceras_telefono",
    "contexto",
    "cuenta_directo",
    "en_poder",
    "entrega_lista",
    "hoja_a",
    "operacion",
    "principal_de",
    "registrar_salida",
    "sesion_lucg",
    "sesiones_por_rol",
    "telefono_registrado",
    "vehiculo_a",
    "vehiculo_b",
]

HORA = "2026-12-11T10:00:00-05:00"
MARCA = "MARCA-SECRETA"
NUL = f"{MARCA}\x00"
SUSTITUTO = f"{MARCA}\ud800"
Cabeceras = Callable[..., dict[str, str]]


def _enviar_json(
    cliente: TestClient, metodo: str, url: str, h: dict[str, str], cuerpo: Any
) -> httpx.Response:
    """Cuerpo con `\\uXXXX` escapado: httpx no puede codificar en UTF-8 un sustituto suelto."""
    cabeceras_json = {**h, "Content-Type": "application/json"}
    return cliente.request(metodo, url, content=json.dumps(cuerpo).encode(), headers=cabeceras_json)


def _texto_invalido(r: httpx.Response) -> None:
    assert r.status_code == 422, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["title"] == "TEXTO_INVALIDO"
    assert MARCA not in r.text


@pytest.fixture
def avisos(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str | None]]:
    """Llamadas a `sentry_sdk.capture_message` como (mensaje, nivel)."""
    registro: list[tuple[str, str | None]] = []

    def _capturar(mensaje: str, level: str | None = None, **_: Any) -> None:
        registro.append((mensaje, level))

    monkeypatch.setattr(sentry_sdk, "capture_message", _capturar)
    return registro


def _de_lote(avisos: list[tuple[str, str | None]]) -> list[tuple[str, str | None]]:
    return [a for a in avisos if a[0].startswith("sync: lote rechazado")]


# --- NUL y sustituto suelto en las rutas reales ----------------------------------------------------------


@pytest.mark.parametrize(
    ("rol", "ruta"),
    [
        ("coordinador", "/api/v1/envios/resolver?ref=MARCA-SECRETA%00"),
        ("superadministrador", "/api/v1/usuarios?rol=MARCA-SECRETA%00"),
        ("coordinador", "/api/v1/bodega/retenidos?motivo=MARCA-SECRETA%00"),
    ],
    ids=["resolver", "usuarios", "retenidos"],
)
def test_nul_en_un_filtro_422(api: TestClient, cabeceras: Cabeceras, rol: str, ruta: str) -> None:
    _texto_invalido(api.get(ruta, headers=cabeceras(rol, clave=None)))


def test_nul_en_hallazgos_de_calidad_422(
    api: TestClient, cabeceras: Cabeceras, cuenta_imile: uuid.UUID
) -> None:
    ruta = f"/api/v1/calidad/hallazgos?cuenta_id={cuenta_imile}&da=MARCA-SECRETA%00"
    _texto_invalido(api.get(ruta, headers=cabeceras("coordinador", clave=None)))


def test_nul_en_aceptacion_legal_422(api: TestClient, cabeceras: Cabeceras) -> None:
    cuerpo = {"texto_codigo": "TEXTO_PRUEBA", "version": NUL}
    r = api.post("/api/v1/aceptaciones-legales", json=cuerpo, headers=cabeceras("coordinador"))
    _texto_invalido(r)


@pytest.mark.parametrize("codigo", [NUL, SUSTITUTO], ids=["nul", "sustituto"])
def test_texto_invalido_en_lectura_de_clasificacion_422(
    api: TestClient, cabeceras: Cabeceras, codigo: str
) -> None:
    cuerpo = {"codigo": codigo, "hora_dispositivo": HORA}
    url = "/api/v1/bodega/clasificacion/lecturas"
    _texto_invalido(_enviar_json(api, "POST", url, cabeceras("bodega", clave=None), cuerpo))


def test_nul_en_bloqueo_422(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, estado=EstadoOperativo.RECIBIDO_BODEGA)
    cuerpo = {
        "envio_id": str(e.envio_id),
        "motivo": "RETENIDO_POR_CUENTA",
        "observacion": NUL,
        "hora_dispositivo": HORA,
    }
    _texto_invalido(api.post("/api/v1/bodega/bloqueos", json=cuerpo, headers=cabeceras("bodega")))


def test_nul_al_editar_una_cuenta_422(
    api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    r = api.patch(
        f"/api/v1/cuentas/{cuenta_directo}",
        json={"nombre": NUL},
        headers=cabeceras("superadministrador"),
    )
    _texto_invalido(r)


# --- qué se considera texto inválido (app mínima) --------------------------------------------------------


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")

    a: int = 0


def _app_que_lanza(error: Exception | None = None) -> TestClient:
    app = FastAPI()
    registrar_manejadores(app)

    @app.get("/falla")
    def _falla() -> None:
        assert error is not None
        raise error

    @app.post("/estricto")
    def _estricto(d: _Estricto) -> None:
        return None

    return TestClient(app, raise_server_exceptions=False)


def _de_datos(orig: Exception) -> DataError:
    return DataError("select 1", {}, orig)


@pytest.mark.parametrize(
    "error",
    [
        _de_datos(psycopg.errors.CharacterNotInRepertoire()),
        _de_datos(psycopg.errors.UntranslatableCharacter()),
        _de_datos(psycopg.DataError("PostgreSQL text fields cannot contain NUL (0x00) bytes")),
        UnicodeEncodeError("utf-8", SUSTITUTO, len(MARCA), len(MARCA) + 1, "surrogates not allowed"),
    ],
    ids=["22021", "22P05", "nul-del-cliente", "sustituto"],
)
def test_texto_que_postgres_no_acepta_422(error: Exception) -> None:
    _texto_invalido(_app_que_lanza(error).get("/falla"))


@pytest.mark.parametrize(
    "error",
    [
        _de_datos(psycopg.errors.NumericValueOutOfRange()),
        _de_datos(psycopg.DataError("timestamp too large (after year 10K)")),
        UnicodeEncodeError("latin-1", "€", 0, 1, "ordinal not in range(256)"),
    ],
    ids=["22003", "sin-sqlstate", "latin-1"],
)
def test_otros_errores_de_datos_siguen_en_500(error: Exception) -> None:
    assert _app_que_lanza(error).get("/falla").status_code == 500


def test_clave_extra_con_sustituto_no_es_500() -> None:
    r = _enviar_json(_app_que_lanza(), "POST", "/estricto", {}, {SUSTITUTO: 1})
    assert r.status_code == 422, r.text


# --- aviso de un lote de sync rechazado ------------------------------------------------------------------


@pytest.fixture
def tel_a(telefono_registrado: Callable[[str], dict[str, str]]) -> dict[str, str]:
    return telefono_registrado("repartidor_a")


def _item_de_entrega(lista: EntregaLista, **cambios: Any) -> dict[str, Any]:
    """Ítem ENTREGA válido de todos los bultos, con una foto y el punto GPS."""
    foto = {"id": str(uuid.uuid4()), "clase": "FOTO", "sha256": "a" * 64, "bytes": 2048}
    payload = {
        "envio_id": str(lista.envio_id),
        "bultos": [str(b) for b in lista.bultos],
        "receptor": {
            "tipo": "DESTINATARIO",
            "nombre": "Ana Pérez",
            "documento_tipo": "CC",
            "documento": "1020304050",
        },
        "evidencias": [foto],
        "ubicacion": {"lat": 7.8833, "lon": -76.6333, "precision_m": 12.5, "hora": HORA},
        **cambios,
    }
    return item_json(tipo="ENTREGA", payload=payload)


def test_nul_en_un_lote_422_con_un_aviso(
    api: TestClient,
    tel_a: dict[str, str],
    entrega_lista: FabricaEntrega,
    avisos: list[tuple[str, str | None]],
) -> None:
    lista = entrega_lista()
    _texto_invalido(enviar(api, tel_a, lote([_item_de_entrega(lista, observaciones=NUL)])))
    assert _de_lote(avisos) == [("sync: lote rechazado TEXTO_INVALIDO", "warning")]
    # El mismo ítem sin el NUL entra: lo que rechaza el lote es el texto.
    r = enviar(api, tel_a, lote([_item_de_entrega(lista, observaciones="bien")]))
    assert resultados(r) == [("aceptado", None)]


@pytest.mark.parametrize(
    ("cambios", "tipo"),
    [
        ({"payload": {"x": SUSTITUTO}}, "value_error"),
        ({MARCA: 1}, "extra_forbidden"),
    ],
    ids=["sustituto", "clave-extra"],
)
def test_item_que_tumba_el_lote_avisa_solo_con_los_tipos(
    api: TestClient,
    tel_a: dict[str, str],
    avisos: list[tuple[str, str | None]],
    cambios: dict[str, Any],
    tipo: str,
) -> None:
    cuerpo = lote([{**item_json(uuid.uuid4()), **cambios}])
    h = {**tel_a, "Idempotency-Key": cuerpo["lote_id"]}
    r = _enviar_json(api, "POST", URL_SYNC, h, cuerpo)
    assert r.status_code == 422, r.text
    assert _de_lote(avisos) == [(f"sync: lote rechazado {tipo}", "warning")]


def test_sin_aviso_fuera_de_un_lote_rechazado(
    api: TestClient,
    cabeceras: Cabeceras,
    tel_a: dict[str, str],
    avisos: list[tuple[str, str | None]],
) -> None:
    ruta = "/api/v1/envios/resolver?ref=MARCA-SECRETA%00"
    _texto_invalido(api.get(ruta, headers=cabeceras("coordinador", clave=None)))
    r = enviar(api, tel_a, lote([item_json(uuid.uuid4(), tipo="TIPO_FUTURO")]))
    assert resultados(r) == [("rechazado", "TIPO_NO_ADMITIDO")]
    assert _de_lote(avisos) == []
