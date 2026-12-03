"""Firma de subidas al bucket privado `prueba-campo` (fase 0.3, D-12, regla 6).

El bucket no tiene políticas en storage.objects: solo la API, con la clave de servicio, firma las URL de
subida (válidas 2 h, las de Storage). La clave nunca se registra ni se devuelve.
"""

import httpx

from app.core.config import get_settings
from app.core.errors import ErrorDominio

BUCKET = "prueba-campo"
_TIMEOUT = 10


def _base_y_cabeceras() -> tuple[str, dict[str, str]]:
    cfg = get_settings()
    clave = cfg.supabase_service_key
    if not clave:
        raise ErrorDominio(
            "STORAGE_NO_CONFIGURADO", "El almacenamiento de fotos no está configurado.", status=503
        )
    base = f"{str(cfg.supabase_url).rstrip('/')}/storage/v1"
    return base, {"apikey": clave, "Authorization": f"Bearer {clave}"}


def firmar_subida(ruta: str) -> str:
    """URL absoluta firmada para hacer PUT del JPEG en `ruta` (la arma el servidor, nunca el cliente)."""
    base, cabeceras = _base_y_cabeceras()
    try:
        r = httpx.post(f"{base}/object/upload/sign/{BUCKET}/{ruta}", headers=cabeceras, timeout=_TIMEOUT)
        r.raise_for_status()
        relativa = str(r.json()["url"])
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise ErrorDominio(
            "STORAGE_NO_DISPONIBLE", "No se pudo firmar la subida de la foto.", status=503
        ) from e
    return f"{base}{relativa}"


def info_objeto(ruta: str) -> int | None:
    """Tamaño en bytes del objeto subido, o None si todavía no existe."""
    base, cabeceras = _base_y_cabeceras()
    try:
        r = httpx.get(
            f"{base}/object/info/authenticated/{BUCKET}/{ruta}", headers=cabeceras, timeout=_TIMEOUT
        )
    except httpx.HTTPError as e:
        raise ErrorDominio("STORAGE_NO_DISPONIBLE", "No se pudo consultar la foto.", status=503) from e
    if 400 <= r.status_code < 500:  # Storage responde 400/404 cuando el objeto no existe
        return None
    try:
        r.raise_for_status()
        return int(r.json()["size"])
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise ErrorDominio("STORAGE_NO_DISPONIBLE", "No se pudo consultar la foto.", status=503) from e
