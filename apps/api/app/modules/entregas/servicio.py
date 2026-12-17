"""Manejadores de la cola del repartidor para la entrega (fase 3.3; ADR-031 §1, §3; D-01, D-02, D-19, D-22).

Regla 3: este módulo escribe eventos solo por `envios.servicio.registrar_evento`, que vuelve a validar la hoja
del payload, la salida y la custodia en toda puerta (`_validar_en_ruta`). No importa el registro de tipos de
la cola (`MANEJADORES`, que lo importa a él): lo común del lote viene de `sync.comun`.

`iniciar_ruta` (RUTA_INICIADA, un ítem por bulto, D-01):
- Id del evento `uuid5(NAMESPACE_SYNC, "<usuario>:<ítem>")` y búsqueda del evento previo **antes** de validar:
  un reenvío es `duplicado` aunque el bulto ya se haya entregado o la hoja haya cambiado; el mismo id con otro
  bulto u otra hora es `ITEM_REUTILIZADO`.
- No usa la hoja de hoy del lote: la hoja es la **vigente del bulto** (D-22: una hoja EN_CURSO de ayer sigue
  valiendo). Se bloquea FOR SHARE antes del envío (orden hoja → envío, Pitfall 8); si la hoja vigente cambió
  entre la lectura y el candado del envío, se bloquea la nueva (share con share no se estorba).
- Bulto ya EN_RUTA del actor → `duplicado` (la recarga vuelve a tocar «Iniciar ruta»); custodia REPARTIDOR de
  otro → LO_TIENE_OTRO; sin hoja o de otro → NO_EN_TU_HOJA; hoja ABIERTA → HOJA_SIN_SALIDA (D-02).
- Teléfono revocado: un bulto asignado (hora del servidor) después de `revocado_en` → TELEFONO_DESACTIVADO
  (WR-01); si no, se anota `dispositivo_revocado`. Hora absurda anotada (D-15).
- El payload `{hoja_ruta_id, vehiculo_id}` lo resuelve el servidor, nunca el cliente.
"""

import uuid

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.entregas.esquemas import PayloadRutaIniciada
from app.modules.envios.errores import EventoIdReutilizado, HojaSinSalida
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.comun import Hoja, hoja_compartida
from app.modules.hojas_ruta.repartidor import _REPARTIDOR, _Bulto, _bulto_bloqueado
from app.modules.sync.comun import (
    ContextoLote,
    evento_id_sync,
    evento_previo,
    hora_absurda,
    item_duplicado,
    ultimo_asignado,
)
from app.modules.sync.errores import (
    BULTO_NO_ENCONTRADO,
    ITEM_REUTILIZADO,
    LO_TIENE_OTRO,
    NO_EN_TU_HOJA,
    TELEFONO_DESACTIVADO,
    PayloadInvalidoSync,
    RechazoSync,
)
from app.modules.sync.esquemas import ItemSyncIn, ItemSyncOut

_RUTA = TipoEvento.RUTA_INICIADA.value
_EN_RUTA = EstadoOperativo.EN_RUTA.value
_ABIERTA = "ABIERTA"

_HOJA_DEL_BULTO = text("select hoja_ruta_id from app.bultos where id = :b")


def _hoja_y_bulto(s: Session, bulto_id: uuid.UUID) -> tuple[Hoja | None, _Bulto]:
    """La hoja vigente del bulto (FOR SHARE) y el bulto re-leído con su envío bloqueado, en ese orden."""
    fila = s.execute(_HOJA_DEL_BULTO, {"b": bulto_id}).one_or_none()
    if fila is None:
        raise RechazoSync(BULTO_NO_ENCONTRADO)
    hoja = hoja_compartida(s, fila[0]) if fila[0] is not None else None
    b = _bulto_bloqueado(s, bulto_id)
    if b is None:  # pragma: no cover (lo vio un instante antes, en la misma transacción)
        raise RechazoSync(BULTO_NO_ENCONTRADO)
    if b.hoja_ruta_id != (hoja.id if hoja else None):
        # Asignado o transferido entre la lectura y el candado del envío: con el envío bloqueado ya no cambia.
        hoja = hoja_compartida(s, b.hoja_ruta_id) if b.hoja_ruta_id is not None else None
    return hoja, b


def iniciar_ruta(s: Session, ctx: ContextoLote, item: ItemSyncIn) -> ItemSyncOut:
    """El repartidor tocó «Iniciar ruta» con el bulto en su poder (D-01)."""
    try:
        datos = PayloadRutaIniciada.model_validate(item.payload)
    except ValidationError:
        raise PayloadInvalidoSync() from None
    evento_id = evento_id_sync(ctx.actor, item.id)

    previo = evento_previo(s, evento_id)
    if previo is not None:  # reenvío del ítem: no importa lo que le pasó al bulto o a la hoja después
        if (previo["tipo"], previo["bulto_id"], previo["hora_dispositivo"]) != (
            _RUTA,
            datos.bulto_id,
            item.hora_dispositivo,
        ):
            raise RechazoSync(ITEM_REUTILIZADO)
        return item_duplicado(item, previo["hora_servidor"])

    h, b = _hoja_y_bulto(s, datos.bulto_id)
    if b.custodia_tipo == _REPARTIDOR and b.custodia_id != ctx.actor:
        raise RechazoSync(LO_TIENE_OTRO)
    if b.estado == _EN_RUTA and b.custodia_tipo == _REPARTIDOR:
        return item_duplicado(item)  # ya iniciado (recarga u otra cola suya)
    if h is None or h.repartidor_usuario_id != ctx.actor:
        raise RechazoSync(NO_EN_TU_HOJA)
    if h.estado == _ABIERTA:
        raise HojaSinSalida()

    if ctx.revocado_en is not None:
        asignado = ultimo_asignado(s, b.id)
        if asignado is not None and asignado > ctx.revocado_en:
            raise RechazoSync(TELEFONO_DESACTIVADO)

    anotaciones = hora_absurda(s, item.hora_dispositivo, b.id, ctx.ahora)
    if ctx.revocado_en is not None:
        anotaciones["dispositivo_revocado"] = True
    try:
        ev = registrar_evento(
            s,
            EventoNuevo(
                id=evento_id,
                envio_id=b.envio_id,
                bulto_id=b.id,
                tipo=TipoEvento.RUTA_INICIADA,
                actor_tipo=ActorTipo.USUARIO,
                actor_id=ctx.actor,
                hora_dispositivo=item.hora_dispositivo,
                dispositivo_id=ctx.dispositivo_id,
                payload={"hoja_ruta_id": str(h.id), "vehiculo_id": str(h.vehiculo_id)},
            ),
            anotaciones=anotaciones,
        )
    except EventoIdReutilizado:
        raise RechazoSync(ITEM_REUTILIZADO) from None
    return ItemSyncOut(
        id=item.id, resultado="duplicado" if ev.duplicado else "aceptado", hora_servidor=ev.hora_servidor
    )
