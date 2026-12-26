"""Foto o PDF que sube una persona (regla 6; T-4.1-35, T-4.3-18): tipo por sus bytes, topes y bucket.

Compartido por el acta firmada de una devolución y la respuesta de una PQR. La ruta la arma cada módulo.
"""

from typing import Final, Literal

from app.core.config import get_settings
from app.core.errors import ErrorDominio

MimeAdjunto = Literal["image/jpeg", "application/pdf"]

MAX_BYTES_FOTO: Final = 512 * 1024
#: Más bajo que el del bucket `actas`, que también guarda los PDF que genera el worker (ADR-035, A3).
MAX_BYTES_PDF: Final = 5 * 1024 * 1024


class ArchivoInvalido(ErrorDominio):
    """El contenido no es un JPEG ni un PDF, diga lo que diga su nombre o su tipo. 422."""

    def __init__(self, detalle: str = "El archivo debe ser una foto JPEG o un PDF") -> None:
        super().__init__("ARCHIVO_INVALIDO", detalle, status=422, extra={"campo": "archivo"})


class ArchivoDemasiadoGrande(ErrorDominio):
    """La foto o el PDF supera su tope. 413, con el mismo código del tope de la petición (`RutaConTope`)."""

    def __init__(self) -> None:
        super().__init__(
            "ARCHIVO_DEMASIADO_GRANDE",
            "El archivo supera el máximo: 512 KB para una foto y 5 MB para un PDF",
            status=413,
        )


def reconocer(datos: bytes, *, invalido: type[ArchivoInvalido] = ArchivoInvalido) -> MimeAdjunto:
    """El tipo sale de los primeros bytes, nunca del nombre ni del tipo declarado (422; 413)."""
    mime: MimeAdjunto
    if datos.startswith(b"\xff\xd8\xff"):
        mime, tope = "image/jpeg", MAX_BYTES_FOTO
    elif datos.startswith(b"%PDF-"):
        mime, tope = "application/pdf", MAX_BYTES_PDF
    else:
        raise invalido()
    if len(datos) > tope:
        raise ArchivoDemasiadoGrande()
    return mime


def extension(mime: MimeAdjunto) -> str:
    return "jpg" if mime == "image/jpeg" else "pdf"


def bucket(mime: MimeAdjunto) -> str:
    """Las fotos van a evidencias y los PDF a actas; los dos son privados."""
    cfg = get_settings()
    return cfg.storage_bucket_evidencias if mime == "image/jpeg" else cfg.storage_bucket_actas
