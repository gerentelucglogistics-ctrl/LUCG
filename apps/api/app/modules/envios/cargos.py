"""Envoltorios de registrar_evento para los cargos de liquidación (fase 1.4, D-01, D-05; ADR-016).

registrar_evento sigue siendo el único escritor de app.eventos (regla 3). envios no importa liquidacion: los
ids deterministas y el payload llegan como argumentos.

Contrato de claves del payload del cargo (lo arma liquidacion; aquí solo se registra):
- `concepto`, `repartidor_id`, `tarifa_id`, `evento_entrega_id`: texto (ids como UUID en texto).
- `valor_unitario` y `valor`: texto decimal (serializar_json rechaza Decimal); `cantidad`: 1 o -1.
- `fecha_entrega`: fecha ISO en America/Bogota; `semana_iso`, `periodo`, `periodo_entrega`; `version`.
Sin nombres ni documentos: el payload es inmutable (Pitfall 8).

El cargo no mueve el envío (CARGO_GENERADO es un evento sin cambio de estado). El reverso es una CORRECCION
de un usuario coordinador o superadministrador sin `estado_destino` (solo `motivo` y `cargo`; ADR-023,
Pitfall 3): no cambia el estado ni la custodia de ningún bulto, así un envío ENTREGADO_PARCIAL conserva el
estado de cada bulto, y registrar_evento deja la auditoría (R14). Antes llevaba el estado agregado como
destino, lo que aplanaba los bultos de un envío de varios.
"""

import uuid
from collections.abc import Mapping
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import EnvioNoEncontrado
from app.modules.envios.esquemas import EventoNuevo, EventoRegistrado
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento


def registrar_cargo_generado(
    s: Session, *, cargo_id: uuid.UUID, envio_id: uuid.UUID, payload: Mapping[str, Any]
) -> EventoRegistrado:
    """CARGO_GENERADO del sistema con id = id del cargo; reenviar lo mismo es un duplicado (D-01)."""
    ev = EventoNuevo(
        id=cargo_id,
        envio_id=envio_id,
        tipo=TipoEvento.CARGO_GENERADO,
        actor_tipo=ActorTipo.SISTEMA,
        payload=dict(payload),
    )
    return registrar_evento(s, ev)


def registrar_reverso_cargo(
    s: Session,
    *,
    reverso_id: uuid.UUID,
    envio_id: uuid.UUID,
    cargo_id: uuid.UUID,
    actor_id: uuid.UUID,
    motivo: str,
    cargo: Mapping[str, Any],
) -> EventoRegistrado:
    """CORRECCION sin `estado_destino` del CARGO_GENERADO `cargo_id`: no cambia el envío ni sus bultos (D-05;
    D-04 de 2.2, Pitfall 3)."""
    existe = s.execute(
        text("select exists (select 1 from app.envios where id = :id)"), {"id": envio_id}
    ).scalar_one()
    if not existe:
        raise EnvioNoEncontrado(envio_id)
    ev = EventoNuevo(
        id=reverso_id,
        envio_id=envio_id,
        tipo=TipoEvento.CORRECCION,
        actor_tipo=ActorTipo.USUARIO,
        actor_id=actor_id,
        corrige_evento_id=cargo_id,
        payload={"motivo": motivo, "cargo": dict(cargo)},
    )
    return registrar_evento(s, ev)
