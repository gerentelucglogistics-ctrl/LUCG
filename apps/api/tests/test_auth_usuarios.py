"""D-01 (fase 2.1, ADR-020): la API autoriza con la fila de app.usuarios, no con el JWT. Base real."""

import uuid
from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

Fabrica = Callable[..., uuid.UUID]
Yo = Callable[..., httpx.Response]


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def yo(client: TestClient, emitir_token: Callable[..., str]) -> Yo:
    def _yo(sub: uuid.UUID, **claims: object) -> httpx.Response:
        token = emitir_token(sub=str(sub), **claims)
        return client.get("/api/v1/yo", headers={"Authorization": f"Bearer {token}"})

    return _yo


def _actualizar(engine: Engine, usuario: uuid.UUID, cambio: str) -> None:
    with Session(engine) as s:
        s.execute(text(f"update app.usuarios set {cambio} where id = :i"), {"i": usuario})  # noqa: S608
        s.commit()


def test_sin_fila_da_401(yo: Yo) -> None:
    r = yo(uuid.uuid4())
    assert r.status_code == 401
    assert r.json()["detail"] == "Usuario sin acceso"


def test_usuario_inactivo_da_403(yo: Yo, usuario_confirmado: Fabrica) -> None:
    assert yo(usuario_confirmado(["coordinador"], estado="INACTIVO")).status_code == 403


def test_cuenta_inactiva_deja_sin_acceso_a_sus_usuarios(yo: Yo, usuario_confirmado: Fabrica) -> None:
    usuario = usuario_confirmado(["administrador"], org_tipo="cuenta", estado_cuenta="INACTIVA")
    assert yo(usuario).status_code == 403


def test_usuario_de_cuenta_activa_entra(yo: Yo, usuario_confirmado: Fabrica) -> None:
    r = yo(usuario_confirmado(["consulta"], org_tipo="cuenta"))
    assert r.status_code == 200
    assert r.json()["org_tipo"] == "cuenta"


def test_la_baja_vale_en_la_peticion_siguiente_con_el_mismo_token(
    yo: Yo, usuario_confirmado: Fabrica, engine_admin: Engine
) -> None:
    usuario = usuario_confirmado(["coordinador"])
    assert yo(usuario).status_code == 200
    _actualizar(engine_admin, usuario, "estado = 'INACTIVO'")
    assert yo(usuario).status_code == 403


def test_el_cambio_de_rol_se_refleja_sin_token_nuevo(
    yo: Yo, usuario_confirmado: Fabrica, engine_admin: Engine
) -> None:
    usuario = usuario_confirmado(["coordinador"])
    assert yo(usuario).json()["roles"] == ["coordinador"]
    _actualizar(engine_admin, usuario, "roles = '{bodega}'")
    assert yo(usuario).json()["roles"] == ["bodega"]


def test_app_metadata_no_autoriza(yo: Yo, usuario_confirmado: Fabrica) -> None:
    usuario = usuario_confirmado(["bodega"])
    r = yo(usuario, app_metadata={"org_tipo": "lucg", "roles": ["superadministrador"]})
    assert r.json()["roles"] == ["bodega"]
