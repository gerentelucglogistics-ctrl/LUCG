"""Firma de subidas al bucket privado `prueba-campo` (fase 0.3, D-12, regla 6).

El bucket no tiene políticas en storage.objects: solo la API, con la clave de servicio, firma las URL de
subida (válidas 2 h, las de Storage). La clave nunca se registra ni se devuelve.
"""

import httpx

from app.core.config import get_settings
from app.core.errors import ErrorDominio

BUCKET = "prueba-campo"

# Un solo cliente por proceso: reutiliza conexiones (keep-alive) entre peticiones.
_cliente = httpx.Client(timeout=10)


def _base_y_cabeceras() -> tuple[str, dict[str, str]]:
    cfg = get_settings()
    clave = cfg.supabase_service_key
    if not clave:
        raise ErrorDominio(
            "STORAGE_NO_CONFIGURADO", "El almacenamiento de fotos no está configurado.", status=503
        )
    base = f"{str(cfg.supabase_url).rstrip('/')}/storage/v1"
    return base, {"apikey": clave, "Authorization": f"Bearer {clave}"}


def _no_existe(r: httpx.Response) -> bool:
    """404, o el 400 con cuerpo `not_found` con que responde Storage; 401/403 y demás no lo son."""
    if r.status_code == 404:
        return True
    if r.status_code != 400:
        return False
    try:
        cuerpo = r.json()
    except ValueError:
        return False
    return isinstance(cuerpo, dict) and (
        cuerpo.get("error") == "not_found" or str(cuerpo.get("statusCode")) == "404"
    )


def firmar_subida(ruta: str) -> str:
    """URL absoluta firmada para hacer PUT del JPEG en `ruta` (la arma el servidor, nunca el cliente).

    Se firma con `x-upsert`: si un PUT anterior llegó pero su confirmación no, Storage ya tiene el objeto y,
    sin upsert, se negaría a firmar o a subir de nuevo (`Duplicate`) y la foto quedaría bloqueada. La ruta
    la fija el servidor con el id de la foto, así que sobrescribir es reenviar el mismo JPEG.
    """
    base, cabeceras = _base_y_cabeceras()
    try:
        r = _cliente.post(
            f"{base}/object/upload/sign/{BUCKET}/{ruta}", headers={**cabeceras, "x-upsert": "true"}
        )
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
        r = _cliente.get(f"{base}/object/info/authenticated/{BUCKET}/{ruta}", headers=cabeceras)
    except httpx.HTTPError as e:
        raise ErrorDominio("STORAGE_NO_DISPONIBLE", "No se pudo consultar la foto.", status=503) from e
    if _no_existe(r):
        return None
    try:
        r.raise_for_status()
        return int(r.json()["size"])
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise ErrorDominio("STORAGE_NO_DISPONIBLE", "No se pudo consultar la foto.", status=503) from e
