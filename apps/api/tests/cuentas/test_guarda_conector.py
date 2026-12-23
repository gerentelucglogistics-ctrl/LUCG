"""Guarda del conector en las lecturas IMILE (fase 3.5.1; D-05, D-06, D-13, D-14): las que reciben `cuenta_id`
por query y el detalle de una importación, que la toma de la fila.

Matriz por HTTP: 401 y 403 ganan al 409; una cuenta que existe y no usa el conector da 409
CUENTA_SIN_CONECTOR; una inexistente responde como antes de la guarda y una IMILE, como siempre.
"""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.cuentas.test_conector import _importar
from tests.fabricas import crear_cuenta

Cabeceras = Callable[..., dict[str, str]]

RUTAS = (
    "/seguimiento/resumen",
    "/seguimiento/pendientes",
    "/seguimiento/vencimientos",
    "/seguimiento/vencimientos.xlsx",
    "/importaciones",
    "/calidad/hallazgos",
    "/cierres/imile/2026-10",
    "/cierres/imile/2026-10/reporte.xlsx",
    "/equivalencias",
)


def _aliado_sin_conector(s: Session) -> uuid.UUID:
    return crear_cuenta(s, f"Otro aliado {uuid.uuid4().hex[:8]}")


def _directo_con_importaciones(s: Session) -> uuid.UUID:
    cuenta = crear_cuenta(s, tipo="DIRECTO")
    _importar(s, cuenta)
    return cuenta


def _get(api: TestClient, ruta: str, cuenta: uuid.UUID | str, h: dict[str, str]) -> Any:
    return api.get(f"/api/v1{ruta}", params={"cuenta_id": str(cuenta)}, headers=h)


@pytest.mark.parametrize("ruta", RUTAS)
def test_sin_token_401(api_lectura: TestClient, sesion_lucg: Session, ruta: str) -> None:
    assert _get(api_lectura, ruta, _aliado_sin_conector(sesion_lucg), {}).status_code == 401


@pytest.mark.parametrize("ruta", RUTAS)
@pytest.mark.parametrize("quien", ["bodega", "repartidor", "externo"])
def test_sin_permiso_403_antes_que_409(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    ruta: str,
    quien: str,
) -> None:
    cuenta = _aliado_sin_conector(sesion_lucg)
    h = (
        cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=cuenta)
        if quien == "externo"
        else cabeceras_lectura([quien])
    )
    assert _get(api_lectura, ruta, cuenta, h).status_code == 403


@pytest.mark.parametrize("ruta", RUTAS)
@pytest.mark.parametrize("crear", [_aliado_sin_conector, _directo_con_importaciones])
def test_cuenta_sin_conector_409(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    ruta: str,
    crear: Callable[[Session], uuid.UUID],
) -> None:
    r = _get(api_lectura, ruta, crear(sesion_lucg), cabeceras_lectura())
    assert r.status_code == 409, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    cuerpo = r.json()
    assert (cuerpo["title"], cuerpo["detail"]) == (
        "CUENTA_SIN_CONECTOR",
        "La cuenta no usa el conector IMILE",
    )


@pytest.mark.parametrize("ruta", RUTAS)
def test_cuenta_inexistente_responde_como_antes(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, ruta: str
) -> None:
    r = _get(api_lectura, ruta, uuid.uuid4(), cabeceras_lectura())
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("ruta", RUTAS)
def test_cuenta_imile_200(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID, ruta: str
) -> None:
    r = _get(api_lectura, ruta, cuenta_imile, cabeceras_lectura())
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("ruta", RUTAS)
def test_cuenta_id_no_uuid_422(api_lectura: TestClient, cabeceras_lectura: Cabeceras, ruta: str) -> None:
    assert _get(api_lectura, ruta, "no-es-uuid", cabeceras_lectura()).status_code == 422


def test_verificacion_del_cierre_sigue_sin_guarda(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras
) -> None:
    """Es global y no recibe `cuenta_id` (D-13)."""
    r = api_lectura.get("/api/v1/cierres/imile/2026-10/verificacion", headers=cabeceras_lectura())
    assert r.status_code == 200, r.text


def _importacion_de(s: Session, cuenta: uuid.UUID) -> uuid.UUID:
    fila = s.execute(
        text("select id from app.importaciones where cuenta_id = :c"), {"c": cuenta}
    ).scalar_one()
    return uuid.UUID(str(fila))


def test_detalle_importacion_inexistente_404(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    r = api_lectura.get(f"/api/v1/importaciones/{uuid.uuid4()}", headers=cabeceras_lectura())
    assert (r.status_code, r.json()["title"]) == (404, "IMPORTACION_NO_ENCONTRADA")


def test_detalle_importacion_de_cuenta_sin_conector_409(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session
) -> None:
    importacion = _importacion_de(sesion_lucg, _directo_con_importaciones(sesion_lucg))
    r = api_lectura.get(f"/api/v1/importaciones/{importacion}", headers=cabeceras_lectura())
    assert (r.status_code, r.json()["title"]) == (409, "CUENTA_SIN_CONECTOR")


def test_detalle_importacion_de_cuenta_imile_200(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
) -> None:
    _importar(sesion_lucg, cuenta_imile)
    importacion = _importacion_de(sesion_lucg, cuenta_imile)
    r = api_lectura.get(f"/api/v1/importaciones/{importacion}", headers=cabeceras_lectura())
    assert r.status_code == 200, r.text
