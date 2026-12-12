"""API de hojas de ruta (fase 3.1, R34, R40; ADR-029): la vida de la hoja desde la consola.

- `GET /hojas-ruta?fecha=` (`hojas_ruta.ver`): hojas de la fecha (por defecto hoy en Bogotá) con conteos.
- `POST /hojas-ruta` (`hojas_ruta.crear`, `Idempotency-Key`): crea la hoja (D-05, D-08, D-14, D-15).
- `GET /hojas-ruta/{hoja_id}` (`hojas_ruta.ver`): detalle con bultos y avisos, sin datos del destinatario.
- `PATCH /hojas-ruta/{hoja_id}/vehiculo` (`hojas_ruta.crear`, `Idempotency-Key`): cambia el vehículo (D-06).
- `POST /hojas-ruta/{hoja_id}/salida` (`hojas_ruta.salida`, `Idempotency-Key`): registra la salida (D-17).
- `POST /hojas-ruta/{hoja_id}/lecturas` (`hojas_ruta.asignar`, sin clave): qué es lo leído para la hoja y sus
  avisos (D-09..D-13); no escribe nada.

`hojas_ruta.ver`, `hojas_ruta.asignar` y `hojas_ruta.salida` = superadministrador, coordinador y bodega;
`hojas_ruta.crear` = superadministrador y coordinador (T-3.1-32). Sin permiso de router: cada ruta declara el
suyo (`test_toda_ruta_declara_permiso`). Las rutas del repartidor (`/hojas-ruta/mia...`) van en un router
aparte que se incluye **antes** que este, para que `mia` no se lea como `{hoja_id}`.
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia
from app.modules.bodega.esquemas import LecturaBodegaIn
from app.modules.hojas_ruta import asignacion, hojas
from app.modules.hojas_ruta.esquemas import (
    CambioVehiculoIn,
    HojaIn,
    HojaOut,
    HojaResumenOut,
    LecturaAsignacionOut,
    SalidaIn,
)

router = APIRouter(prefix="/hojas-ruta", tags=["hojas_ruta"])

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("hojas_ruta.ver")
_puede_crear = requiere_permiso("hojas_ruta.crear")
_puede_despachar = requiere_permiso("hojas_ruta.salida")
_puede_asignar = requiere_permiso("hojas_ruta.asignar")

LectorDep = Annotated[Principal, Depends(_puede_ver)]
CreadorDep = Annotated[Principal, Depends(_puede_crear)]
DespachadorDep = Annotated[Principal, Depends(_puede_despachar)]
AsignadorDep = Annotated[Principal, Depends(_puede_asignar)]


@router.get("", response_model=list[HojaResumenOut], operation_id="hojas_listar")
def listar(p: LectorDep, s: SesionDep, fecha: date | None = None) -> list[HojaResumenOut]:
    """Hojas de la fecha con cuántos bultos están por recibir y recibidos."""
    return hojas.listar_hojas(s, p, fecha)


@router.post("", response_model=HojaOut, status_code=201, operation_id="hojas_crear")
def crear(datos: HojaIn, p: CreadorDep, s: SesionDep, clave: ClaveIdempotencia) -> HojaOut:
    """Crea la hoja; reenviar con la misma clave y cuerpo devuelve la misma hoja (regla 4, T-3.1-33)."""
    return hojas.crear_hoja(s, p, datos, clave)


@router.get("/{hoja_id}", response_model=HojaOut, operation_id="hojas_detalle")
def detalle(hoja_id: uuid.UUID, p: LectorDep, s: SesionDep) -> HojaOut:
    """Cabecera, bultos por recibir y recibidos y avisos de la hoja."""
    return hojas.detalle_hoja(s, p, hoja_id)


@router.patch("/{hoja_id}/vehiculo", response_model=HojaOut, operation_id="hojas_cambiar_vehiculo")
def cambiar_vehiculo(
    hoja_id: uuid.UUID, datos: CambioVehiculoIn, p: CreadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> HojaOut:
    """Cambia el vehículo de una hoja ABIERTA por uno apto en su fecha."""
    return hojas.cambiar_vehiculo(s, p, hoja_id, datos, clave)


@router.post("/{hoja_id}/salida", response_model=HojaOut, operation_id="hojas_registrar_salida")
def registrar_salida(
    hoja_id: uuid.UUID, datos: SalidaIn, p: DespachadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> HojaOut:
    """Registra la salida: la hoja pasa a EN_CURSO con quién la autorizó; no es evento del envío (D-17)."""
    return hojas.registrar_salida(s, p, hoja_id, datos, clave)


@router.post(
    "/{hoja_id}/lecturas", response_model=LecturaAsignacionOut, operation_id="hojas_leer_para_asignar"
)
def leer_para_asignar(
    hoja_id: uuid.UUID, datos: LecturaBodegaIn, p: AsignadorDep, s: SesionDep
) -> LecturaAsignacionOut:
    """Identifica el bulto leído y dice si se puede asignar a esta hoja, con sus avisos. No escribe nada."""
    return asignacion.leer_para_asignar(s, p, hoja_id, codigo=datos.codigo)
