"""Cómo termina un bulto que salió: recibo con acta firmada o siniestro (fase 4.1, D-11, D-12; ADR-035 §7).

Es lo único que devuelve un bulto al remitente: no hay aceptación tácita. El archivo se sube primero y su
sha256 viaja con el recibo. Lo que salió y no llegó sigue EN_DEVOLUCION, como diferencia, hasta que otro
recibo lo traiga o se declare su siniestro. El siniestro no depende de que haya un recibo: sin esa puerta un
lote perdido completo no terminaría nunca.

El nombre de quien recibió queda solo en `app.recibos_devolucion`: nunca en el evento, la auditoría ni la
idempotencia (T-4.1-37).

Candados: el lote `for update` y después los envíos por id, como en el cierre. Con Storage se habla siempre
sin transacción abierta, porque puede tardar y ocuparía una conexión: `guardar_acta_firmada` y
`registrar_recibo` cierran la suya antes, así que exigen una sesión sin transacción de la ruta.
"""

import hashlib
import uuid
from collections.abc import Sequence
from typing import Final

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente, idempotente_sin_datos
from app.modules.devoluciones import consulta, lotes
from app.modules.devoluciones.errores import (
    ActaFirmadaNoEncontrada,
    ArchivoActaDemasiadoGrande,
    ArchivoActaInvalido,
    BultoNoEstaEnLote,
    BultosCambiaron,
    FechaReciboInvalida,
    ReciboNoEncontrado,
    ReciboNoPermitido,
    SiniestroNoPermitido,
)
from app.modules.devoluciones.esquemas import (
    ActaFirmadaOut,
    BultoImpedimentoOut,
    LoteResumenOut,
    MimeActaFirmada,
    ReciboIn,
    ReciboOut,
    SiniestroIn,
    UrlActaFirmadaOut,
)
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento

MAX_BYTES_FOTO: Final = 512 * 1024
#: Más bajo que el del bucket `actas`, que también guarda los PDF que genera el worker (ADR-035, A3).
MAX_BYTES_PDF: Final = 5 * 1024 * 1024
#: Vigencia de la URL firmada del acta firmada.
SEGUNDOS_URL: Final = 300

# En orden de id, como en el cierre: dos escrituras con envíos en común no se cruzan.
_BLOQUEAR_ENVIOS = text(
    "select id from app.envios where id in (select envio_id from app.lote_devolucion_bultos"
    " where lote_id = :l and bulto_id = any(:b)) order by id for update"
)
_FECHAS = text("select salida_en, clock_timestamp() as ahora from app.lotes_devolucion where id = :l")
# `clock_timestamp()`: con el lote bloqueado, el orden de los recibos es el de su registro.
_INSERTAR = text(
    "insert into app.recibos_devolucion (cuenta_id, lote_id, recibio_nombre, fecha_recibo, archivo_ruta,"
    " archivo_sha256, archivo_mime, registrado_por,"
    " registrado_en)"
    " values (:c, :l, :nombre, :fecha, :ruta, :sha, :mime, :u, clock_timestamp()) returning id"
)
_INSERTAR_BULTOS = text(
    "insert into app.recibo_devolucion_bultos (cuenta_id, recibo_id, lote_id, bulto_id)"
    " select :c, :r, :l, b from unnest(cast(:b as uuid[])) as b"
)
_BULTO = text(
    "select x.envio_id, b.estado::text as estado from app.lote_devolucion_bultos x"
    " join app.bultos b on b.id = x.bulto_id where x.lote_id = :l and x.bulto_id = :b"
)
_RECIBO = text(
    "select r.id, r.lote_id, r.fecha_recibo,"
    " (select count(*) from app.recibo_devolucion_bultos b where b.recibo_id = r.id) as bultos"
    " from app.recibos_devolucion r where r.id = :r"
)
_ARCHIVO = text("select archivo_ruta, archivo_mime from app.recibos_devolucion where id = :r")


# --- el archivo del acta firmada (regla 6, T-4.1-35) ------------------------------------------------------


def _bucket(mime: MimeActaFirmada) -> str:
    cfg = get_settings()
    return cfg.storage_bucket_evidencias if mime == "image/jpeg" else cfg.storage_bucket_actas


def _ruta(cuenta_id: uuid.UUID, sha256: str, mime: MimeActaFirmada) -> str:
    """La arma el servidor con la cuenta del lote y el sha256: un recibo no puede nombrar el de otra."""
    extension = "jpg" if mime == "image/jpeg" else "pdf"
    return f"devoluciones/firmadas/{cuenta_id}/{sha256}.{extension}"


def _reconocer(datos: bytes) -> MimeActaFirmada:
    """El tipo sale de los primeros bytes, nunca del nombre ni del tipo declarado."""
    mime: MimeActaFirmada
    if datos.startswith(b"\xff\xd8\xff"):
        mime, tope = "image/jpeg", MAX_BYTES_FOTO
    elif datos.startswith(b"%PDF-"):
        mime, tope = "application/pdf", MAX_BYTES_PDF
    else:
        raise ArchivoActaInvalido()
    if len(datos) > tope:
        raise ArchivoActaDemasiadoGrande()
    return mime


def _cuenta_del_lote(s: Session, principal: Principal, lote_id: uuid.UUID) -> uuid.UUID:
    """La cuenta del lote, que no cambia (404), y la transacción cerrada."""
    fijar_contexto(s, principal)
    cuenta_id = consulta.resumen(s, lote_id).cuenta_id
    s.commit()
    return cuenta_id


def guardar_acta_firmada(
    s: Session, principal: Principal, *, lote_id: uuid.UUID, datos: bytes
) -> ActaFirmadaOut:
    """Sube el archivo y devuelve su sha256 y su tipo (404; 413; 422 ARCHIVO_INVALIDO). `datos` trae a lo
    sumo `MAX_BYTES_PDF` + 1 bytes."""
    cuenta_id = _cuenta_del_lote(s, principal, lote_id)
    mime = _reconocer(datos)
    sha256 = hashlib.sha256(datos).hexdigest()
    storage.subir(_bucket(mime), _ruta(cuenta_id, sha256, mime), datos, mime)
    return ActaFirmadaOut(archivo_sha256=sha256, archivo_mime=mime)


def url_acta_firmada(s: Session, recibo_id: uuid.UUID) -> UrlActaFirmadaOut:
    """URL firmada (300 s) del archivo del recibo (404)."""
    fila = s.execute(_ARCHIVO, {"r": recibo_id}).one_or_none()
    if fila is None:
        raise ReciboNoEncontrado()
    return UrlActaFirmadaOut(
        url=storage.firmar_lectura(_bucket(fila.archivo_mime), fila.archivo_ruta, SEGUNDOS_URL),
        expira_en_segundos=SEGUNDOS_URL,
        archivo_mime=fila.archivo_mime,
    )


# --- el recibo por bulto (D-11, D-12) ---------------------------------------------------------------------


def registrar_recibo(
    s: Session, principal: Principal, *, lote_id: uuid.UUID, datos: ReciboIn, clave: str
) -> ReciboOut:
    """Registra el recibo y un DEVUELTO por bulto, o nada (404; 409 RECIBO_NO_PERMITIDO o BULTOS_CAMBIARON;
    422 ACTA_FIRMADA_NO_ENCONTRADA o FECHA_RECIBO_INVALIDA). Misma clave: misma respuesta. No
    confirma el recibo."""
    ruta = _ruta(_cuenta_del_lote(s, principal, lote_id), datos.archivo_sha256, datos.archivo_mime)
    if not storage.existe(_bucket(datos.archivo_mime), ruta):
        raise ActaFirmadaNoEncontrada()
    fijar_contexto(s, principal)
    # El lote antes que la clave, como en el cierre: un reenvío simultáneo espera y recibe la misma respuesta.
    lotes.bloquear_lote(s, lote_id)
    recibo, _ = idempotente_sin_datos(
        s,
        ambito="devoluciones.lote.recibo",
        clave=clave,
        cuerpo={"lote_id": str(lote_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: _registrar(s, uuid.UUID(principal.user_id), lote_id, datos, ruta),
        releer=lambda i: _leer(s, i),
    )
    return recibo


def _leer(s: Session, recibo_id: uuid.UUID) -> ReciboOut:
    return ReciboOut.model_validate(dict(s.execute(_RECIBO, {"r": recibo_id}).mappings().one()))


def _bloquear_envios(s: Session, lote_id: uuid.UUID, bultos: Sequence[uuid.UUID]) -> None:
    s.execute(_BLOQUEAR_ENVIOS, {"l": lote_id, "b": list(bultos)})


def _registrar(s: Session, actor: uuid.UUID, lote_id: uuid.UUID, datos: ReciboIn, ruta: str) -> ReciboOut:
    if lotes.bloquear_lote(s, lote_id).estado != "CON_SALIDA":
        raise ReciboNoPermitido()
    pedidos = list(dict.fromkeys(datos.bultos))
    _bloquear_envios(s, lote_id, pedidos)
    # Releído con todo bloqueado: desde aquí nadie cambia estos bultos.
    lote = consulta.resumen(s, lote_id)
    del_lote = {b.bulto_id: b for b in consulta.bultos_del_lote(s, lote_id, lote.estado)}
    if any(b not in del_lote for b in pedidos):
        raise BultoNoEstaEnLote()
    fechas = s.execute(_FECHAS, {"l": lote_id}).one()
    salida, hoy = (h.astimezone(BOGOTA).date() for h in (fechas.salida_en, fechas.ahora))
    if not salida <= datos.fecha_recibo <= hoy:
        raise FechaReciboInvalida()
    recibidos = [del_lote[b] for b in pedidos]
    cambiaron = [
        BultoImpedimentoOut(
            bulto_id=b.bulto_id, guia=b.guia, codigo_mostrado=b.codigo_mostrado, razon="CAMBIO"
        )
        for b in recibidos
        if b.estado_operativo is not EstadoOperativo.EN_DEVOLUCION
    ]
    if cambiaron:
        raise BultosCambiaron(cambiaron)

    recibo_id: uuid.UUID = s.execute(
        _INSERTAR,
        {
            "c": lote.cuenta_id,
            "l": lote_id,
            "nombre": datos.recibio_nombre,
            "fecha": datos.fecha_recibo,
            "ruta": ruta,
            "sha": datos.archivo_sha256,
            "mime": datos.archivo_mime,
            "u": actor,
        },
    ).scalar_one()
    s.execute(_INSERTAR_BULTOS, {"c": lote.cuenta_id, "r": recibo_id, "l": lote_id, "b": pedidos})
    for b in recibidos:
        registrar_evento(
            s,
            EventoNuevo(
                id=uuid.uuid5(lotes.NAMESPACE_DEVOLUCIONES, f"{recibo_id}:{b.bulto_id}"),
                envio_id=b.envio_id,
                bulto_id=b.bulto_id,
                tipo=TipoEvento.DEVUELTO,
                actor_tipo=ActorTipo.USUARIO,
                actor_id=actor,
                # El corte de mes convierte `fecha_recibo` a fecha y la línea de eventos, `recibo_id` a uuid.
                payload={
                    "lote_id": str(lote_id),
                    "lote_numero": lote.numero,
                    "recibo_id": str(recibo_id),
                    "fecha_recibo": datos.fecha_recibo.isoformat(),
                },
            ),
        )
    despues = consulta.resumen(s, lote_id).estado
    auditar(
        s,
        actor_id=actor,
        accion="LOTE_DEVOLUCION_RECIBO",
        objeto=lotes.OBJETO_LOTE,
        objeto_id=lote_id,
        antes={"estado": lote.estado},
        despues={
            "estado": despues,
            "recibo_id": recibo_id,
            "archivo_sha256": datos.archivo_sha256,
            "bultos_recibidos": len(recibidos),
            "bultos_pendientes": len(consulta.pendientes(del_lote.values())) - len(recibidos),
        },
        motivo=None,
    )
    return ReciboOut(id=recibo_id, lote_id=lote_id, fecha_recibo=datos.fecha_recibo, bultos=len(recibidos))


# --- lo que no llegó (D-12) -------------------------------------------------------------------------------


def declarar_siniestro(
    s: Session,
    principal: Principal,
    *,
    lote_id: uuid.UUID,
    bulto_id: uuid.UUID,
    datos: SiniestroIn,
    clave: str,
) -> LoteResumenOut:
    """Declara siniestrado un bulto EN_DEVOLUCION de un lote que salió, haya o no un recibo (404; 409
    SINIESTRO_NO_PERMITIDO). Solo registra el evento: el cargo PERDIDO es de H6 (D-18, C2)."""
    fijar_contexto(s, principal)
    lotes.bloquear_lote(s, lote_id)  # antes que la clave, como en el recibo
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s,
        ambito="devoluciones.lote.siniestro",
        clave=clave,
        cuerpo={"lote_id": str(lote_id), "bulto_id": str(bulto_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: _siniestrar(s, actor, lote_id, bulto_id, datos).model_dump(mode="json"),
    )
    return LoteResumenOut.model_validate(respuesta)


def _siniestrar(
    s: Session, actor: uuid.UUID, lote_id: uuid.UUID, bulto_id: uuid.UUID, datos: SiniestroIn
) -> LoteResumenOut:
    _bloquear_envios(s, lote_id, [bulto_id])
    lote = consulta.resumen(s, lote_id)
    bulto = s.execute(_BULTO, {"l": lote_id, "b": bulto_id}).one_or_none()
    if bulto is None:
        raise BultoNoEstaEnLote()
    if lote.estado not in consulta.ESTADOS_POR_RECIBIR or bulto.estado != "EN_DEVOLUCION":
        raise SiniestroNoPermitido()
    valor = format(datos.valor_cobrado, "f")  # sin notación científica
    registrar_evento(
        s,
        EventoNuevo(
            id=uuid.uuid5(lotes.NAMESPACE_DEVOLUCIONES, f"{lote_id}:{bulto_id}:siniestro"),
            envio_id=bulto.envio_id,
            bulto_id=bulto_id,
            tipo=TipoEvento.SINIESTRO,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=actor,
            payload={"valor_cobrado": valor, "soporte": datos.motivo},
        ),
    )
    despues = consulta.resumen(s, lote_id)
    # Sin el motivo: queda solo en el evento.
    auditar(
        s,
        actor_id=actor,
        accion="LOTE_DEVOLUCION_SINIESTRO",
        objeto=lotes.OBJETO_LOTE,
        objeto_id=lote_id,
        antes={"estado": lote.estado},
        despues={"estado": despues.estado, "bulto_id": bulto_id, "valor_cobrado": valor},
        motivo=None,
    )
    return despues
