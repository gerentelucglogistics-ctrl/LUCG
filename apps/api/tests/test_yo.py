import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


def test_yo_aplica_contexto(
    client: TestClient,
    emitir_token: Callable[..., str],
    usuario_confirmado: Callable[..., uuid.UUID],
    engine_admin: Engine,
) -> None:
    usuario = usuario_confirmado(["superadministrador"])
    token = emitir_token(sub=str(usuario))
    r = client.get("/api/v1/yo", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    cuerpo = r.json()
    permisos = cuerpo.pop("permisos")
    with Session(engine_admin) as s:
        nombre = s.execute(text("select nombre from app.usuarios where id = :i"), {"i": usuario}).scalar_one()
    assert nombre and cuerpo.pop("nombre") == nombre
    assert cuerpo == {
        "usuario": str(usuario),
        "roles": ["superadministrador"],
        "rol_db": "lucg_api",
        "org_tipo": "lucg",
        "interno": True,
        "cuenta_id": None,
    }
    assert permisos == sorted(permisos)
    assert "usuarios.invitar_superior" in permisos


def test_yo_coordinador_trae_permisos_ordenados(
    client: TestClient, emitir_token: Callable[..., str], usuario_confirmado: Callable[..., uuid.UUID]
) -> None:
    usuario = usuario_confirmado(["coordinador"])
    r = client.get("/api/v1/yo", headers={"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"})
    permisos = r.json()["permisos"]
    assert permisos == sorted(permisos)
    assert "cuentas.editar" in permisos
    assert "usuarios.invitar_superior" not in permisos


def test_yo_de_consulta_trae_su_cuenta(
    client: TestClient,
    emitir_token: Callable[..., str],
    usuario_confirmado: Callable[..., uuid.UUID],
    engine_admin: Engine,
) -> None:
    usuario = usuario_confirmado(["consulta"], org_tipo="cuenta")
    r = client.get("/api/v1/yo", headers={"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"})
    cuerpo = r.json()
    assert cuerpo["org_tipo"] == "cuenta"
    assert {"envios.ver", "aceptaciones.registrar"} <= set(cuerpo["permisos"])
    assert "cuentas.editar" not in cuerpo["permisos"]
    with Session(engine_admin) as s:
        consulta = text("select cuenta_id from app.usuarios where id = :i")
        cuenta = s.execute(consulta, {"i": usuario}).scalar_one()
    assert cuerpo["cuenta_id"] == str(cuenta)
    assert cuerpo["nombre"]
