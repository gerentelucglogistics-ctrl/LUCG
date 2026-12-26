"""Adjunto de la respuesta de una PQR (regla 6; T-4.3-18, T-4.3-19).

Se sube antes de responder y su huella viaja con la respuesta. La ruta la arma el servidor con el id de la
PQR, así que no se puede nombrar el archivo de otra. Se lee con una URL firmada que solo sale por la PQR a la
que pertenece el movimiento.
"""

import hashlib
import uuid
from typing import Final

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import adjuntos, storage
from app.core.adjuntos import MimeAdjunto
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.pqr.errores import AdjuntoNoEncontrado, PqrNoEncontrada
from app.modules.pqr.esquemas import AdjuntoPqrOut, UrlAdjuntoOut

SEGUNDOS_URL: Final = 300

_EXISTE = text("select 1 from app.pqr where id = :p")
_ARCHIVO = text(
    "select archivo_ruta, archivo_mime from app.pqr_movimientos"
    " where id = :m and pqr_id = :p and archivo_ruta is not null"
)


def ruta(pqr_id: uuid.UUID, sha256: str, mime: MimeAdjunto) -> str:
    return f"pqr/{pqr_id}/{sha256}.{adjuntos.extension(mime)}"


def guardar(s: Session, principal: Principal, pqr_id: uuid.UUID, datos: bytes) -> AdjuntoPqrOut:
    """Sube el archivo y devuelve su huella y su tipo (404; 413; 422 ARCHIVO_INVALIDO). `datos` trae a lo
    sumo `MAX_BYTES_PDF` + 1 bytes. Exige una sesión sin transacción de la ruta: cierra la suya antes de
    hablar con Storage, que puede tardar."""
    fijar_contexto(s, principal)
    existe = s.execute(_EXISTE, {"p": pqr_id}).scalar()
    s.commit()
    if existe is None:
        raise PqrNoEncontrada()
    mime = adjuntos.reconocer(datos)
    sha256 = hashlib.sha256(datos).hexdigest()
    storage.subir(adjuntos.bucket(mime), ruta(pqr_id, sha256, mime), datos, mime)
    return AdjuntoPqrOut(sha256=sha256, mime=mime)


def url(s: Session, principal: Principal, pqr_id: uuid.UUID, movimiento_id: uuid.UUID) -> UrlAdjuntoOut:
    """URL firmada (300 s) del adjunto de ese movimiento (404 si no es de esta PQR o no tiene)."""
    fijar_contexto(s, principal)
    fila = s.execute(_ARCHIVO, {"m": movimiento_id, "p": pqr_id}).one_or_none()
    if fila is None:
        raise AdjuntoNoEncontrado()
    firmada = storage.firmar_lectura(adjuntos.bucket(fila.archivo_mime), fila.archivo_ruta, SEGUNDOS_URL)
    return UrlAdjuntoOut(url=firmada, segundos=SEGUNDOS_URL)
