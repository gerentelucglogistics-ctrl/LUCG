"""Teléfono activo en las rutas del repartidor (fase 3.2, D-01, D-02; ADR-030 §1; T-3.2-29).

Toda ruta de `/hojas-ruta/mia*` exige el teléfono ACTIVO de la sesión: sin cabecera, nunca registrado o con la
cabecera de otra sesión → 403 DISPOSITIVO_NO_REGISTRADO; tras la revocación del coordinador → 403
DISPOSITIVO_REVOCADO. Con el teléfono activo, la ruta responde como en 3.1. El permiso va antes: un rol sin
`hojas_ruta.mia` recibe 403 por permiso aunque tenga cabecera.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.dispositivos.conftest import Cabeceras
from tests.fabricas_rutas import ActoresRutas

Registrado = Callable[[str], dict[str, str]]
HORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC).isoformat()
_MIA = "/api/v1/hojas-ruta/mia"

#: (método, ruta, cuerpo) de cada ruta del repartidor.
RUTAS_MIA: list[tuple[str, str, dict[str, Any] | None]] = [
    ("GET", _MIA, None),
    ("GET", f"{_MIA}/descarga", None),
    ("POST", f"{_MIA}/recepciones", {"codigo": "X", "hora_dispositivo": HORA}),
    (
        "POST",
        f"{_MIA}/transferencias",
        {"bulto_id": "00000000-0000-4000-8000-000000000001", "hora_dispositivo": HORA},
    ),
]
_IDS = [f"{m} {r.removeprefix(_MIA) or '/'}" for m, r, _ in RUTAS_MIA]


def _llamar(api: TestClient, metodo: str, ruta: str, cuerpo: dict[str, Any] | None, h: dict[str, str]) -> Any:
    return api.request(metodo, ruta, json=cuerpo, headers=h)


def _titulo(r: Any) -> tuple[int, str]:
    return r.status_code, r.json().get("title", "")


@pytest.mark.parametrize(("metodo", "ruta", "cuerpo"), RUTAS_MIA, ids=_IDS)
def test_sin_telefono_registrado_403(
    api: TestClient, cabeceras_telefono: Cabeceras, metodo: str, ruta: str, cuerpo: dict[str, Any] | None
) -> None:
    r = _llamar(api, metodo, ruta, cuerpo, cabeceras_telefono("repartidor"))
    assert _titulo(r) == (403, "DISPOSITIVO_NO_REGISTRADO")


@pytest.mark.parametrize(("metodo", "ruta", "cuerpo"), RUTAS_MIA, ids=_IDS)
def test_sin_cabecera_403(
    api: TestClient,
    cabeceras_telefono: Cabeceras,
    telefono_registrado: Registrado,
    metodo: str,
    ruta: str,
    cuerpo: dict[str, Any] | None,
) -> None:
    telefono_registrado("repartidor")
    h = cabeceras_telefono("repartidor")
    del h["X-Dispositivo-Id"]
    assert _titulo(_llamar(api, metodo, ruta, cuerpo, h)) == (403, "DISPOSITIVO_NO_REGISTRADO")


@pytest.mark.parametrize(("metodo", "ruta", "cuerpo"), RUTAS_MIA, ids=_IDS)
def test_cabecera_con_otra_sesion_403(
    api: TestClient,
    cabeceras_telefono: Cabeceras,
    telefono_registrado: Registrado,
    metodo: str,
    ruta: str,
    cuerpo: dict[str, Any] | None,
) -> None:
    """T-3.2-22: la cabecera del teléfono registrado con un token de otra sesión no encuentra fila."""
    telefono_registrado("repartidor")
    h = cabeceras_telefono("repartidor", sesion=str(uuid.uuid4()))
    assert _titulo(_llamar(api, metodo, ruta, cuerpo, h)) == (403, "DISPOSITIVO_NO_REGISTRADO")


@pytest.mark.parametrize(("metodo", "ruta", "cuerpo"), RUTAS_MIA, ids=_IDS)
def test_telefono_revocado_403(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_telefono: Cabeceras,
    telefono_registrado: Registrado,
    actores: ActoresRutas,
    metodo: str,
    ruta: str,
    cuerpo: dict[str, Any] | None,
) -> None:
    """T-3.2-29: un teléfono revocado (perdido o robado) no lee la ruta ni escribe."""
    telefono_registrado("repartidor")
    revocar = api.post(
        f"/api/v1/repartidores/{actores.repartidor_a.repartidor_id}/telefono/revocar",
        json={"motivo": "Teléfono perdido en ruta"},
        headers=cabeceras("coordinador"),
    )
    assert revocar.status_code == 200, revocar.text
    r = _llamar(api, metodo, ruta, cuerpo, cabeceras_telefono("repartidor"))
    assert _titulo(r) == (403, "DISPOSITIVO_REVOCADO")


@pytest.mark.parametrize(("metodo", "ruta", "cuerpo"), RUTAS_MIA, ids=_IDS)
def test_telefono_activo_pasa(
    api: TestClient,
    cabeceras_telefono: Cabeceras,
    telefono_registrado: Registrado,
    metodo: str,
    ruta: str,
    cuerpo: dict[str, Any] | None,
) -> None:
    """Con el teléfono activo la ruta responde como en 3.1 (sin hoja hoy: hoja null, SIN_HOJA o 409)."""
    telefono_registrado("repartidor")
    r = _llamar(api, metodo, ruta, cuerpo, cabeceras_telefono("repartidor"))
    assert r.status_code not in (401, 403), r.text


@pytest.mark.parametrize(("metodo", "ruta", "cuerpo"), RUTAS_MIA, ids=_IDS)
def test_sin_permiso_403_aunque_tenga_cabecera(
    api: TestClient, cabeceras: Cabeceras, metodo: str, ruta: str, cuerpo: dict[str, Any] | None
) -> None:
    """El permiso `hojas_ruta.mia` se comprueba primero: el coordinador recibe 403 por permiso."""
    h = cabeceras("coordinador") | {"X-Dispositivo-Id": "tel-coordinador"}
    r = _llamar(api, metodo, ruta, cuerpo, h)
    assert r.status_code == 403 and r.json().get("title") != "DISPOSITIVO_NO_REGISTRADO"
