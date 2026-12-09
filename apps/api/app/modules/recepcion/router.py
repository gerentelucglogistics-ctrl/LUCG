"""API de relaciones de llegada (D-01, D-03, D-04; R30; ADR-014).

- `POST /relaciones`: valida el archivo (.xlsx o .csv, hasta 10 MB), guarda el original y registra la relación
  IMPORTANDO (el servicio hace commit) y DESPUÉS encola el job; responde 202 sin esperar el procesamiento.
- `GET /relaciones`: lista paginada (filtros `cuenta_id` y `estado`).
- `GET /relaciones/plantilla`: plantilla .xlsx descargable.
- `GET /relaciones/cuentas`: cuentas ACTIVAS sin conector IMILE para el selector (D-03).
- `GET /relaciones/{relacion_id}`: detalle con avance y una página del reporte por fila.

Solo internos: `relaciones.ver` (coordinador, bodega, superadministrador) para leer y `relaciones.importar`
(coordinador, superadministrador) para subir y elegir la cuenta.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Query, Response, UploadFile
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, SessionLocal
from app.core.idempotency import ClaveIdempotencia
from app.core.paginacion import Limite, Posicion
from app.jobs.worker import encolar_relacion
from app.modules.conectores.imile.columnas import MIME_XLSX
from app.modules.conectores.imile.errores import ArchivoDemasiadoGrande, ArchivoInvalido

# Mismo tope que IMILE (10 MB + margen multipart): 413 antes de parsear el multipart (T-2.3-32).
from app.modules.conectores.imile.router import RutaConTope
from app.modules.recepcion import relaciones
from app.modules.recepcion.esquemas import (
    CuentaRelacionOut,
    DetalleRelacionOut,
    EstadoRelacion,
    PaginaRelacionesOut,
    RelacionOut,
    ResultadoFilaRelacion,
)
from app.modules.recepcion.plantilla import Formato, plantilla_xlsx

# Una sola instancia: FastAPI la resuelve una vez por petición aunque la usen el router y las rutas.
_puede_ver = requiere_permiso("relaciones.ver")
_puede_importar = requiere_permiso("relaciones.importar")

router = APIRouter(
    prefix="/relaciones",
    tags=["recepcion"],
    dependencies=[Depends(_puede_ver)],
    route_class=RutaConTope,
)

ImportadorDep = Annotated[Principal, Depends(_puede_importar)]
_FORMATOS: dict[str, Formato] = {".xlsx": "XLSX", ".csv": "CSV"}


def hora_actual() -> datetime:
    """Único punto que lee el reloj; el servicio recibe la hora inyectada (las pruebas la fijan)."""
    return datetime.now(UTC)


def sesion_importacion() -> Iterator[Session]:
    """Sesión SIN transacción abierta: `crear_relacion` fija el contexto y hace su propio commit.

    No se usa `SesionDep` en el POST: confirmaría al salir de la ruta, después del encolado, y el job podría
    buscar una relación que aún no se ve (Pitfall 5).
    """
    with SessionLocal() as s:
        yield s


def _formato(nombre: str | None) -> Formato:
    nombre = (nombre or "").lower()
    for extension, formato in _FORMATOS.items():
        if nombre.endswith(extension):
            return formato
    raise ArchivoInvalido("El archivo debe ser un .xlsx o un .csv")


@router.post("", status_code=202, response_model=RelacionOut)
async def subir_relacion(
    archivo: UploadFile,
    cuenta_id: Annotated[uuid.UUID, Form()],
    fecha_anunciada: Annotated[date, Form()],
    p: ImportadorDep,
    clave: ClaveIdempotencia,
    s: Annotated[Session, Depends(sesion_importacion)],
) -> RelacionOut:
    """Registra la relación y encola su procesamiento por fila."""
    formato = _formato(archivo.filename)
    datos = await archivo.read(relaciones.MAX_BYTES_RELACION + 1)
    if len(datos) > relaciones.MAX_BYTES_RELACION:
        raise ArchivoDemasiadoGrande(relaciones.MAX_BYTES_RELACION)
    creada = await run_in_threadpool(
        relaciones.crear_relacion,
        s,
        principal=p,
        cuenta_id=cuenta_id,
        datos=datos,
        nombre_archivo=archivo.filename,
        formato=formato,
        fecha_anunciada=fecha_anunciada,
        clave=clave,
        ahora=hora_actual(),
    )
    # El servicio ya hizo commit: el worker encuentra la relación.
    if creada.encolar:
        await encolar_relacion(creada.relacion.id)
    return creada.relacion


@router.get("", response_model=PaginaRelacionesOut)
def lista(
    s: SesionDep,
    cuenta_id: uuid.UUID | None = None,
    estado: EstadoRelacion | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaRelacionesOut:
    """Relaciones, la más reciente primero; filtros por cuenta y estado."""
    return relaciones.listar(s, cuenta_id=cuenta_id, estado=estado, posicion=posicion, limite=limite)


@router.get("/plantilla", response_class=Response)
def plantilla() -> Response:
    """Plantilla LUCG de relación de llegada (.xlsx con una fila de ejemplo e instrucciones)."""
    return Response(
        content=plantilla_xlsx(),
        media_type=MIME_XLSX,
        headers={"Content-Disposition": 'attachment; filename="plantilla-relacion.xlsx"'},
    )


@router.get("/cuentas", response_model=list[CuentaRelacionOut], dependencies=[Depends(_puede_importar)])
def cuentas(s: SesionDep) -> list[CuentaRelacionOut]:
    """Cuentas ACTIVAS sin conector IMILE: las únicas que suben relaciones (D-03)."""
    return relaciones.cuentas_para_relacion(s)


@router.get("/{relacion_id}", response_model=DetalleRelacionOut)
def detalle(
    relacion_id: uuid.UUID,
    s: SesionDep,
    resultado: ResultadoFilaRelacion | None = None,
    desde_fila: Annotated[int, Query(ge=2)] = 2,
    limite: Limite = 100,
) -> DetalleRelacionOut:
    """Relación, avance y filas con `fila >= desde_fila` (a lo sumo `limite`); 404 si no es visible."""
    return relaciones.detalle(s, relacion_id, resultado=resultado, desde_fila=desde_fila, limite=limite)
