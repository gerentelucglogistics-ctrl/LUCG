"""API de bodega (fase 2.5, R32; ADR-028): clasificación por zona y catálogos de la pantalla.

- `GET /bodega/zonas` (`envios.clasificar`) y `GET /bodega/motivos-bloqueo` (`envios.bloquear`): catálogos
  activos para la consola, porque bodega no tiene `catalogos.ver` (Pitfall 5). NO_UBICADO sale con
  `seleccionable = false` (D-10).
- `GET /bodega/cuentas` (`envios.bloquear`): id y nombre de las cuentas para filtrar Retenidos, porque bodega
  no tiene `cuentas.ver` (ME-03; mismo patrón que las zonas).
- `GET /bodega/envios/{envio_id}/zona` (`envios.clasificar`): zona actual y propuesta del envío (D-17).
- `POST /bodega/clasificacion/lecturas` (`envios.clasificar`): qué es lo leído y qué zona se propone, sin
  escribir nada y sin `Idempotency-Key`.
- `POST /bodega/clasificaciones` (`envios.clasificar`, `Idempotency-Key`): un CLASIFICADO por bulto.
- `POST /bodega/bloqueos` (`envios.bloquear`, `Idempotency-Key`): retener un envío o un bulto NO_UBICADO.
- `POST /bodega/desbloqueos` (`envios.desbloquear`: superadministrador y coordinador, `Idempotency-Key`).
- `POST /bodega/correcciones-zona` (`envios.corregir`, `Idempotency-Key`): CORRECCION de la zona.
- `POST /bodega/pesos` (`envios.corregir_peso`, `Idempotency-Key`): corrige el peso del envío (D-10 de 5.1);
  el precio que resulta solo va a quien tiene `tarifas.ver`.
- `GET /bodega/retenidos` (`envios.bloquear`): un renglón por bulto retenido, filtrable y paginado.
- `POST /bodega/envios/{envio_id}/fotos` y `GET .../fotos/{sha256}/url` (`envios.bloquear`): foto del
  bloqueo en Storage privado y su URL firmada de 300 s (regla 6).

Sin permiso de router: cada ruta declara el suyo (`test_toda_ruta_declara_permiso`). El permiso del evento
lo vuelve a exigir `registrar_evento` (`PERMISO_EVENTO`).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, UploadFile

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, fijar_contexto
from app.core.idempotency import ClaveIdempotencia
from app.core.paginacion import Limite, Posicion
from app.modules.bodega import bloqueos, clasificacion, comun, peso, retenidos
from app.modules.bodega.esquemas import (
    ClasificacionIn,
    ClasificacionOut,
    CorreccionZonaIn,
    CorreccionZonaOut,
    DesbloqueoIn,
    DesbloqueoOut,
    LecturaBodegaIn,
    LecturaClasificacionOut,
    MotivoOut,
    PaginaRetenidos,
    PesoCorregidoOut,
    PesoIn,
    RetencionIn,
    RetencionOut,
    ZonaEnvioOut,
    ZonaOut,
)
from app.modules.conectores.imile.router import RutaConTope
from app.modules.cuentas.esquemas import CuentaOpcionOut
from app.modules.cuentas.servicio import opciones_cuentas
from app.modules.recepcion.esquemas import FotoOut, UrlFotoOut
from app.modules.recepcion.lecturas import MAX_BYTES_FOTO, SEGUNDOS_URL_FOTO

# `RutaConTope`: rechaza con 413 un POST demasiado grande antes de leer el multipart de la foto.
router = APIRouter(prefix="/bodega", tags=["bodega"], route_class=RutaConTope)

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_clasificar = requiere_permiso("envios.clasificar")
_puede_bloquear = requiere_permiso("envios.bloquear")
_puede_desbloquear = requiere_permiso("envios.desbloquear")
_puede_corregir = requiere_permiso("envios.corregir")
_puede_corregir_peso = requiere_permiso("envios.corregir_peso")

ClasificadorDep = Annotated[Principal, Depends(_puede_clasificar)]
RetenedorDep = Annotated[Principal, Depends(_puede_bloquear)]
LiberadorDep = Annotated[Principal, Depends(_puede_desbloquear)]
CorrectorDep = Annotated[Principal, Depends(_puede_corregir)]
CorrectorPesoDep = Annotated[Principal, Depends(_puede_corregir_peso)]
Sha256 = Annotated[str, Path(pattern="^[0-9a-f]{64}$")]


@router.get("/zonas", response_model=list[ZonaOut], operation_id="bodega_listar_zonas")
def listar_zonas(p: ClasificadorDep, s: SesionDep) -> list[ZonaOut]:
    """Zonas activas del catálogo, para elegir la zona al clasificar o desbloquear."""
    fijar_contexto(s, p)
    return comun.listar_zonas(s)


@router.get("/cuentas", response_model=list[CuentaOpcionOut], operation_id="bodega_listar_cuentas")
def listar_cuentas(p: RetenedorDep, s: SesionDep) -> list[CuentaOpcionOut]:
    """Cuentas (id y nombre) para el filtro de la vista de retenidos (D-18)."""
    fijar_contexto(s, p)
    return opciones_cuentas(s)


@router.get("/motivos-bloqueo", response_model=list[MotivoOut], operation_id="bodega_listar_motivos")
def listar_motivos(p: RetenedorDep, s: SesionDep) -> list[MotivoOut]:
    """Motivos de bloqueo activos; NO_UBICADO no es seleccionable en el bloqueo general (D-10)."""
    fijar_contexto(s, p)
    return comun.listar_motivos(s)


@router.get("/envios/{envio_id}/zona", response_model=ZonaEnvioOut, operation_id="bodega_zona_envio")
def zona_envio(envio_id: uuid.UUID, p: ClasificadorDep, s: SesionDep) -> ZonaEnvioOut:
    """Zona actual del envío y la propuesta (la actual o la única activa de su municipio)."""
    fijar_contexto(s, p)
    z = comun.proponer_zona(s, envio_id)
    return ZonaEnvioOut(zona_actual=z.actual, zona_propuesta=z.propuesta, requiere_zona=z.actual is None)


@router.post(
    "/clasificacion/lecturas",
    response_model=LecturaClasificacionOut,
    operation_id="bodega_leer_para_clasificar",
)
def leer_para_clasificar(datos: LecturaBodegaIn, p: ClasificadorDep, s: SesionDep) -> LecturaClasificacionOut:
    """Identifica lo leído y propone la zona (D-01, D-03..D-05). No escribe nada."""
    return clasificacion.leer_para_clasificar(s, p, codigo=datos.codigo)


@router.post("/clasificaciones", response_model=ClasificacionOut, operation_id="bodega_clasificar")
def clasificar(
    datos: ClasificacionIn, p: ClasificadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> ClasificacionOut:
    """Clasifica un bulto en la zona elegida; reenviar con la misma clave devuelve la misma respuesta."""
    return clasificacion.clasificar(s, p, datos=datos, clave=clave)


# --- bloqueos, desbloqueos y corrección de zona (D-06, D-10, D-14..D-17) ----------------------------------


@router.post("/bloqueos", response_model=RetencionOut, operation_id="bodega_retener")
def retener(datos: RetencionIn, p: RetenedorDep, s: SesionDep, clave: ClaveIdempotencia) -> RetencionOut:
    """Retiene un envío (cada bulto que admite bloqueo) o un bulto NO_UBICADO de un conteo cerrado."""
    return bloqueos.retener(s, p, datos=datos, clave=clave)


@router.post("/desbloqueos", response_model=DesbloqueoOut, operation_id="bodega_desbloquear")
def desbloquear(
    datos: DesbloqueoIn, p: LiberadorDep, s: SesionDep, clave: ClaveIdempotencia
) -> DesbloqueoOut:
    """Libera los bultos retenidos del envío (o uno); sin zona en el envío exige `zona_id`."""
    return bloqueos.desbloquear(s, p, datos=datos, clave=clave)


@router.post("/correcciones-zona", response_model=CorreccionZonaOut, operation_id="bodega_corregir_zona")
def corregir_zona(
    datos: CorreccionZonaIn, p: CorrectorDep, s: SesionDep, clave: ClaveIdempotencia
) -> CorreccionZonaOut:
    """Corrige la zona del envío con una CORRECCION (no cambia estados ni custodia)."""
    return bloqueos.corregir_zona(s, p, datos=datos, clave=clave)


@router.post("/pesos", response_model=PesoCorregidoOut, operation_id="bodega_corregir_peso")
def corregir_peso(
    datos: PesoIn, p: CorrectorPesoDep, s: SesionDep, clave: ClaveIdempotencia
) -> PesoCorregidoOut:
    """Corrige el peso del envío completo y recalcula su precio con la misma tarifa (D-07, D-10 de 5.1). El
    mismo peso no agrega nada; un envío ya cobrado cambia de peso y no de precio."""
    return peso.corregir_peso(s, p, datos=datos, clave=clave)


@router.get("/retenidos", response_model=PaginaRetenidos, operation_id="bodega_listar_retenidos")
def listar_retenidos(
    p: RetenedorDep,
    s: SesionDep,
    cuenta_id: uuid.UUID | None = None,
    motivo: str | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaRetenidos:
    """Bultos retenidos con motivo, quién, desde y días retenido (Bogotá), el más antiguo primero."""
    fijar_contexto(s, p)
    return retenidos.listar_retenidos(s, cuenta_id=cuenta_id, motivo=motivo, posicion=posicion, limite=limite)


# --- foto del bloqueo (D-16) ------------------------------------------------------------------------------


@router.post(
    "/envios/{envio_id}/fotos",
    response_model=FotoOut,
    status_code=201,
    # Sin él, el esquema del multipart se publicaría como «Body_..._bodega_envios__envio_id__fotos_post».
    operation_id="bodega_subir_foto",
)
def subir_foto(envio_id: uuid.UUID, archivo: UploadFile, p: RetenedorDep, s: SesionDep) -> FotoOut:
    """Sube la foto JPEG (≤ 512 KB) de un bloqueo y devuelve su id (sha256).

    Sin `Idempotency-Key`: la ruta en Storage sale del contenido y la subida usa `x-upsert`.
    """
    fijar_contexto(s, p)
    datos = archivo.file.read(MAX_BYTES_FOTO + 1)
    return FotoOut(foto_id=bloqueos.subir_foto(s, envio_id=envio_id, datos=datos))


@router.get(
    "/envios/{envio_id}/fotos/{sha256}/url", response_model=UrlFotoOut, operation_id="bodega_url_foto"
)
def url_foto(envio_id: uuid.UUID, sha256: Sha256, p: RetenedorDep, s: SesionDep) -> UrlFotoOut:
    """URL firmada (300 s) de una foto que un BLOQUEADO del envío referencia; si no, 404."""
    fijar_contexto(s, p)
    url = bloqueos.url_foto(s, envio_id=envio_id, sha256=sha256)
    return UrlFotoOut(url=url, expira_en_segundos=SEGUNDOS_URL_FOTO)
