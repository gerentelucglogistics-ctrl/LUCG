"""Bloqueos de bodega por bulto (fase 2.5, R32; D-06, D-10, D-14..D-17; ADR-028 §2 y §4).

- `retener`: un solo servicio para el escaneo, el detalle y el reporte de conteo (D-14). Con `envio_id`, un
  BLOQUEADO por cada bulto del envío que la matriz deja bloquear (`ADMITE_BLOQUEAR`, D-15); con `bulto_id`,
  solo ese bulto, y solo con motivo NO_UBICADO y un conteo CERRADO que lo tiene en el grupo NO_ENCONTRADO
  (D-10) sin nada posterior al cierre que diga que apareció (ME-02, `no_encontrados_actuales`).
- `desbloquear`: un DESBLOQUEADO por bulto BLOQUEADO_BODEGA del envío, o solo el pedido (D-17). Sin zona en el
  envío exige `zona_id` (ZONA_REQUERIDA, lo valida `registrar_evento`). Por envío no libera los bultos cuyo
  bloqueo vigente es NO_UBICADO (no están en la bodega, D-10; ME-01): esos se liberan uno a uno.
- `corregir_zona`: una CORRECCION `{motivo, zona_id}` sin `estado_destino` (D-06), solo en envíos no
  terminales con algún bulto DISPONIBLE_ASIGNACION, BLOQUEADO_BODEGA o ASIGNADO (P4 de ADR-028).

Cada escritura lleva `Idempotency-Key` (regla 4) y sus eventos ids `uuid5(NAMESPACE_BODEGA,
"<ámbito>:<clave>:<bulto o envío>")`: un reenvío con la clave vencida sale como duplicado, no como transición
inválida. Motivo, observación, zona y permiso por evento los valida `registrar_evento` (regla 3: este módulo
nunca escribe en app.eventos, app.envios ni app.bultos).

La foto del bloqueo vive en `evidencias/bloqueos/<cuenta del envío>/<sha256>.jpg`: `PREFIJO_FOTO_BLOQUEO` es
la única fuente del prefijo para la comprobación al retener, la subida y la URL firmada.
"""

import hashlib
import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Row, text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.modules.bodega.comun import ADMITE_BLOQUEAR, MOTIVO_NO_UBICADO, NAMESPACE_BODEGA, zona_del_envio
from app.modules.bodega.errores import BultoNoEncontrado, NadaQueRetener, NoUbicadoInvalido, ZonaNoCorregible
from app.modules.bodega.esquemas import (
    CorreccionZonaIn,
    CorreccionZonaOut,
    DesbloqueoIn,
    DesbloqueoOut,
    RetencionIn,
    RetencionOut,
)
from app.modules.envios.errores import EnvioNoEncontrado
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import TERMINALES, ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.inventario.conteos import no_encontrados_actuales
from app.modules.recepcion.errores import FotoDemasiadoGrande, FotoInvalida, FotoNoEncontrada
from app.modules.recepcion.lecturas import (
    _FIRMA_JPEG,
    MAX_BYTES_FOTO,
    SEGUNDOS_URL_FOTO,
    bodega_principal,
    exigir_foto,
    ruta_foto,
)

#: Prefijo de las fotos de bloqueo en el bucket evidencias (una foto de recepción no sirve aquí).
PREFIJO_FOTO_BLOQUEO = "bloqueos"

_AMBITO_BLOQUEOS = "bodega.bloqueos"
_AMBITO_DESBLOQUEOS = "bodega.desbloqueos"
_AMBITO_CORRECCIONES = "bodega.correcciones_zona"
_BLOQUEADO = EstadoOperativo.BLOQUEADO_BODEGA.value
_TERMINALES = frozenset(e.value for e in TERMINALES)
#: Bultos con los que la zona del envío todavía importa para el reparto (P4 de ADR-028).
_ZONA_CORREGIBLE = sorted(
    e.value
    for e in (
        EstadoOperativo.DISPONIBLE_ASIGNACION,
        EstadoOperativo.BLOQUEADO_BODEGA,
        EstadoOperativo.ASIGNADO,
    )
)

_ENVIO_DEL_BULTO = text("select envio_id from app.bultos where id = :b")
# Candado del envío (`FOR UPDATE`) con lo que se necesita de él; `registrar_evento` lo vuelve a tomar.
_ENVIO = text(
    "select cuenta_id, estado_operativo::text as estado, zona_id from app.envios where id = :e for update"
)
_BULTOS = text("select id, estado::text as estado from app.bultos where envio_id = :e order by codigo, id")
_CON_BULTO_CORREGIBLE = text(
    "select exists (select 1 from app.bultos where envio_id = :e and estado::text = any(:estados))"
)
# Bultos del envío cuyo bloqueo vigente (el último BLOQUEADO del bulto, como en retenidos.py) es NO_UBICADO.
_NO_UBICADOS = text(
    "select b.id from app.bultos b join lateral ("
    "   select x.payload from app.eventos x"
    "    where x.envio_id = b.envio_id and x.tipo = 'BLOQUEADO' and (x.bulto_id = b.id or x.bulto_id is null)"
    "    order by x.hora_servidor desc, x.id desc limit 1"
    " ) ev on true"
    " where b.envio_id = :e and b.estado = 'BLOQUEADO_BODEGA' and ev.payload->>'motivo' = :motivo"
)


def _envio(s: Session, envio_id: uuid.UUID) -> Row[Any]:
    fila = s.execute(_ENVIO, {"e": envio_id}).one_or_none()
    if fila is None:
        raise EnvioNoEncontrado(envio_id)
    return fila


def _bultos(s: Session, envio_id: uuid.UUID) -> Sequence[Row[Any]]:
    return s.execute(_BULTOS, {"e": envio_id}).all()


def _evento(
    s: Session,
    *,
    id_: uuid.UUID,
    tipo: TipoEvento,
    actor: uuid.UUID,
    envio_id: uuid.UUID,
    bulto_id: uuid.UUID | None,
    payload: dict[str, Any],
    hora_dispositivo: datetime | None,
) -> uuid.UUID:
    registrado = registrar_evento(
        s,
        EventoNuevo(
            id=id_,
            envio_id=envio_id,
            bulto_id=bulto_id,
            tipo=tipo,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=actor,
            hora_dispositivo=hora_dispositivo,
            ubicacion_id=bodega_principal(s),
            payload=payload,
        ),
    )
    return registrado.evento_id


# --- retener (D-10, D-14, D-15, D-16) ---------------------------------------------------------------------


def retener(s: Session, principal: Principal, *, datos: RetencionIn, clave: str) -> RetencionOut:
    """Retiene un envío (cada bulto que admite BLOQUEADO) o un bulto NO_UBICADO, en la transacción de `s`.

    Reenviar con la misma clave y cuerpo devuelve la misma respuesta sin eventos nuevos; con otro cuerpo, 422
    IDEMPOTENCY_KEY_REUTILIZADA. `hora_dispositivo` no entra en la comparación.
    """
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    cuerpo = datos.model_dump(mode="json", exclude={"hora_dispositivo"})

    def ejecutar() -> dict[str, Any]:
        return _retener(s, actor, datos, clave).model_dump(mode="json")

    respuesta = idempotente(s, ambito=_AMBITO_BLOQUEOS, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    return RetencionOut.model_validate(respuesta)


def _retener(s: Session, actor: uuid.UUID, datos: RetencionIn, clave: str) -> RetencionOut:
    # D-10: NO_UBICADO es solo por bulto, y por bulto solo se retiene con NO_UBICADO.
    if (datos.motivo == MOTIVO_NO_UBICADO) != (datos.bulto_id is not None):
        raise NoUbicadoInvalido()
    if datos.bulto_id is not None:
        encontrado = s.execute(_ENVIO_DEL_BULTO, {"b": datos.bulto_id}).scalar_one_or_none()
        if encontrado is None:
            raise BultoNoEncontrado()
        envio_id = uuid.UUID(str(encontrado))
    else:
        assert datos.envio_id is not None  # RetencionIn exige exactamente uno de los dos
        envio_id = datos.envio_id
    envio = _envio(s, envio_id)
    bultos = _bultos(s, envio_id)
    if datos.bulto_id is not None:
        # D-10: el bulto está en el grupo NO_ENCONTRADO del contenido congelado de un conteo CERRADO
        # (ADR-028 §5) y nada posterior al cierre dice que apareció (ME-02: el reporte no caduca solo).
        actual = no_encontrados_actuales(s, datos.conteo_id, datos.bulto_id) if datos.conteo_id else []
        if not actual:
            raise NoUbicadoInvalido()
        if actual[0].movimiento_posterior:
            raise NoUbicadoInvalido(
                "El bulto tuvo movimientos o se leyó después del conteo: ya no consta como no ubicado"
            )
    elegidos = [
        b.id
        for b in bultos
        if b.estado in ADMITE_BLOQUEAR and (datos.bulto_id is None or b.id == datos.bulto_id)
    ]
    if not elegidos:
        raise NadaQueRetener()
    payload: dict[str, Any] = {"motivo": datos.motivo}
    if datos.observacion:
        payload["observacion"] = datos.observacion
    if datos.foto_id is not None:
        exigir_foto(uuid.UUID(str(envio.cuenta_id)), datos.foto_id, prefijo=PREFIJO_FOTO_BLOQUEO)
        payload["foto_sha256"] = datos.foto_id
    if datos.conteo_id is not None:
        payload["conteo_id"] = str(datos.conteo_id)
    eventos = [
        _evento(
            s,
            id_=uuid.uuid5(NAMESPACE_BODEGA, f"bloqueos:{clave}:{bulto_id}"),
            tipo=TipoEvento.BLOQUEADO,
            actor=actor,
            envio_id=envio_id,
            bulto_id=bulto_id,
            payload=payload,
            hora_dispositivo=datos.hora_dispositivo,
        )
        for bulto_id in elegidos
    ]
    return RetencionOut(envio_id=envio_id, eventos=eventos, retenidos=len(eventos), total_bultos=len(bultos))


# --- desbloquear (D-16, D-17) -----------------------------------------------------------------------------


def desbloquear(s: Session, principal: Principal, *, datos: DesbloqueoIn, clave: str) -> DesbloqueoOut:
    """Libera los bultos retenidos del envío (o solo `bulto_id`) a DISPONIBLE_ASIGNACION.

    Solo superadministrador y coordinador (`envios.desbloquear`, lo exige `registrar_evento`). Sin bultos
    retenidos → NADA_QUE_RETENER (409).
    """
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    cuerpo = datos.model_dump(mode="json", exclude={"hora_dispositivo"})

    def ejecutar() -> dict[str, Any]:
        return _desbloquear(s, actor, datos, clave).model_dump(mode="json")

    respuesta = idempotente(s, ambito=_AMBITO_DESBLOQUEOS, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    return DesbloqueoOut.model_validate(respuesta)


def _desbloquear(s: Session, actor: uuid.UUID, datos: DesbloqueoIn, clave: str) -> DesbloqueoOut:
    _envio(s, datos.envio_id)
    retenidos = [
        b.id
        for b in _bultos(s, datos.envio_id)
        if b.estado == _BLOQUEADO and (datos.bulto_id is None or b.id == datos.bulto_id)
    ]
    omitidos: set[uuid.UUID] = set()
    if datos.bulto_id is None:
        # ME-01: liberar el envío no pone en DISPONIBLE_ASIGNACION una caja que nadie encontró (D-10).
        filas = s.execute(_NO_UBICADOS, {"e": datos.envio_id, "motivo": MOTIVO_NO_UBICADO}).scalars()
        omitidos = {uuid.UUID(str(b)) for b in filas}
        retenidos = [b for b in retenidos if b not in omitidos]
    if not retenidos:
        if omitidos:
            raise NadaQueRetener(
                "Los bultos retenidos del envío son no ubicados en conteo:"
                " libérelos uno a uno desde Retenidos"
            )
        raise NadaQueRetener("El envío no tiene bultos retenidos")
    payload: dict[str, Any] = {"observacion": datos.observacion}
    if datos.zona_id is not None:
        payload["zona_id"] = str(datos.zona_id)
    eventos = [
        _evento(
            s,
            id_=uuid.uuid5(NAMESPACE_BODEGA, f"desbloqueos:{clave}:{bulto_id}"),
            tipo=TipoEvento.DESBLOQUEADO,
            actor=actor,
            envio_id=datos.envio_id,
            bulto_id=bulto_id,
            payload=payload,
            hora_dispositivo=datos.hora_dispositivo,
        )
        for bulto_id in retenidos
    ]
    return DesbloqueoOut(
        envio_id=datos.envio_id,
        eventos=eventos,
        liberados=len(eventos),
        omitidos_no_ubicado=len(omitidos),
        zona=zona_del_envio(s, datos.envio_id),
    )


# --- corregir zona (D-06) ---------------------------------------------------------------------------------


def corregir_zona(
    s: Session, principal: Principal, *, datos: CorreccionZonaIn, clave: str
) -> CorreccionZonaOut:
    """CORRECCION `{motivo, zona_id}` del envío: cambia solo la zona (ADR-028 §2).

    Solo superadministrador y coordinador (`envios.corregir`; bodega → CORRECCION_SIN_PERMISO). La zona la
    valida `registrar_evento` (ZONA_INVALIDA). `hora_dispositivo` no entra en la comparación de idempotencia:
    vale la de la primera vez.
    """
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    cuerpo = datos.model_dump(mode="json", exclude={"hora_dispositivo"})

    def ejecutar() -> dict[str, Any]:
        return _corregir_zona(s, actor, datos, clave).model_dump(mode="json")

    respuesta = idempotente(s, ambito=_AMBITO_CORRECCIONES, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    return CorreccionZonaOut.model_validate(respuesta)


def _corregir_zona(s: Session, actor: uuid.UUID, datos: CorreccionZonaIn, clave: str) -> CorreccionZonaOut:
    envio = _envio(s, datos.envio_id)
    corregible = s.execute(
        _CON_BULTO_CORREGIBLE, {"e": datos.envio_id, "estados": _ZONA_CORREGIBLE}
    ).scalar_one()
    if envio.estado in _TERMINALES or not corregible or envio.zona_id == datos.zona_id:
        raise ZonaNoCorregible()
    evento_id = _evento(
        s,
        id_=uuid.uuid5(NAMESPACE_BODEGA, f"correcciones_zona:{clave}:{datos.envio_id}"),
        tipo=TipoEvento.CORRECCION,
        actor=actor,
        envio_id=datos.envio_id,
        bulto_id=None,
        payload={"motivo": datos.motivo, "zona_id": str(datos.zona_id)},
        hora_dispositivo=datos.hora_dispositivo,
    )
    zona = zona_del_envio(s, datos.envio_id)
    assert zona is not None  # la CORRECCION acaba de fijar una zona activa
    return CorreccionZonaOut(evento_id=evento_id, zona=zona)


# --- foto del bloqueo (D-16, regla 6) ---------------------------------------------------------------------

_CUENTA_DEL_ENVIO = text("select cuenta_id from app.envios where id = :e")
_FOTO_REFERENCIADA = text(
    "select exists (select 1 from app.eventos where envio_id = :e and tipo = 'BLOQUEADO'"
    " and payload->>'foto_sha256' = :f)"
)


def _cuenta_del_envio(s: Session, envio_id: uuid.UUID) -> uuid.UUID:
    cuenta = s.execute(_CUENTA_DEL_ENVIO, {"e": envio_id}).scalar_one_or_none()
    if cuenta is None:
        raise EnvioNoEncontrado(envio_id)
    return uuid.UUID(str(cuenta))


def subir_foto(s: Session, *, envio_id: uuid.UUID, datos: bytes) -> str:
    """Sube un JPEG (≤ 512 KB) a `evidencias/bloqueos/{cuenta del envío}/{sha256}.jpg`; devuelve el sha256.

    Idempotente por contenido (ruta del sha256 y `x-upsert`), como en recepción: reenviar los mismos bytes
    escribe el mismo objeto y devuelve el mismo id.
    """
    cuenta = _cuenta_del_envio(s, envio_id)
    if len(datos) > MAX_BYTES_FOTO:
        raise FotoDemasiadoGrande()
    if not datos.startswith(_FIRMA_JPEG):
        raise FotoInvalida()
    sha256 = hashlib.sha256(datos).hexdigest()
    ruta = ruta_foto(cuenta, sha256, prefijo=PREFIJO_FOTO_BLOQUEO)
    storage.subir(get_settings().storage_bucket_evidencias, ruta, datos, "image/jpeg")
    return sha256


def url_foto(s: Session, *, envio_id: uuid.UUID, sha256: str) -> str:
    """URL firmada (300 s) de una foto que un BLOQUEADO del envío referencia (T-2.5-33); si no, 404
    FOTO_NO_ENCONTRADA aunque el objeto esté en Storage."""
    if not s.execute(_FOTO_REFERENCIADA, {"e": envio_id, "f": sha256}).scalar_one():
        raise FotoNoEncontrada()
    ruta = ruta_foto(_cuenta_del_envio(s, envio_id), sha256, prefijo=PREFIJO_FOTO_BLOQUEO)
    return storage.firmar_lectura(get_settings().storage_bucket_evidencias, ruta, SEGUNDOS_URL_FOTO)
