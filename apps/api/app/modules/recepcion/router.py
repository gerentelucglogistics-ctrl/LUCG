"""API de relaciones de llegada (D-01, D-03, D-04; R30; ADR-014).

- `POST /relaciones`: valida el archivo (.xlsx o .csv, hasta 10 MB), guarda el original y registra la relación
  IMPORTANDO (el servicio hace commit) y DESPUÉS encola el job; responde 202 sin esperar el procesamiento.
- `GET /relaciones`: lista paginada (filtros `cuenta_id` y `estado`).
- `GET /relaciones/plantilla`: plantilla .xlsx descargable.
- `GET /relaciones/cuentas`: cuentas ACTIVAS sin conector IMILE para el selector (D-03).
- `GET /relaciones/{relacion_id}`: detalle con avance y una página del reporte por fila.
- Recepción por escaneo (R31): `POST /{relacion_id}/lecturas`, `/sobrantes` y `/fotos`,
  `GET /{relacion_id}/fotos/{sha256}/url`, `POST /{relacion_id}/anulaciones` y `GET /{relacion_id}/recepcion`.

- Cierre (D-11): `POST /{relacion_id}/cierres` emite el acta (`envios.recibir`) y `POST /{relacion_id}/cierre`
  da por cerrada la relación (`relaciones.cerrar`).
- Captura rápida (2.4, D-01): `POST /capturas` («Nuevo envío», `envios.capturar`) y
  `POST` del envío de un sobrante de la relación (sobrante con envío, `envios.recibir`).
- Actas (`router_actas`, D-11..D-13): `GET /actas`, `GET /actas/{id}`, `GET /actas/{id}/pdf` con `actas.ver`;
  `POST /actas/{id}/objecion`, `/resolucion` y `/reenvio` con `actas.gestionar`.

Solo internos: `relaciones.ver` (coordinador, bodega, superadministrador) para leer y `relaciones.importar`
(coordinador, superadministrador) para subir y elegir la cuenta. Lecturas, sobrantes y fotos exigen además
`envios.recibir`; deshacer una lectura, `envios.corregir` (coordinador, superadministrador). Bodega cierra la
recepción pero no la relación ni gestiona actas.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Path, Response, UploadFile
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, SessionLocal, fijar_contexto
from app.core.idempotency import ClaveIdempotencia, idempotente_sin_datos
from app.core.paginacion import DesdeFila, Limite, Posicion
from app.core.permisos import permisos_de
from app.jobs.worker import encolar_acta, encolar_notificacion_async, encolar_relacion
from app.modules.conectores.imile.columnas import MIME_XLSX
from app.modules.conectores.imile.errores import ArchivoDemasiadoGrande, ArchivoInvalido

# Mismo tope que IMILE (10 MB + margen multipart): 413 antes de parsear el multipart (T-2.3-32).
from app.modules.conectores.imile.router import RutaConTope
from app.modules.envios.plazos import BOGOTA
from app.modules.recepcion import actas, captura, lecturas, notificaciones, relaciones
from app.modules.recepcion.esquemas import (
    ActaDetalleOut,
    ActaOut,
    AnulacionIn,
    AnulacionOut,
    CapturaIn,
    CapturaOut,
    CierreRelacionIn,
    CuentaRelacionOut,
    DetalleRelacionOut,
    EnvioDeSobranteIn,
    EstadoActa,
    EstadoRecepcionOut,
    EstadoRelacion,
    FotoOut,
    LecturaIn,
    LecturaOut,
    ObjecionIn,
    PaginaActasOut,
    PaginaRelacionesOut,
    ReenvioOut,
    RelacionOut,
    ResolucionIn,
    ResultadoFilaRelacion,
    SobranteCreadoOut,
    SobranteIn,
    UrlFotoOut,
    UrlPdfActaOut,
)
from app.modules.recepcion.plantilla import Formato, plantilla_xlsx
from app.modules.tarifas.consulta import precio_de_envio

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
CerradorDep = Annotated[Principal, Depends(requiere_permiso("relaciones.cerrar"))]
GestorActasDep = Annotated[Principal, Depends(requiere_permiso("actas.gestionar"))]
_FORMATOS: dict[str, Formato] = {".xlsx": "XLSX", ".csv": "CSV"}
# Ámbitos de `Idempotency-Key`: el cuerpo guardado lleva el id de la ruta (otra relación o acta con la misma
# clave → 422 IDEMPOTENCY_KEY_REUTILIZADA) y la respuesta guardada es solo el id del recurso.
_AMBITO_CIERRES = "recepcion.cierres"
_AMBITO_CIERRES_RELACION = "recepcion.cierres_relacion"
_AMBITO_OBJECIONES = "actas.objeciones"
_AMBITO_RESOLUCIONES = "actas.resoluciones"
_AMBITO_REENVIOS = "actas.reenvios"


def hora_actual() -> datetime:
    """Único punto que lee el reloj; el servicio recibe la hora inyectada (las pruebas la fijan)."""
    return datetime.now(UTC)


def sesion_importacion() -> Iterator[Session]:
    """Sesión SIN transacción abierta para las rutas que encolan: el servicio (o la ruta) fija el contexto y
    confirma ANTES de encolar (subida de relación, cierre de recepción, reenvío del acta).

    No se usa `SesionDep`: confirmaría al salir de la ruta, después del encolado, y el job podría buscar algo
    que aún no se ve (Pitfall 5).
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


@router.post("/{relacion_id}/sobrantes/{novedad_id}/envio", response_model=CapturaOut, status_code=201)
def envio_de_sobrante(
    relacion_id: uuid.UUID,
    novedad_id: uuid.UUID,
    datos: EnvioDeSobranteIn,
    p: RecibidorDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> CapturaOut:
    """Sobrante con envío (D-02): el envío se crea en la relación y se recibe; en el acta sigue siendo
    sobrante. La cuenta es la de la relación; reenviar la misma `Idempotency-Key` devuelve el mismo envío.
    Nunca trae precio, para ningún rol (D-16 de 5.1)."""
    return captura.capturar_sobrante(
        s,
        principal=p,
        relacion_id=relacion_id,
        novedad_id=novedad_id,
        datos=datos,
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


# --- cierre de la recepción (acta) y de la relación (D-11) ------------------------------------------


def _cerrar_recepcion(s: Session, p: Principal, relacion_id: uuid.UUID, clave: str) -> ActaOut:
    fijar_contexto(s, p)
    acta, _ = idempotente_sin_datos(
        s,
        ambito=_AMBITO_CIERRES,
        clave=clave,
        cuerpo={"relacion_id": str(relacion_id)},
        ejecutar=lambda: actas.cerrar(s, principal=p, relacion_id=relacion_id, ahora=hora_actual()),
        releer=lambda acta_id: actas.leer_acta(s, acta_id),
    )
    s.commit()
    return acta


@router.post("/{relacion_id}/cierres", response_model=ActaOut, status_code=201)
async def cierre_recepcion(
    relacion_id: uuid.UUID,
    p: RecibidorDep,
    clave: ClaveIdempotencia,
    s: Annotated[Session, Depends(sesion_importacion)],
) -> ActaOut:
    """Emite el acta de lo recibido (la primera siempre; las complementarias con algo nuevo), confirma y
    DESPUÉS encola su job (RECEPCION_CERRADA por envío, PDF y correo).

    La misma `Idempotency-Key` devuelve la misma acta y vuelve a encolar su job (idempotente): repara un
    encolado perdido entre el commit y la cola.
    """
    acta = await run_in_threadpool(_cerrar_recepcion, s, p, relacion_id, clave)
    await encolar_acta(acta.id)
    return acta


@router.post("/{relacion_id}/cierre", response_model=RelacionOut)
def cierre_relacion(
    relacion_id: uuid.UUID, datos: CierreRelacionIn, p: CerradorDep, s: SesionDep, clave: ClaveIdempotencia
) -> RelacionOut:
    """El coordinador da por cerrada la relación con motivo; los faltantes siguen por recibir.

    409 ACTA_PENDIENTE si algo recibido, dañado o sobrante no está aún en un acta.
    """
    relacion, _ = idempotente_sin_datos(
        s,
        ambito=_AMBITO_CIERRES_RELACION,
        clave=clave,
        cuerpo={"relacion_id": str(relacion_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: actas.cerrar_relacion(
            s,
            relacion_id=relacion_id,
            actor_id=uuid.UUID(p.user_id),
            motivo=datos.motivo,
            ahora=hora_actual(),
        ),
        releer=lambda i: relaciones.leer_relacion(s, i),
    )
    return relacion


@router.get("/{relacion_id}", response_model=DetalleRelacionOut)
def detalle(
    relacion_id: uuid.UUID,
    s: SesionDep,
    resultado: ResultadoFilaRelacion | None = None,
    desde_fila: DesdeFila = 2,
    limite: Limite = 100,
) -> DetalleRelacionOut:
    """Relación, avance y filas con `fila >= desde_fila` (a lo sumo `limite`); 404 si no es visible."""
    return relaciones.detalle(s, relacion_id, resultado=resultado, desde_fila=desde_fila, limite=limite)


# --- captura rápida: «Nuevo envío» (D-01, D-03 de 2.4; ADR-027) ------------------------------------

_puede_capturar = requiere_permiso("envios.capturar")
router_capturas = APIRouter(prefix="/capturas", tags=["recepcion"], dependencies=[Depends(_puede_capturar)])
CapturadorDep = Annotated[Principal, Depends(_puede_capturar)]


@router_capturas.post("", response_model=CapturaOut, status_code=201)
def capturar(datos: CapturaIn, p: CapturadorDep, s: SesionDep, clave: ClaveIdempotencia) -> CapturaOut:
    """«Nuevo envío»: el envío entra en la relación de captura de la cuenta y, con `caja_aqui`, se recibe.

    Reenviar la misma `Idempotency-Key` devuelve el mismo envío (sin otro); la respuesta lleva las etiquetas
    de los bultos y nunca datos del destinatario. El precio va solo a quien tiene `tarifas.ver` (D-16 de 5.1),
    también al reenviar.
    """
    salida = captura.capturar(s, principal=p, datos=datos, ahora=hora_actual(), clave=clave)
    permisos = permisos_de(p.roles)
    if "tarifas.ver" in permisos:
        salida.precio = precio_de_envio(
            s,
            salida.id,
            hoy=hora_actual().astimezone(BOGOTA).date(),
            asigna_tarifa="precios.resolver" in permisos,
        )
    return salida


# --- actas de recepción (D-11, D-12, D-13) ----------------------------------------------------------

router_actas = APIRouter(
    prefix="/actas", tags=["recepcion"], dependencies=[Depends(requiere_permiso("actas.ver"))]
)


@router_actas.get("", response_model=PaginaActasOut)
def lista_actas(
    s: SesionDep,
    cuenta_id: uuid.UUID | None = None,
    relacion_id: uuid.UUID | None = None,
    estado: EstadoActa | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaActasOut:
    """Actas, la más reciente primero; filtros por cuenta, relación y estado."""
    return actas.listar_actas(
        s, cuenta_id=cuenta_id, relacion_id=relacion_id, estado=estado, posicion=posicion, limite=limite
    )


@router_actas.get("/{acta_id}", response_model=ActaDetalleOut)
def detalle_acta(acta_id: uuid.UUID, s: SesionDep) -> ActaDetalleOut:
    """Acta con sus renglones congelados; la huella se verifica al leer (500 INTEGRIDAD_ACTA si no cuadra)."""
    return actas.leer_acta(s, acta_id)


@router_actas.get("/{acta_id}/pdf", response_model=UrlPdfActaOut)
def pdf_acta(acta_id: uuid.UUID, s: SesionDep) -> UrlPdfActaOut:
    """URL firmada (300 s) del PDF; 409 PDF_ACTA_NO_LISTO mientras el job no lo genere."""
    return UrlPdfActaOut(url=actas.url_pdf(s, acta_id), expira_en_segundos=actas.SEGUNDOS_URL_PDF)


@router_actas.post("/{acta_id}/objecion", response_model=ActaOut)
def objecion(
    acta_id: uuid.UUID, datos: ObjecionIn, p: GestorActasDep, s: SesionDep, clave: ClaveIdempotencia
) -> ActaOut:
    """El coordinador registra la objeción que la cuenta envió respondiendo el correo (D-12)."""
    acta, _ = idempotente_sin_datos(
        s,
        ambito=_AMBITO_OBJECIONES,
        clave=clave,
        cuerpo={"acta_id": str(acta_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: actas.objetar(
            s,
            acta_id=acta_id,
            actor_id=uuid.UUID(p.user_id),
            recibida_en=datos.recibida_en,
            motivo=datos.motivo,
            ahora=hora_actual(),
        ),
        releer=lambda i: actas.leer_acta(s, i),
    )
    return acta


@router_actas.post("/{acta_id}/resolucion", response_model=ActaOut)
def resolucion(
    acta_id: uuid.UUID, datos: ResolucionIn, p: GestorActasDep, s: SesionDep, clave: ClaveIdempotencia
) -> ActaOut:
    """Resuelve la objeción del acta (OBJETADA → RESUELTA)."""
    acta, _ = idempotente_sin_datos(
        s,
        ambito=_AMBITO_RESOLUCIONES,
        clave=clave,
        cuerpo={"acta_id": str(acta_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: actas.resolver(
            s,
            acta_id=acta_id,
            actor_id=uuid.UUID(p.user_id),
            resolucion=datos.resolucion,
            ahora=hora_actual(),
        ),
        releer=lambda i: actas.leer_acta(s, i),
    )
    return acta


def _reenviar(s: Session, p: Principal, acta_id: uuid.UUID, clave: str) -> tuple[ReenvioOut, bool]:
    fijar_contexto(s, p)
    hecho = idempotente_sin_datos(
        s,
        ambito=_AMBITO_REENVIOS,
        clave=clave,
        cuerpo={"acta_id": str(acta_id)},
        ejecutar=lambda: ReenvioOut(
            id=notificaciones.reenviar(s, acta_id, actor_id=uuid.UUID(p.user_id), ahora=hora_actual()),
            acta_id=acta_id,
        ),
        releer=lambda i: ReenvioOut(id=i, acta_id=acta_id),
    )
    s.commit()
    return hecho


@router_actas.post("/{acta_id}/reenvio", response_model=ReenvioOut, status_code=201)
async def reenvio(
    acta_id: uuid.UUID,
    p: GestorActasDep,
    clave: ClaveIdempotencia,
    s: Annotated[Session, Depends(sesion_importacion)],
) -> ReenvioOut:
    """Notificación nueva de un acta cuyos correos fallaron todos; confirma y DESPUÉS encola su envío.

    Reenviar la misma `Idempotency-Key` devuelve la misma notificación sin encolar otra vez (el periódico
    `reintentar_notificaciones` repara un encolado perdido).
    """
    notificacion, nueva = await run_in_threadpool(_reenviar, s, p, acta_id, clave)
    if nueva:
        await encolar_notificacion_async(notificacion.id)
    return notificacion
