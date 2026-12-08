import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


def test_yo_aplica_contexto(
    client: TestClient, emitir_token: Callable[..., str], usuario_confirmado: Callable[..., uuid.UUID]
) -> None:
    usuario = usuario_confirmado(["superadministrador"])
    token = emitir_token(sub=str(usuario))
    r = client.get("/api/v1/yo", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json() == {
        "usuario": str(usuario),
        "roles": ["superadministrador"],
        "rol_db": "lucg_api",
        "org_tipo": "lucg",
        "interno": True,
    }
