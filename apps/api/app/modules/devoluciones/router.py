"""API de devoluciones (fase 4.1, R50; ADR-035): la decisión del coordinador, por envío o por varios.

Todo el router exige `devoluciones.ver` (también bodega):
- `GET /devoluciones`: envíos por devolver, paginado, con filtros de cuenta y motivo.
- `GET /devoluciones/motivos`: el catálogo o, con `en_uso`, los motivos de lo que hay por devolver.
- `GET /devoluciones/cuentas`: cuentas con envíos por devolver (y, con `con_lotes`, las que tienen lotes).
- `GET /devoluciones/lotes`: lotes, con filtros de cuenta y estado.
- `GET /devoluciones/lotes/{lote_id}`: ficha con avance, razones de cierre y acciones.
- `GET /devoluciones/lotes/{lote_id}/faltantes` y `.../bultos`: lo que falta y lo que hay, paginado.
- `GET /devoluciones/lotes/{lote_id}/pdf`: URL firmada del PDF del acta (D-10).
- `GET /devoluciones/lotes/{lote_id}/exportacion`: el lote cerrado en .xlsx (D-17).

El recibo exige, además, `devoluciones.confirmar` (superadministrador y coordinador; D-11, T-4.1-38):
- `POST /devoluciones/lotes/{lote_id}/acta-firmada`: sube la foto o el PDF del acta firmada.
- `GET /devoluciones/lotes/{lote_id}/por-confirmar`: los bultos que puede traer un recibo.
- `POST /devoluciones/lotes/{lote_id}/recibos` (`Idempotency-Key`): un DEVUELTO por bulto recibido.
- `GET /devoluciones/recibos/{recibo_id}/acta-firmada`: URL firmada del archivo.
- `POST /devoluciones/lotes/{lote_id}/bultos/{bulto_id}/siniestro` (`Idempotency-Key`): lo que no
  llegó (D-12).

Las rutas de la decisión exigen, además, `devoluciones.decidir` (superadministrador y coordinador; T-4.1-09):
- `POST /devoluciones/consulta`: qué pasaría con cada código pegado; no escribe.
- `POST /devoluciones/marcas` (`Idempotency-Key`): varios envíos quedan por devolver.
- `GET /devoluciones/envios/{envio_id}/propuesta`: qué bultos entrarían, motivo derivado y catálogo.
- `POST /devoluciones/envios/{envio_id}` (`Idempotency-Key`): el envío queda por devolver.
- `POST /devoluciones/envios/{envio_id}/cancelacion` (`Idempotency-Key`): cancela con motivo mientras el lote
  no se cierre.

Toda escritura sobre un lote puede responder 409 LOTE_OCUPADO, sin haber escrito nada, si otra operación lo
tiene tomado: se repite con la misma clave (`candados.py`).

Las rutas del lote exigen, además, `devoluciones.armar` (también bodega; D-07) e `Idempotency-Key`:
- `POST /devoluciones/lotes`: abre el lote de una cuenta.
- `POST /devoluciones/lotes/{lote_id}/cierre`: registra los LOTE_DEVOLUCION y emite el acta (D-08, D-10);
  después del commit encola el PDF.
- `POST /devoluciones/lotes/{lote_id}/anulacion`: anula un lote abierto.
- `POST /devoluciones/lotes/{lote_id}/referencia`: cambia la referencia de devolución del aliado (D-17).
- `POST /devoluciones/lotes/{lote_id}/lecturas`: agrega el bulto leído o dice por qué no; sin eventos
  (D-08).
- `POST /devoluciones/lotes/{lote_id}/bultos/{bulto_id}/retiro`: saca un bulto del lote abierto.
- `POST /devoluciones/lotes/{lote_id}/salida`: registra la salida o lo deja listo para recoger (D-09); después
  del commit encola el correo a la cuenta (D-13).

Reenviar ese correo exige `devoluciones.confirmar` (superadministrador y coordinador) e `Idempotency-Key`:
- `POST /devoluciones/lotes/{lote_id}/notificacion`.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, SessionLocal, fijar_contexto
from app.core.idempotency import ClaveIdempotencia
from app.core.paginacion import Limite, Posicion
from app.core.permisos import permisos_de
from app.jobs.worker import encolar_lote_devolucion, encolar_notificacion_async
from app.modules.conectores.imile.router import RutaConTope
from app.modules.devoluciones import consulta, decisiones, exportacion, lecturas, lotes, recibos, salida
from app.modules.devoluciones.esquemas import (
    AbrirLoteIn,
    ActaFirmadaOut,
    AnularLoteIn,
    AvanceLoteOut,
    BultoLoteOut,
    CancelarDevolucionIn,
    ConsultaDevolucionIn,
    ConsultaDevolucionOut,
    CuentaPorDevolverOut,
    DevolucionOut,
    DevolverIn,
    EstadoLote,
    LecturaLoteDevolucionOut,
    LecturaLoteIn,
    LoteDetalleOut,
    LoteResumenOut,
    MarcarIn,
    MarcasOut,
    MotivoFiltroOut,
    PaginaBultosLote,
    PaginaFaltantesLote,
    PaginaLotes,
    PaginaPorDevolver,
    PropuestaDevolucionOut,
    ReciboIn,
    ReciboOut,
    ReenvioLoteOut,
    ReferenciaLoteIn,
    SalidaLoteIn,
    SiniestroIn,
    UrlActaFirmadaOut,
    UrlPdfLoteOut,
)
from app.modules.envios.exportacion import MIME_XLSX

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("devoluciones.ver")
_puede_decidir = requiere_permiso("devoluciones.decidir")
_puede_armar = requiere_permiso("devoluciones.armar")
_puede_confirmar = requiere_permiso("devoluciones.confirmar")

# `RutaConTope`: rechaza con 413 un POST demasiado grande antes de leer el multipart del acta firmada.
router = APIRouter(
    prefix="/devoluciones",
    tags=["devoluciones"],
    dependencies=[Depends(_puede_ver)],
    route_class=RutaConTope,
)

LectorDep = Annotated[Principal, Depends(_puede_ver)]
DecisorDep = Annotated[Principal, Depends(_puede_decidir)]
ArmadorDep = Annotated[Principal, Depends(_puede_armar)]
ConfirmadorDep = Annotated[Principal, Depends(_puede_confirmar)]
#: «ORIGEN:CODIGO», como lo entrega `GET /devoluciones/motivos` (T-4.1-18).
FiltroMotivo = Annotated[str | None, Query(pattern=r"^(INTENTO|CATALOGO):[A-Z0-9_]{1,60}$")]


def sesion_sin_transaccion() -> Iterator[Session]:
    """Sesión SIN transacción abierta: la ruta hace su propio commit antes de responder."""
    with SessionLocal() as s:
        yield s


SesionSinTransaccion = Annotated[Session, Depends(sesion_sin_transaccion)]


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


@router.get("/lotes", response_model=PaginaLotes, operation_id="devoluciones_lotes")
def listar_lotes(
    p: LectorDep,
    s: SesionDep,
    cuenta_id: uuid.UUID | None = None,
    estado: EstadoLote | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaLotes:
    """Lotes, el más reciente primero."""
    fijar_contexto(s, p)
    return consulta.listar_lotes(s, cuenta_id=cuenta_id, estado=estado, posicion=posicion, limite=limite)


@router.get("/lotes/{lote_id}", response_model=LoteDetalleOut, operation_id="devoluciones_lote")
def ver_lote(lote_id: uuid.UUID, p: LectorDep, s: SesionDep) -> LoteDetalleOut:
    """Ficha del lote, con su acta si ya se cerró (404 LOTE_NO_ENCONTRADO; 500 INTEGRIDAD_LOTE). Quién
    recibió, solo con `devoluciones.confirmar`."""
    fijar_contexto(s, p)
    return consulta.detalle(s, lote_id, ve_quien_recibio="devoluciones.confirmar" in permisos_de(p.roles))


@router.get(
    "/lotes/{lote_id}/faltantes",
    response_model=PaginaFaltantesLote,
    operation_id="devoluciones_faltantes_lote",
)
def faltantes_lote(
    lote_id: uuid.UUID, p: LectorDep, s: SesionDep, posicion: Posicion = 0, limite: Limite = 50
) -> PaginaFaltantesLote:
    """Envíos con bultos por escanear, los incompletos primero (404)."""
    fijar_contexto(s, p)
    return consulta.listar_faltantes(s, lote_id, posicion=posicion, limite=limite)


@router.get(
    "/lotes/{lote_id}/bultos", response_model=PaginaBultosLote, operation_id="devoluciones_bultos_lote"
)
def bultos_lote(
    lote_id: uuid.UUID, p: LectorDep, s: SesionDep, posicion: Posicion = 0, limite: Limite = 50
) -> PaginaBultosLote:
    """Bultos del lote con su situación de hoy (404)."""
    fijar_contexto(s, p)
    return consulta.listar_bultos(s, lote_id, posicion=posicion, limite=limite)


@router.get("/lotes/{lote_id}/pdf", response_model=UrlPdfLoteOut, operation_id="devoluciones_pdf_lote")
def pdf_lote(lote_id: uuid.UUID, p: LectorDep, s: SesionDep) -> UrlPdfLoteOut:
    """URL firmada (300 s) del PDF del acta (404; 409 LOTE_SIN_ACTA o PDF_EN_PROCESO)."""
    fijar_contexto(s, p)
    return UrlPdfLoteOut(url=consulta.url_pdf(s, lote_id), expira_en_segundos=consulta.SEGUNDOS_URL_PDF)


@router.get(
    "/lotes/{lote_id}/exportacion",
    response_class=Response,
    responses={200: {"content": {MIME_XLSX: {}}}},
    operation_id="devoluciones_exportar_lote",
)
def exportar_lote(lote_id: uuid.UUID, p: LectorDep, s: SesionDep) -> Response:
    """El lote cerrado en .xlsx (404; 409 LOTE_SIN_ACTA; 500 INTEGRIDAD_LOTE)."""
    fijar_contexto(s, p)
    acta = consulta.acta_congelada(s, lote_id)
    datos = exportacion.libro_lote(
        acta["contenido"], referencia_aliado=acta["referencia_aliado"], generado=datetime.now(UTC)
    )
    # El nombre solo lleva el número del lote: ni la cuenta ni la referencia.
    nombre = f"devolucion-{acta['contenido']['numero']}.xlsx"
    return Response(
        content=datos,
        media_type=MIME_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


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


@router.post("/lotes", response_model=LoteResumenOut, operation_id="devoluciones_abrir_lote")
def abrir_lote(datos: AbrirLoteIn, p: ArmadorDep, s: SesionDep, clave: ClaveIdempotencia) -> LoteResumenOut:
    """Abre el lote de una cuenta (404 CUENTA_NO_ENCONTRADA; 409 LOTE_YA_ABIERTO, con `extra.lote_id` y
    `extra.numero`, o CUENTA_SIN_DEVOLUCIONES)."""
    return lotes.abrir_lote(s, p, datos=datos, clave=clave)


@router.post(
    "/lotes/{lote_id}/cierre", response_model=LoteResumenOut, operation_id="devoluciones_cerrar_lote"
)
async def cerrar_lote(
    lote_id: uuid.UUID, p: ArmadorDep, s: SesionSinTransaccion, clave: ClaveIdempotencia
) -> LoteResumenOut:
    """Cierra el lote y emite el acta, o no escribe nada (404; 409 LOTE_NO_ABIERTO, LOTE_VACIO o LOTE_CAMBIO,
    con `extra.bultos`). Confirma y DESPUÉS encola el PDF; la misma clave vuelve a encolarlo, que repara un
    encolado perdido."""
    lote = await run_in_threadpool(_cerrar_y_confirmar, s, p, lote_id, clave)
    await encolar_lote_devolucion(lote.id)
    return lote


def _cerrar_y_confirmar(s: Session, p: Principal, lote_id: uuid.UUID, clave: str) -> LoteResumenOut:
    lote = lotes.cerrar_lote(s, p, lote_id=lote_id, clave=clave)
    s.commit()
    return lote


@router.post(
    "/lotes/{lote_id}/anulacion", response_model=LoteResumenOut, operation_id="devoluciones_anular_lote"
)
def anular_lote(
    lote_id: uuid.UUID, datos: AnularLoteIn, p: ArmadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> LoteResumenOut:
    """Anula un lote abierto; sus envíos siguen por devolver (404; 409 LOTE_NO_ABIERTO)."""
    return lotes.anular_lote(s, p, lote_id=lote_id, motivo=datos.motivo, clave=clave)


@router.post(
    "/lotes/{lote_id}/referencia",
    response_model=LoteResumenOut,
    operation_id="devoluciones_referencia_lote",
)
def referencia_lote(
    lote_id: uuid.UUID, datos: ReferenciaLoteIn, p: ArmadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> LoteResumenOut:
    """Cambia o borra la referencia de devolución del aliado (404; 409 LOTE_TERMINADO)."""
    return lotes.cambiar_referencia(s, p, lote_id=lote_id, referencia=datos.referencia_aliado, clave=clave)


@router.post(
    "/lotes/{lote_id}/lecturas",
    response_model=LecturaLoteDevolucionOut,
    operation_id="devoluciones_leer_en_lote",
)
def leer_en_lote(
    lote_id: uuid.UUID, datos: LecturaLoteIn, p: ArmadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> LecturaLoteDevolucionOut:
    """AGREGADO, YA_EN_LOTE, OTRA_CUENTA, NO_POR_DEVOLVER, NO_DEVOLVIBLE, AMBIGUO, LEER_CODIGO_BULTO o
    NO_ENCONTRADO; solo el primero agrega (404; 409 LOTE_NO_ABIERTO o LOTE_LLENO, con `extra.tope`)."""
    return lecturas.leer_en_lote(
        s,
        p,
        lote_id=lote_id,
        codigo=datos.codigo,
        hora_dispositivo=datos.hora_dispositivo,
        clave=clave,
    )


@router.post(
    "/lotes/{lote_id}/bultos/{bulto_id}/retiro",
    response_model=AvanceLoteOut,
    operation_id="devoluciones_quitar_del_lote",
)
def quitar_del_lote(
    lote_id: uuid.UUID, bulto_id: uuid.UUID, p: ArmadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> AvanceLoteOut:
    """Saca un bulto del lote abierto (404 BULTO_NO_ESTA_EN_LOTE; 409 LOTE_NO_ABIERTO)."""
    return lecturas.quitar_del_lote(s, p, lote_id=lote_id, bulto_id=bulto_id, clave=clave)


@router.post(
    "/lotes/{lote_id}/salida", response_model=LoteResumenOut, operation_id="devoluciones_salida_lote"
)
async def salida_lote(
    lote_id: uuid.UUID, datos: SalidaLoteIn, p: ArmadorDep, s: SesionSinTransaccion, clave: ClaveIdempotencia
) -> LoteResumenOut:
    """Registra la salida o deja el lote listo para recoger (404; 409 SALIDA_NO_PERMITIDA; 422
    HORA_SALIDA_INVALIDA). Confirma y DESPUÉS encola el correo a la cuenta."""
    lote, notificacion = await run_in_threadpool(_salir_y_confirmar, s, p, lote_id, datos, clave)
    if notificacion is not None:
        await encolar_notificacion_async(notificacion)
    return lote


def _salir_y_confirmar(
    s: Session, p: Principal, lote_id: uuid.UUID, datos: SalidaLoteIn, clave: str
) -> tuple[LoteResumenOut, uuid.UUID | None]:
    hecho = salida.registrar_salida(s, p, lote_id=lote_id, datos=datos, clave=clave)
    s.commit()
    return hecho


@router.post(
    "/lotes/{lote_id}/notificacion",
    response_model=ReenvioLoteOut,
    status_code=201,
    operation_id="devoluciones_reenviar_correo_lote",
)
async def reenviar_correo_lote(
    lote_id: uuid.UUID, p: ConfirmadorDep, s: SesionSinTransaccion, clave: ClaveIdempotencia
) -> ReenvioLoteOut:
    """Notificación nueva de un lote cuyos correos fallaron todos (404; 409 LOTE_SIN_SALIDA,
    NOTIFICACION_YA_ENVIADA o SIN_DESTINATARIOS). Confirma y DESPUÉS encola su envío; la misma clave devuelve
    la misma sin encolar otra vez."""
    notificacion, nueva = await run_in_threadpool(_reenviar_y_confirmar, s, p, lote_id, clave)
    if nueva:
        await encolar_notificacion_async(notificacion.id)
    return notificacion


def _reenviar_y_confirmar(
    s: Session, p: Principal, lote_id: uuid.UUID, clave: str
) -> tuple[ReenvioLoteOut, bool]:
    hecho = salida.reenviar_correo(s, p, lote_id=lote_id, clave=clave)
    s.commit()
    return hecho


@router.post(
    "/lotes/{lote_id}/acta-firmada",
    response_model=ActaFirmadaOut,
    status_code=201,
    # Sin él, el esquema del multipart se publicaría con un nombre derivado de la ruta.
    operation_id="devoluciones_subir_acta_firmada",
)
def subir_acta_firmada(
    lote_id: uuid.UUID, archivo: UploadFile, p: ConfirmadorDep, s: SesionSinTransaccion
) -> ActaFirmadaOut:
    """Sube la foto (JPEG, 512 KB) o el PDF (5 MB) del acta firmada (404; 413; 422 ARCHIVO_INVALIDO).

    No exige `Idempotency-Key`: la ruta en Storage sale del contenido, así que reenviar los mismos bytes
    escribe el mismo objeto y devuelve lo mismo.
    """
    datos = archivo.file.read(recibos.MAX_BYTES_PDF + 1)
    return recibos.guardar_acta_firmada(s, p, lote_id=lote_id, datos=datos)


@router.get(
    "/lotes/{lote_id}/por-confirmar",
    response_model=list[BultoLoteOut],
    operation_id="devoluciones_por_confirmar",
)
def por_confirmar(lote_id: uuid.UUID, p: ConfirmadorDep, s: SesionDep) -> list[BultoLoteOut]:
    """Todos los bultos del lote que un recibo puede traer, sin paginar; ninguno si no ha salido (404)."""
    fijar_contexto(s, p)
    return consulta.bultos_por_confirmar(s, lote_id)


@router.post(
    "/lotes/{lote_id}/recibos",
    response_model=ReciboOut,
    status_code=201,
    operation_id="devoluciones_registrar_recibo",
)
def registrar_recibo(
    lote_id: uuid.UUID, datos: ReciboIn, p: ConfirmadorDep, s: SesionSinTransaccion, clave: ClaveIdempotencia
) -> ReciboOut:
    """Los bultos recibidos quedan devueltos al remitente, o no se escribe nada (404; 409 RECIBO_NO_PERMITIDO
    o BULTOS_CAMBIARON, con `extra.bultos`; 422 ACTA_FIRMADA_NO_ENCONTRADA o FECHA_RECIBO_INVALIDA)."""
    recibo = recibos.registrar_recibo(s, p, lote_id=lote_id, datos=datos, clave=clave)
    s.commit()
    return recibo


@router.get(
    "/recibos/{recibo_id}/acta-firmada",
    response_model=UrlActaFirmadaOut,
    operation_id="devoluciones_url_acta_firmada",
)
def url_acta_firmada(recibo_id: uuid.UUID, p: ConfirmadorDep, s: SesionDep) -> UrlActaFirmadaOut:
    """URL firmada (300 s) del acta firmada de un recibo (404 RECIBO_NO_ENCONTRADO)."""
    fijar_contexto(s, p)
    return recibos.url_acta_firmada(s, recibo_id)


@router.post(
    "/lotes/{lote_id}/bultos/{bulto_id}/siniestro",
    response_model=LoteResumenOut,
    operation_id="devoluciones_declarar_siniestro",
)
def declarar_siniestro(
    lote_id: uuid.UUID,
    bulto_id: uuid.UUID,
    datos: SiniestroIn,
    p: ConfirmadorDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> LoteResumenOut:
    """El bulto queda siniestrado, haya o no un recibo del lote (404 LOTE_NO_ENCONTRADO o
    BULTO_NO_ESTA_EN_LOTE; 409 SINIESTRO_NO_PERMITIDO). No genera ningún cargo (D-18)."""
    return recibos.declarar_siniestro(s, p, lote_id=lote_id, bulto_id=bulto_id, datos=datos, clave=clave)
