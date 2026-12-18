"""Lo común a los manejadores de `/sync/eventos` (fases 3.2 y 3.3; ADR-030 §3, §4; D-15).

Vive aparte de `sync.tipos` para que los módulos con manejadores propios (`entregas`) lo importen sin ciclo:
`sync.tipos` registra sus manejadores y los importa; ellos importan de aquí, nunca de `sync.tipos`.

- `ContextoLote`: usuario de la sesión, hoja de hoy (FOR SHARE), teléfono, revocación, hora del servidor y
  `lote_id` (el primer lote de un conflicto, fase 3.5).
- `evento_id_sync`: id del evento que deja un ítem, `uuid5(NAMESPACE_SYNC, "<usuario>:<ítem>")`.
- `evento_previo`: el evento ya registrado con ese id (reenvío → duplicado o ITEM_REUTILIZADO).
- `hora_absurda`: marca del servidor si la hora del teléfono no es creíble (margen de 10 min).
- `ultimo_asignado`: `hora_servidor` del último ASIGNADO del bulto (corte del teléfono revocado, WR-01).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.hojas_ruta.comun import NAMESPACE_SYNC, Hoja
from app.modules.sync.esquemas import ItemSyncIn, ItemSyncOut

#: Tolerancia del reloj del teléfono (A2, ADR-030 §4).
MARGEN_HORA = timedelta(minutes=10)

_ULTIMO_ASIGNADO = text(
    "select max(hora_servidor) from app.eventos where bulto_id = :b and tipo = 'ASIGNADO'"
    " and (cast(:hasta as timestamptz) is null or hora_servidor <= cast(:hasta as timestamptz))"
)
_EVENTO = text(
    "select tipo::text as tipo, bulto_id, hora_dispositivo, hora_servidor from app.eventos where id = :id"
)


@dataclass(frozen=True)
class ContextoLote:
    """Lo común a todos los ítems de un lote."""

    actor: uuid.UUID  # `usuarios.id` de la sesión
    hoja: Hoja | None  # la de hoy (Bogotá) del usuario, con candado compartido; None si no tiene
    dispositivo_id: str  # el del teléfono registrado de la sesión
    revocado_en: datetime | None  # el teléfono fue revocado: los ítems que se procesan se anotan (D-02)
    ahora: datetime
    lote_id: uuid.UUID  # el lote en curso; se guarda en el conflicto de un ítem rechazado (D-02)


Manejador = Callable[[Session, ContextoLote, ItemSyncIn], ItemSyncOut]


def evento_id_sync(actor: uuid.UUID, item_id: uuid.UUID) -> uuid.UUID:
    """Id del evento que deja un ítem de la cola: el mismo ítem en cualquier lote da el mismo id."""
    return uuid.uuid5(NAMESPACE_SYNC, f"{actor}:{item_id}")


def evento_previo(s: Session, evento_id: uuid.UUID) -> RowMapping | None:
    """`{tipo, bulto_id, hora_dispositivo, hora_servidor}` del evento con ese id, o None si no existe."""
    return s.execute(_EVENTO, {"id": evento_id}).mappings().one_or_none()


def ultimo_asignado(s: Session, bulto_id: uuid.UUID, *, hasta: datetime | None = None) -> datetime | None:
    """`hora_servidor` del último ASIGNADO del bulto; con `hasta`, solo los registrados hasta esa hora."""
    hora: datetime | None = s.execute(_ULTIMO_ASIGNADO, {"b": bulto_id, "hasta": hasta}).scalar_one()
    return hora


def hora_absurda(
    s: Session, hora: datetime, bulto_id: uuid.UUID, ahora: datetime, *, hasta: datetime | None = None
) -> dict[str, Any]:
    """`{"hora_dispositivo_descartada": ...}` si la hora del teléfono no es creíble (D-15), si no `{}`:
    FUTURA si pasa de `ahora` + margen; ANTERIOR_A_ASIGNACION si es anterior en más del margen a la
    `hora_servidor` del último ASIGNADO del bulto (con `hasta`, del último registrado hasta esa hora: la
    resolución de un conflicto juzga la hora como al rechazar el ítem, WR-04)."""
    if hora > ahora + MARGEN_HORA:
        return {"hora_dispositivo_descartada": "FUTURA"}
    asignado = ultimo_asignado(s, bulto_id, hasta=hasta)
    if asignado is not None and hora < asignado - MARGEN_HORA:
        return {"hora_dispositivo_descartada": "ANTERIOR_A_ASIGNACION"}
    return {}


def item_duplicado(item: ItemSyncIn, hora_servidor: datetime | None = None) -> ItemSyncOut:
    return ItemSyncOut(id=item.id, resultado="duplicado", hora_servidor=hora_servidor)
