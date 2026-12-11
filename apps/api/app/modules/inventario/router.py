"""API de inventario (fase 2.5, R32; D-07, D-08, D-12; ADR-028 §5): sesión de conteo por escaneo.

Todo el router exige `inventario.contar` (superadministrador, coordinador y bodega; T-2.5-40):
- `GET /inventario/bodegas`: bodegas activas donde abrir un conteo.
- `GET /inventario/cuentas`: id y nombre de las cuentas para abrir un conteo por cuenta (D-12), porque bodega
  no tiene `cuentas.ver` (ME-03).
- `GET /inventario/conteos` y `GET /inventario/conteos/{conteo_id}`: listado paginado y detalle (cabecera,
  bultos leídos y últimas 20 lecturas).
- `POST /inventario/conteos` (`Idempotency-Key`): abre un conteo total o filtrado por cuenta o por zona.
- `POST /inventario/conteos/{conteo_id}/lecturas` (`Idempotency-Key`): una lectura, sin eventos (D-08).
- `POST /inventario/conteos/{conteo_id}/anulacion` (`inventario.cerrar`: superadministrador y coordinador,
  `Idempotency-Key`): anula un conteo ABIERTO con motivo (T-2.5-36).
- `POST /inventario/conteos/{conteo_id}/cierre` (`inventario.cerrar`, `Idempotency-Key`): cierra el conteo
  con el reporte congelado y su huella (D-08, D-09, D-13; T-2.5-45).
- `GET /inventario/conteos/{conteo_id}/pdf`: URL firmada de 300 s del PDF del conteo cerrado (T-2.5-44).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, fijar_contexto
from app.core.idempotency import ClaveIdempotencia
from app.core.paginacion import Limite, Posicion
from app.modules.cuentas.esquemas import CuentaOpcionOut
from app.modules.cuentas.servicio import opciones_cuentas
from app.modules.inventario import conteos, lecturas
from app.modules.inventario.esquemas import (
    AbrirConteoIn,
    AnularConteoIn,
    BodegaOut,
    ConteoDetalleOut,
    ConteoResumenOut,
    EstadoConteo,
    LecturaConteoIn,
    LecturaConteoOut,
    PaginaConteos,
    UrlPdfConteoOut,
)

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_contar = requiere_permiso("inventario.contar")
_puede_cerrar = requiere_permiso("inventario.cerrar")

router = APIRouter(prefix="/inventario", tags=["inventario"], dependencies=[Depends(_puede_contar)])

ContadorDep = Annotated[Principal, Depends(_puede_contar)]
CerradorDep = Annotated[Principal, Depends(_puede_cerrar)]


@router.get("/bodegas", response_model=list[BodegaOut], operation_id="inventario_listar_bodegas")
def listar_bodegas(p: ContadorDep, s: SesionDep) -> list[BodegaOut]:
    """Bodegas activas, la principal primero."""
    fijar_contexto(s, p)
    return conteos.listar_bodegas(s)


@router.get("/cuentas", response_model=list[CuentaOpcionOut], operation_id="inventario_listar_cuentas")
def listar_cuentas(p: ContadorDep, s: SesionDep) -> list[CuentaOpcionOut]:
    """Cuentas (id y nombre) para el filtro «una cuenta» al abrir un conteo."""
    fijar_contexto(s, p)
    return opciones_cuentas(s)


@router.get("/conteos", response_model=PaginaConteos, operation_id="inventario_listar_conteos")
def listar_conteos(
    p: ContadorDep,
    s: SesionDep,
    estado: EstadoConteo | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaConteos:
    """Conteos, el más reciente primero; `estado` filtra solo si viene."""
    fijar_contexto(s, p)
    return conteos.listar_conteos(s, estado=estado, posicion=posicion, limite=limite)


@router.post("/conteos", response_model=ConteoResumenOut, operation_id="inventario_abrir_conteo")
def abrir_conteo(
    datos: AbrirConteoIn, p: ContadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> ConteoResumenOut:
    """Abre un conteo de una bodega activa (uno solo ABIERTO por bodega y filtros: 409 CONTEO_YA_ABIERTO)."""
    return conteos.abrir_conteo(s, p, datos=datos, clave=clave)


@router.get("/conteos/{conteo_id}", response_model=ConteoDetalleOut, operation_id="inventario_detalle_conteo")
def detalle_conteo(conteo_id: uuid.UUID, p: ContadorDep, s: SesionDep) -> ConteoDetalleOut:
    """Cabecera, bultos leídos y las últimas 20 lecturas (404 CONTEO_NO_ENCONTRADO)."""
    fijar_contexto(s, p)
    return conteos.detalle_conteo(s, conteo_id)


@router.post("/conteos/{conteo_id}/lecturas", response_model=LecturaConteoOut, operation_id="inventario_leer")
def leer(
    conteo_id: uuid.UUID, datos: LecturaConteoIn, p: ContadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> LecturaConteoOut:
    """Registra una lectura en un conteo ABIERTO (409 CONTEO_CERRADO si no); nunca registra eventos."""
    return lecturas.leer_en_conteo(
        s, p, conteo_id=conteo_id, codigo=datos.codigo, hora_dispositivo=datos.hora_dispositivo, clave=clave
    )


@router.post(
    "/conteos/{conteo_id}/anulacion", response_model=ConteoResumenOut, operation_id="inventario_anular_conteo"
)
def anular_conteo(
    conteo_id: uuid.UUID, datos: AnularConteoIn, p: CerradorDep, s: SesionDep, clave: ClaveIdempotencia
) -> ConteoResumenOut:
    """Anula un conteo ABIERTO con motivo (solo coordinador y superadministrador)."""
    return conteos.anular_conteo(s, p, conteo_id=conteo_id, motivo=datos.motivo, clave=clave)


@router.post(
    "/conteos/{conteo_id}/cierre", response_model=ConteoDetalleOut, operation_id="inventario_cerrar_conteo"
)
def cerrar_conteo(
    conteo_id: uuid.UUID, p: CerradorDep, s: SesionDep, clave: ClaveIdempotencia
) -> ConteoDetalleOut:
    """Cierra un conteo ABIERTO con el reporte congelado y su huella (solo coordinador y superadministrador;
    409 CONTEO_CERRADO si ya está cerrado o anulado). Nunca registra eventos."""
    return conteos.cerrar_conteo(s, p, conteo_id=conteo_id, clave=clave)


@router.get("/conteos/{conteo_id}/pdf", response_model=UrlPdfConteoOut, operation_id="inventario_pdf_conteo")
def pdf_conteo(conteo_id: uuid.UUID, p: ContadorDep, s: SesionDep) -> UrlPdfConteoOut:
    """URL firmada (300 s) del PDF del conteo CERRADO; se genera la primera vez (409 CONTEO_NO_CERRADO si
    está abierto o anulado)."""
    fijar_contexto(s, p)
    return conteos.url_pdf_conteo(s, conteo_id)
