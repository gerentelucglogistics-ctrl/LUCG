"""API de bodega (fase 2.5, R32; ADR-028): clasificación por zona y catálogos de la pantalla.

- `GET /bodega/zonas` (`envios.clasificar`) y `GET /bodega/motivos-bloqueo` (`envios.bloquear`): catálogos
  activos para la consola, porque bodega no tiene `catalogos.ver` (Pitfall 5). NO_UBICADO sale con
  `seleccionable = false` (D-10).
- `GET /bodega/envios/{envio_id}/zona` (`envios.clasificar`): zona actual y propuesta del envío (D-17).
- `POST /bodega/clasificacion/lecturas` (`envios.clasificar`): qué es lo leído y qué zona se propone, sin
  escribir nada y sin `Idempotency-Key`.
- `POST /bodega/clasificaciones` (`envios.clasificar`, `Idempotency-Key`): un CLASIFICADO por bulto.

Sin permiso de router: cada ruta declara el suyo (`test_toda_ruta_declara_permiso`). El permiso del evento
lo vuelve a exigir `registrar_evento` (`PERMISO_EVENTO`).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, fijar_contexto
from app.core.idempotency import ClaveIdempotencia
from app.modules.bodega import clasificacion, comun
from app.modules.bodega.esquemas import (
    ClasificacionIn,
    ClasificacionOut,
    LecturaBodegaIn,
    LecturaClasificacionOut,
    MotivoOut,
    ZonaEnvioOut,
    ZonaOut,
)

router = APIRouter(prefix="/bodega", tags=["bodega"])

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_clasificar = requiere_permiso("envios.clasificar")
_puede_bloquear = requiere_permiso("envios.bloquear")

ClasificadorDep = Annotated[Principal, Depends(_puede_clasificar)]
RetenedorDep = Annotated[Principal, Depends(_puede_bloquear)]


@router.get("/zonas", response_model=list[ZonaOut], operation_id="bodega_listar_zonas")
def listar_zonas(p: ClasificadorDep, s: SesionDep) -> list[ZonaOut]:
    """Zonas activas del catálogo, para elegir la zona al clasificar o desbloquear."""
    fijar_contexto(s, p)
    return comun.listar_zonas(s)


@router.get("/motivos-bloqueo", response_model=list[MotivoOut], operation_id="bodega_listar_motivos")
def listar_motivos(p: RetenedorDep, s: SesionDep) -> list[MotivoOut]:
    """Motivos de bloqueo activos; NO_UBICADO no es seleccionable en el bloqueo general (D-10)."""
    fijar_contexto(s, p)
    return comun.listar_motivos(s)


@router.get("/envios/{envio_id}/zona", response_model=ZonaEnvioOut, operation_id="bodega_zona_envio")
def zona_envio(envio_id: uuid.UUID, p: ClasificadorDep, s: SesionDep) -> ZonaEnvioOut:
    """Zona actual del envío y la propuesta (la actual o la única activa de su municipio)."""
    fijar_contexto(s, p)
    z = comun.proponer_zona(s, envio_id)
    return ZonaEnvioOut(zona_actual=z.actual, zona_propuesta=z.propuesta, requiere_zona=z.actual is None)


@router.post(
    "/clasificacion/lecturas",
    response_model=LecturaClasificacionOut,
    operation_id="bodega_leer_para_clasificar",
)
def leer_para_clasificar(datos: LecturaBodegaIn, p: ClasificadorDep, s: SesionDep) -> LecturaClasificacionOut:
    """Identifica lo leído y propone la zona (D-01, D-03..D-05). No escribe nada."""
    return clasificacion.leer_para_clasificar(s, p, codigo=datos.codigo)


@router.post("/clasificaciones", response_model=ClasificacionOut, operation_id="bodega_clasificar")
def clasificar(
    datos: ClasificacionIn, p: ClasificadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> ClasificacionOut:
    """Clasifica un bulto en la zona elegida; reenviar con la misma clave devuelve la misma respuesta."""
    return clasificacion.clasificar(s, p, datos=datos, clave=clave)
