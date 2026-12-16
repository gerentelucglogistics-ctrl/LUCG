import time
import uuid
from collections.abc import Callable, Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.auth import Principal, principal_actual
from app.core.usuario_sesion import FilaUsuario


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture(autouse=True)
def _usuario_activo() -> Iterator[None]:
    """Cargador falso: cualquier sub tiene fila ACTIVA (aquí se prueba el token, no la base)."""
    from app.core.auth import cargador_usuarios
    from app.core.usuario_sesion import FilaUsuario
    from app.main import app

    fila = FilaUsuario("lucg", None, ["superadministrador"], "ACTIVO", None)
    app.dependency_overrides[cargador_usuarios] = lambda: lambda _sub: fila
    yield
    app.dependency_overrides.pop(cargador_usuarios, None)


def _get(client: TestClient, token: str | None) -> httpx.Response:
    cab = {"Authorization": f"Bearer {token}"} if token else {}
    return client.get("/api/v1/yo", headers=cab)


def test_token_valido_es256(client: TestClient, emitir_token: Callable[..., str]) -> None:
    assert _get(client, emitir_token()).status_code == 200


def test_aud_incorrecto(client: TestClient, emitir_token: Callable[..., str]) -> None:
    r = _get(client, emitir_token(aud="otro"))
    assert r.status_code == 401
    assert r.json()["detail"] == "Token inválido"


def test_hs256_rechazado(
    client: TestClient, emitir_token: Callable[..., str], jwks_falso: Callable[..., None]
) -> None:
    secreto = "s" * 48
    jwks_falso(clave_publica=secreto)
    assert _get(client, emitir_token(algoritmo="HS256", clave=secreto)).status_code == 401


def test_token_expirado(client: TestClient, emitir_token: Callable[..., str]) -> None:
    assert _get(client, emitir_token(exp=int(time.time()) - 60)).status_code == 401


def test_sin_token(client: TestClient) -> None:
    r = _get(client, None)
    assert r.status_code == 401
    assert r.json()["detail"] == "Falta el token"


def test_iss_incorrecto(client: TestClient, emitir_token: Callable[..., str]) -> None:
    assert _get(client, emitir_token(iss="https://otro-proyecto.supabase.co/auth/v1")).status_code == 401


def test_sub_que_no_es_uuid(client: TestClient, emitir_token: Callable[..., str]) -> None:
    r = _get(client, emitir_token(sub="no-es-uuid"))
    assert r.status_code == 401
    assert r.json()["detail"] == "Token inválido"


def _principal(**claims: object) -> Principal:
    fila = FilaUsuario("lucg", None, ["repartidor"], "ACTIVO", None)
    return principal_actual({"sub": str(uuid.uuid4()), **claims}, lambda _sub: fila)


def test_principal_lee_session_id() -> None:
    """D-01 de 3.2: la sesión sale del claim `session_id` firmado del JWT."""
    sesion = "1f0c6a54-6a3e-4c55-9d64-0b3c2a7e9f11"
    assert _principal(session_id=sesion).sesion_id == sesion
    assert _principal().sesion_id is None


def test_principal_ignora_dispositivo_del_jwt() -> None:
    """ADR-030 §1 (T-3.2-16): el teléfono llega por cabecera y se valida contra la tabla; nunca del JWT."""
    assert _principal(dispositivo_id="tel-falso").dispositivo_id is None


def test_session_id_por_token(client: TestClient, emitir_token: Callable[..., str]) -> None:
    """El claim `session_id` de un token real no rompe la autenticación."""
    assert _get(client, emitir_token(session_id="1f0c6a54-6a3e-4c55-9d64-0b3c2a7e9f11")).status_code == 200
