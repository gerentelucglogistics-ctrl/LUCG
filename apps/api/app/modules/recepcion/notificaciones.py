"""Notificaciones por correo (ADR-025): la del acta de recepción (D-12, D-13 de 2.3), la del lote de
devolución (fase 4.1, D-13; ADR-035 §8) y la del reporte diario (fase 4.2, ADR-036 §6). Comparten la cola, el
envío y los reintentos.

Cada fila de app.notificaciones tiene un solo origen: un acta, un lote o un reporte. La del acta se crea en la
transacción del cierre (`crear_notificacion`); la del lote, en la que registra su salida o lo deja listo para
recoger (`crear_notificacion_lote`); la del reporte, en la que lo emite (`crear_notificacion_reporte`). El
worker la envía (`enviar`) con su adjunto (PDF, o el Excel guardado del reporte, comprobado contra su sha256)
por el transporte de `app.core.correo`, con la clave = id de la notificación (el proveedor no envía dos veces
la misma clave).

Solo la del acta de recepción arranca un plazo: al quedar ENVIADA, en la misma transacción,
`vence_en = enviada_en + 24 horas corridas` (D-12). Las demás son informativas, sin aceptación tácita.
Destinatarios: los correos de notificación de la cuenta o, si no hay, los de sus administradores activos.

El correo lleva solo referencias de la relación (o el número del lote) y totales
(docs/legal/datos-personales.md): el detalle por bulto o por guía va en el adjunto. Los textos variables se
limpian de caracteres de control (asunto sin inyección de cabeceras) y se escapan en el html.
"""

import hashlib
import unicodedata
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from html import escape
from typing import Any

import sentry_sdk
from sqlalchemy import Row, TextClause, text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.auditoria import auditar
from app.core.config import get_settings
from app.core.correo import (
    Adjunto,
    CorreoNoConfigurado,
    CorreoRechazado,
    CorreoSinConfirmar,
    Mensaje,
    ProveedorCorreoNoDisponible,
    TransporteCorreo,
)
from app.core.db import fijar_contexto
from app.modules.envios.plazos import BOGOTA
from app.modules.recepcion.errores import ActaNoEncontrada, NotificacionYaEnviada, SinDestinatarios
from app.modules.reportes.errores import IntegridadReporte, ReporteNoEncontrado, ReporteSinContenido

#: Plazo de aceptación tácita: 24 horas corridas (no hábiles) desde la notificación enviada (D-12).
PLAZO_ACEPTACION = timedelta(hours=24)
#: Espera en minutos antes de cada reintento por proveedor no disponible (intentos 1..5).
ESPERAS = (1, 5, 15, 60, 60)
#: Al sexto intento fallido la notificación queda FALLIDA con el código del error.
MAX_INTENTOS = len(ESPERAS) + 1
OBJETO_ACTA = "acta_recepcion"
#: El mismo de `devoluciones.lotes`, que no se puede importar desde aquí sin un ciclo.
OBJETO_LOTE = "lote_devolucion"
OBJETO_REPORTE = "reporte_diario"

_CORREOS_CUENTA = text("select correos_notificacion from app.cuentas where id = :c")
_CORREOS_ADMINISTRADORES = text("select * from app.correos_administradores(:c)")
_INSERTAR = text(
    "insert into app.notificaciones"
    " (cuenta_id, acta_id, lote_devolucion_id, reporte_diario_id, estado, destinatarios, codigo_error)"
    " values (:c, :a, :l, :r, :e, :d, :err) returning id"
)
# Primero se bloquea la fila y después se lee su documento: el acta, el lote o el reporte.
_BLOQUEAR = text(
    "select estado, destinatarios, intentos, acta_id, lote_devolucion_id, reporte_diario_id,"
    " primer_intento_en from app.notificaciones where id = :id for update"
)
_ACTA = text(
    "select a.numero, a.tipo, a.contenido, a.pdf_ruta as ruta, c.nombre as cuenta from app.actas_recepcion a"
    " join app.cuentas c on c.id = a.cuenta_id where a.id = :id"
)
_LOTE = text("select contenido, modalidad, pdf_ruta as ruta from app.lotes_devolucion where id = :id")
_REPORTE = text(
    "select contenido, xlsx_ruta as ruta, xlsx_sha256 as sha256 from app.reportes_diarios where id = :id"
)
_ENVIADA = text(
    "update app.notificaciones set estado = 'ENVIADA', enviada_en = :ahora, proveedor_id = :p,"
    " intentos = intentos + 1, siguiente_intento_en = null, codigo_error = null where id = :id"
)
_ENVIADA_SIN_CONFIRMAR = text(
    "update app.notificaciones set estado = 'ENVIADA', enviada_en = :ahora, proveedor_id = null,"
    " intentos = intentos + 1, siguiente_intento_en = null, codigo_error = :e where id = :id"
)
# El trigger del acta no deja cambiar vence_en una vez fijado: solo se fija si aún es null.
_ARRANCAR_PLAZO = text("update app.actas_recepcion set vence_en = :v where id = :a and vence_en is null")
# Se fija una sola vez (trigger de la migración 0016): el plazo que anuncia el correo sale de aquí.
_PRIMER_INTENTO = text(
    "update app.notificaciones set primer_intento_en = :ahora where id = :id and primer_intento_en is null"
)
_EN_ESPERA = text("update app.notificaciones set codigo_error = :e where id = :id")
_REINTENTO = text(
    "update app.notificaciones set intentos = :n, codigo_error = :e, siguiente_intento_en = :t where id = :id"
)
_FALLIDA = text(
    "update app.notificaciones set estado = 'FALLIDA', intentos = :n, codigo_error = :e,"
    " siguiente_intento_en = null where id = :id"
)
_PENDIENTES = text(
    "select id from app.notificaciones where estado = 'PENDIENTE'"
    " and (siguiente_intento_en is null or siguiente_intento_en <= :ahora)"
    " order by coalesce(siguiente_intento_en, creado_en), id"
)
_BLOQUEAR_ACTA = text("select cuenta_id from app.actas_recepcion where id = :a for update")
_NOTIFICACIONES_ACTA = text("select id, estado from app.notificaciones where acta_id = :a")
_CUENTA_LOTE = text("select cuenta_id from app.lotes_devolucion where id = :l for update")
_NOTIFICACIONES_LOTE = text("select id, estado from app.notificaciones where lote_devolucion_id = :l")
_BLOQUEAR_REPORTE = text("select cuenta_id, con_contenido from app.reportes_diarios where id = :r for update")
_NOTIFICACIONES_REPORTE = text("select id, estado from app.notificaciones where reporte_diario_id = :r")


def destinatarios(s: Session, cuenta_id: uuid.UUID) -> tuple[str, ...]:
    """Correos de notificación de la cuenta; si no tiene, los de sus administradores ACTIVOS (D-13)."""
    propios = s.execute(_CORREOS_CUENTA, {"c": cuenta_id}).scalar_one_or_none()
    if propios:
        return tuple(propios)
    return tuple(s.execute(_CORREOS_ADMINISTRADORES, {"c": cuenta_id}).scalars())


def _insertar(
    s: Session,
    cuenta_id: uuid.UUID,
    para: Sequence[str],
    *,
    acta_id: uuid.UUID | None = None,
    lote_id: uuid.UUID | None = None,
    reporte_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """PENDIENTE, o FALLIDA con SIN_DESTINATARIOS si no hay a quién."""
    estado, error = ("PENDIENTE", None) if para else ("FALLIDA", "SIN_DESTINATARIOS")
    origen = {"a": acta_id, "l": lote_id, "r": reporte_id}
    nid = s.execute(
        _INSERTAR, {"c": cuenta_id, **origen, "e": estado, "d": list(para), "err": error}
    ).scalar_one()
    return uuid.UUID(str(nid))


def crear_notificacion(s: Session, *, acta_id: uuid.UUID, cuenta_id: uuid.UUID) -> uuid.UUID:
    """Notificación PENDIENTE del acta, o FALLIDA con SIN_DESTINATARIOS si la cuenta no tiene a quién avisar
    (el acta queda EMITIDA sin plazo). No confirma: va en la transacción del cierre."""
    return _insertar(s, cuenta_id, destinatarios(s, cuenta_id), acta_id=acta_id)


def crear_notificacion_lote(s: Session, *, lote_id: uuid.UUID, cuenta_id: uuid.UUID) -> uuid.UUID:
    """Como `crear_notificacion`, del lote que sale o queda listo para recoger. No confirma: va en la
    transacción que lo registra."""
    return _insertar(s, cuenta_id, destinatarios(s, cuenta_id), lote_id=lote_id)


def crear_notificacion_reporte(s: Session, *, reporte_id: uuid.UUID, cuenta_id: uuid.UUID) -> uuid.UUID:
    """Como `crear_notificacion`, del reporte diario con contenido. No confirma: va en la transacción que lo
    emite."""
    return _insertar(s, cuenta_id, destinatarios(s, cuenta_id), reporte_id=reporte_id)


# --- envío --------------------------------------------------------------------------------------------


def enviar(
    s: Session, notificacion_id: uuid.UUID, *, transporte: TransporteCorreo | None, ahora: datetime
) -> str | None:
    """Intenta enviar la notificación y confirma; devuelve su estado (None si no existe: no-op).

    Solo una PENDIENTE se envía (bloqueada con FOR UPDATE): ENVIADA o FALLIDA no vuelven a salir. Si es de un
    acta de recepción, al quedar ENVIADA arranca su plazo en la misma transacción. Proveedor o Storage no
    disponibles cuentan un intento con espera creciente hasta MAX_INTENTOS; un rechazo la deja FALLIDA; sin
    adjunto todavía, sin transporte o sin configuración sigue PENDIENTE sin contar intento. El Excel de un
    reporte que no coincide con su sha256 no se envía: queda FALLIDA con INTEGRIDAD_REPORTE.

    El cuerpo es el mismo en todos los intentos (HI-02): el plazo que anuncia sale de `primer_intento_en`,
    que se fija y se confirma antes del primer envío real. Si el proveedor responde que la clave ya se usó con
    otro cuerpo (CorreoSinConfirmar), el correo pudo salir: queda ENVIADA con ese código y el plazo del acta
    corre desde ahora.
    """
    fijar_contexto(s, None)
    f = _bloquear(s, notificacion_id)
    estado = None if f is None else _intentar(s, notificacion_id, f, transporte, ahora)
    s.commit()
    return estado


def _bloquear(s: Session, nid: uuid.UUID) -> Mapping[str, Any] | None:
    """La notificación bloqueada, junto con los datos de su documento (None si no existe)."""
    n = s.execute(_BLOQUEAR, {"id": nid}).mappings().first()
    if n is None:
        return None
    origen = _origen(n)
    return {**n, **s.execute(origen.consulta, {"id": n[origen.columna]}).mappings().one()}


def _fijar_primer_intento(s: Session, nid: uuid.UUID, ahora: datetime) -> Mapping[str, Any] | None:
    """Fija `primer_intento_en`, lo confirma y vuelve a bloquear la notificación (None si ya no está)."""
    s.execute(_PRIMER_INTENTO, {"id": nid, "ahora": ahora})
    s.commit()
    fijar_contexto(s, None)
    return _bloquear(s, nid)


def _arrancar_plazo(s: Session, f: Mapping[str, Any], ahora: datetime) -> None:
    """Solo el correo del acta de recepción arranca un plazo: los demás son informativos (D-13, T-4.1-32)."""
    if f["acta_id"] is not None:
        s.execute(_ARRANCAR_PLAZO, {"a": f["acta_id"], "v": ahora + PLAZO_ACEPTACION})


def _intentar(
    s: Session,
    nid: uuid.UUID,
    f: Mapping[str, Any],
    transporte: TransporteCorreo | None,
    ahora: datetime,
) -> str:
    if f["estado"] != "PENDIENTE":
        return str(f["estado"])
    if transporte is None:
        return _en_espera(s, nid, "CORREO_DESACTIVADO")
    if f["ruta"] is None:
        return "PENDIENTE"  # el job del documento aún no generó el adjunto
    origen = _origen(f)
    try:
        datos = storage.descargar(origen.bucket(), f["ruta"])
        if f.get("sha256") and hashlib.sha256(datos).hexdigest() != f["sha256"]:
            return _no_integro(s, nid, f["intentos"] + 1)
        if f["primer_intento_en"] is None:
            # Se confirma antes de enviar: si falla el commit de después, el reintento lleva el mismo cuerpo.
            bloqueada = _fijar_primer_intento(s, nid, ahora)
            if bloqueada is None or bloqueada["estado"] != "PENDIENTE":
                return "PENDIENTE" if bloqueada is None else str(bloqueada["estado"])
            f = bloqueada
        proveedor_id = transporte.enviar(origen.redactar(f, datos), clave=str(nid))
    except storage.ObjetoNoEncontrado:
        return "PENDIENTE"
    except (storage.StorageNoConfigurado, CorreoNoConfigurado) as e:
        return _en_espera(s, nid, e.codigo)
    except (storage.StorageNoDisponible, ProveedorCorreoNoDisponible) as e:
        return _reintentar(s, nid, f["intentos"] + 1, e.codigo, ahora)
    except CorreoRechazado as e:
        s.execute(_FALLIDA, {"id": nid, "n": f["intentos"] + 1, "e": e.codigo})
        return "FALLIDA"
    except CorreoSinConfirmar as e:
        s.execute(_ENVIADA_SIN_CONFIRMAR, {"id": nid, "ahora": ahora, "e": e.codigo})
        _arrancar_plazo(s, f, ahora)
        sentry_sdk.capture_message(
            f"{origen.que} enviada sin confirmar (clave ya usada)",
            level="warning",
            tags={"notificacion_id": str(nid)},
        )
        return "ENVIADA"
    s.execute(_ENVIADA, {"id": nid, "ahora": ahora, "p": proveedor_id})
    _arrancar_plazo(s, f, ahora)
    return "ENVIADA"


def _no_integro(s: Session, nid: uuid.UUID, intentos: int) -> str:
    """El archivo de Storage ya no es el que se guardó (T-4.2-32): no sale. Sentry, solo con el id."""
    s.execute(_FALLIDA, {"id": nid, "n": intentos, "e": IntegridadReporte().codigo})
    sentry_sdk.capture_message(
        "reportes: el Excel guardado no coincide con su huella",
        level="error",
        tags={"notificacion_id": str(nid)},
    )
    return "FALLIDA"


def _en_espera(s: Session, nid: uuid.UUID, codigo: str) -> str:
    s.execute(_EN_ESPERA, {"id": nid, "e": codigo})
    return "PENDIENTE"


def _reintentar(s: Session, nid: uuid.UUID, intentos: int, codigo: str, ahora: datetime) -> str:
    if intentos >= MAX_INTENTOS:
        s.execute(_FALLIDA, {"id": nid, "n": intentos, "e": codigo})
        return "FALLIDA"
    espera = timedelta(minutes=ESPERAS[intentos - 1])
    s.execute(_REINTENTO, {"id": nid, "n": intentos, "e": codigo, "t": ahora + espera})
    return "PENDIENTE"


# --- mensaje ------------------------------------------------------------------------------------------


def limpio(valor: str) -> str:
    """Sin caracteres de control ni saltos (Cc, Cf, ...): una sola línea con espacios simples."""
    return " ".join("".join(" " if unicodedata.category(c)[0] == "C" else c for c in valor).split())


def _hora_bogota(t: datetime) -> str:
    return t.astimezone(BOGOTA).strftime("%d/%m/%Y %H:%M")


@dataclass(frozen=True)
class Bloque:
    """Un párrafo ya armado en sus dos formas (la tabla de totales). Quien lo crea escapa su html."""

    texto: str
    html: str


def armar_correo(
    para: Sequence[str], asunto: str, parrafos: Sequence[str | Bloque], adjunto: Adjunto
) -> Mensaje:
    """El correo en texto y html, con la firma y el adjunto. Los párrafos sueltos se escapan aquí."""
    bloques = [
        p if isinstance(p, Bloque) else Bloque(p, f"<p>{escape(p)}</p>")
        for p in (*parrafos, "LUCG LOGISTICS")
    ]
    return Mensaje(
        para=tuple(para),
        asunto=asunto,
        texto="\n\n".join(b.texto for b in bloques) + "\n",
        html="".join(b.html for b in bloques),
        adjuntos=(adjunto,),
    )


def _pdf(nombre: str, datos: bytes) -> Adjunto:
    return Adjunto(nombre=nombre, datos=datos, mime="application/pdf")


def _mensaje(f: Mapping[str, Any], pdf: bytes) -> Mensaje:
    """Determinista por notificación: el plazo anunciado sale de `primer_intento_en` (HI-02)."""
    contenido = f["contenido"]
    relacion, totales = contenido["relacion"], contenido["totales"]
    numero, tipo = int(f["numero"]), str(f["tipo"]).lower()
    cuenta = limpio(str(f["cuenta"]))
    archivo = limpio(str(relacion["nombre_archivo"]))
    anunciada = date.fromisoformat(relacion["fecha_anunciada"]).strftime("%d/%m/%Y")
    vence = _hora_bogota(f["primer_intento_en"] + PLAZO_ACEPTACION)
    parrafos = (
        f"Le enviamos el acta de recepción n.º {numero} ({tipo}) de {cuenta}, de la relación de llegada"
        f" «{archivo}» anunciada para el {anunciada}. El acta va adjunta en PDF.",
        f"Esperados: {totales['esperados']} · Recibidos: {totales['recibidos']} · Faltantes:"
        f" {totales['faltantes']} · Sobrantes: {totales['sobrantes']} · Dañados: {totales['danados']}",
        f"Tiene 24 horas desde este correo, hasta el {vence} (hora de Colombia), para objetar el acta"
        " respondiendo este correo. Si no recibimos su respuesta en ese plazo, el acta queda aceptada.",
    )
    asunto = f"LUCG · Acta de recepción n.º {numero} ({tipo}) · {cuenta}"
    return armar_correo(f["destinatarios"], asunto, parrafos, _pdf(f"acta-{numero}.pdf", pdf))


def _contar(n: int, palabra: str) -> str:
    return f"{n} {palabra}" if n == 1 else f"{n} {palabra}s"


def _mensaje_lote(f: Mapping[str, Any], pdf: bytes) -> Mensaje:
    """Determinista por lote: todo sale del contenido congelado, y la modalidad no cambia una vez fijada. Sin
    plazos, guías ni destinatarios de los envíos (D-13).

    Cuando la cuenta recoge, el correo puede salir después de la recogida (reenvío o proveedor caído).
    El texto sirve en los dos momentos y no mira la salida: si cambiara entre intentos, la misma clave
    llevaría otro cuerpo (HI-02)."""
    contenido = f["contenido"]
    numero, totales = int(contenido["numero"]), contenido["totales"]
    cuenta = limpio(str(contenido["cuenta"]["nombre"]))
    devolucion = f"devolución n.º {numero} de {cuenta}"
    cuanto = f"con {_contar(totales['bultos'], 'bulto')} de {_contar(totales['envios'], 'envío')}"
    if f["modalidad"] == "CUENTA_RECOGE":
        parrafo = (
            f"La {devolucion}, {cuanto}, quedó lista para recoger en la bodega de LUCG. El acta va adjunta"
            " en PDF. Si ya la recogió, este correo es solo para enviarle el acta."
        )
    else:
        parrafo = (
            f"Le informamos que salió la {devolucion}, {cuanto}. El acta va adjunta en PDF. Por favor"
            " devuélvanos el acta firmada al recibir."
        )
    asunto = f"LUCG · Devolución n.º {numero} · {cuenta}"
    return armar_correo(f["destinatarios"], asunto, (parrafo,), _pdf(f"acta-devolucion-{numero}.pdf", pdf))


def _mensaje_reporte(f: Mapping[str, Any], datos: bytes) -> Mensaje:
    # Importe diferido: `reportes` importa este módulo, no al revés.
    from app.modules.reportes.correo_diario import mensaje_diario

    return mensaje_diario(f["contenido"], f["destinatarios"], datos)


# --- origen -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Origen:
    """Lo que cambia según de qué es la notificación."""

    columna: str
    consulta: TextClause  # da `ruta` (y `sha256` si el adjunto se comprueba) y lo que lee `redactar`
    bucket: Callable[[], str]
    redactar: Callable[[Mapping[str, Any], bytes], Mensaje]
    que: str  # para Sentry


def _bucket_actas() -> str:
    return get_settings().storage_bucket_actas


def _bucket_reportes() -> str:
    return get_settings().storage_bucket_reportes


_ORIGENES = (
    _Origen("acta_id", _ACTA, _bucket_actas, _mensaje, "recepcion: notificación del acta"),
    _Origen("lote_devolucion_id", _LOTE, _bucket_actas, _mensaje_lote, "devoluciones: notificación del lote"),
    _Origen(
        "reporte_diario_id", _REPORTE, _bucket_reportes, _mensaje_reporte, "reportes: correo del reporte"
    ),
)


def _origen(n: Mapping[Any, Any]) -> _Origen:
    """La base garantiza uno y solo uno (`notificaciones_origen`)."""
    return next(o for o in _ORIGENES if n[o.columna] is not None)


# --- reintentos y reenvío -----------------------------------------------------------------------------


def reintentar_pendientes(s: Session, *, ahora: datetime) -> list[uuid.UUID]:
    """Ids de las PENDIENTE cuya espera ya pasó (o sin espera), para encolar `enviar`. No confirma."""
    fijar_contexto(s, None)
    return [uuid.UUID(str(i)) for i in s.execute(_PENDIENTES, {"ahora": ahora}).scalars()]


def reenviar(s: Session, acta_id: uuid.UUID, *, actor_id: uuid.UUID, ahora: datetime) -> uuid.UUID:
    """Notificación nueva del acta cuyas notificaciones fallaron todas, con auditoría; no confirma.

    409 NOTIFICACION_YA_ENVIADA si alguna salió; si hay una PENDIENTE en curso la devuelve sin crear otra;
    409 SIN_DESTINATARIOS si la cuenta sigue sin a quién avisar; 404 si el acta no existe o no es visible.
    """
    cuenta_id = s.execute(_BLOQUEAR_ACTA, {"a": acta_id}).scalar_one_or_none()
    if cuenta_id is None:
        raise ActaNoEncontrada()
    previas = s.execute(_NOTIFICACIONES_ACTA, {"a": acta_id}).all()
    return _reenviar(
        s,
        cuenta_id,
        previas,
        acta_id=acta_id,
        accion="ACTA_NOTIFICACION_REENVIADA",
        objeto=OBJETO_ACTA,
        objeto_id=acta_id,
        actor_id=actor_id,
        ahora=ahora,
    )


def reenviar_lote(s: Session, lote_id: uuid.UUID, *, actor_id: uuid.UUID, ahora: datetime) -> uuid.UUID:
    """`reenviar` para el correo de un lote. Quien llama ya comprobó que el lote existe y que salió o quedó
    listo para recoger (`devoluciones.salida.reenviar_correo`)."""
    cuenta_id = s.execute(_CUENTA_LOTE, {"l": lote_id}).scalar_one()
    previas = s.execute(_NOTIFICACIONES_LOTE, {"l": lote_id}).all()
    return _reenviar(
        s,
        cuenta_id,
        previas,
        lote_id=lote_id,
        accion="LOTE_DEVOLUCION_NOTIFICACION_REENVIADA",
        objeto=OBJETO_LOTE,
        objeto_id=lote_id,
        actor_id=actor_id,
        ahora=ahora,
    )


def reenviar_reporte(s: Session, reporte_id: uuid.UUID, *, actor_id: uuid.UUID, ahora: datetime) -> uuid.UUID:
    """`reenviar` para el correo de un reporte diario, que también se repite si ya salió (D-05): el mismo
    contenido y el mismo Excel, a los destinatarios de hoy. 404 REPORTE_NO_ENCONTRADO; 409
    REPORTE_SIN_CONTENIDO o SIN_DESTINATARIOS; no confirma."""
    reporte = s.execute(_BLOQUEAR_REPORTE, {"r": reporte_id}).one_or_none()
    if reporte is None:
        raise ReporteNoEncontrado()
    if not reporte.con_contenido:
        raise ReporteSinContenido()
    previas = s.execute(_NOTIFICACIONES_REPORTE, {"r": reporte_id}).all()
    return _reenviar(
        s,
        reporte.cuenta_id,
        previas,
        reporte_id=reporte_id,
        repite_enviada=True,
        accion="REPORTE_DIARIO_REENVIADO",
        objeto=OBJETO_REPORTE,
        objeto_id=reporte_id,
        actor_id=actor_id,
        ahora=ahora,
    )


def _reenviar(
    s: Session,
    cuenta_id: uuid.UUID,
    previas: Sequence[Row[Any]],
    *,
    acta_id: uuid.UUID | None = None,
    lote_id: uuid.UUID | None = None,
    reporte_id: uuid.UUID | None = None,
    repite_enviada: bool = False,
    accion: str,
    objeto: str,
    objeto_id: uuid.UUID,
    actor_id: uuid.UUID,
    ahora: datetime,
) -> uuid.UUID:
    """La regla del reenvío, con el documento ya bloqueado y sus notificaciones leídas. Solo el reporte
    diario repite uno que ya salió (`repite_enviada`)."""
    enviadas = sum(p.estado == "ENVIADA" for p in previas)
    if enviadas and not repite_enviada:
        raise NotificacionYaEnviada()
    en_curso = next((p.id for p in previas if p.estado == "PENDIENTE"), None)
    if en_curso is not None:
        return uuid.UUID(str(en_curso))
    para = destinatarios(s, cuenta_id)
    if not para:
        raise SinDestinatarios()
    nid = _insertar(s, cuenta_id, para, acta_id=acta_id, lote_id=lote_id, reporte_id=reporte_id)
    antes = {"notificaciones_fallidas": sum(p.estado == "FALLIDA" for p in previas)}
    if repite_enviada:
        antes["notificaciones_enviadas"] = enviadas
    auditar(
        s,
        actor_id=actor_id,
        accion=accion,
        objeto=objeto,
        objeto_id=objeto_id,
        antes=antes,
        despues={"notificacion_id": str(nid), "destinatarios": len(para), "solicitada_en": ahora},
        motivo=None,
    )
    return nid
