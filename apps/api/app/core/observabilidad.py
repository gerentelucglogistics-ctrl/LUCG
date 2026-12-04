"""Inicialización de Sentry compartida por la API y el worker (Pitfall 8 de 01.2)."""

import sentry_sdk

from app.core import version
from app.core.config import get_settings


def iniciar_sentry() -> None:
    """Activa Sentry si hay `SENTRY_DSN`; idempotente (si el cliente ya está activo no hace nada)."""
    settings = get_settings()
    if not settings.sentry_dsn or sentry_sdk.get_client().is_active():
        return
    # D-15 / T-0.1-14: recolección restrictiva (sentry-sdk 3).
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.app_env,
        release=version.sha_completo(),
        traces_sample_rate=0.1,
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_headers": {
                "request": {
                    "mode": "denylist",
                    "terms": ["authorization", "cookie", "x-api-key", "apikey", "idempotency-key"],
                }
            },
            "http_bodies": [],
            "url_query_params": {"mode": "off"},
            "database_query_data": False,
            "queues": False,
            # Sin variables de los frames: en el worker y los conectores guardan filas con datos personales.
            "stack_frame_variables": False,
        },
    )
