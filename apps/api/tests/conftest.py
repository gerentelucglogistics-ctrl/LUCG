import os
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated, Any

import httpx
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


@pytest.fixture(scope="module")
def engine_admin() -> Iterator[Engine]:
    engine = create_engine(os.environ["DATABASE_URL_ADMIN"])
    yield engine
    engine.dispose()


# Las fábricas se importan dentro de las fixtures: este módulo fija el entorno antes de cargar `app`.
@pytest.fixture
def cuenta_imile(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta ALIADO nueva con contrato vigente (plazo de 2 días con corte a fin de día)."""
    from tests.envios.conftest import crear_contrato, crear_cuenta

    cuenta = crear_cuenta(sesion_lucg, f"IMILE prueba {uuid.uuid4().hex[:8]}")
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 2, "plazo_corte": "fin_de_dia"})
    return cuenta


@pytest.fixture
def cuenta_confirmada(engine_admin: Engine) -> uuid.UUID:
    """Cuenta ALIADO con contrato vigente, confirmada de verdad (el worker y el CLI abren otra conexión)."""
    from tests.envios.conftest import crear_contrato, crear_cuenta

    with Session(engine_admin) as s:
        cuenta = crear_cuenta(s, f"IMILE confirmada {uuid.uuid4().hex[:8]}")
        crear_contrato(s, cuenta, {"plazo_dias": 2, "plazo_corte": "fin_de_dia"})
        s.commit()
    return cuenta


PREFIJO_STORAGE = "/storage/v1/object/importaciones/"


@pytest.fixture
def storage_falso(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, bytes]]:
    """Storage en memoria: los POST guardan el archivo por ruta y los GET lo devuelven (o 400 not_found)."""
    from app.core.config import get_settings
    from app.modules.conectores.imile import storage

    objetos: dict[str, bytes] = {}

    def responder(r: httpx.Request) -> httpx.Response:
        ruta = r.url.path.removeprefix(PREFIJO_STORAGE)
        if r.method == "POST":
            # Cuerpo multipart: basta con extraer el contenido del único campo `file`.
            cuerpo = r.read()
            frontera = r.headers["content-type"].split("boundary=")[1].encode()
            parte = cuerpo.split(b"--" + frontera)[1]
            objetos[ruta] = parte.split(b"\r\n\r\n", 1)[1].removesuffix(b"\r\n")
            return httpx.Response(200, json={"Key": f"importaciones/{ruta}"})
        if ruta in objetos:
            return httpx.Response(200, content=objetos[ruta])
        return httpx.Response(400, json={"statusCode": "404", "error": "not_found"})

    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "clave-falsa-de-prueba")
    get_settings.cache_clear()
    monkeypatch.setattr(storage, "_cliente", httpx.Client(transport=httpx.MockTransport(responder)))
    yield objetos
    get_settings.cache_clear()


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


# Lectura por HTTP (plan 01.3-06: /seguimiento y /calidad) ----------------------------------------


@pytest.fixture
def api_lectura(
    client: TestClient, sesion_lucg: Session, jwks_falso: Callable[..., None]
) -> Iterator[TestClient]:
    """Cliente con JWKS falso cuyos endpoints usan `sesion_lucg` con el contexto de RLS del token."""
    from fastapi import Depends

    from app.core.auth import Principal, principal_actual
    from app.core.db import sesion_dep
    from app.main import app
    from tests.envios.conftest import fijar_contexto

    jwks_falso()

    def _sesion(p: Annotated[Principal, Depends(principal_actual)]) -> Iterator[Session]:
        fijar_contexto(sesion_lucg, p.org_tipo, uuid.UUID(p.org_id) if p.org_id else None, p.roles)
        try:
            yield sesion_lucg
        finally:
            fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    app.dependency_overrides[sesion_dep] = _sesion
    try:
        yield client
    finally:
        app.dependency_overrides.pop(sesion_dep, None)


@pytest.fixture
def cabeceras_lectura(emitir_token: Callable[..., str]) -> Callable[..., dict[str, str]]:
    """Fábrica de cabeceras con solo `Authorization` (roles por defecto: coordinador)."""

    def _cabeceras(
        roles: list[str] | None = None, org_tipo: str = "lucg", org_id: uuid.UUID | None = None
    ) -> dict[str, str]:
        meta: dict[str, Any] = {"org_tipo": org_tipo, "roles": roles or ["coordinador"]}
        if org_id is not None:
            meta["org_id"] = str(org_id)
        return {"Authorization": f"Bearer {emitir_token(app_metadata=meta)}"}

    return _cabeceras
