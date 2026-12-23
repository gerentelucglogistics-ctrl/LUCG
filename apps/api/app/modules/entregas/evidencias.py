"""Evidencias declaradas por los ítems ENTREGA y NOVEDAD (fases 3.3 y 3.4; D-08, D-20; ADR-031 §8; ADR-033 §3;
regla 6).

`declarar` corre dentro del SAVEPOINT del ítem (`sync.servicio._procesar`), después de los INTENTO_EXITOSO (o
de los INTENTO_FALLIDO de la novedad, cuyo id hace de `entrega_id`): el ítem y sus evidencias declaradas
entran juntos o no entra ninguno (D-08). Cada fila nace con `subida_en`
nulo; el archivo llega después por la API (bucket privado `evidencias`, URLs firmadas; regla 6) y «faltan N
evidencias» se deriva de las filas pendientes, nunca se escribe en el evento (regla 2).

- `cuenta_id`, `envio_id` y `evento_id` (el primer INTENTO_EXITOSO o INTENTO_FALLIDO) los pone el servidor,
  nunca el teléfono.
- Ítem rechazado (fase 3.5; D-09, ADR-034 §5): sus evidencias se declaran contra su conflicto
  (`conflicto_id`, `evento_id` nulo) desde `conflictos.registro`, para que el teléfono pueda subirlas y el
  coordinador las vea al resolver. `subir` y `url` no distinguen el origen.
- Insert con `on conflict (id) do nothing`: el `id` lo genera el teléfono. Si ya existía, debe ser la misma
  evidencia de esta entrega (misma clase, sha256 y tamaño); si es de otra entrega o con otro contenido, el
  ítem se rechaza con ITEM_REUTILIZADO y el SAVEPOINT deshace todo lo del ítem.

`subir` (POST /evidencias/{id}, T-3.3-36, T-3.3-37, T-3.3-40): la fila declarada se bloquea FOR UPDATE; solo
quien la declaró sube sus bytes, que deben ser un JPEG ≤ 512 KB con el sha256 declarado. La ruta en Storage
la arma el servidor desde la fila (`entregas/{cuenta}/{envio}/{sha256}.jpg`, `x-upsert`). `subida_en` se marca
una sola vez (el trigger de 0024 lo protege); si Storage falla, el error sale antes del UPDATE y la fila sigue
pendiente (el teléfono conserva los bytes y reintenta). `url` firma la lectura por 300 s; nunca se guarda.
"""

import hashlib
import uuid
from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.modules.entregas.errores import (
    EvidenciaDemasiadoGrande,
    EvidenciaDeOtro,
    EvidenciaDistinta,
    EvidenciaInvalida,
    EvidenciaNoDeclarada,
)
from app.modules.entregas.esquemas import MAX_BYTES_EVIDENCIA, EvidenciaDeclarada, EvidenciaSubidaOut
from app.modules.recepcion.lecturas import SEGUNDOS_URL_FOTO
from app.modules.sync.errores import ITEM_REUTILIZADO, RechazoSync

#: Firma de un JPEG (SOI + primer marcador).
_FIRMA_JPEG = b"\xff\xd8\xff"
#: Vigencia de la URL firmada de una evidencia (T-3.3-39): la misma de las fotos de recepción y bodega.
SEGUNDOS_URL_EVIDENCIA = SEGUNDOS_URL_FOTO

_INSERTAR = text(
    "insert into app.evidencias_entrega"
    " (id, cuenta_id, envio_id, entrega_id, evento_id, conflicto_id, clase, sha256, bytes, declarada_por)"
    " values (:id, :cuenta, :envio, :entrega, :evento, :conflicto, :clase, :sha256, :bytes, :usuario)"
    " on conflict (id) do nothing returning id"
)
_EXISTENTE = text("select entrega_id, clase, sha256, bytes from app.evidencias_entrega where id = :id")


def declarar(
    s: Session,
    *,
    entrega_id: uuid.UUID,
    envio_id: uuid.UUID,
    cuenta_id: uuid.UUID,
    evento_id: uuid.UUID | None,
    declaradas: Sequence[EvidenciaDeclarada],
    usuario: uuid.UUID,
    conflicto_id: uuid.UUID | None = None,
) -> None:
    """Inserta las evidencias declaradas por el ítem `entrega_id` (entrega o novedad; pendientes de subir),
    contra su evento o, si el ítem se rechazó, contra su conflicto (`evento_id` None)."""
    for e in declaradas:
        nueva = s.execute(
            _INSERTAR,
            {
                "id": e.id,
                "cuenta": cuenta_id,
                "envio": envio_id,
                "entrega": entrega_id,
                "evento": evento_id,
                "conflicto": conflicto_id,
                "clase": e.clase,
                "sha256": e.sha256,
                "bytes": e.bytes,
                "usuario": usuario,
            },
        ).scalar_one_or_none()
        if nueva is not None:
            continue
        previa = s.execute(_EXISTENTE, {"id": e.id}).one_or_none()
        if previa is None or tuple(previa) != (entrega_id, e.clase, e.sha256, e.bytes):
            raise RechazoSync(ITEM_REUTILIZADO)


# --- subida del archivo (D-20, regla 6) -------------------------------------------------------------------

_DECLARADA = text(
    "select cuenta_id, envio_id, sha256, declarada_por, subida_en from app.evidencias_entrega"
    " where id = :id for update"
)
_MARCAR_SUBIDA = text(
    "update app.evidencias_entrega set subida_en = now(), subida_por = :u"
    " where id = :id and subida_en is null returning subida_en"
)


def ruta_evidencia(cuenta_id: uuid.UUID, envio_id: uuid.UUID, sha256: str) -> str:
    """`entregas/{cuenta}/{envio}/{sha256}.jpg` en el bucket de evidencias (la arma el servidor)."""
    return f"entregas/{cuenta_id}/{envio_id}/{sha256}.jpg"


def subir(s: Session, *, evidencia_id: uuid.UUID, usuario_id: uuid.UUID, datos: bytes) -> EvidenciaSubidaOut:
    """Sube los bytes de una evidencia declarada y marca su llegada; repetir devuelve la misma `subida_en`."""
    fila = s.execute(_DECLARADA, {"id": evidencia_id}).mappings().one_or_none()
    if fila is None:
        raise EvidenciaNoDeclarada()
    if fila["declarada_por"] != usuario_id:
        raise EvidenciaDeOtro()
    if not datos.startswith(_FIRMA_JPEG):
        raise EvidenciaInvalida()
    if len(datos) > MAX_BYTES_EVIDENCIA:
        raise EvidenciaDemasiadoGrande()
    if hashlib.sha256(datos).hexdigest() != fila["sha256"]:
        raise EvidenciaDistinta()
    if fila["subida_en"] is not None:
        return EvidenciaSubidaOut(evidencia_id=evidencia_id, subida_en=fila["subida_en"])
    ruta = ruta_evidencia(fila["cuenta_id"], fila["envio_id"], fila["sha256"])
    storage.subir(get_settings().storage_bucket_evidencias, ruta, datos, "image/jpeg")
    subida_en = s.execute(_MARCAR_SUBIDA, {"id": evidencia_id, "u": usuario_id}).scalar_one()
    return EvidenciaSubidaOut(evidencia_id=evidencia_id, subida_en=subida_en)


def url(cuenta_id: uuid.UUID, envio_id: uuid.UUID, sha256: str) -> str:
    """URL firmada de lectura (300 s) de una evidencia ya subida; se genera por petición, nunca se guarda."""
    ruta = ruta_evidencia(cuenta_id, envio_id, sha256)
    return storage.firmar_lectura(get_settings().storage_bucket_evidencias, ruta, SEGUNDOS_URL_EVIDENCIA)
