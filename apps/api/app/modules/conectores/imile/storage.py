"""Original de cada importación IMILE en el bucket privado `importaciones` (regla 6; D-03 de 1.2).

Delega en `app.core.storage` (un solo adaptador para IMILE, fotos y actas, fase 2.3). La ruta la arma el
servidor con la fecha de Bogotá y el sha256 del contenido; nunca con lo que mande el cliente. Los fallos de
red y los 5xx son `StorageNoDisponible`: el worker reintenta el job (plan 06).
"""

from datetime import datetime

from app.core import storage as _storage
from app.core.config import get_settings
from app.modules.conectores.imile.columnas import MIME_XLSX
from app.modules.conectores.imile.errores import OriginalNoEncontrado
from app.modules.envios.plazos import BOGOTA


def ruta_original(sha256: str, cuando: datetime) -> str:
    """`imile/{AAAA-MM-DD en Bogotá}/{sha256}.xlsx`."""
    return f"imile/{cuando.astimezone(BOGOTA):%Y-%m-%d}/{sha256}.xlsx"


def subir(ruta: str, datos: bytes) -> None:
    """Sube el original con `x-upsert`: D-04 sube el mismo archivo más de una vez a la misma ruta."""
    _storage.subir(get_settings().storage_bucket_importaciones, ruta, datos, MIME_XLSX)


def descargar(ruta: str) -> bytes:
    """Bytes del original; `OriginalNoEncontrado` si no está en el bucket."""
    try:
        return _storage.descargar(get_settings().storage_bucket_importaciones, ruta)
    except _storage.ObjetoNoEncontrado:
        raise OriginalNoEncontrado() from None
