"""Módulo DESECHABLE de la prueba de campo (fase 0.3, D-10/D-11).

Se borra en 3.5 cuando exista /sync/eventos.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import Principal, requiere_rol
from app.core.db import sesion_dep
from app.core.idempotency import IdempotencyKey, requerir_clave
from app.modules.prueba_campo import ruta_prueba, servicio
from app.modules.prueba_campo.esquemas import FotoConfirmadaOut, FotosIn, FotosOut, LoteIn, LoteOut, RutaOut

router = APIRouter(
    prefix="/prueba-campo",
    tags=["prueba-campo"],
    dependencies=[Depends(requiere_rol("repartidor"))],
)

PrincipalDep = Annotated[Principal, Depends(requiere_rol("repartidor"))]
SesionDep = Annotated[Session, Depends(sesion_dep)]


@router.get("/ruta", response_model=RutaOut)
def ruta() -> RutaOut:
    return RutaOut.model_validate(
        {
            "id": ruta_prueba.RUTA_ID,
            "version": ruta_prueba.VERSION,
            "fecha": servicio.hoy_bogota().date(),
            "paradas": ruta_prueba.PARADAS,
            "catalogos": {
                "causas_novedad": ruta_prueba.CAUSAS_NOVEDAD,
                "tipos_receptor": ruta_prueba.TIPOS_RECEPTOR,
            },
        }
    )


@router.post("/eventos", response_model=LoteOut)
def eventos(lote: LoteIn, p: PrincipalDep, s: SesionDep, idempotency_key: IdempotencyKey = None) -> LoteOut:
    clave = requerir_clave(idempotency_key)
    return LoteOut.model_validate(servicio.registrar_lote(s, p, clave, lote))


@router.post("/fotos/urls", response_model=FotosOut)
def fotos_urls(cuerpo: FotosIn, s: SesionDep, idempotency_key: IdempotencyKey = None) -> FotosOut:
    clave = requerir_clave(idempotency_key)
    return FotosOut.model_validate(servicio.firmar_fotos(s, clave, cuerpo))


@router.patch("/fotos/{foto_id}", response_model=FotoConfirmadaOut)
def foto_confirmar(
    foto_id: uuid.UUID, s: SesionDep, idempotency_key: IdempotencyKey = None
) -> FotoConfirmadaOut:
    clave = requerir_clave(idempotency_key)
    return FotoConfirmadaOut.model_validate(servicio.confirmar_foto(s, clave, foto_id))
