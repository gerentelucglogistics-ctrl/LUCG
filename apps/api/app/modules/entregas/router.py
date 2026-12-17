"""API de entregas (fase 3.3, R42, R45; ADR-031 §7, §8; D-20; regla 6).

- `POST /evidencias/{evidencia_id}` (`sync.eventos`): el teléfono sube la foto o la firma que declaró un ítem
  ENTREGA ya aceptado. El teléfono debe estar registrado; como en la cola, el REVOCADO pasa (D-02): la
  evidencia ya está declarada por una entrega aceptada. `Idempotency-Key` obligatoria e igual al id.

Sin permiso de router: cada ruta declara el suyo (`test_toda_ruta_declara_permiso`), antes del teléfono para
que el 403 por permiso llegue primero.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, fijar_contexto
from app.core.errors import ErrorDominio
from app.core.idempotency import ClaveIdempotencia
from app.modules.conectores.imile.router import RutaConTope
from app.modules.dispositivos.dependencias import TelefonoParaSyncDep
from app.modules.entregas import evidencias
from app.modules.entregas.esquemas import MAX_BYTES_EVIDENCIA, EvidenciaSubidaOut

# `RutaConTope`: rechaza con 413 un POST demasiado grande antes de leer el multipart de la evidencia.
router = APIRouter(tags=["entregas"], route_class=RutaConTope)

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_sincroniza = requiere_permiso("sync.eventos")
SincronizaDep = Annotated[Principal, Depends(_sincroniza)]


@router.post(
    "/evidencias/{evidencia_id}",
    response_model=EvidenciaSubidaOut,
    # Sin él, el esquema del multipart se publicaría con un nombre derivado de la ruta.
    operation_id="entregas_subir_evidencia",
)
def subir_evidencia(
    evidencia_id: uuid.UUID,
    archivo: UploadFile,
    p: SincronizaDep,
    telefono: TelefonoParaSyncDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> EvidenciaSubidaOut:
    """Sube el JPEG (≤ 512 KB) de una evidencia declarada; reenviarlo devuelve la misma `subida_en`."""
    if clave != str(evidencia_id):
        raise ErrorDominio(
            "IDEMPOTENCY_KEY_DISTINTA_DE_EVIDENCIA",
            "La Idempotency-Key debe ser igual al id de la evidencia.",
            status=422,
        )
    fijar_contexto(s, p)
    datos = archivo.file.read(MAX_BYTES_EVIDENCIA + 1)
    return evidencias.subir(s, evidencia_id=evidencia_id, usuario_id=telefono.usuario_id, datos=datos)
