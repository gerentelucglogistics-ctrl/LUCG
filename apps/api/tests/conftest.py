import os
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://lucg_api:lucg_api@127.0.0.1:55322/postgres")
os.environ.setdefault("DATABASE_URL_ADMIN", "postgresql+psycopg://postgres:postgres@127.0.0.1:55322/postgres")
os.environ.setdefault("SUPABASE_URL", "http://127.0.0.1:55321")
os.environ.setdefault("SUPABASE_JWKS_URL", "http://127.0.0.1:55321/auth/v1/.well-known/jwks.json")

RAIZ = Path(__file__).resolve().parents[3]


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as c:  # with: corre el lifespan (pool de procrastinate)
        yield c


@pytest.fixture
def clave_ec() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def emitir_token(clave_ec: ec.EllipticCurvePrivateKey) -> Callable[..., str]:
    """Fábrica de JWT. Overrides de claims por kwargs; `algoritmo` y `clave` cambian la firma."""
    from app.core.config import get_settings

    iss = f"{str(get_settings().supabase_url).rstrip('/')}/auth/v1"

    def _emitir(*, algoritmo: str = "ES256", clave: Any = None, **overrides: Any) -> str:
        claims: dict[str, Any] = {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "iss": iss,
            "exp": int(time.time()) + 3600,
            "app_metadata": {"org_tipo": "lucg", "roles": ["superadministrador"]},
        }
        claims.update(overrides)
        return jwt.encode(claims, clave if clave is not None else clave_ec, algorithm=algoritmo)

    return _emitir


@pytest.fixture
def jwks_falso(monkeypatch: pytest.MonkeyPatch, clave_ec: ec.EllipticCurvePrivateKey) -> Callable[..., None]:
    """Sustituye app.core.auth._jwks por un cliente falso (ninguna prueba depende de GoTrue)."""

    def _instalar(clave_publica: Any = None) -> None:
        clave = clave_publica if clave_publica is not None else clave_ec.public_key()
        falso = SimpleNamespace(get_signing_key_from_jwt=lambda _t: SimpleNamespace(key=clave))
        monkeypatch.setattr("app.core.auth._jwks", lambda: falso)

    return _instalar


# Fixtures compartidas por tests/envios y tests/conectores ---------------------------------------


@pytest.fixture(scope="session")
def engine_lucg() -> Iterator[Engine]:
    engine = create_engine(os.environ["DATABASE_URL"])  # rol lucg_api, sin BYPASSRLS
    yield engine
    engine.dispose()


@pytest.fixture
def sesion_lucg(engine_lucg: Engine) -> Iterator[Session]:
    """Sesión `lucg_api` en una transacción externa con savepoint; nada queda en la base."""
    with engine_lucg.connect() as con:
        trans = con.begin()
        # Contexto en la transacción externa: un s.rollback() dentro de la prueba no lo deshace.
        con.execute(
            text("select app.set_contexto(:t, :o, :r)"), {"t": "lucg", "o": None, "r": ["coordinador"]}
        )
        s = Session(bind=con, join_transaction_mode="create_savepoint")
        try:
            yield s
        finally:
            s.close()
            trans.rollback()


@pytest.fixture
def clave_servicio(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Clave de servicio del Supabase local (o de SUPABASE_SERVICE_KEY) puesta en el entorno de Settings."""
    from app.core.config import get_settings

    clave = os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not clave:
        salida = subprocess.run(
            ["supabase", "status", "-o", "env"],  # noqa: S607
            cwd=RAIZ,
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        valores = {k: v.strip('"') for k, _, v in (ln.partition("=") for ln in salida.splitlines())}
        clave = valores.get("SERVICE_ROLE_KEY") or valores.get("SECRET_KEY") or ""
    if not clave:
        pytest.fail("No hay SUPABASE_SERVICE_KEY ni `supabase status` disponible: levanta Supabase local.")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", clave)
    get_settings.cache_clear()
    yield clave
    get_settings.cache_clear()
