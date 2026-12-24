import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from procrastinate.exceptions import ConnectorException

from app.core.paginacion import MAX_BIGINT
from app.jobs.worker import app as worker_app

RUTAS = [
    ("post", "/api/v1/diagnostico/ping"),
    ("post", "/api/v1/diagnostico/error"),
    ("get", "/api/v1/diagnostico/jobs/1"),
]
SIN_ROL: list[dict[str, Any]] = [
    {"org_tipo": "cuenta", "roles": ["consulta"]},
    {"org_tipo": "lucg", "roles": []},
]


@pytest.mark.parametrize(("metodo", "ruta"), RUTAS)
def test_diagnostico_sin_token_401(client: TestClient, metodo: str, ruta: str) -> None:
    assert getattr(client, metodo)(ruta).status_code == 401


@pytest.mark.parametrize(("metodo", "ruta"), RUTAS)
@pytest.mark.parametrize("meta", SIN_ROL)
def test_diagnostico_sin_rol_403(
    client: TestClient,
    emitir_token: Callable[..., str],
    jwks_falso: Callable[..., None],
    usuario_confirmado: Callable[..., uuid.UUID],
    metodo: str,
    ruta: str,
    meta: dict[str, Any],
) -> None:
    jwks_falso()
    usuario = usuario_confirmado(meta["roles"], org_tipo=meta["org_tipo"])
    token = emitir_token(sub=str(usuario))
    r = getattr(client, metodo)(ruta, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403


def test_error_de_prueba_lanza(
    client: TestClient,
    emitir_token: Callable[..., str],
    jwks_falso: Callable[..., None],
    usuario_confirmado: Callable[..., uuid.UUID],
) -> None:
    jwks_falso()
    token = emitir_token(sub=str(usuario_confirmado(["superadministrador"])))
    with pytest.raises(RuntimeError, match="Error de prueba Sentry"):
        client.post("/api/v1/diagnostico/error", headers={"Authorization": f"Bearer {token}"})


def test_ping_se_encola(
    client: TestClient,
    emitir_token: Callable[..., str],
    jwks_falso: Callable[..., None],
    usuario_confirmado: Callable[..., uuid.UUID],
) -> None:
    jwks_falso()
    h = {"Authorization": f"Bearer {emitir_token(sub=str(usuario_confirmado(['superadministrador'])))}"}
    r = client.post("/api/v1/diagnostico/ping", headers=h)
    assert r.status_code == 200
    job_id = r.json()["job_id"]
    assert isinstance(job_id, int)
    r2 = client.get(f"/api/v1/diagnostico/jobs/{job_id}", headers=h)
    assert r2.json() == {"job_id": job_id, "estado": "todo"}


@pytest.fixture
def superadmin(
    emitir_token: Callable[..., str],
    jwks_falso: Callable[..., None],
    usuario_confirmado: Callable[..., uuid.UUID],
) -> dict[str, str]:
    jwks_falso()
    return {"Authorization": f"Bearer {emitir_token(sub=str(usuario_confirmado(['superadministrador'])))}"}


def test_job_inexistente_404(client: TestClient, superadmin: dict[str, str]) -> None:
    r = client.get(f"/api/v1/diagnostico/jobs/{MAX_BIGINT}", headers=superadmin)
    assert r.status_code == 404, r.text
    assert r.headers["content-type"] == "application/problem+json"
    assert r.json()["title"] == "TRABAJO_NO_ENCONTRADO"


@pytest.mark.parametrize("job_id", [0, MAX_BIGINT + 1])
def test_job_fuera_de_rango_422(client: TestClient, superadmin: dict[str, str], job_id: int) -> None:
    assert client.get(f"/api/v1/diagnostico/jobs/{job_id}", headers=superadmin).status_code == 422


def test_job_otro_error_de_la_cola_no_es_404(
    client: TestClient, superadmin: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _caida(job_id: int) -> None:
        raise ConnectorException("base caída")

    monkeypatch.setattr(worker_app.job_manager, "get_job_status_async", _caida)
    with pytest.raises(ConnectorException):
        client.get("/api/v1/diagnostico/jobs/1", headers=superadmin)
