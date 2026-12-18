"""Tipos de ítem de `/sync/eventos` y su manejador (D-12, D-13, D-15; ADR-030 §3, §4).

`MANEJADORES` es el registro tipo → manejador; 3.3 y 3.4 agregan los suyos (RUTA_INICIADA y ENTREGA viven
en `entregas.servicio`; NOVEDAD y REPROGRAMADO, en `novedades.servicio`, ADR-033 §3-§4). Un manejador recibe
el `ContextoLote` (usuario, hoja de hoy ya bloqueada FOR SHARE, teléfono, hora del servidor) y un ítem, y
devuelve su `ItemSyncOut` (aceptado o duplicado) o lanza un `ErrorDominio` cuyo `codigo` es el motivo del
rechazo. Corre dentro del SAVEPOINT del ítem (`servicio.registrar_lote`): un rechazo deshace solo lo suyo.
`ContextoLote` y las utilidades compartidas viven en `sync.comun` (sin ciclo con `entregas` ni
`novedades`); aquí se reexportan.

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

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.modules.entregas.servicio import iniciar_ruta, registrar_entrega
from app.modules.envios.errores import EventoIdReutilizado
from app.modules.envios.estados import TipoEvento
from app.modules.hojas_ruta.repartidor import (
    _ASIGNADO,
    _EN_PODER,
    _REPARTIDOR,
    _bulto_bloqueado,
    recibir_bulto,
)
from app.modules.novedades.servicio import registrar_novedad, reprogramar
from app.modules.sync.comun import (
    MARGEN_HORA,
    ContextoLote,
    Manejador,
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
    SIN_HOJA,
    TELEFONO_DESACTIVADO,
    PayloadInvalidoSync,
    RechazoSync,
)
from app.modules.sync.esquemas import ItemSyncIn, ItemSyncOut, PayloadCustodia

# Reexportados para los importadores de antes de 3.3 (`sync.servicio`, pruebas).
__all__ = [
    "MANEJADORES",
    "MARGEN_HORA",
    "ContextoLote",
    "Manejador",
    "custodia_repartidor",
    "evento_id_sync",
    "hora_absurda",
]

_CUSTODIA = TipoEvento.CUSTODIA_REPARTIDOR.value


def custodia_repartidor(s: Session, ctx: ContextoLote, item: ItemSyncIn) -> ItemSyncOut:
    """El repartidor certificó sin red que tiene el bulto (D-12)."""
    try:
        datos = PayloadCustodia.model_validate(item.payload)
    except ValidationError:
        raise PayloadInvalidoSync() from None
    evento_id = evento_id_sync(ctx.actor, item.id)

    previo = evento_previo(s, evento_id)
    if previo is not None:  # reenvío del ítem: no importa lo que le pasó al bulto después
        if (previo["tipo"], previo["bulto_id"], previo["hora_dispositivo"]) != (
            _CUSTODIA,
            datos.bulto_id,
            item.hora_dispositivo,
        ):
            raise RechazoSync(ITEM_REUTILIZADO)
        return item_duplicado(item, previo["hora_servidor"])

    h = ctx.hoja
    if h is None:
        raise RechazoSync(SIN_HOJA)
    b = _bulto_bloqueado(s, datos.bulto_id)
    if b is None:
        raise RechazoSync(BULTO_NO_ENCONTRADO)
    if b.estado == _EN_PODER and b.custodia_tipo == _REPARTIDOR:
        if b.custodia_id == ctx.actor:
            return item_duplicado(item)
        raise RechazoSync(LO_TIENE_OTRO)  # transferir exige red
    if b.estado != _ASIGNADO or b.hoja_ruta_id != h.id:
        raise RechazoSync(NO_EN_TU_HOJA)

    if ctx.revocado_en is not None:
        # Asignado después de revocar: el teléfono revocado no pudo descargarlo (WR-01), diga lo que diga
        # su reloj.
        asignado = ultimo_asignado(s, b.id)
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


MANEJADORES: dict[str, Manejador] = {
    _CUSTODIA: custodia_repartidor,
    "RUTA_INICIADA": iniciar_ruta,  # fase 3.3 (D-01, ADR-031 §1)
    "ENTREGA": registrar_entrega,  # fase 3.3 (D-05..D-16, ADR-031 §2)
    "NOVEDAD": registrar_novedad,  # fase 3.4 (D-01, D-02, ADR-033)
    "REPROGRAMADO": reprogramar,  # fase 3.4 (D-08)
}
