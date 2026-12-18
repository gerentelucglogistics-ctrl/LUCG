"""Manejadores de la cola del repartidor para la novedad (fase 3.4; ADR-033 §3; D-01, D-02, D-12, D-17).

Regla 3: este módulo escribe eventos solo por `envios.servicio.registrar_evento`, que vuelve a validar la hoja
del payload, la salida, la custodia y la matriz en toda puerta. Como `entregas`, no importa el registro de
tipos de la cola (`sync.tipos`, que lo importa a él): lo común del lote viene de `sync.comun` y de `entregas`.

`registrar_novedad` (NOVEDAD) sigue paso a paso a `entregas.servicio.registrar_entrega` y es atómica por el
SAVEPOINT del ítem de `sync.servicio._procesar` (aquí no hay código de transacción):
1. Payload tolerante (una `ubicacion` inválida pasa a `ubicacion_falta = SIN_POSICION` y nunca rechaza).
2. Evento previo con el id base **antes** de validar nada (tipo INTENTO_FALLIDO, primer bulto ordenado, hora
   del teléfono) → `duplicado` o ITEM_REUTILIZADO, aunque la hoja ya esté CERRADA o el bulto haya vuelto a
   bodega (Pitfall 2).
3. `entregas.hojas_y_bultos` (hojas vigentes FOR SHARE y después el envío, Pitfall 8); por bulto, en orden:
   ENTREGADO → YA_ENTREGADO; custodia BODEGA (DEVUELTO_BODEGA, DISPONIBLE_ASIGNACION) → YA_EN_BODEGA
   (Pitfall 1); hoja vigente CERRADA → HOJA_CERRADA (D-12: un bulto FALTANTE de una hoja cerrada; la matriz
   respondería TRANSICION_INVALIDA); custodia REPARTIDOR de otro → LO_TIENE_OTRO; sin hoja o de otro →
   NO_EN_TU_HOJA.
4. La causa, activa en el catálogo vigente (A10), y lo que exige: `exige_foto` sin fotos →
   EVIDENCIA_REQUERIDA; `exige_nota` sin nota → NOTA_REQUERIDA (D-02). La app solo lo muestra; la API
   decide (regla 5).
5. Teléfono revocado: un bulto asignado después de `revocado_en` → TELEFONO_DESACTIVADO (WR-01); si no, se
   anota `dispositivo_revocado`. Hora absurda anotada (D-15 de 3.2).
6. Un INTENTO_FALLIDO por bulto (ordenados; el primero con el id base, los demás `"<actor>:<ítem>:<bulto>"`)
   con las coordenadas en la columna y `{hoja_ruta_id, vehiculo_id, novedad_id, causa, nota?, evidencias,
   gps | ubicacion_falta}` en el payload; después las fotos declaradas con `entrega_id` = id del ítem.
   Nunca RECAUDO: una novedad por recaudo incompleto no cobra nada (Pitfall 10).

`reprogramar` (REPROGRAMADO, D-08) usa el mismo molde: payload estricto (PAYLOAD_INVALIDO), previo de tipo
REPROGRAMADO antes de validar (el reenvío tras el retorno o el cierre es `duplicado`), los mismos rechazos por
bulto y el teléfono revocado; después un REPROGRAMADO por bulto con `{hoja_ruta_id, fecha_acordada?,
novedad_id?}`. La matriz solo lo admite desde CON_NOVEDAD (un bulto EN_RUTA → TRANSICION_INVALIDA) y el rango
de la fecha acordada lo valida `registrar_evento` (FECHA_ACORDADA_INVALIDA, A6). Para volver a intentar un
bulto REPROGRAMADO el mismo día la app encola antes su RUTA_INICIADA (REPROGRAMADO · RUTA_INICIADA → EN_RUTA).
"""

import uuid
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.entregas import evidencias
from app.modules.entregas.errores import EVIDENCIA_REQUERIDA, YA_ENTREGADO, RechazoEntrega
from app.modules.entregas.servicio import CERRADA, hojas_y_bultos, payload_tolerante
from app.modules.envios.errores import EventoIdReutilizado, HojaCerrada
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.comun import NAMESPACE_SYNC, Hoja
from app.modules.novedades.errores import CAUSA_INVALIDA, NOTA_REQUERIDA, YA_EN_BODEGA, RechazoNovedad
from app.modules.novedades.esquemas import PayloadNovedad, PayloadReprogramado
from app.modules.sync.comun import (
    ContextoLote,
    evento_id_sync,
    evento_previo,
    hora_absurda,
    item_duplicado,
    ultimo_asignado,
)
from app.modules.sync.errores import (
    ITEM_REUTILIZADO,
    LO_TIENE_OTRO,
    NO_EN_TU_HOJA,
    TELEFONO_DESACTIVADO,
    PayloadInvalidoSync,
    RechazoSync,
)
from app.modules.sync.esquemas import ItemSyncIn, ItemSyncOut

_FALLIDO = TipoEvento.INTENTO_FALLIDO.value
_REPROGRAMADO = TipoEvento.REPROGRAMADO.value
_ENTREGADO = EstadoOperativo.ENTREGADO.value
_REPARTIDOR = "REPARTIDOR"
_BODEGA = "BODEGA"

_CAUSA_ACTIVA = text("select exige_foto, exige_nota from app.causas_novedad where codigo = :c and activo")
_CUENTA_DEL_ENVIO = text("select cuenta_id from app.envios where id = :e")


def _previo(
    s: Session, evento_id: uuid.UUID, tipo: str, bulto: uuid.UUID, item: ItemSyncIn
) -> ItemSyncOut | None:
    """Reenvío del ítem → `duplicado`; el mismo id con otro tipo, bulto u hora → ITEM_REUTILIZADO."""
    previo = evento_previo(s, evento_id)
    if previo is None:
        return None
    if (previo["tipo"], previo["bulto_id"], previo["hora_dispositivo"]) != (
        tipo,
        bulto,
        item.hora_dispositivo,
    ):
        raise RechazoSync(ITEM_REUTILIZADO)
    return item_duplicado(item, previo["hora_servidor"])


def _validar_bultos(
    hojas: Mapping[uuid.UUID, Hoja],
    filas: Mapping[uuid.UUID, RowMapping],
    bultos: list[uuid.UUID],
    actor: uuid.UUID,
) -> None:
    """Rechazos por bulto antes de `registrar_evento`, en el orden del docstring (paso 3)."""
    for b in bultos:
        f = filas[b]
        if f["estado"] == _ENTREGADO:
            raise RechazoEntrega(YA_ENTREGADO)
        if f["custodia_tipo"] == _BODEGA:
            raise RechazoNovedad(YA_EN_BODEGA)
        h = hojas.get(f["hoja_ruta_id"])
        if h is not None and h.estado == CERRADA:
            raise HojaCerrada()
        if f["custodia_tipo"] == _REPARTIDOR and f["custodia_id"] != actor:
            raise RechazoSync(LO_TIENE_OTRO)
        if h is None or h.repartidor_usuario_id != actor:
            raise RechazoSync(NO_EN_TU_HOJA)


def _sin_revocar(s: Session, ctx: ContextoLote, bultos: list[uuid.UUID]) -> None:
    """Teléfono revocado: un bulto asignado (hora del servidor) después de `revocado_en` nunca lo conoció."""
    if ctx.revocado_en is None:
        return
    for b in bultos:
        asignado = ultimo_asignado(s, b)
        if asignado is not None and asignado > ctx.revocado_en:
            raise RechazoSync(TELEFONO_DESACTIVADO)


def _anotaciones(s: Session, ctx: ContextoLote, item: ItemSyncIn, bulto: uuid.UUID) -> dict[str, Any]:
    anotaciones = hora_absurda(s, item.hora_dispositivo, bulto, ctx.ahora)
    if ctx.revocado_en is not None:
        anotaciones["dispositivo_revocado"] = True
    return anotaciones


def _id_evento(ctx: ContextoLote, item: ItemSyncIn, i: int, bulto: uuid.UUID, base: uuid.UUID) -> uuid.UUID:
    return base if i == 0 else uuid.uuid5(NAMESPACE_SYNC, f"{ctx.actor}:{item.id}:{bulto}")


def _validar_causa(s: Session, datos: PayloadNovedad, nota: str | None) -> None:
    """La causa activa del catálogo vigente (A10) y la evidencia que exige (D-02)."""
    exige = s.execute(_CAUSA_ACTIVA, {"c": datos.causa}).one_or_none()
    if exige is None:
        raise RechazoNovedad(CAUSA_INVALIDA)
    if exige.exige_foto and not datos.evidencias:
        raise RechazoEntrega(EVIDENCIA_REQUERIDA)
    if exige.exige_nota and nota is None:
        raise RechazoNovedad(NOTA_REQUERIDA)


def registrar_novedad(s: Session, ctx: ContextoLote, item: ItemSyncIn) -> ItemSyncOut:
    """El repartidor no pudo entregar uno o varios bultos de un envío (D-01, D-02, D-17)."""
    datos = payload_tolerante(PayloadNovedad, item.payload)
    bultos = sorted(datos.bultos)
    evento_id = evento_id_sync(ctx.actor, item.id)
    duplicado = _previo(s, evento_id, _FALLIDO, bultos[0], item)
    if duplicado is not None:
        return duplicado

    hojas, filas = hojas_y_bultos(s, datos.envio_id, bultos)
    _validar_bultos(hojas, filas, bultos, ctx.actor)
    nota = (datos.nota or "").strip() or None
    _validar_causa(s, datos, nota)
    _sin_revocar(s, ctx, bultos)

    comun: dict[str, Any] = {
        "novedad_id": str(item.id),
        "causa": datos.causa,
        "evidencias": [{"id": str(e.id), "clase": e.clase, "sha256": e.sha256} for e in datos.evidencias],
    }
    if nota is not None:
        comun["nota"] = nota
    coordenadas = None
    if datos.ubicacion is not None:
        u = datos.ubicacion
        coordenadas = (u.lat, u.lon)
        comun["gps"] = {"precision_m": u.precision_m, "hora": u.hora.isoformat()}
    else:
        comun["ubicacion_falta"] = datos.ubicacion_falta

    try:
        registrados = []
        for i, b in enumerate(bultos):
            h = hojas[filas[b]["hoja_ruta_id"]]
            registrados.append(
                registrar_evento(
                    s,
                    EventoNuevo(
                        id=_id_evento(ctx, item, i, b, evento_id),
                        envio_id=datos.envio_id,
                        bulto_id=b,
                        tipo=TipoEvento.INTENTO_FALLIDO,
                        actor_tipo=ActorTipo.USUARIO,
                        actor_id=ctx.actor,
                        hora_dispositivo=item.hora_dispositivo,
                        coordenadas=coordenadas,
                        dispositivo_id=ctx.dispositivo_id,
                        payload={"hoja_ruta_id": str(h.id), "vehiculo_id": str(h.vehiculo_id), **comun},
                    ),
                    anotaciones=_anotaciones(s, ctx, item, b),
                )
            )
    except EventoIdReutilizado:
        raise RechazoSync(ITEM_REUTILIZADO) from None

    evidencias.declarar(
        s,
        entrega_id=item.id,
        envio_id=datos.envio_id,
        cuenta_id=s.execute(_CUENTA_DEL_ENVIO, {"e": datos.envio_id}).scalar_one(),
        evento_id=evento_id,
        declaradas=datos.evidencias,
        usuario=ctx.actor,
    )
    primero = registrados[0]
    return ItemSyncOut(
        id=item.id,
        resultado="duplicado" if primero.duplicado else "aceptado",
        hora_servidor=primero.hora_servidor,
    )


def reprogramar(s: Session, ctx: ContextoLote, item: ItemSyncIn) -> ItemSyncOut:
    """El destinatario acordó otro intento (con fecha o sin ella) para bultos CON_NOVEDAD (D-08)."""
    try:
        datos = PayloadReprogramado.model_validate(item.payload)
    except ValidationError:
        raise PayloadInvalidoSync() from None
    bultos = sorted(datos.bultos)
    evento_id = evento_id_sync(ctx.actor, item.id)
    duplicado = _previo(s, evento_id, _REPROGRAMADO, bultos[0], item)
    if duplicado is not None:
        return duplicado

    hojas, filas = hojas_y_bultos(s, datos.envio_id, bultos)
    _validar_bultos(hojas, filas, bultos, ctx.actor)
    _sin_revocar(s, ctx, bultos)

    extra: dict[str, Any] = {}
    if datos.fecha_acordada is not None:
        extra["fecha_acordada"] = datos.fecha_acordada.isoformat()
    if datos.novedad_id is not None:
        extra["novedad_id"] = str(datos.novedad_id)
    try:
        registrados = [
            registrar_evento(
                s,
                EventoNuevo(
                    id=_id_evento(ctx, item, i, b, evento_id),
                    envio_id=datos.envio_id,
                    bulto_id=b,
                    tipo=TipoEvento.REPROGRAMADO,
                    actor_tipo=ActorTipo.USUARIO,
                    actor_id=ctx.actor,
                    hora_dispositivo=item.hora_dispositivo,
                    dispositivo_id=ctx.dispositivo_id,
                    payload={"hoja_ruta_id": str(filas[b]["hoja_ruta_id"]), **extra},
                ),
                anotaciones=_anotaciones(s, ctx, item, b),
            )
            for i, b in enumerate(bultos)
        ]
    except EventoIdReutilizado:
        raise RechazoSync(ITEM_REUTILIZADO) from None
    primero = registrados[0]
    return ItemSyncOut(
        id=item.id,
        resultado="duplicado" if primero.duplicado else "aceptado",
        hora_servidor=primero.hora_servidor,
    )
