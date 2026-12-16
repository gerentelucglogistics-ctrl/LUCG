"""Tipos de ítem de `/sync/eventos` y su manejador (D-12, D-13, D-15; ADR-030 §3, §4).

`MANEJADORES` es el registro tipo → manejador; 3.3 y 3.4 agregan los suyos. Un manejador recibe el
`ContextoLote` (usuario, hoja de hoy ya bloqueada FOR SHARE, teléfono, hora del servidor) y un ítem, y
devuelve su `ItemSyncOut` (aceptado o duplicado) o lanza un `ErrorDominio` cuyo `codigo` es el motivo del
rechazo. Corre dentro del SAVEPOINT del ítem (`servicio.registrar_lote`): un rechazo deshace solo lo suyo.

CUSTODIA_REPARTIDOR (D-12) reutiliza la recepción de 3.1 (`hojas_ruta.repartidor.recibir_bulto`, la única
escritura de esa custodia) y no confía en el cliente: la hoja es la de hoy del usuario de la sesión y el
bulto se re-lee con su envío bloqueado (Pitfall 8) y debe estar ASIGNADO en esa hoja.

- Id del evento `uuid5(NAMESPACE_SYNC, "<usuario>:<ítem>")`: el mismo ítem en otro lote es `duplicado`
  aunque el bulto ya haya avanzado (EN_RUTA, transferido); el mismo id con otro bulto u otra hora es
  `ITEM_REUTILIZADO`.
- Bulto ya en poder del mismo repartidor (recibido en línea o desde otra cola suya) → `duplicado` (A4).
- Hora absurda (D-15, margen de 10 min): la columna `hora_dispositivo` guarda siempre la del teléfono
  (regla 7; participa en la comparación de duplicados) y la marca va en
  `payload._servidor.hora_dispositivo_descartada`.
- Teléfono revocado (D-02, WR-01 de la revisión de 3.2): además del corte por `hora_dispositivo` de
  `servicio._procesar`, se rechaza (TELEFONO_DESACTIVADO) la custodia de un bulto cuyo último ASIGNADO
  (`hora_servidor`, reloj del servidor) es posterior a `revocado_en`: un teléfono revocado no descarga la
  ruta, así que nunca pudo conocer ese bulto. Ese corte no depende del reloj del teléfono.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import EventoIdReutilizado
from app.modules.envios.estados import TipoEvento
from app.modules.hojas_ruta.comun import NAMESPACE_SYNC, Hoja
from app.modules.hojas_ruta.repartidor import (
    _ASIGNADO,
    _EN_PODER,
    _REPARTIDOR,
    _bulto_bloqueado,
    recibir_bulto,
)
from app.modules.sync.errores import (
    BULTO_NO_ENCONTRADO,
    ITEM_REUTILIZADO,
    LO_TIENE_OTRO,
    NO_EN_TU_HOJA,
    SIN_HOJA,
    TELEFONO_DESACTIVADO,
    PayloadInvalidoSync,
    RechazoSync,
)
from app.modules.sync.esquemas import ItemSyncIn, ItemSyncOut, PayloadCustodia

#: Tolerancia del reloj del teléfono (A2, ADR-030 §4).
MARGEN_HORA = timedelta(minutes=10)

_CUSTODIA = TipoEvento.CUSTODIA_REPARTIDOR.value

_ULTIMO_ASIGNADO = text(
    "select max(hora_servidor) from app.eventos where bulto_id = :b and tipo = 'ASIGNADO'"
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


Manejador = Callable[[Session, ContextoLote, ItemSyncIn], ItemSyncOut]


def evento_id_sync(actor: uuid.UUID, item_id: uuid.UUID) -> uuid.UUID:
    """Id del evento que deja un ítem de la cola: el mismo ítem en cualquier lote da el mismo id."""
    return uuid.uuid5(NAMESPACE_SYNC, f"{actor}:{item_id}")


def _ultimo_asignado(s: Session, bulto_id: uuid.UUID) -> datetime | None:
    hora: datetime | None = s.execute(_ULTIMO_ASIGNADO, {"b": bulto_id}).scalar_one()
    return hora


def hora_absurda(s: Session, hora: datetime, bulto_id: uuid.UUID, ahora: datetime) -> dict[str, Any]:
    """`{"hora_dispositivo_descartada": ...}` si la hora del teléfono no es creíble (D-15), si no `{}`:
    FUTURA si pasa de `ahora` + margen; ANTERIOR_A_ASIGNACION si es anterior en más del margen a la
    `hora_servidor` del último ASIGNADO del bulto."""
    if hora > ahora + MARGEN_HORA:
        return {"hora_dispositivo_descartada": "FUTURA"}
    asignado = _ultimo_asignado(s, bulto_id)
    if asignado is not None and hora < asignado - MARGEN_HORA:
        return {"hora_dispositivo_descartada": "ANTERIOR_A_ASIGNACION"}
    return {}


def _duplicado(item: ItemSyncIn, hora_servidor: datetime | None = None) -> ItemSyncOut:
    return ItemSyncOut(id=item.id, resultado="duplicado", hora_servidor=hora_servidor)


def custodia_repartidor(s: Session, ctx: ContextoLote, item: ItemSyncIn) -> ItemSyncOut:
    """El repartidor certificó sin red que tiene el bulto (D-12)."""
    try:
        datos = PayloadCustodia.model_validate(item.payload)
    except ValidationError:
        raise PayloadInvalidoSync() from None
    evento_id = evento_id_sync(ctx.actor, item.id)

    previo = s.execute(_EVENTO, {"id": evento_id}).mappings().one_or_none()
    if previo is not None:  # reenvío del ítem: no importa lo que le pasó al bulto después
        if (previo["tipo"], previo["bulto_id"], previo["hora_dispositivo"]) != (
            _CUSTODIA,
            datos.bulto_id,
            item.hora_dispositivo,
        ):
            raise RechazoSync(ITEM_REUTILIZADO)
        return _duplicado(item, previo["hora_servidor"])

    h = ctx.hoja
    if h is None:
        raise RechazoSync(SIN_HOJA)
    b = _bulto_bloqueado(s, datos.bulto_id)
    if b is None:
        raise RechazoSync(BULTO_NO_ENCONTRADO)
    if b.estado == _EN_PODER and b.custodia_tipo == _REPARTIDOR:
        if b.custodia_id == ctx.actor:
            return _duplicado(item)
        raise RechazoSync(LO_TIENE_OTRO)  # transferir exige red
    if b.estado != _ASIGNADO or b.hoja_ruta_id != h.id:
        raise RechazoSync(NO_EN_TU_HOJA)

    if ctx.revocado_en is not None:
        # Asignado después de revocar: el teléfono revocado no pudo descargarlo (WR-01), diga lo que diga
        # su reloj.
        asignado = _ultimo_asignado(s, b.id)
        if asignado is not None and asignado > ctx.revocado_en:
            raise RechazoSync(TELEFONO_DESACTIVADO)

    anotaciones = hora_absurda(s, item.hora_dispositivo, b.id, ctx.ahora)
    if ctx.revocado_en is not None:
        anotaciones["dispositivo_revocado"] = True
    try:
        ev = recibir_bulto(
            s,
            ctx.actor,
            h,
            b,
            evento_id=evento_id,
            hora_dispositivo=item.hora_dispositivo,
            dispositivo_id=ctx.dispositivo_id,
            anotaciones=anotaciones,
        )
    except EventoIdReutilizado:
        raise RechazoSync(ITEM_REUTILIZADO) from None
    return ItemSyncOut(
        id=item.id, resultado="duplicado" if ev.duplicado else "aceptado", hora_servidor=ev.hora_servidor
    )


MANEJADORES: dict[str, Manejador] = {_CUSTODIA: custodia_repartidor}
