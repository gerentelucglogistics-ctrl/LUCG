"""Init de Sentry compartido por la API y el worker (Pitfall 8, D-15 / T-0.1-14).

Las pruebas que activan el cliente corren en un subproceso: el SDK queda activo por proceso y no debe
contaminar el resto de la suite. Con un DSN falso nada sale a la red (el envío es en segundo plano y el
proceso termina antes).
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from app.core import observabilidad
from app.core.config import get_settings

API = Path(__file__).resolve().parents[1]
DSN_FALSO = "https://clave@o0.ingest.sentry.io/0"


def _correr(codigo: str, *, dsn: str | None) -> str:
    env = {k: v for k, v in os.environ.items() if k != "SENTRY_DSN"}
    if dsn is not None:
        env["SENTRY_DSN"] = dsn
    r = subprocess.run(  # noqa: S603 (código fijo de la prueba)
        [sys.executable, "-c", codigo], env=env, cwd=API, capture_output=True, text=True, check=False
    )
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_sin_dsn_no_activa_el_cliente() -> None:
    codigo = (
        "import sentry_sdk\n"
        "from app.core.observabilidad import iniciar_sentry\n"
        "iniciar_sentry()\n"
        "print(sentry_sdk.get_client().is_active())\n"
    )
    assert _correr(codigo, dsn=None) == "False"


def test_el_worker_activa_sentry_sin_importar_main() -> None:
    codigo = (
        "import sys, sentry_sdk\n"
        "import app.jobs.worker\n"
        "print(sentry_sdk.get_client().is_active(), 'app.main' in sys.modules)\n"
    )
    assert _correr(codigo, dsn=DSN_FALSO) == "True False"


def test_la_segunda_llamada_no_reinicializa() -> None:
    codigo = (
        "import sentry_sdk\n"
        "from app.core.observabilidad import iniciar_sentry\n"
        "iniciar_sentry()\n"
        "primero = sentry_sdk.get_client()\n"
        "iniciar_sentry()\n"
        "print(sentry_sdk.get_client() is primero)\n"
    )
    assert _correr(codigo, dsn=DSN_FALSO) == "True"


def test_configuracion_restrictiva(monkeypatch: pytest.MonkeyPatch) -> None:
    llamadas: list[dict[str, Any]] = []
    monkeypatch.setenv("SENTRY_DSN", DSN_FALSO)
    get_settings.cache_clear()
    monkeypatch.setattr(observabilidad.sentry_sdk, "init", lambda **kw: llamadas.append(kw))
    try:
        observabilidad.iniciar_sentry()
    finally:
        get_settings.cache_clear()

    assert len(llamadas) == 1
    datos = llamadas[0]["data_collection"]
    assert llamadas[0]["dsn"] == DSN_FALSO
    assert datos["http_bodies"] == []
    assert datos["queues"] is False
    assert datos["user_info"] is False
    assert datos["database_query_data"] is False
    assert "idempotency-key" in datos["http_headers"]["request"]["terms"]
    assert datos["http_headers"]["request"]["mode"] == "denylist"
    assert datos["stack_frame_variables"] is False


def test_los_errores_de_la_base_no_llevan_los_parametros() -> None:
    """hide_parameters: un error de SQLAlchemy no lleva `[parameters: ...]` (datos personales) a Sentry."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    from app.core.db import SessionLocal

    with SessionLocal() as s, pytest.raises(DBAPIError) as exc:
        s.execute(text("select cast(:v as text), 1 / 0"), {"v": "Juana Pérez"})
    assert "Juana" not in str(exc.value)
