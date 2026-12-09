"""Notificación del acta de recepción por correo (D-12, D-13, ADR-025).

Cada acta tiene una fila en app.notificaciones creada en la transacción del cierre (`crear_notificacion`). El
worker la envía (`enviar`) con el PDF adjunto por el transporte de `app.core.correo`, con la clave = id de la
notificación (el proveedor no envía dos veces la misma clave). Solo al quedar ENVIADA, en la misma
transacción, arranca el plazo de aceptación tácita: `vence_en = enviada_en + 24 horas corridas` (D-12).
Destinatarios: los correos de notificación de la cuenta o, si no hay, los de sus administradores activos.
"""

import uuid
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

#: Plazo de aceptación tácita: 24 horas corridas (no hábiles) desde la notificación enviada (D-12).
PLAZO_ACEPTACION = timedelta(hours=24)
#: Espera en minutos antes de cada reintento por proveedor no disponible (intentos 1..5).
ESPERAS = (1, 5, 15, 60, 60)
#: Al sexto intento fallido la notificación queda FALLIDA con el código del error.
MAX_INTENTOS = len(ESPERAS) + 1

_CORREOS_CUENTA = text("select correos_notificacion from app.cuentas where id = :c")
_CORREOS_ADMINISTRADORES = text("select * from app.correos_administradores(:c)")
_INSERTAR = text(
    "insert into app.notificaciones (cuenta_id, acta_id, estado, destinatarios, codigo_error)"
    " values (:c, :a, :e, :d, :err) returning id"
)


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
