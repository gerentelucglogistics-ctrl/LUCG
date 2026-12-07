"""GET /api/v1/catalogos/municipios (fase 1.5, plan 01; hueco 3 de RESEARCH)."""

import uuid
from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.fabricas import crear_cuenta

URL = "/api/v1/catalogos/municipios"
Cabeceras = Callable[..., dict[str, str]]


def test_municipios_con_forma(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    r = api_lectura.get(URL, headers=cabeceras_lectura())
    assert r.status_code == 200, r.text
    filas = r.json()
    assert filas, "el catálogo de municipios no puede estar vacío"
    assert all(set(f) == {"codigo", "nombre", "activo"} for f in filas)
    assert all(isinstance(f["activo"], bool) for f in filas)


def test_municipios_matriz_de_permisos(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras
) -> None:
    cuenta = crear_cuenta(sesion_lucg, f"Cuenta {uuid.uuid4().hex[:8]}")
    assert api_lectura.get(URL).status_code == 401
    de_cuenta = cabeceras_lectura(roles=["usuario_cuenta"], org_tipo="cuenta", org_id=cuenta)
    assert api_lectura.get(URL, headers=de_cuenta).status_code == 403
    assert api_lectura.get(URL, headers=cabeceras_lectura(roles=["repartidor"])).status_code == 403
    assert api_lectura.get(URL, headers=cabeceras_lectura(roles=["coordinador"])).status_code == 200
    assert api_lectura.get(URL, headers=cabeceras_lectura(roles=["superadministrador"])).status_code == 200
