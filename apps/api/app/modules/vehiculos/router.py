"""API de vehículos (fase 3.1, R34, D-14, D-15, D-18; ADR-029).

- `GET /vehiculos` (`vehiculos.ver`): lista con estado de SOAT y RTM; filtros `estado` y `documentos`.
- `GET /vehiculos/catalogos` (`vehiculos.ver`): tipos de vehículo y categorías de licencia activos.
- `GET /vehiculos/relacion.xlsx` (`vehiculos.ver`): relación de vehículos (HP-03); el nombre del archivo solo
  lleva la fecha (T-3.1-30).
- `GET /vehiculos/{vehiculo_id}` (`vehiculos.ver`).
- `POST /vehiculos` y `PATCH /vehiculos/{vehiculo_id}` (`vehiculos.editar`, `Idempotency-Key`): alta y edición
  (desactivar es `activo = false`).

`vehiculos.ver` = superadministrador, coordinador y bodega; `vehiculos.editar` = superadministrador y
coordinador (T-3.1-27). Sin permiso de router: cada ruta declara el suyo. `/catalogos` y `/relacion.xlsx` van
antes de `/{vehiculo_id}`. La idempotencia guarda solo el id del vehículo (WR-05: sin nombres de conductores
en `app.idempotencia`); un reenvío relee el vehículo.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, fijar_contexto
from app.core.idempotency import ClaveIdempotencia, idempotente_sin_datos
from app.modules.envios.exportacion import MIME_XLSX
from app.modules.envios.plazos import BOGOTA
from app.modules.liquidacion.router import descarga
from app.modules.vehiculos import exportacion, servicio
from app.modules.vehiculos.esquemas import (
    CatalogosVehiculoOut,
    FiltroDocumentos,
    FiltroEstado,
    VehiculoCambiosIn,
    VehiculoIn,
    VehiculoOut,
)

router = APIRouter(prefix="/vehiculos", tags=["vehiculos"])

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("vehiculos.ver")
_puede_editar = requiere_permiso("vehiculos.editar")

LectorDep = Annotated[Principal, Depends(_puede_ver)]
EditorDep = Annotated[Principal, Depends(_puede_editar)]


def hora_actual() -> datetime:
    """Único punto que lee el reloj en este router."""
    return datetime.now(UTC)


@router.get("", response_model=list[VehiculoOut], operation_id="vehiculos_listar")
def listar(
    p: LectorDep,
    s: SesionDep,
    estado: FiltroEstado | None = None,
    documentos: FiltroDocumentos | None = None,
) -> list[VehiculoOut]:
    """Vehículos por placa; `documentos=por_vencer` deja los de SOAT o RTM por vencer, vencido o sin fecha."""
    fijar_contexto(s, p)
    return servicio.listar(s, estado=estado, documentos=documentos)


@router.get("/catalogos", response_model=CatalogosVehiculoOut, operation_id="vehiculos_catalogos")
def catalogos(p: LectorDep, s: SesionDep) -> CatalogosVehiculoOut:
    """Tipos de vehículo y categorías de licencia activos (regla 8)."""
    fijar_contexto(s, p)
    return servicio.catalogos(s)


@router.get(
    "/relacion.xlsx",
    response_class=Response,
    responses={200: {"content": {MIME_XLSX: {}}}},
    operation_id="vehiculos_relacion_xlsx",
)
def relacion_xlsx(
    p: LectorDep,
    s: SesionDep,
    estado: FiltroEstado | None = None,
    documentos: FiltroDocumentos | None = None,
) -> Response:
    """Relación de vehículos (HP-03) con los mismos filtros de la lista."""
    fijar_contexto(s, p)
    ahora = hora_actual()
    hoy = ahora.astimezone(BOGOTA).date()
    filas = servicio.listar(s, estado=estado, documentos=documentos, hoy=hoy)
    datos = exportacion.relacion_xlsx(filas, ahora)
    return descarga(datos, MIME_XLSX, f"relacion-vehiculos-{hoy.isoformat()}.xlsx")


@router.get("/{vehiculo_id}", response_model=VehiculoOut, operation_id="vehiculos_detalle")
def detalle(vehiculo_id: uuid.UUID, p: LectorDep, s: SesionDep) -> VehiculoOut:
    fijar_contexto(s, p)
    return servicio.detalle(s, vehiculo_id)


@router.post("", response_model=VehiculoOut, status_code=201, operation_id="vehiculos_crear")
def crear(datos: VehiculoIn, p: EditorDep, s: SesionDep, clave: ClaveIdempotencia) -> VehiculoOut:
    """Alta; reenviar con la misma clave y cuerpo devuelve el mismo vehículo (regla 4, T-3.1-28)."""
    fijar_contexto(s, p)
    actor = uuid.UUID(p.user_id)
    vehiculo, _ = idempotente_sin_datos(
        s,
        ambito="vehiculos.crear",
        clave=clave,
        cuerpo=datos.model_dump(mode="json"),
        ejecutar=lambda: servicio.crear(s, datos, actor_id=actor),
        releer=lambda i: servicio.detalle(s, i),
    )
    return vehiculo


@router.patch("/{vehiculo_id}", response_model=VehiculoOut, operation_id="vehiculos_editar")
def editar(
    vehiculo_id: uuid.UUID, cambios: VehiculoCambiosIn, p: EditorDep, s: SesionDep, clave: ClaveIdempotencia
) -> VehiculoOut:
    """Edición parcial o desactivación (`activo = false`); reenviar con la misma clave no repite nada."""
    fijar_contexto(s, p)
    actor = uuid.UUID(p.user_id)
    vehiculo, _ = idempotente_sin_datos(
        s,
        ambito="vehiculos.editar",
        clave=clave,
        cuerpo={"vehiculo_id": str(vehiculo_id), **cambios.model_dump(mode="json", exclude_unset=True)},
        ejecutar=lambda: servicio.editar(s, vehiculo_id, cambios, actor_id=actor),
        releer=lambda i: servicio.detalle(s, i),
    )
    return vehiculo
