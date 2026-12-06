"""Actor de los CLI de liquidación (fase 1.4; R14).

Los CLI corren con el contexto de sistema, sin principal. Para que lo confirmado o cerrado tenga responsable,
exigen `--actor <usuario_id>`: un usuario interno de LUCG, activo y con rol de coordinador o
superadministrador. Es trazabilidad, no autenticación (T-01.4-47).
"""

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.liquidacion.errores import ActorSinPermiso

_ACTOR = text(
    "select id from app.usuarios where id = :u and org_tipo = 'lucg' and estado = 'ACTIVO'"
    " and roles && array['coordinador', 'superadministrador']"
)


def actor_interno(s: Session, usuario_id: uuid.UUID) -> uuid.UUID:
    """El mismo id si es usuario lucg ACTIVO coordinador o superadministrador; si no, ActorSinPermiso."""
    if s.execute(_ACTOR, {"u": usuario_id}).first() is None:
        raise ActorSinPermiso()
    return usuario_id
