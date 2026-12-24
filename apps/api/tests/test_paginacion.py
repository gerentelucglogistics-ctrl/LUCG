"""Límites de `posicion` y `desde_fila` (fase 3.5.2, D-06): fuera de bigint es 422, nunca 500."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.paginacion import MAX_BIGINT

Cabeceras = Callable[..., dict[str, str]]

# Las rutas que mandan `posicion` a un OFFSET; `True` si exigen la cuenta IMILE.
RUTAS = [
    ("/api/v1/importaciones", True),
    ("/api/v1/relaciones", False),
    ("/api/v1/actas", False),
    ("/api/v1/inventario/conteos", False),
    ("/api/v1/bodega/retenidos", False),
    ("/api/v1/calidad/hallazgos", True),
    ("/api/v1/liquidacion/periodos/2026-10/cargos", False),
]


@pytest.mark.parametrize(("ruta", "con_cuenta"), RUTAS)
@pytest.mark.parametrize(("posicion", "admitida"), [(MAX_BIGINT, True), (MAX_BIGINT + 1, False)])
def test_posicion_tope_bigint(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    ruta: str,
    con_cuenta: bool,
    posicion: int,
    admitida: bool,
) -> None:
    h = cabeceras_lectura(["superadministrador"])
    params: dict[str, Any] = {"posicion": posicion}
    if con_cuenta:
        params["cuenta_id"] = str(cuenta_imile)
    r = api_lectura.get(ruta, params=params, headers=h)
    if admitida:
        assert r.status_code < 500, r.text
    else:
        assert r.status_code == 422, r.text


@pytest.mark.parametrize("ruta", ["/api/v1/importaciones", "/api/v1/relaciones"])
def test_desde_fila_tope_bigint(api_lectura: TestClient, cabeceras_lectura: Cabeceras, ruta: str) -> None:
    h = cabeceras_lectura(["superadministrador"])
    url = f"{ruta}/{uuid.uuid4()}"
    r = api_lectura.get(url, params={"desde_fila": MAX_BIGINT + 1}, headers=h)
    assert r.status_code == 422, r.text
    # El tope es exacto: el máximo llega a la consulta y el id inexistente responde 404.
    assert api_lectura.get(url, params={"desde_fila": MAX_BIGINT}, headers=h).status_code == 404
