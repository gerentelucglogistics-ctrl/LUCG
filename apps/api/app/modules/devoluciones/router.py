"""API de devoluciones (fase 4.1, R50; ADR-035): la decisión del coordinador, por envío o por varios.

Todo el router exige `devoluciones.ver` (también bodega):
- `GET /devoluciones`: envíos por devolver, paginado, con filtros de cuenta y motivo.
- `GET /devoluciones/motivos`: el catálogo o, con `en_uso`, los motivos de lo que hay por devolver.
- `GET /devoluciones/cuentas`: cuentas con envíos por devolver (y, con `con_lotes`, las que tienen lotes).

Las rutas de la decisión exigen, además, `devoluciones.decidir` (superadministrador y coordinador; T-4.1-09):
- `POST /devoluciones/consulta`: qué pasaría con cada código pegado; no escribe.
- `POST /devoluciones/marcas` (`Idempotency-Key`): varios envíos quedan por devolver.
- `GET /devoluciones/envios/{envio_id}/propuesta`: qué bultos entrarían, motivo derivado y catálogo.
- `POST /devoluciones/envios/{envio_id}` (`Idempotency-Key`): el envío queda por devolver.
- `POST /devoluciones/envios/{envio_id}/cancelacion` (`Idempotency-Key`): cancela con motivo mientras el lote
  no se cierre.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, fijar_contexto
from app.core.idempotency import ClaveIdempotencia
from app.core.paginacion import Limite, Posicion
from app.modules.devoluciones import consulta, decisiones
from app.modules.devoluciones.esquemas import (
    CancelarDevolucionIn,
    ConsultaDevolucionIn,
    ConsultaDevolucionOut,
    CuentaPorDevolverOut,
    DevolucionOut,
    DevolverIn,
    MarcarIn,
    MarcasOut,
    MotivoFiltroOut,
    PaginaPorDevolver,
    PropuestaDevolucionOut,
)

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("devoluciones.ver")
_puede_decidir = requiere_permiso("devoluciones.decidir")

router = APIRouter(prefix="/devoluciones", tags=["devoluciones"], dependencies=[Depends(_puede_ver)])

LectorDep = Annotated[Principal, Depends(_puede_ver)]
DecisorDep = Annotated[Principal, Depends(_puede_decidir)]
#: «ORIGEN:CODIGO», como lo entrega `GET /devoluciones/motivos` (T-4.1-18).
FiltroMotivo = Annotated[str | None, Query(pattern=r"^(INTENTO|CATALOGO):[A-Z0-9_]{1,60}$")]


@router.get("", response_model=PaginaPorDevolver, operation_id="devoluciones_por_devolver")
def por_devolver(
    p: LectorDep,
    s: SesionDep,
    cuenta_id: uuid.UUID | None = None,
    motivo: FiltroMotivo = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaPorDevolver:
    """Envíos por devolver, el decidido antes primero."""
    fijar_contexto(s, p)
    return consulta.listar_por_devolver(
        s, cuenta_id=cuenta_id, motivo=motivo, posicion=posicion, limite=limite
    )


@router.get("/motivos", response_model=list[MotivoFiltroOut], operation_id="devoluciones_motivos")
def motivos(p: LectorDep, s: SesionDep, en_uso: bool = False) -> list[MotivoFiltroOut]:
    """Motivos del catálogo; con `en_uso`, los de los envíos por devolver, causas incluidas."""
    fijar_contexto(s, p)
    return consulta.listar_motivos(s, en_uso=en_uso)


@router.get("/cuentas", response_model=list[CuentaPorDevolverOut], operation_id="devoluciones_cuentas")
def cuentas(p: LectorDep, s: SesionDep, con_lotes: bool = False) -> list[CuentaPorDevolverOut]:
    """Cuentas para el filtro y para abrir un lote (bodega no tiene `cuentas.ver`)."""
    fijar_contexto(s, p)
    return consulta.listar_cuentas(s, con_lotes=con_lotes)


@router.post("/consulta", response_model=ConsultaDevolucionOut, operation_id="devoluciones_consultar")
def consultar(datos: ConsultaDevolucionIn, p: DecisorDep, s: SesionDep) -> ConsultaDevolucionOut:
    """Resultado por código (SE_PUEDE, YA_POR_DEVOLVER, EN_DEVOLUCION, NO_DEVOLVIBLE, AMBIGUO o
    NO_ENCONTRADO), sin escribir."""
    fijar_contexto(s, p)
    return decisiones.consultar(s, datos.codigos)


@router.post("/marcas", response_model=MarcasOut, operation_id="devoluciones_marcar")
def marcar(datos: MarcarIn, p: DecisorDep, s: SesionDep, clave: ClaveIdempotencia) -> MarcasOut:
    """Marca los que se puedan (422 MOTIVO_REQUERIDO, MOTIVO_INVALIDO u OBSERVACION_REQUERIDA, sin marcar
    ninguno)."""
    return decisiones.marcar(s, p, datos=datos, clave=clave)


@router.get(
    "/envios/{envio_id}/propuesta",
    response_model=PropuestaDevolucionOut,
    operation_id="devoluciones_propuesta",
)
def propuesta(envio_id: uuid.UUID, p: DecisorDep, s: SesionDep) -> PropuestaDevolucionOut:
    """Lo que pasaría al devolver el envío (404 ENVIO_NO_ENCONTRADO)."""
    fijar_contexto(s, p)
    return decisiones.proponer(s, envio_id)


@router.post("/envios/{envio_id}", response_model=DevolucionOut, operation_id="devoluciones_decidir")
def decidir(
    envio_id: uuid.UUID, datos: DevolverIn, p: DecisorDep, s: SesionDep, clave: ClaveIdempotencia
) -> DevolucionOut:
    """Deja el envío por devolver, sin eventos (409 NO_DEVOLVIBLE o YA_POR_DEVOLVER; 422 MOTIVO_REQUERIDO,
    MOTIVO_INVALIDO u OBSERVACION_REQUERIDA)."""
    return decisiones.decidir(s, p, envio_id=envio_id, datos=datos, clave=clave)


@router.post(
    "/envios/{envio_id}/cancelacion",
    response_model=DevolucionOut,
    operation_id="devoluciones_cancelar",
)
def cancelar(
    envio_id: uuid.UUID, datos: CancelarDevolucionIn, p: DecisorDep, s: SesionDep, clave: ClaveIdempotencia
) -> DevolucionOut:
    """Cancela la devolución y saca sus bultos del lote abierto (409 NO_POR_DEVOLVER)."""
    return decisiones.cancelar(s, p, envio_id=envio_id, motivo=datos.motivo, clave=clave)
