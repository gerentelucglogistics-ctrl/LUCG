"""Original de cada importación IMILE en el bucket privado `importaciones` (regla 6; D-03 de 1.2).

Solo la API y el worker, con la clave de servicio, suben y descargan; el bucket no tiene políticas en
storage.objects. La clave nunca se registra ni se devuelve: los errores llevan mensajes fijos.
La ruta la arma el servidor con la fecha de Bogotá y el sha256 del contenido; nunca con lo que mande el
cliente. Los fallos de red y los 5xx son `StorageNoDisponible`: el worker reintenta el job (plan 06).
"""

from datetime import datetime

import httpx

from app.core.config import get_settings
from app.modules.conectores.imile.columnas import MIME_XLSX
from app.modules.conectores.imile.errores import (
    OriginalNoEncontrado,
    StorageNoConfigurado,
    StorageNoDisponible,
)
from app.modules.envios.plazos import BOGOTA

# Un solo cliente por proceso: reutiliza conexiones (keep-alive). El archivo del mes pesa ~250 KB.
_cliente = httpx.Client(timeout=30)


def ruta_original(sha256: str, cuando: datetime) -> str:
    """`imile/{AAAA-MM-DD en Bogotá}/{sha256}.xlsx`."""
    return f"imile/{cuando.astimezone(BOGOTA):%Y-%m-%d}/{sha256}.xlsx"


def _base_y_cabeceras() -> tuple[str, dict[str, str]]:
    cfg = get_settings()
    clave = cfg.supabase_service_key
    if not clave:
        raise StorageNoConfigurado()
    base = f"{str(cfg.supabase_url).rstrip('/')}/storage/v1/object/{cfg.storage_bucket_importaciones}"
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


def subir(ruta: str, datos: bytes) -> None:
    """Sube el original con `x-upsert`: D-04 sube el mismo archivo más de una vez a la misma ruta."""
    base, cabeceras = _base_y_cabeceras()
    objeto = ruta.rsplit("/", 1)[-1]
    try:
        r = _cliente.post(
            f"{base}/{ruta}",
            headers={**cabeceras, "x-upsert": "true"},
            files={"file": (objeto, datos, MIME_XLSX)},
        )
        r.raise_for_status()
    except httpx.HTTPError:
        raise StorageNoDisponible() from None


def descargar(ruta: str) -> bytes:
    """Bytes del original; `OriginalNoEncontrado` si no está en el bucket."""
    base, cabeceras = _base_y_cabeceras()
    try:
        r = _cliente.get(f"{base}/{ruta}", headers=cabeceras)
    except httpx.HTTPError:
        raise StorageNoDisponible() from None
    if _no_existe(r):
        raise OriginalNoEncontrado()
    try:
        r.raise_for_status()
    except httpx.HTTPError:
        raise StorageNoDisponible() from None
    return r.content
