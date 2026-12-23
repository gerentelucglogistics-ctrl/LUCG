"""API del importador IMILE (D-01, D-03; R20, R21, R22; ADR-014).

- `POST /importaciones/imile`: valida, guarda el original y registra la importación PENDIENTE (el servicio
  hace commit) y DESPUÉS encola el job; responde 202 sin esperar el procesamiento.
- `GET /importaciones?cuenta_id=`: historial paginado de la cuenta (D-01.2 de 1.5).
- `GET /importaciones/{importacion_id}`: estado, conteos y una página de filas del reporte.

Solo coordinador (o superadministrador) interno: el mismo criterio que CORRECCION en 1.1.
"""

import uuid
from collections.abc import Callable, Coroutine, Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, Query, Request, Response, UploadFile
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.types import Message

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, SessionLocal
from app.core.idempotency import ClaveIdempotencia
from app.core.paginacion import Limite, Posicion
from app.jobs.worker import encolar_importacion
from app.modules.conectores.imile.columnas import MAX_BYTES, TipoArchivo
from app.modules.conectores.imile.errores import ArchivoDemasiadoGrande, ArchivoInvalido
from app.modules.conectores.imile.esquemas import (
    EstadoImportacion,
    ImportacionOut,
    PaginaImportacionesOut,
    ReporteImportacionOut,
    ResultadoFila,
)
from app.modules.conectores.imile.servicio import crear_importacion, listar_importaciones, obtener_importacion
from app.modules.cuentas.dependencias import CuentaImileDep

# Holgura para las cabeceras multipart y el campo cuenta_id por encima del tamaño máximo del archivo.
MARGEN_MULTIPART = 64 * 1024
_TOPE_CUERPO = MAX_BYTES + MARGEN_MULTIPART


def _envolver_receive(request: Request) -> None:
    """Cuenta los bytes del cuerpo a medida que llegan y corta al pasar el tope (sin Content-Length)."""
    recibir = request._receive
    total = 0

    async def contar() -> Message:
        nonlocal total
        mensaje = await recibir()
        if mensaje["type"] == "http.request":
            total += len(mensaje.get("body", b""))
            if total > _TOPE_CUERPO:
                raise ArchivoDemasiadoGrande(MAX_BYTES)
        return mensaje

    request._receive = contar


class RutaConTope(APIRoute):
    """Rechaza con 413 los POST demasiado grandes ANTES de que FastAPI parsee el multipart (T-01.2-33).

    FastAPI lee el cuerpo (y Starlette lo vuelca a disco) antes de resolver dependencias, así que una
    dependencia no basta: el tope va en el handler de la ruta.
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def con_tope(request: Request) -> Response:
            if request.method == "POST":
                largo = request.headers.get("content-length")
                if largo is None:
                    _envolver_receive(request)
                elif not largo.isdigit() or int(largo) > _TOPE_CUERPO:  # malformada: también se rechaza
                    raise ArchivoDemasiadoGrande(MAX_BYTES)
            try:
                return await original(request)
            except HTTPException as e:
                # FastAPI convierte cualquier error al leer el cuerpo en 400; se recupera el 413 del contador.
                if isinstance(e.__cause__, ArchivoDemasiadoGrande):
                    raise e.__cause__ from None
                raise

        return con_tope


# Una sola instancia: FastAPI la resuelve una vez por petición aunque la usen el router y las rutas.
_puede_ver = requiere_permiso("importacion.ver")
_puede_ejecutar = requiere_permiso("importacion.ejecutar")

router = APIRouter(
    prefix="/importaciones",
    tags=["importaciones"],
    dependencies=[Depends(_puede_ver)],
    route_class=RutaConTope,
)

PrincipalDep = Annotated[Principal, Depends(_puede_ejecutar)]


def sesion_importacion() -> Iterator[Session]:
    """Sesión SIN transacción abierta: `crear_importacion` fija el contexto y hace su propio commit.

    No se usa `SesionDep` en el POST: confirmaría al salir de la ruta, después del encolado, y el job podría
    buscar una importación que aún no se ve (Pitfall 5).
    """
    with SessionLocal() as s:
        yield s


@router.post("/imile", status_code=202, response_model=ImportacionOut)
async def importar_imile(
    archivo: UploadFile,
    cuenta_id: Annotated[uuid.UUID, Form()],
    p: PrincipalDep,
    clave: ClaveIdempotencia,
    s: Annotated[Session, Depends(sesion_importacion)],
) -> ImportacionOut:
    """Registra la importación (llegada o entregas, se detecta por la cabecera) y encola su procesamiento."""
    if not (archivo.filename or "").lower().endswith(".xlsx"):
        raise ArchivoInvalido("El archivo debe ser un .xlsx")
    datos = await archivo.read(MAX_BYTES + 1)
    if len(datos) > MAX_BYTES:
        raise ArchivoDemasiadoGrande(MAX_BYTES)
    creada = await run_in_threadpool(
        crear_importacion,
        s,
        cuenta_id=cuenta_id,
        datos=datos,
        nombre_archivo=archivo.filename,
        origen="API",
        principal=p,
        clave=clave,
    )
    # El servicio ya hizo commit: el worker encuentra la importación.
    if creada.encolar:
        await encolar_importacion(creada.importacion.id)
    return creada.importacion


@router.get("", response_model=PaginaImportacionesOut)
def lista(
    cuenta_id: CuentaImileDep,
    s: SesionDep,
    tipo: TipoArchivo | None = None,
    estado: EstadoImportacion | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaImportacionesOut:
    """Importaciones de la cuenta, la más reciente primero; filtros por tipo y estado (D-01.2 de 1.5)."""
    return listar_importaciones(
        s, cuenta_id, tipo=tipo.value if tipo else None, estado=estado, posicion=posicion, limite=limite
    )


@router.get("/{importacion_id}", response_model=ReporteImportacionOut)
def reporte(
    importacion_id: uuid.UUID,
    s: SesionDep,
    resultado: ResultadoFila | None = None,
    desde_fila: Annotated[int, Query(ge=2)] = 2,
    limite: Limite = 100,
) -> ReporteImportacionOut:
    """Estado, conteos y filas con `fila >= desde_fila` (a lo sumo `limite`); 404 si no es visible."""
    return obtener_importacion(s, importacion_id, resultado=resultado, desde_fila=desde_fila, limite=limite)
