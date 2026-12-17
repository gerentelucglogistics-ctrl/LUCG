"""Evidencias declaradas por el ítem ENTREGA (fase 3.3; D-08, D-20; ADR-031 §8; regla 6).

`declarar` corre dentro del SAVEPOINT del ítem (`sync.servicio._procesar`), después de los INTENTO_EXITOSO: la
entrega y sus evidencias declaradas entran juntas o no entra ninguna (D-08). Cada fila nace con `subida_en`
nulo; el archivo llega después por la API (bucket privado `evidencias`, URLs firmadas; regla 6) y «faltan N
evidencias» se deriva de las filas pendientes, nunca se escribe en el evento (regla 2).

- `cuenta_id`, `envio_id` y `evento_id` (el primer INTENTO_EXITOSO) los pone el servidor, nunca el teléfono.
- Insert con `on conflict (id) do nothing`: el `id` lo genera el teléfono. Si ya existía, debe ser la misma
  evidencia de esta entrega (misma clase, sha256 y tamaño); si es de otra entrega o con otro contenido, el
  ítem se rechaza con ITEM_REUTILIZADO y el SAVEPOINT deshace todo lo del ítem.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.entregas.esquemas import EvidenciaDeclarada
from app.modules.sync.errores import ITEM_REUTILIZADO, RechazoSync

_INSERTAR = text(
    "insert into app.evidencias_entrega"
    " (id, cuenta_id, envio_id, entrega_id, evento_id, clase, sha256, bytes, declarada_por)"
    " values (:id, :cuenta, :envio, :entrega, :evento, :clase, :sha256, :bytes, :usuario)"
    " on conflict (id) do nothing returning id"
)
_EXISTENTE = text("select entrega_id, clase, sha256, bytes from app.evidencias_entrega where id = :id")


def declarar(
    s: Session,
    *,
    entrega_id: uuid.UUID,
    envio_id: uuid.UUID,
    cuenta_id: uuid.UUID,
    evento_id: uuid.UUID,
    declaradas: Sequence[EvidenciaDeclarada],
    usuario: uuid.UUID,
) -> None:
    """Inserta las evidencias declaradas por la entrega `entrega_id` (pendientes de subir)."""
    for e in declaradas:
        nueva = s.execute(
            _INSERTAR,
            {
                "id": e.id,
                "cuenta": cuenta_id,
                "envio": envio_id,
                "entrega": entrega_id,
                "evento": evento_id,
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
