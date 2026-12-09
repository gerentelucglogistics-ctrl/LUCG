"""API de relaciones de llegada (D-01, D-03, D-04; R30; ADR-014).

- `POST /relaciones`: valida el archivo (.xlsx o .csv, hasta 10 MB), guarda el original y registra la relación
  IMPORTANDO (el servicio hace commit) y DESPUÉS encola el job; responde 202 sin esperar el procesamiento.
- `GET /relaciones`: lista paginada (filtros `cuenta_id` y `estado`).
- `GET /relaciones/plantilla`: plantilla .xlsx descargable.
- `GET /relaciones/cuentas`: cuentas ACTIVAS sin conector IMILE para el selector (D-03).
- `GET /relaciones/{relacion_id}`: detalle con avance y una página del reporte por fila.
- Recepción por escaneo (R31): `POST /{relacion_id}/lecturas`, `/sobrantes` y `/fotos`,
  `GET /{relacion_id}/fotos/{sha256}/url`, `POST /{relacion_id}/anulaciones` y `GET /{relacion_id}/recepcion`.

Solo internos: `relaciones.ver` (coordinador, bodega, superadministrador) para leer y `relaciones.importar`
(coordinador, superadministrador) para subir y elegir la cuenta. Lecturas, sobrantes y fotos exigen además
`envios.recibir`; deshacer una lectura, `envios.corregir` (coordinador, superadministrador).
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Path, Query, Response, UploadFile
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
from app.modules.recepcion import lecturas, relaciones
from app.modules.recepcion.esquemas import (
    AnulacionIn,
    AnulacionOut,
    CuentaRelacionOut,
    DetalleRelacionOut,
    EstadoRecepcionOut,
    EstadoRelacion,
    FotoOut,
    LecturaIn,
    LecturaOut,
    PaginaRelacionesOut,
    RelacionOut,
    ResultadoFilaRelacion,
    SobranteCreadoOut,
    SobranteIn,
    UrlFotoOut,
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

_puede_recibir = requiere_permiso("envios.recibir")
_puede_corregir = requiere_permiso("envios.corregir")

ImportadorDep = Annotated[Principal, Depends(_puede_importar)]
RecibidorDep = Annotated[Principal, Depends(_puede_recibir)]
CorrectorDep = Annotated[Principal, Depends(_puede_corregir)]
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


# --- recepción por escaneo (D-05, D-07..D-10; R31) -------------------------------------------------


@router.post("/{relacion_id}/lecturas", response_model=LecturaOut)
def lectura(
    relacion_id: uuid.UUID, datos: LecturaIn, p: RecibidorDep, s: SesionDep, clave: ClaveIdempotencia
) -> LecturaOut:
    """Una lectura: recibe un bulto al instante (o explica por qué no) con el avance de la relación.

    La `Idempotency-Key` la genera la consola por lectura; reenviarla devuelve la respuesta guardada
    (completa: no lleva datos personales) sin otro evento.
    """
    return lecturas.recibir(
        s,
        principal=p,
        relacion_id=relacion_id,
        codigo=datos.codigo,
        danado=datos.danado,
        hora_dispositivo=datos.hora_dispositivo,
        clave=clave,
    )


@router.post("/{relacion_id}/sobrantes", response_model=SobranteCreadoOut, status_code=201)
def sobrante(
    relacion_id: uuid.UUID, datos: SobranteIn, p: RecibidorDep, s: SesionDep, clave: ClaveIdempotencia
) -> SobranteCreadoOut:
    """Sobrante confirmado por el operador (D-08): novedad de la relación, sin envío ni evento."""
    return lecturas.registrar_sobrante(
        s,
        principal=p,
        relacion_id=relacion_id,
        codigo=datos.codigo,
        observacion=datos.observacion,
        foto_id=datos.foto_id,
        ahora=hora_actual(),
        clave=clave,
    )


@router.post(
    "/{relacion_id}/fotos",
    response_model=FotoOut,
    status_code=201,
    dependencies=[Depends(_puede_recibir)],
    # Sin él, el esquema del multipart se publicaría como «Body_..._relaciones__relacion_id__fotos_post».
    operation_id="subir_foto_recepcion",
)
def foto(relacion_id: uuid.UUID, archivo: UploadFile, s: SesionDep) -> FotoOut:
    """Sube la foto JPEG (≤ 512 KB) de un daño o de un sobrante y devuelve su id (sha256).

    No exige `Idempotency-Key`: la ruta en Storage sale del contenido y la subida usa `x-upsert`, así que
    reenviar los mismos bytes escribe el mismo objeto y devuelve el mismo id.
    """
    datos = archivo.file.read(lecturas.MAX_BYTES_FOTO + 1)
    return FotoOut(foto_id=lecturas.subir_foto(s, relacion_id=relacion_id, datos=datos))


@router.get("/{relacion_id}/fotos/{sha256}/url", response_model=UrlFotoOut)
def url_foto(
    relacion_id: uuid.UUID, sha256: Annotated[str, Path(pattern="^[0-9a-f]{64}$")], s: SesionDep
) -> UrlFotoOut:
    """URL firmada (300 s) de una foto que una novedad o un evento de la relación referencia; si no, 404."""
    url = lecturas.url_foto(s, relacion_id=relacion_id, sha256=sha256)
    return UrlFotoOut(url=url, expira_en_segundos=lecturas.SEGUNDOS_URL_FOTO)


@router.post("/{relacion_id}/anulaciones", response_model=AnulacionOut, status_code=201)
def anulacion(
    relacion_id: uuid.UUID, datos: AnulacionIn, p: CorrectorDep, s: SesionDep, clave: ClaveIdempotencia
) -> AnulacionOut:
    """Deshace una lectura errónea con una CORRECCION del bulto (solo coordinador o superadministrador)."""
    evento_id = lecturas.anular_lectura(
        s, principal=p, relacion_id=relacion_id, bulto_id=datos.bulto_id, motivo=datos.motivo, clave=clave
    )
    return AnulacionOut(
        evento_id=evento_id, bulto_id=datos.bulto_id, avance=relaciones.avance(s, relacion_id)
    )


@router.get("/{relacion_id}/recepcion", response_model=EstadoRecepcionOut)
def recepcion(relacion_id: uuid.UUID, s: SesionDep) -> EstadoRecepcionOut:
    """Estado de la sesión de recepción: avance, últimas 20 lecturas y sobrantes."""
    return lecturas.estado_recepcion(s, relacion_id)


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
