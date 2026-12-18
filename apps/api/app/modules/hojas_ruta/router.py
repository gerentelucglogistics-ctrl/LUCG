"""API de hojas de ruta (fase 3.1, R34, R40; ADR-029): la vida de la hoja desde la consola.

- `GET /hojas-ruta?fecha=` (`hojas_ruta.ver`): hojas de la fecha (por defecto hoy en Bogotá) con conteos; con
  `sin_cerrar=true` (excluyente con `fecha`), las EN_CURSO de días anteriores (fase 3.4, Pitfall 5).
- `POST /hojas-ruta` (`hojas_ruta.crear`, `Idempotency-Key`): crea la hoja (D-05, D-08, D-14, D-15).
- `GET /hojas-ruta/{hoja_id}` (`hojas_ruta.ver`): detalle con bultos y avisos, sin datos del destinatario.
- `PATCH /hojas-ruta/{hoja_id}/vehiculo` (`hojas_ruta.crear`, `Idempotency-Key`): cambia el vehículo (D-06).
- `POST /hojas-ruta/{hoja_id}/salida` (`hojas_ruta.salida`, `Idempotency-Key`): registra la salida (D-17).
- `POST /hojas-ruta/{hoja_id}/lecturas` (`hojas_ruta.asignar`, sin clave): qué es lo leído para la hoja y sus
  avisos (D-09..D-13); no escribe nada.
- `POST /hojas-ruta/{hoja_id}/asignaciones`, `/desasignaciones` y `/movimientos` (`hojas_ruta.asignar`,
  `Idempotency-Key`): ASIGNADO, DESASIGNADO y el movimiento entre hojas (D-07, D-09, D-12). Solo por escaneo:
  ninguna ruta asigna por lista ni por zona (D-13).
- `GET /hojas-ruta/{hoja_id}/cierre` (`hojas_ruta.cierre`): resumen del cierre de ruta (fase 3.4, D-11).
- `POST /hojas-ruta/{hoja_id}/retornos` (`hojas_ruta.cierre`, `Idempotency-Key`): escaneo de retorno de bodega
  con el reintentar automático (D-09, D-10, D-16).
- `POST /hojas-ruta/{hoja_id}/faltantes` (`hojas_ruta.faltante`, `Idempotency-Key`): el coordinador confirma
  el FALTANTE de un bulto de la hoja con observación (D-11).
- `POST /hojas-ruta/{hoja_id}/regreso` (`hojas_ruta.cierre`, `Idempotency-Key`): regreso del vehículo; la hoja
  pasa a CERRADA si no quedan bultos sin resolver (D-12, R34).
- `POST /hojas-ruta/{hoja_id}/legalizaciones` (`hojas_ruta.legalizar`, `Idempotency-Key`): quien recibe el
  efectivo legaliza el recaudo cobrado en la hoja, por envío (D-13, D-14).

`hojas_ruta.ver`, `hojas_ruta.asignar` y `hojas_ruta.salida` = superadministrador, coordinador y bodega;
`hojas_ruta.crear` = superadministrador y coordinador (T-3.1-32); `hojas_ruta.cierre` = superadministrador,
coordinador y bodega; `hojas_ruta.faltante` y `hojas_ruta.legalizar` = superadministrador y coordinador
(T-3.4-30, T-3.4-37). Sin permiso de
router: cada ruta declara el suyo (`test_toda_ruta_declara_permiso`). Las rutas del repartidor
(`/hojas-ruta/mia...`) van en un router aparte que se incluye **antes** que este, para que `mia` no se lea
como `{hoja_id}`.
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia
from app.modules.bodega.esquemas import LecturaBodegaIn
from app.modules.hojas_ruta import asignacion, cierre, hojas
from app.modules.hojas_ruta.errores import FechaYSinCerrar
from app.modules.hojas_ruta.esquemas import (
    AsignacionIn,
    AsignacionOut,
    CambioVehiculoIn,
    DesasignacionIn,
    DesasignacionOut,
    HojaIn,
    HojaOut,
    HojaResumenOut,
    LecturaAsignacionOut,
    MovimientoIn,
    MovimientoOut,
    SalidaIn,
)
from app.modules.hojas_ruta.esquemas_cierre import (
    CierreOut,
    FaltanteIn,
    FaltanteOut,
    LegalizacionIn,
    LegalizacionOut,
    RegresoIn,
    RetornoIn,
    RetornoOut,
)

router = APIRouter(prefix="/hojas-ruta", tags=["hojas_ruta"])

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("hojas_ruta.ver")
_puede_crear = requiere_permiso("hojas_ruta.crear")
_puede_despachar = requiere_permiso("hojas_ruta.salida")
_puede_asignar = requiere_permiso("hojas_ruta.asignar")
_puede_cerrar = requiere_permiso("hojas_ruta.cierre")
_puede_confirmar_faltante = requiere_permiso("hojas_ruta.faltante")
_puede_legalizar = requiere_permiso("hojas_ruta.legalizar")

LectorDep = Annotated[Principal, Depends(_puede_ver)]
CreadorDep = Annotated[Principal, Depends(_puede_crear)]
DespachadorDep = Annotated[Principal, Depends(_puede_despachar)]
AsignadorDep = Annotated[Principal, Depends(_puede_asignar)]
CierreDep = Annotated[Principal, Depends(_puede_cerrar)]
FaltanteDep = Annotated[Principal, Depends(_puede_confirmar_faltante)]
LegalizadorDep = Annotated[Principal, Depends(_puede_legalizar)]


@router.get("", response_model=list[HojaResumenOut], operation_id="hojas_listar")
def listar(
    p: LectorDep, s: SesionDep, fecha: date | None = None, sin_cerrar: bool = False
) -> list[HojaResumenOut]:
    """Hojas de la fecha (o, con `sin_cerrar`, las EN_CURSO de días anteriores) con cuántos bultos están por
    recibir y recibidos."""
    if sin_cerrar and fecha is not None:
        raise FechaYSinCerrar()
    return hojas.listar_hojas(s, p, fecha, sin_cerrar=sin_cerrar)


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


@router.post("/{hoja_id}/asignaciones", response_model=AsignacionOut, operation_id="hojas_asignar")
def asignar(
    hoja_id: uuid.UUID, datos: AsignacionIn, p: AsignadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> AsignacionOut:
    """Asigna el bulto a la hoja (ASIGNADO con la hoja y su vehículo); ya en esta hoja → EN_ESTA_HOJA."""
    return asignacion.asignar(s, p, hoja_id, datos, clave)


@router.post("/{hoja_id}/desasignaciones", response_model=DesasignacionOut, operation_id="hojas_desasignar")
def desasignar(
    hoja_id: uuid.UUID, datos: DesasignacionIn, p: AsignadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> DesasignacionOut:
    """Quita de la hoja un bulto que sigue ASIGNADO (DESASIGNADO → DISPONIBLE_ASIGNACION)."""
    return asignacion.desasignar(s, p, hoja_id, datos, clave)


@router.post("/{hoja_id}/movimientos", response_model=MovimientoOut, operation_id="hojas_mover")
def mover(
    hoja_id: uuid.UUID, datos: MovimientoIn, p: AsignadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> MovimientoOut:
    """Mueve a esta hoja un bulto asignado en otra: DESASIGNADO y ASIGNADO en una transacción."""
    return asignacion.mover(s, p, hoja_id, datos, clave)


@router.get("/{hoja_id}/cierre", response_model=CierreOut, operation_id="hojas_cierre")
def resumen_cierre(hoja_id: uuid.UUID, p: CierreDep, s: SesionDep) -> CierreOut:
    """Resumen del cierre: entregados, sin resolver, retornados, faltantes, asignados sin recoger y el
    teléfono del repartidor. No escribe nada."""
    return cierre.resumen_cierre(s, p, hoja_id)


@router.post("/{hoja_id}/retornos", response_model=RetornoOut, operation_id="hojas_retornar")
def retornar(
    hoja_id: uuid.UUID, datos: RetornoIn, p: CierreDep, s: SesionDep, clave: ClaveIdempotencia
) -> RetornoOut:
    """Bodega escanea un bulto que vuelve: RETORNO_BODEGA y, si quedan intentos, disponible para otra hoja."""
    return cierre.retornar(s, p, hoja_id, datos, clave)


@router.post("/{hoja_id}/faltantes", response_model=FaltanteOut, operation_id="hojas_confirmar_faltante")
def confirmar_faltante(
    hoja_id: uuid.UUID, datos: FaltanteIn, p: FaltanteDep, s: SesionDep, clave: ClaveIdempotencia
) -> FaltanteOut:
    """El coordinador confirma el FALTANTE de un bulto de la hoja con observación; responsable = último
    custodio."""
    return cierre.confirmar_faltante(s, p, hoja_id, datos, clave)


@router.post("/{hoja_id}/legalizaciones", response_model=LegalizacionOut, operation_id="hojas_legalizar")
def legalizar(
    hoja_id: uuid.UUID, datos: LegalizacionIn, p: LegalizadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> LegalizacionOut:
    """Quien recibe el efectivo confirma, por envío, el recaudo cobrado en la hoja (RECAUDO_LEGALIZADO); lo no
    confirmado sigue en poder del repartidor."""
    return cierre.legalizar(s, p, hoja_id, datos, clave)


@router.post("/{hoja_id}/regreso", response_model=HojaOut, operation_id="hojas_registrar_regreso")
def registrar_regreso(
    hoja_id: uuid.UUID, datos: RegresoIn, p: CierreDep, s: SesionDep, clave: ClaveIdempotencia
) -> HojaOut:
    """Registra el regreso del vehículo: la hoja pasa a CERRADA con quién la recibió y lo asignado sin recoger
    se desasigna; no es evento del envío (D-12, R34)."""
    return cierre.registrar_regreso(s, p, hoja_id, datos, clave)
