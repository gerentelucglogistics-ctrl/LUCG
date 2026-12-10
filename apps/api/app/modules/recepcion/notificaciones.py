"""Notificación del acta de recepción por correo (D-12, D-13, ADR-025).

Cada acta tiene una fila en app.notificaciones creada en la transacción del cierre (`crear_notificacion`). El
worker la envía (`enviar`) con el PDF adjunto por el transporte de `app.core.correo`, con la clave = id de la
notificación (el proveedor no envía dos veces la misma clave). Solo al quedar ENVIADA, en la misma
transacción, arranca el plazo de aceptación tácita: `vence_en = enviada_en + 24 horas corridas` (D-12).
Destinatarios: los correos de notificación de la cuenta o, si no hay, los de sus administradores activos.

El correo lleva solo referencias de la relación y totales (docs/legal/datos-personales.md): el detalle por
bulto va en el PDF. Los textos variables se limpian de caracteres de control (asunto sin inyección de
cabeceras) y se escapan en el html.
"""

import unicodedata
import uuid
from datetime import date, datetime, timedelta
from html import escape

import sentry_sdk
from sqlalchemy import RowMapping, text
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

#: Plazo de aceptación tácita: 24 horas corridas (no hábiles) desde la notificación enviada (D-12).
PLAZO_ACEPTACION = timedelta(hours=24)
#: Espera en minutos antes de cada reintento por proveedor no disponible (intentos 1..5).
ESPERAS = (1, 5, 15, 60, 60)
#: Al sexto intento fallido la notificación queda FALLIDA con el código del error.
MAX_INTENTOS = len(ESPERAS) + 1
OBJETO_ACTA = "acta_recepcion"

_CORREOS_CUENTA = text("select correos_notificacion from app.cuentas where id = :c")
_CORREOS_ADMINISTRADORES = text("select * from app.correos_administradores(:c)")
_INSERTAR = text(
    "insert into app.notificaciones (cuenta_id, acta_id, estado, destinatarios, codigo_error)"
    " values (:c, :a, :e, :d, :err) returning id"
)
_BLOQUEAR = text(
    "select n.estado, n.destinatarios, n.intentos, n.acta_id, n.primer_intento_en, a.numero, a.tipo,"
    " a.contenido, a.pdf_ruta, c.nombre as cuenta"
    " from app.notificaciones n"
    " join app.actas_recepcion a on a.id = n.acta_id"
    " join app.cuentas c on c.id = n.cuenta_id"
    " where n.id = :id for update of n"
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


def destinatarios(s: Session, cuenta_id: uuid.UUID) -> tuple[str, ...]:
    """Correos de notificación de la cuenta; si no tiene, los de sus administradores ACTIVOS (D-13)."""
    propios = s.execute(_CORREOS_CUENTA, {"c": cuenta_id}).scalar_one_or_none()
    if propios:
        return tuple(propios)
    return tuple(s.execute(_CORREOS_ADMINISTRADORES, {"c": cuenta_id}).scalars())


def crear_notificacion(s: Session, *, acta_id: uuid.UUID, cuenta_id: uuid.UUID) -> uuid.UUID:
    """Notificación PENDIENTE del acta, o FALLIDA con SIN_DESTINATARIOS si la cuenta no tiene a quién avisar
    (el acta queda EMITIDA sin plazo). No confirma: va en la transacción del cierre."""
    para = destinatarios(s, cuenta_id)
    estado, error = ("PENDIENTE", None) if para else ("FALLIDA", "SIN_DESTINATARIOS")
    nid = s.execute(
        _INSERTAR, {"c": cuenta_id, "a": acta_id, "e": estado, "d": list(para), "err": error}
    ).scalar_one()
    return uuid.UUID(str(nid))


# --- envío --------------------------------------------------------------------------------------------


def enviar(
    s: Session, notificacion_id: uuid.UUID, *, transporte: TransporteCorreo | None, ahora: datetime
) -> str | None:
    """Intenta enviar la notificación y confirma; devuelve su estado (None si no existe: no-op).

    Solo una PENDIENTE se envía (bloqueada con FOR UPDATE): ENVIADA o FALLIDA no vuelven a salir. Al quedar
    ENVIADA arranca el plazo del acta en la misma transacción. Proveedor o Storage no disponibles cuentan un
    intento con espera creciente hasta MAX_INTENTOS; un rechazo la deja FALLIDA; sin PDF todavía, sin
    transporte o sin configuración sigue PENDIENTE sin contar intento.

    El cuerpo es el mismo en todos los intentos (HI-02): el plazo que anuncia sale de `primer_intento_en`,
    que se fija y se confirma antes del primer envío real. Si el proveedor responde que la clave ya se usó con
    otro cuerpo (CorreoSinConfirmar), el correo pudo salir: queda ENVIADA con ese código y el plazo corre
    desde ahora.
    """
    fijar_contexto(s, None)
    f = s.execute(_BLOQUEAR, {"id": notificacion_id}).mappings().first()
    estado = None if f is None else _intentar(s, notificacion_id, f, transporte, ahora)
    s.commit()
    return estado


def _fijar_primer_intento(s: Session, nid: uuid.UUID, ahora: datetime) -> RowMapping | None:
    """Fija `primer_intento_en`, lo confirma y vuelve a bloquear la notificación (None si ya no está)."""
    s.execute(_PRIMER_INTENTO, {"id": nid, "ahora": ahora})
    s.commit()
    fijar_contexto(s, None)
    return s.execute(_BLOQUEAR, {"id": nid}).mappings().first()


def _intentar(
    s: Session,
    nid: uuid.UUID,
    f: RowMapping,
    transporte: TransporteCorreo | None,
    ahora: datetime,
) -> str:
    if f["estado"] != "PENDIENTE":
        return str(f["estado"])
    if transporte is None:
        return _en_espera(s, nid, "CORREO_DESACTIVADO")
    if f["pdf_ruta"] is None:
        return "PENDIENTE"  # el job del acta aún no generó el PDF
    try:
        pdf = storage.descargar(get_settings().storage_bucket_actas, f["pdf_ruta"])
        if f["primer_intento_en"] is None:
            # Se confirma antes de enviar: si falla el commit de después, el reintento lleva el mismo cuerpo.
            bloqueada = _fijar_primer_intento(s, nid, ahora)
            if bloqueada is None or bloqueada["estado"] != "PENDIENTE":
                return "PENDIENTE" if bloqueada is None else str(bloqueada["estado"])
            f = bloqueada
        proveedor_id = transporte.enviar(_mensaje(f, pdf), clave=str(nid))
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
        s.execute(_ARRANCAR_PLAZO, {"a": f["acta_id"], "v": ahora + PLAZO_ACEPTACION})
        sentry_sdk.capture_message(
            "recepcion: notificación del acta enviada sin confirmar (clave ya usada)",
            level="warning",
            tags={"notificacion_id": str(nid)},
        )
        return "ENVIADA"
    s.execute(_ENVIADA, {"id": nid, "ahora": ahora, "p": proveedor_id})
    s.execute(_ARRANCAR_PLAZO, {"a": f["acta_id"], "v": ahora + PLAZO_ACEPTACION})
    return "ENVIADA"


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


def _limpio(valor: str) -> str:
    """Sin caracteres de control ni saltos (Cc, Cf, ...): una sola línea con espacios simples."""
    return " ".join("".join(" " if unicodedata.category(c)[0] == "C" else c for c in valor).split())


def _hora_bogota(t: datetime) -> str:
    return t.astimezone(BOGOTA).strftime("%d/%m/%Y %H:%M")


def _mensaje(f: RowMapping, pdf: bytes) -> Mensaje:
    """Determinista por notificación: el plazo anunciado sale de `primer_intento_en` (HI-02)."""
    contenido = f["contenido"]
    relacion, totales = contenido["relacion"], contenido["totales"]
    numero, tipo = int(f["numero"]), str(f["tipo"]).lower()
    cuenta = _limpio(str(f["cuenta"]))
    archivo = _limpio(str(relacion["nombre_archivo"]))
    anunciada = date.fromisoformat(relacion["fecha_anunciada"]).strftime("%d/%m/%Y")
    vence = _hora_bogota(f["primer_intento_en"] + PLAZO_ACEPTACION)
    parrafos = (
        f"Le enviamos el acta de recepción n.º {numero} ({tipo}) de {cuenta}, de la relación de llegada"
        f" «{archivo}» anunciada para el {anunciada}. El acta va adjunta en PDF.",
        f"Esperados: {totales['esperados']} · Recibidos: {totales['recibidos']} · Faltantes:"
        f" {totales['faltantes']} · Sobrantes: {totales['sobrantes']} · Dañados: {totales['danados']}",
        f"Tiene 24 horas desde este correo, hasta el {vence} (hora de Colombia), para objetar el acta"
        " respondiendo este correo. Si no recibimos su respuesta en ese plazo, el acta queda aceptada.",
        "LUCG LOGISTICS",
    )
    return Mensaje(
        para=tuple(f["destinatarios"]),
        asunto=f"LUCG · Acta de recepción n.º {numero} ({tipo}) · {cuenta}",
        texto="\n\n".join(parrafos) + "\n",
        html="".join(f"<p>{escape(p)}</p>" for p in parrafos),
        adjuntos=(Adjunto(nombre=f"acta-{numero}.pdf", datos=pdf, mime="application/pdf"),),
    )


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
    if any(p.estado == "ENVIADA" for p in previas):
        raise NotificacionYaEnviada()
    en_curso = next((p.id for p in previas if p.estado == "PENDIENTE"), None)
    if en_curso is not None:
        return uuid.UUID(str(en_curso))
    para = destinatarios(s, cuenta_id)
    if not para:
        raise SinDestinatarios()
    nid = s.execute(
        _INSERTAR, {"c": cuenta_id, "a": acta_id, "e": "PENDIENTE", "d": list(para), "err": None}
    ).scalar_one()
    auditar(
        s,
        actor_id=actor_id,
        accion="ACTA_NOTIFICACION_REENVIADA",
        objeto=OBJETO_ACTA,
        objeto_id=acta_id,
        antes={"notificaciones_fallidas": len(previas)},
        despues={"notificacion_id": str(nid), "destinatarios": len(para), "solicitada_en": ahora},
        motivo=None,
    )
    return uuid.UUID(str(nid))
