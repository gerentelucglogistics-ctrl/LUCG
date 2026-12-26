"""API de PQR (fase 4.3, R51; D-01 a D-05 y D-09; ADR-037).

Todo el router exige `pqr.ver` (superadministrador y coordinador):
- `GET /pqr`: la lista, con filtros de estado, plazo, clase, cuenta, «sin cuenta» y envío. Sin datos de quien
  presenta la PQR.
- `GET /pqr/{pqr_id}`: la ficha con su envío, su plazo y su historial.
- `GET /pqr/{pqr_id}/movimientos/{movimiento_id}/adjunto`: URL firmada del adjunto de una respuesta.

Lo demás exige, además, `pqr.gestionar`:
- `GET /pqr/responsables`: quién puede responder. Va antes de `/{pqr_id}` para que no se lea como id.
- `POST /pqr` y `POST /pqr/{pqr_id}/notas|respuesta|reapertura|responsable|correccion|siniestro`, todos con
  `Idempotency-Key`. El siniestro exige también `envios.siniestro`.
- `POST /pqr/{pqr_id}/adjuntos`: sube el archivo de una respuesta. Sin clave: la ruta en Storage sale del
  contenido, así que reenviar los mismos bytes escribe el mismo objeto.

No hay rutas DELETE: una PQR no se borra (D-05).
"""

import uuid
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, UploadFile
from sqlalchemy.orm import Session

from app.core import adjuntos as archivos
from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, SessionLocal, fijar_contexto
from app.core.idempotency import ClaveIdempotencia
from app.core.paginacion import Limite, Posicion
from app.modules.conectores.imile.router import RutaConTope
from app.modules.pqr import adjuntos, consulta, movimientos, servicio, siniestro
from app.modules.pqr.esquemas import (
    AdjuntoPqrOut,
    ClasePqr,
    CorreccionIn,
    FiltroEstadoPqr,
    NotaIn,
    PaginaPqr,
    PqrIn,
    PqrOut,
    ReaperturaIn,
    ResponsableIn,
    ResponsablePqrOut,
    RespuestaIn,
    SiniestroPqrIn,
    UrlAdjuntoOut,
)
from app.modules.pqr.filtros import FiltroPlazoPqr

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("pqr.ver")
_puede_gestionar = requiere_permiso("pqr.gestionar")
_puede_siniestrar = requiere_permiso("envios.siniestro")

# `RutaConTope`: rechaza con 413 un POST demasiado grande antes de leer el multipart del adjunto.
router = APIRouter(prefix="/pqr", tags=["pqr"], dependencies=[Depends(_puede_ver)], route_class=RutaConTope)

LectorDep = Annotated[Principal, Depends(_puede_ver)]
GestorDep = Annotated[Principal, Depends(_puede_gestionar)]

#: Los status de error declarados en el OpenAPI (schemathesis).
_NO_ENCONTRADA: dict[int | str, dict[str, Any]] = {404: {"description": "PQR_NO_ENCONTRADA"}}
_SIN_CLAVE: dict[int | str, dict[str, Any]] = {400: {"description": "IDEMPOTENCY_KEY_REQUERIDA"}}
_ENTRADA = "Entrada inválida o Idempotency-Key reutilizada con otro cuerpo"


def _errores(conflicto: str, invalido: str = _ENTRADA) -> dict[int | str, dict[str, Any]]:
    """Errores de una escritura sobre una PQR ya registrada."""
    return {
        **_SIN_CLAVE,
        **_NO_ENCONTRADA,
        409: {"description": conflicto},
        422: {"description": invalido},
    }


def sesion_sin_transaccion() -> Iterator[Session]:
    """Sesión SIN transacción abierta: la subida cierra la suya antes de hablar con Storage."""
    with SessionLocal() as s:
        yield s


SesionSinTransaccion = Annotated[Session, Depends(sesion_sin_transaccion)]


@router.get(
    "",
    response_model=PaginaPqr,
    operation_id="pqr_listar",
    responses={422: {"description": "FILTRO_CONTRADICTORIO o filtro inválido"}},
)
def listar(
    p: LectorDep,
    s: SesionDep,
    estado: FiltroEstadoPqr = "sin_cerrar",
    plazo: FiltroPlazoPqr | None = None,
    clase: ClasePqr | None = None,
    cuenta_id: uuid.UUID | None = None,
    sin_cuenta: bool = False,
    envio_id: uuid.UUID | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaPqr:
    """Sin cerrar primero, por vencimiento; después las cerradas, la más reciente arriba."""
    filtros = consulta.FiltrosPqr(
        estado=estado,
        plazo=plazo,
        clase=clase,
        cuenta_id=cuenta_id,
        sin_cuenta=sin_cuenta,
        envio_id=envio_id,
    )
    return consulta.lista(s, p, filtros, posicion, limite)


@router.post(
    "",
    response_model=PqrOut,
    status_code=201,
    operation_id="pqr_registrar",
    responses={
        **_SIN_CLAVE,
        422: {
            "description": "RECLAMO_SIN_ENVIO, ENVIO_INVALIDO, CUENTA_INVALIDA, RESPONSABLE_INVALIDO,"
            " FECHA_FUTURA, FECHA_ANTERIOR o entrada inválida"
        },
    },
)
def registrar(datos: PqrIn, p: GestorDep, s: SesionDep, clave: ClaveIdempotencia) -> PqrOut:
    """Registra la PQR con su plazo; número, cuenta de un envío y vencimiento los pone el servidor."""
    return servicio.registrar(s, p, datos, clave)


@router.get("/responsables", response_model=list[ResponsablePqrOut], operation_id="pqr_responsables")
def responsables(p: GestorDep, s: SesionDep) -> list[ResponsablePqrOut]:
    """Usuarios activos que pueden responder una PQR, por nombre."""
    return consulta.responsables(s, p)


@router.get("/{pqr_id}", response_model=PqrOut, operation_id="pqr_ver", responses=_NO_ENCONTRADA)
def ver(pqr_id: uuid.UUID, p: LectorDep, s: SesionDep) -> PqrOut:
    """Ficha de la PQR, con sus datos personales y lo que esta persona puede hacer."""
    fijar_contexto(s, p)
    return consulta.detalle(s, p, pqr_id)


@router.post(
    "/{pqr_id}/notas",
    response_model=PqrOut,
    operation_id="pqr_anotar",
    responses=_errores("PQR_CERRADA"),
)
def anotar(pqr_id: uuid.UUID, datos: NotaIn, p: GestorDep, s: SesionDep, clave: ClaveIdempotencia) -> PqrOut:
    """Agrega una nota a la investigación; no cambia el plazo."""
    return movimientos.anotar(s, p, pqr_id, datos, clave)


@router.post(
    "/{pqr_id}/respuesta",
    response_model=PqrOut,
    operation_id="pqr_responder",
    responses=_errores(
        "PQR_CERRADA o PQR_CAMBIADA", f"ARCHIVO_NO_ENCONTRADO, FECHA_FUTURA, FECHA_ANTERIOR o {_ENTRADA}"
    ),
)
def responder(
    pqr_id: uuid.UUID, datos: RespuestaIn, p: GestorDep, s: SesionDep, clave: ClaveIdempotencia
) -> PqrOut:
    """Registra la respuesta ya entregada y cierra la PQR; la plataforma no envía nada."""
    # Antes de buscar el adjunto en Storage: sin la PQR es un 404, no un archivo que falta.
    consulta.exigir_existente(s, p, pqr_id)
    return movimientos.responder(s, p, pqr_id, datos, clave)


@router.post(
    "/{pqr_id}/reapertura",
    response_model=PqrOut,
    operation_id="pqr_reabrir",
    responses=_errores("PQR_NO_CERRADA o PQR_CAMBIADA", f"FECHA_FUTURA, FECHA_ANTERIOR o {_ENTRADA}"),
)
def reabrir(
    pqr_id: uuid.UUID, datos: ReaperturaIn, p: GestorDep, s: SesionDep, clave: ClaveIdempotencia
) -> PqrOut:
    """La persona recurrió: la PQR vuelve a quedar sin cerrar, con un plazo nuevo."""
    return movimientos.reabrir(s, p, pqr_id, datos, clave)


@router.post(
    "/{pqr_id}/responsable",
    response_model=PqrOut,
    operation_id="pqr_cambiar_responsable",
    responses=_errores("PQR_CERRADA o PQR_CAMBIADA", f"RESPONSABLE_INVALIDO o {_ENTRADA}"),
)
def cambiar_responsable(
    pqr_id: uuid.UUID, datos: ResponsableIn, p: GestorDep, s: SesionDep, clave: ClaveIdempotencia
) -> PqrOut:
    """Cambia quién responde."""
    return movimientos.cambiar_responsable(s, p, pqr_id, datos, clave)


@router.post(
    "/{pqr_id}/correccion",
    response_model=PqrOut,
    operation_id="pqr_corregir",
    responses=_errores(
        "PQR_CERRADA, PQR_CAMBIADA o PQR_CON_SINIESTRO",
        f"RECLAMO_SIN_ENVIO, ENVIO_INVALIDO, CUENTA_INVALIDA, FECHA_FUTURA, FECHA_ANTERIOR o {_ENTRADA}",
    ),
)
def corregir(
    pqr_id: uuid.UUID, datos: CorreccionIn, p: GestorDep, s: SesionDep, clave: ClaveIdempotencia
) -> PqrOut:
    """Corrige clase, motivo, valor, envío o cuenta y fecha; lo anterior queda en el historial."""
    return movimientos.corregir(s, p, pqr_id, datos, clave)


@router.post(
    "/{pqr_id}/siniestro",
    response_model=PqrOut,
    operation_id="pqr_declarar_siniestro",
    dependencies=[Depends(_puede_siniestrar)],
    responses=_errores("PQR_CERRADA, PQR_CAMBIADA o SINIESTRO_NO_ADMITIDO"),
)
def declarar_siniestro(
    pqr_id: uuid.UUID, datos: SiniestroPqrIn, p: GestorDep, s: SesionDep, clave: ClaveIdempotencia
) -> PqrOut:
    """Declara el siniestro de los bultos marcados: todos o ninguno. No cierra la PQR."""
    return siniestro.declarar(s, p, pqr_id, datos, clave)


@router.post(
    "/{pqr_id}/adjuntos",
    response_model=AdjuntoPqrOut,
    status_code=201,
    # Sin él, el esquema del multipart se publicaría con un nombre derivado de la ruta.
    operation_id="pqr_subir_adjunto",
    responses={
        **_NO_ENCONTRADA,
        413: {"description": "ARCHIVO_DEMASIADO_GRANDE"},
        422: {"description": "ARCHIVO_INVALIDO o entrada inválida"},
    },
)
def subir_adjunto(
    pqr_id: uuid.UUID, archivo: UploadFile, p: GestorDep, s: SesionSinTransaccion
) -> AdjuntoPqrOut:
    """Sube la foto (JPEG, 512 KB) o el PDF (5 MB) de una respuesta; devuelve su huella para responder."""
    return adjuntos.guardar(s, p, pqr_id, archivo.file.read(archivos.MAX_BYTES_PDF + 1))


@router.get(
    "/{pqr_id}/movimientos/{movimiento_id}/adjunto",
    response_model=UrlAdjuntoOut,
    operation_id="pqr_url_adjunto",
    responses={404: {"description": "ADJUNTO_NO_ENCONTRADO"}},
)
def url_adjunto(pqr_id: uuid.UUID, movimiento_id: uuid.UUID, p: LectorDep, s: SesionDep) -> UrlAdjuntoOut:
    """URL firmada (300 s) del adjunto de ese movimiento."""
    return adjuntos.url(s, p, pqr_id, movimiento_id)
