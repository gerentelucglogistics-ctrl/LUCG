"""Storage privado de Supabase (regla 6): subir, descargar y URL firmada de lectura (fase 2.3).

Solo la API y el worker, con la clave de servicio, suben, leen y firman; los buckets privados no tienen
políticas en storage.objects. La clave nunca se registra ni se devuelve: los errores llevan mensajes fijos
y se lanzan sin causa encadenada. Las rutas las arma siempre un servicio del servidor (sha256, ids, fechas),
nunca el cliente (T-2.3-15). Los fallos de red y los 5xx son `StorageNoDisponible`: el worker reintenta.
"""

import httpx

from app.core.config import get_settings
from app.core.errors import ErrorDominio

# Un solo cliente por proceso: reutiliza conexiones (keep-alive). Las pruebas lo sustituyen.
_cliente = httpx.Client(timeout=30)


class StorageNoConfigurado(ErrorDominio):
    """Falta la clave de servicio de Storage. 503."""

    def __init__(self) -> None:
        super().__init__(
            "STORAGE_NO_CONFIGURADO", "El almacenamiento de archivos no está configurado", status=503
        )


class StorageNoDisponible(ErrorDominio):
    """Storage no respondió al guardar, leer o firmar un objeto. 503."""

    def __init__(self) -> None:
        super().__init__(
            "STORAGE_NO_DISPONIBLE", "El almacenamiento de archivos no está disponible", status=503
        )


class StorageRechazado(ErrorDominio):
    """Storage rechazó el objeto al subirlo (tamaño o tipo fuera del bucket): reintentar no sirve. 502."""

    def __init__(self) -> None:
        super().__init__("STORAGE_RECHAZADO", "El almacenamiento rechazó el archivo", status=502)


class ObjetoNoEncontrado(ErrorDominio):
    """El objeto no está en el bucket. 404. Los módulos lo traducen a su propio error si lo necesitan."""

    def __init__(self) -> None:
        super().__init__("OBJETO_NO_ENCONTRADO", "No se encontró el archivo", status=404)


def _base_y_cabeceras() -> tuple[str, dict[str, str]]:
    """(base de /storage/v1, cabeceras con la clave de servicio)."""
    cfg = get_settings()
    clave = cfg.supabase_service_key
    if not clave:
        raise StorageNoConfigurado()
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


#: Respuestas de una subida que rechazan el objeto (tamaño, tipo o validación): no cambian al reintentar.
#: Un 400 solo si su cuerpo lo dice (Storage responde 400 con `statusCode` 413/415 o `invalid_mime_type`);
#: un 400 ilegible, 401/403 (clave o permisos) y 5xx siguen siendo `StorageNoDisponible`.
_RECHAZOS = frozenset({413, 415, 422})
_RECHAZOS_400 = frozenset({"413", "415", "422", "invalid_mime_type", "Payload too large"})


def _rechazado(r: httpx.Response) -> bool:
    if r.status_code in _RECHAZOS:
        return True
    if r.status_code != 400:
        return False
    try:
        cuerpo = r.json()
    except ValueError:
        return False
    return isinstance(cuerpo, dict) and bool(
        {str(cuerpo.get("statusCode")), str(cuerpo.get("error"))} & _RECHAZOS_400
    )


def subir(bucket: str, ruta: str, datos: bytes, mime: str) -> None:
    """Sube el objeto con `x-upsert`: reenviar el mismo contenido a la misma ruta no falla.

    `StorageRechazado` si Storage rechaza el objeto (ME-04: p. ej. un PDF más grande que el bucket); red,
    5xx y demás son `StorageNoDisponible`.
    """
    base, cabeceras = _base_y_cabeceras()
    objeto = ruta.rsplit("/", 1)[-1]
    try:
        r = _cliente.post(
            f"{base}/object/{bucket}/{ruta}",
            headers={**cabeceras, "x-upsert": "true"},
            files={"file": (objeto, datos, mime)},
        )
    except httpx.HTTPError:
        raise StorageNoDisponible() from None
    if _rechazado(r):
        raise StorageRechazado()
    try:
        r.raise_for_status()
    except httpx.HTTPError:
        raise StorageNoDisponible() from None


def descargar(bucket: str, ruta: str) -> bytes:
    """Bytes del objeto; `ObjetoNoEncontrado` si no está en el bucket."""
    base, cabeceras = _base_y_cabeceras()
    try:
        r = _cliente.get(f"{base}/object/{bucket}/{ruta}", headers=cabeceras)
    except httpx.HTTPError:
        raise StorageNoDisponible() from None
    if _no_existe(r):
        raise ObjetoNoEncontrado()
    try:
        r.raise_for_status()
    except httpx.HTTPError:
        raise StorageNoDisponible() from None
    return r.content


def existe(bucket: str, ruta: str) -> bool:
    """Si el objeto está en el bucket, por sus metadatos: sin descargarlo."""
    base, cabeceras = _base_y_cabeceras()
    try:
        r = _cliente.get(f"{base}/object/info/{bucket}/{ruta}", headers=cabeceras)
        if _no_existe(r):
            return False
        r.raise_for_status()
    except httpx.HTTPError:
        raise StorageNoDisponible() from None
    return True


def firmar_lectura(bucket: str, ruta: str, segundos: int) -> str:
    """URL absoluta de solo lectura válida `segundos` (T-2.3-16: los servicios usan 300 s).

    Storage firma aunque el objeto no exista; quien firma ya sabe que lo subió.
    """
    if segundos <= 0:
        raise ValueError("segundos debe ser positivo")
    base, cabeceras = _base_y_cabeceras()
    try:
        r = _cliente.post(
            f"{base}/object/sign/{bucket}/{ruta}", headers=cabeceras, json={"expiresIn": segundos}
        )
        r.raise_for_status()
        relativa = str(r.json()["signedURL"])
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        raise StorageNoDisponible() from None
    return f"{base}{relativa}"
