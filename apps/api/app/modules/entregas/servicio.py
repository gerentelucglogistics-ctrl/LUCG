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

`registrar_entrega` (ENTREGA, D-05..D-16, D-19..D-22; ADR-031 §2, §5-§9), atómica por el SAVEPOINT del
ítem de `sync.servicio._procesar` (D-08; aquí no hay código de transacción):
1. Evento previo con el id base **antes** de rearmar nada (tipo INTENTO_EXITOSO, primer bulto ordenado,
   hora del teléfono) → `duplicado` o ITEM_REUTILIZADO, aunque la hoja cambió o el bulto ya está ENTREGADO.
2. Bultos del envío del payload (si no, BULTO_NO_ENCONTRADO); hojas vigentes FOR SHARE en orden de id y
   después el envío (Pitfall 8; `hojas_y_bultos`, que también usa `novedades`). Bulto ENTREGADO →
   YA_ENTREGADO (también por una IMILE_ENTREGA, ADR-032); hoja vigente CERRADA → HOJA_CERRADA (D-12 de 3.4:
   un bulto FALTANTE de una hoja cerrada; la matriz respondería TRANSICION_INVALIDA); custodia de otro →
   LO_TIENE_OTRO; sin hoja o de otro → NO_EN_TU_HOJA. Lo demás (salida, custodia, matriz) lo valida
   `registrar_evento` en toda puerta.
3. Reglas del contrato vigente **en la fecha de la entrega** (WR-02, D-22: hora del teléfono si es creíble,
   si no la del servidor) revalidadas (regla 5): receptor permitido y activo en `app.tipos_receptor`,
   firma delegada, evidencias exigidas (`foto`/`firma` del contrato → FOTO/FIRMA del payload) y recaudo
   (efectivo y por el valor completo, una sola vez: D-13..D-16).
4. Teléfono revocado: un bulto asignado después de `revocado_en` → TELEFONO_DESACTIVADO (WR-01).
5. Un INTENTO_EXITOSO por bulto (ordenados; el primero con el id base, los demás `"<actor>:<ítem>:<bulto>"`)
   con las coordenadas en la columna `(lat, lon)` y el documento del receptor **solo** en el payload (D-10);
   después RECAUDO_COBRADO (`"<actor>:<ítem>:RECAUDO_COBRADO"`) y al final las evidencias declaradas.
"""

import uuid
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.bodega.comun import bloquear_envio
from app.modules.cuentas.reglas import ReglasContrato
from app.modules.entregas import evidencias
from app.modules.entregas.errores import (
    EVIDENCIA_REQUERIDA,
    FIRMA_DELEGADA_NO_PERMITIDA,
    RECAUDO_DISTINTO,
    RECAUDO_NO_PERMITIDO,
    RECAUDO_REQUERIDO,
    RECAUDO_YA_COBRADO,
    RECEPTOR_NO_PERMITIDO,
    YA_ENTREGADO,
    RechazoEntrega,
)
from app.modules.entregas.esquemas import PayloadEntrega, PayloadRutaIniciada
from app.modules.envios.errores import EventoIdReutilizado, HojaCerrada, HojaSinSalida
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, EstadoRecaudo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento, reglas_vigentes
from app.modules.hojas_ruta.comun import NAMESPACE_SYNC, Hoja, hoja_compartida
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
#: Estado de la hoja tras el regreso del vehículo (D-12 de 3.4): no admite más ítems de la cola.
CERRADA = "CERRADA"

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


# --- ENTREGA ---------------------------------------------------------------------------------------------

_EXITO = TipoEvento.INTENTO_EXITOSO.value
_ENTREGADO = EstadoOperativo.ENTREGADO.value
_DESTINATARIO = "DESTINATARIO"
_EFECTIVO = "EFECTIVO"
#: Valores por defecto de las reglas de entrega del contrato (`cuentas.reglas.ReglasContrato`).
_REGLAS_DEFECTO = ReglasContrato()

_HOJAS_DE_BULTOS = text("select id, hoja_ruta_id from app.bultos where envio_id = :e")
_BULTOS_DEL_ENVIO = text(
    "select id, estado::text as estado, custodia_tipo::text as custodia_tipo, custodia_id, hoja_ruta_id"
    " from app.bultos where envio_id = :e"
)
_ENVIO = text(
    "select cuenta_id, monto_recaudo, estado_recaudo::text as estado_recaudo from app.envios where id = :e"
)
_RECEPTOR_ACTIVO = text("select exists (select 1 from app.tipos_receptor where codigo = :c and activo)")


def _regla(reglas: Mapping[str, Any], clave: str) -> Any:
    return reglas.get(clave, getattr(_REGLAS_DEFECTO, clave))


def _validar_contrato(s: Session, datos: PayloadEntrega, reglas: Mapping[str, Any]) -> None:
    """Receptor, firma delegada y evidencias exigidas por el contrato vigente (D-09, D-11, D-12)."""
    tipo = datos.receptor.tipo
    if (
        tipo not in _regla(reglas, "receptores_permitidos")
        or not s.execute(_RECEPTOR_ACTIVO, {"c": tipo}).scalar_one()
    ):
        raise RechazoEntrega(RECEPTOR_NO_PERMITIDO)
    if tipo != _DESTINATARIO and not _regla(reglas, "firma_delegada_permitida"):
        raise RechazoEntrega(FIRMA_DELEGADA_NO_PERMITIDA)
    declaradas = {e.clase for e in datos.evidencias}
    exigidas = {str(c).upper() for c in _regla(reglas, "evidencias_requeridas")}
    if not exigidas <= declaradas:
        raise RechazoEntrega(EVIDENCIA_REQUERIDA)


def _cobro(datos: PayloadEntrega, envio: RowMapping, reglas: Mapping[str, Any]) -> Decimal | None:
    """El valor a cobrar con esta entrega (RECAUDO_COBRADO) o None (D-13..D-16); Decimal exacto."""
    monto: Decimal | None = envio["monto_recaudo"]
    if not (_regla(reglas, "recaudo_permitido") and monto is not None and monto > 0):
        if datos.recaudo is not None:
            raise RechazoEntrega(RECAUDO_NO_PERMITIDO)
        return None
    if envio["estado_recaudo"] != EstadoRecaudo.PENDIENTE.value:
        if datos.recaudo is not None:
            raise RechazoEntrega(RECAUDO_YA_COBRADO)
        return None
    if datos.recaudo is None:
        raise RechazoEntrega(RECAUDO_REQUERIDO)
    if datos.recaudo != monto:
        raise RechazoEntrega(RECAUDO_DISTINTO)
    return monto


def hojas_y_bultos(
    s: Session, envio_id: uuid.UUID, bultos: list[uuid.UUID]
) -> tuple[dict[uuid.UUID, Hoja], dict[uuid.UUID, RowMapping]]:
    """Hojas vigentes de los bultos FOR SHARE (orden de id) y después el envío FOR UPDATE (Pitfall 8); los
    bultos re-leídos ya con el envío bloqueado. BULTO_NO_ENCONTRADO si alguno no es del envío (o no se ve)."""
    hojas_previas = {f.id: f.hoja_ruta_id for f in s.execute(_HOJAS_DE_BULTOS, {"e": envio_id})}
    if any(b not in hojas_previas for b in bultos):
        raise RechazoSync(BULTO_NO_ENCONTRADO)
    hojas: dict[uuid.UUID, Hoja] = {}

    def _compartir(ids: set[uuid.UUID | None]) -> None:
        for h in sorted(i for i in ids if i is not None and i not in hojas):
            hojas[h] = hoja_compartida(s, h)

    _compartir({hojas_previas[b] for b in bultos})
    bloquear_envio(s, envio_id)
    filas = {f["id"]: f for f in s.execute(_BULTOS_DEL_ENVIO, {"e": envio_id}).mappings()}
    # Asignado o transferido entre la lectura y el candado del envío: con el envío bloqueado ya no cambia.
    _compartir({filas[b]["hoja_ruta_id"] for b in bultos})
    return hojas, filas


def _fecha_del_hecho(s: Session, item: ItemSyncIn, bultos: list[uuid.UUID], ctx: ContextoLote) -> date:
    """Fecha de Bogotá de la entrega para juzgar el contrato (WR-02, D-22): la del teléfono si es creíble;
    si el servidor la descarta para algún bulto (futura o anterior a su asignación), la del servidor. Así una
    entrega hecha sin señal que sube al otro día se juzga con las reglas que regían al entregar (las que el
    teléfono descargó), y la hora del teléfono no puede ir más atrás que la asignación del bulto."""
    descartada = any(hora_absurda(s, item.hora_dispositivo, b, ctx.ahora) for b in bultos)
    return (ctx.ahora if descartada else item.hora_dispositivo).astimezone(BOGOTA).date()


def payload_tolerante[M: BaseModel](modelo: type[M], payload: Mapping[str, Any]) -> M:
    """Valida el payload de un ítem con `modelo` (ENTREGA, NOVEDAD). Una `ubicacion` inválida (precisión
    absurda de una posición por red, hora en otra escala, coordenadas fuera de rango) nunca rechaza el ítem
    (D-04 de 3.3, WR-01; D-02 de 3.4): si es el único problema, se valida otra vez sin el punto y con
    `ubicacion_falta = SIN_POSICION`, y la consola la marca SIN_COORDENADAS. Cualquier otro error es
    PAYLOAD_INVALIDO."""
    try:
        return modelo.model_validate(payload)
    except ValidationError as e:
        solo_ubicacion = payload.get("ubicacion") is not None and "ubicacion_falta" not in payload
        if not (solo_ubicacion and all(err["loc"][:1] == ("ubicacion",) for err in e.errors())):
            raise PayloadInvalidoSync() from None
    sin_punto = {k: v for k, v in payload.items() if k != "ubicacion"} | {"ubicacion_falta": "SIN_POSICION"}
    try:
        return modelo.model_validate(sin_punto)
    except ValidationError:  # pragma: no cover (el único error era la ubicación)
        raise PayloadInvalidoSync() from None


def registrar_entrega(s: Session, ctx: ContextoLote, item: ItemSyncIn) -> ItemSyncOut:
    """El repartidor entregó uno o varios bultos de un envío (D-05..D-16)."""
    datos = payload_tolerante(PayloadEntrega, item.payload)
    bultos = sorted(datos.bultos)
    evento_id = evento_id_sync(ctx.actor, item.id)

    previo = evento_previo(s, evento_id)
    if previo is not None:  # reenvío: antes de rearmar el payload (la hoja pudo cambiar, Pitfall 6)
        if (previo["tipo"], previo["bulto_id"], previo["hora_dispositivo"]) != (
            _EXITO,
            bultos[0],
            item.hora_dispositivo,
        ):
            raise RechazoSync(ITEM_REUTILIZADO)
        return item_duplicado(item, previo["hora_servidor"])

    hojas, filas = hojas_y_bultos(s, datos.envio_id, bultos)
    for b in bultos:
        f = filas[b]
        if f["estado"] == _ENTREGADO:
            raise RechazoEntrega(YA_ENTREGADO)
        h = hojas.get(f["hoja_ruta_id"])
        if h is not None and h.estado == CERRADA:
            # D-12 de 3.4: lo que sube después del regreso. Sin esto, un bulto FALTANTE de la hoja cerrada
            # daría TRANSICION_INVALIDA (la matriz corre antes que `_validar_rutas`).
            raise HojaCerrada()
        if f["custodia_tipo"] == _REPARTIDOR and f["custodia_id"] != ctx.actor:
            raise RechazoSync(LO_TIENE_OTRO)
        if h is None or h.repartidor_usuario_id != ctx.actor:
            raise RechazoSync(NO_EN_TU_HOJA)

    envio = s.execute(_ENVIO, {"e": datos.envio_id}).mappings().one()
    reglas = reglas_vigentes(s, envio["cuenta_id"], en=_fecha_del_hecho(s, item, bultos, ctx), o_hoy=True)
    _validar_contrato(s, datos, reglas)
    cobro = _cobro(datos, envio, reglas)

    if ctx.revocado_en is not None:
        for b in bultos:
            asignado = ultimo_asignado(s, b)
            if asignado is not None and asignado > ctx.revocado_en:
                raise RechazoSync(TELEFONO_DESACTIVADO)

    comun: dict[str, Any] = {
        "entrega_id": str(item.id),
        "receptor_tipo": datos.receptor.tipo,
        "receptor_nombre": datos.receptor.nombre,
        "receptor_documento_tipo": datos.receptor.documento_tipo,
        "receptor_documento": datos.receptor.documento,  # solo aquí (D-10): nunca en la respuesta
        "evidencias": [{"id": str(e.id), "clase": e.clase, "sha256": e.sha256} for e in datos.evidencias],
    }
    if datos.observaciones is not None:
        comun["observaciones"] = datos.observaciones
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
            anotaciones = hora_absurda(s, item.hora_dispositivo, b, ctx.ahora)
            if ctx.revocado_en is not None:
                anotaciones["dispositivo_revocado"] = True
            registrados.append(
                registrar_evento(
                    s,
                    EventoNuevo(
                        id=evento_id if i == 0 else uuid.uuid5(NAMESPACE_SYNC, f"{ctx.actor}:{item.id}:{b}"),
                        envio_id=datos.envio_id,
                        bulto_id=b,
                        tipo=TipoEvento.INTENTO_EXITOSO,
                        actor_tipo=ActorTipo.USUARIO,
                        actor_id=ctx.actor,
                        hora_dispositivo=item.hora_dispositivo,
                        coordenadas=coordenadas,
                        dispositivo_id=ctx.dispositivo_id,
                        payload={"hoja_ruta_id": str(h.id), "vehiculo_id": str(h.vehiculo_id), **comun},
                    ),
                    anotaciones=anotaciones,
                )
            )
        if cobro is not None:
            anotaciones = hora_absurda(s, item.hora_dispositivo, bultos[0], ctx.ahora)
            if ctx.revocado_en is not None:
                anotaciones["dispositivo_revocado"] = True
            registrar_evento(
                s,
                EventoNuevo(
                    id=uuid.uuid5(NAMESPACE_SYNC, f"{ctx.actor}:{item.id}:RECAUDO_COBRADO"),
                    envio_id=datos.envio_id,
                    tipo=TipoEvento.RECAUDO_COBRADO,
                    actor_tipo=ActorTipo.USUARIO,
                    actor_id=ctx.actor,
                    hora_dispositivo=item.hora_dispositivo,
                    dispositivo_id=ctx.dispositivo_id,
                    payload={
                        "hoja_ruta_id": str(filas[bultos[0]]["hoja_ruta_id"]),
                        "entrega_id": str(item.id),
                        "valor": str(cobro),
                        "medio": _EFECTIVO,
                    },
                ),
                anotaciones=anotaciones,
            )
    except EventoIdReutilizado:
        raise RechazoSync(ITEM_REUTILIZADO) from None

    evidencias.declarar(
        s,
        entrega_id=item.id,
        envio_id=datos.envio_id,
        cuenta_id=envio["cuenta_id"],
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
