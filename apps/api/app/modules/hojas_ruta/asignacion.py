"""Asignación por escaneo desde la consola (fase 3.1, R40, R34; D-07, D-09..D-13; ADR-029 §3).

- `leer_para_asignar`: identifica el bulto leído con `identificar_bulto` (nunca adivina; IMILE por su guía,
  sin etiqueta LUCG) y dice qué es para esta hoja, con los avisos calculados aquí (regla 5). No escribe nada.
- `asignar`, `desasignar` y `mover`: ASIGNADO / DESASIGNADO por `registrar_evento` con `Idempotency-Key`
  (ámbitos `hojas_ruta.asignaciones`, `.desasignaciones`, `.movimientos`; cuerpo sin la hora del dispositivo)
  e ids `uuid5(NAMESPACE_RUTAS, "<ámbito>:<clave>:<bulto>[:<paso>]")`. Candados siempre hoja (FOR SHARE) →
  envío (FOR UPDATE), y el bulto se re-lee con el envío bloqueado (Pitfall 8): ya en esta hoja → EN_ESTA_HOJA
  sin evento; ASIGNADO en otra → 409 YA_ASIGNADO con la hoja actual. El payload de ruta, la matriz y la zona
  los valida el servicio de eventos (HOJA_INVALIDA, HOJA_CERRADA, TRANSICION_INVALIDA, ZONA_REQUERIDA). El
  movimiento (D-12) registra DESASIGNADO de la hoja de origen y ASIGNADO a esta dentro del mismo
  `idempotente` (savepoint): si el segundo falla, no queda ninguno. La hoja vigente del bulto solo la escribe
  `registrar_evento` (regla 3).

Intentos agotados (fase 3.4, D-06, D-07): un bulto que sería ASIGNABLE, o que está DEVUELTO_BODEGA esperando
al coordinador (D-16), cuyo envío agotó sus intentos en el día de la hoja (`politica_del_envio` con
`momento_del_dia(hoja.fecha, ahora)`, CR-01 de la revisión de 3.4) se lee como INTENTOS_AGOTADOS con los
intentos usados / máximo y el vencimiento de la ventana; el ASIGNADO lo rechaza `registrar_evento` con 409
INTENTOS_AGOTADOS en toda puerta (asignar y mover). En ASIGNABLE va la fecha acordada vigente, de referencia
(D-08, D-10). Un ASIGNADO en otra hoja con el envío agotado se lee INTENTOS_AGOTADOS (con esa hoja en
`otra_hoja`), no EN_OTRA_HOJA movible: el movimiento lo rechazaría (WR-01). Un bulto que se asignaría pero
sigue bajo custodia de un repartidor (el REPROGRAMADO) se lee EN_PODER_REPARTIDOR con su hoja vigente: vuelve
primero a bodega (CR-02 de la revisión de 3.4).

Por devolver (D-01 de 4.1, ADR-035 §3): un bulto que se asignaría, está en otra hoja o se puede devolver, de
un envío con una decisión de devolver que rige, se lee POR_DEVOLVER antes de mirar los intentos. Es solo
presentación: el ASIGNADO lo rechaza `registrar_evento` con 409 POR_DEVOLVER, también al mover.

Los avisos no bloquean (D-10, D-11): ZONA_FUERA (municipio del envío fuera de los del repartidor, solo si su
lista no está vacía, P5), SIN_ZONA, VENCIDO / VENCE_HOY (fecha límite contra `ahora` del servidor, en Bogotá),
CAPACIDAD_SUPERADA (bultos de la hoja + 1 > capacidad del vehículo) y OTRA_HOJA (otro bulto del envío en la
hoja de otro repartidor). Salidas sin datos del destinatario (T-3.1-35). Todas las consultas son constantes.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.modules.bodega.comun import bloquear_envio
from app.modules.bodega.errores import BultoNoEncontrado
from app.modules.bodega.esquemas import CandidatoBultoOut
from app.modules.envios.devolucion import ADMITE_DEVOLVER, por_devolver
from app.modules.envios.errores import HojaCerrada, HojaInvalida, TransicionInvalida
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.intentos import momento_del_dia, politica_del_envio
from app.modules.envios.resolver import BultoIdentificado, Terminal, identificar_bulto
from app.modules.envios.semaforo import horas_amarillo_por_cuenta
from app.modules.envios.servicio import registrar_evento
from app.modules.envios.vencimientos import es_vencido, vence_hoy
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.hojas_ruta.comun import (
    ACTIVOS_EN_HOJA,
    ADMITE_ASIGNAR,
    NAMESPACE_RUTAS,
    Hoja,
    hoja_compartida,
    hoja_sin_candado,
)
from app.modules.hojas_ruta.errores import FechaInvalida, YaAsignado
from app.modules.hojas_ruta.esquemas import (
    AsignacionIn,
    AsignacionOut,
    AvisoAsignacion,
    DesasignacionIn,
    DesasignacionOut,
    LecturaAsignacionOut,
    MovimientoIn,
    MovimientoOut,
    OtraHojaOut,
)
from app.modules.hojas_ruta.hojas import nivel_del_bulto
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.recepcion.lecturas import bodega_principal

_ASIGNADO = EstadoOperativo.ASIGNADO.value
_RETENIDO = EstadoOperativo.BLOQUEADO_BODEGA.value
_DEVUELTO = EstadoOperativo.DEVUELTO_BODEGA.value
_REPARTIDOR = "REPARTIDOR"
_CERRADA = "CERRADA"

# Lo que la pantalla muestra del bulto y lo que deciden el resultado y los avisos, en una sola consulta. Sin
# relación (IMILE) la posición es el orden por (codigo, id) dentro del envío; `de_captura`, como en
# bodega/clasificacion.py. El motivo del retenido es el del último BLOQUEADO del bulto (bodega/retenidos.py).
# `otra` es la hoja de otro bulto del envío con otro repartidor (OTRA_HOJA); `vigente`, la hoja del bulto.
# Ocupación, «N de M» y OTRA_HOJA (y `_EN_HOJA`) cuentan solo los bultos de la hoja por recibir (ASIGNADO)
# o con el repartidor (custodia REPARTIDOR). Los entregados y faltantes conservan la hoja (ADR-029 §2) pero ya
# no ocupan el vehículo ni están pendientes (WR-02 de la revisión de 3.1); el RETORNO_BODEGA limpia la hoja
# vigente (D-10 de 3.4), así que un DEVUELTO_BODEGA ya no está en ninguna.
_DETALLE = text(
    "select e.municipio_codigo, m.nombre as municipio, c.nombre as cuenta, e.zona_id, e.fecha_limite,"
    " e.estado_operativo::text as estado_envio,"
    " coalesce(rel.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
    " coalesce(rb.posicion, (select count(*) from app.bultos x where x.envio_id = b.envio_id"
    "   and (x.codigo, x.id) <= (b.codigo, b.id))) as posicion,"
    " (select count(*) from app.bultos x where x.envio_id = b.envio_id and x.hoja_ruta_id = :h"
    "   and (x.estado = 'ASIGNADO' or x.custodia_tipo = 'REPARTIDOR')) as del_envio_en_hoja,"
    " (select count(*) from app.bultos x where x.hoja_ruta_id = :h"
    "   and (x.estado = 'ASIGNADO' or x.custodia_tipo = 'REPARTIDOR')) as en_hoja,"
    " (select ev.payload->>'motivo' from app.eventos ev where ev.envio_id = b.envio_id"
    "   and ev.tipo = 'BLOQUEADO' and (ev.bulto_id = b.id or ev.bulto_id is null)"
    "   order by ev.hora_servidor desc, ev.id desc limit 1) as motivo_retenido,"
    " r.municipios as municipios_repartidor,"
    " vh.id as vigente_id, vh.numero as vigente_numero, vh.fecha as vigente_fecha,"
    " vr.nombre as vigente_repartidor,"
    " otra.id as otra_id, otra.numero as otra_numero, otra.fecha as otra_fecha,"
    " otra.repartidor as otra_repartidor"
    " from app.bultos b join app.envios e on e.id = b.envio_id join app.cuentas c on c.id = e.cuenta_id"
    " cross join app.repartidores r"
    " left join app.municipios m on m.codigo = e.municipio_codigo"
    " left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " left join app.relaciones rel on rel.id = rb.relacion_id"
    " left join app.hojas_ruta vh on vh.id = b.hoja_ruta_id"
    " left join app.repartidores vr on vr.id = vh.repartidor_id"
    " left join lateral ("
    "   select oh.id, oh.numero, oh.fecha, orp.nombre as repartidor from app.bultos x"
    "    join app.hojas_ruta oh on oh.id = x.hoja_ruta_id"
    "    join app.repartidores orp on orp.id = oh.repartidor_id"
    "    where x.envio_id = b.envio_id and x.id <> b.id and oh.repartidor_id <> r.id"
    "    and (x.estado = 'ASIGNADO' or x.custodia_tipo = 'REPARTIDOR')"
    "    order by oh.fecha desc, oh.numero desc limit 1"
    " ) otra on true"
    " where b.id = :b and r.id = :r"
)


# --- lectura (sin escritura) ------------------------------------------------------------------------------


def leer_para_asignar(
    s: Session, principal: Principal, hoja_id: uuid.UUID, *, codigo: str, ahora: datetime | None = None
) -> LecturaAsignacionOut:
    """Qué es lo leído para esta hoja y qué avisos mostrar (D-09..D-13). No escribe nada; 404 si la hoja no
    existe. `ahora` (por defecto la hora del servidor) decide VENCIDO / VENCE_HOY, el nivel del semáforo y
    los intentos agotados."""
    fijar_contexto(s, principal)
    hoja = hoja_sin_candado(s, hoja_id)
    identificado = identificar_bulto(s, codigo, admite=ADMITE_ASIGNAR)
    if isinstance(identificado, Terminal):
        return _terminal(identificado)
    return _identificado(s, hoja, identificado, ahora or datetime.now(UTC))


def _terminal(t: Terminal) -> LecturaAsignacionOut:
    if t.resultado == "AMBIGUO":
        candidatos = [
            CandidatoBultoOut(
                bulto_id=c.bulto_id,
                envio_id=c.envio_id,
                guia_lucg=c.guia_lucg,
                cuenta_id=c.cuenta_id,
                cuenta=c.cuenta_nombre,
                posicion=c.posicion,
                admite_etiqueta=c.admite_etiqueta,
            )
            for c in t.candidatos
        ]
        return LecturaAsignacionOut(resultado="AMBIGUO", candidatos=candidatos)
    return LecturaAsignacionOut(resultado=t.resultado)


def _otra_hoja(d: Any, prefijo: str) -> OtraHojaOut | None:
    if d[f"{prefijo}_id"] is None:
        return None
    return OtraHojaOut(
        hoja_ruta_id=d[f"{prefijo}_id"],
        numero=d[f"{prefijo}_numero"],
        fecha=d[f"{prefijo}_fecha"],
        repartidor_nombre=d[f"{prefijo}_repartidor"],
    )


def _avisos(d: Any, hoja: Hoja, ahora: datetime) -> list[AvisoAsignacion]:
    """Avisos de un bulto ASIGNABLE (D-10, D-11); ninguno impide asignar."""
    avisos: list[AvisoAsignacion] = []
    municipios = d["municipios_repartidor"] or []
    if municipios and d["municipio_codigo"] is not None and d["municipio_codigo"] not in municipios:
        avisos.append("ZONA_FUERA")
    if d["zona_id"] is None:
        avisos.append("SIN_ZONA")
    if es_vencido(d["fecha_limite"], ahora):
        avisos.append("VENCIDO")
    elif vence_hoy(d["fecha_limite"], ahora):
        avisos.append("VENCE_HOY")
    if int(d["en_hoja"]) + 1 > hoja.capacidad:
        avisos.append("CAPACIDAD_SUPERADA")
    if d["otra_id"] is not None:
        avisos.append("OTRA_HOJA")
    return avisos


def _identificado(s: Session, hoja: Hoja, b: BultoIdentificado, ahora: datetime) -> LecturaAsignacionOut:
    d = s.execute(_DETALLE, {"b": b.bulto_id, "h": hoja.id, "r": hoja.repartidor_id}).mappings().one()
    posicion = int(d["posicion"])
    horas = horas_amarillo_por_cuenta(s, [b.cuenta_id])[b.cuenta_id]
    comun: dict[str, Any] = {
        "fecha_limite": d["fecha_limite"],
        "nivel": nivel_del_bulto(b.estado, d["estado_envio"], d["fecha_limite"], horas, ahora),
        "calculado_en": ahora,
        "bulto_id": b.bulto_id,
        "envio_id": b.envio_id,
        "guia_lucg": b.guia_lucg,
        "codigo_mostrado": codigo_mostrado(
            b.codigo, de_captura=bool(d["de_captura"]), guia=b.guia_lucg, posicion=posicion
        ),
        "posicion": f"{posicion} de {b.total_bultos}",
        "cuenta_id": b.cuenta_id,
        "cuenta": d["cuenta"],
        "municipio_codigo": d["municipio_codigo"],
        "municipio": d["municipio"],
        "estado_bulto": EstadoOperativo(b.estado),
        "elegido_por_guia": b.nivel in {"guia_lucg", "referencia"} and b.total_bultos > 1,
    }
    del_envio, en_hoja = int(d["del_envio_en_hoja"]), int(d["en_hoja"])

    if d["vigente_id"] == hoja.id and b.estado in ACTIVOS_EN_HOJA:
        return LecturaAsignacionOut(
            resultado="EN_ESTA_HOJA",
            en_esta_hoja=f"{del_envio} de {b.total_bultos}",
            ocupacion=f"{en_hoja} de {hoja.capacidad}",
            **comun,
        )
    # Un ASIGNADO sin hoja vigente (CORRECCION o sembrado sin payload) no está en ninguna hoja: se asigna
    # liberándolo antes sin hoja (WR-03; ADR-029 §3 y A5).
    asignable = b.estado in ADMITE_ASIGNAR or (b.estado == _ASIGNADO and d["vigente_id"] is None)
    if asignable and b.custodia_tipo == _REPARTIDOR:
        # CR-02: el REPROGRAMADO sigue con el repartidor; vuelve primero a bodega (retorno en el cierre de la
        # hoja `otra_hoja`). El ASIGNADO lo rechaza `registrar_evento` con 409 EN_PODER_REPARTIDOR.
        return LecturaAsignacionOut(
            resultado="EN_PODER_REPARTIDOR",
            otra_hoja=_otra_hoja(d, "vigente"),
            fecha_acordada=politica_del_envio(s, b.envio_id, ahora).fecha_acordada,
            **comun,
        )
    en_otra = b.estado == _ASIGNADO and d["vigente_id"] is not None
    if (asignable or en_otra or b.estado in ADMITE_DEVOLVER) and por_devolver(s, b.envio_id):
        return LecturaAsignacionOut(
            resultado="POR_DEVOLVER", otra_hoja=_otra_hoja(d, "vigente") if en_otra else None, **comun
        )
    if asignable or en_otra or b.estado == _DEVUELTO:
        # CR-01: la política en el día de la hoja (la de mañana se llena hoy), como el ASIGNADO. WR-01:
        # también antes de EN_OTRA_HOJA, porque mover registra un ASIGNADO que la política rechazaría.
        politica = politica_del_envio(s, b.envio_id, momento_del_dia(hoja.fecha, ahora))
        if politica.agotado:  # D-06, D-07: el devuelto agotado espera al coordinador (D-16)
            return LecturaAsignacionOut(
                resultado="INTENTOS_AGOTADOS",
                intentos_usados=politica.usados,
                intentos_maximo=politica.maximo,
                ventana_vence=politica.ventana_vence,
                otra_hoja=_otra_hoja(d, "vigente") if en_otra else None,
                **comun,
            )
        if asignable:
            return LecturaAsignacionOut(
                resultado="ASIGNABLE",
                avisos=_avisos(d, hoja, ahora),
                en_esta_hoja=f"{del_envio + 1} de {b.total_bultos}",
                ocupacion=f"{en_hoja + 1} de {hoja.capacidad}",
                otra_hoja=_otra_hoja(d, "otra"),
                fecha_acordada=politica.fecha_acordada,
                **comun,
            )
    if en_otra:
        return LecturaAsignacionOut(
            resultado="EN_OTRA_HOJA", otra_hoja=_otra_hoja(d, "vigente"), movible=True, **comun
        )
    if b.estado == _RETENIDO:
        return LecturaAsignacionOut(resultado="RETENIDO", motivo_retenido=d["motivo_retenido"], **comun)
    return LecturaAsignacionOut(resultado="NO_ASIGNABLE", **comun)


# --- escrituras (idempotentes) ----------------------------------------------------------------------------

_ENVIO_DEL_BULTO = text("select envio_id from app.bultos where id = :b")
_BULTO = text("select envio_id, estado::text as estado, hoja_ruta_id from app.bultos where id = :b")
_EN_HOJA = text(
    "select count(*) from app.bultos where hoja_ruta_id = :h"
    " and (estado = 'ASIGNADO' or custodia_tipo = 'REPARTIDOR')"
)


@dataclass(frozen=True)
class _Bulto:
    envio_id: uuid.UUID
    estado: str
    hoja_ruta_id: uuid.UUID | None


def _leer_bulto(s: Session, bulto_id: uuid.UUID) -> _Bulto:
    f = s.execute(_BULTO, {"b": bulto_id}).one()
    hoja = None if f.hoja_ruta_id is None else uuid.UUID(str(f.hoja_ruta_id))
    return _Bulto(uuid.UUID(str(f.envio_id)), f.estado, hoja)


def _bulto_bloqueado(s: Session, bulto_id: uuid.UUID) -> _Bulto:
    """El bulto re-leído con su envío bloqueado FOR UPDATE; se llama después del candado de la hoja (orden
    hoja → envío, Pitfall 8). 404 si no existe o no es visible."""
    envio = s.execute(_ENVIO_DEL_BULTO, {"b": bulto_id}).scalar_one_or_none()
    if envio is None:
        raise BultoNoEncontrado()
    bloquear_envio(s, uuid.UUID(str(envio)))
    return _leer_bulto(s, bulto_id)


def _hoja_que_admite_bultos(s: Session, hoja_id: uuid.UUID) -> Hoja:
    """La hoja con candado compartido, si admite bultos: no CERRADA (HOJA_CERRADA) y de hoy o de un día por
    venir en Bogotá (FECHA_INVALIDA): el repartidor solo ve y recibe la de hoy (WR-04; P6 de ADR-029)."""
    h = hoja_compartida(s, hoja_id)
    if h.estado == _CERRADA:
        raise HojaCerrada()
    if h.fecha < hoy_bogota():
        raise FechaInvalida()
    return h


def _en_hoja(s: Session, hoja_id: uuid.UUID) -> int:
    return int(s.execute(_EN_HOJA, {"h": hoja_id}).scalar_one())


def _payload_asignado(h: Hoja) -> dict[str, Any]:
    """ADR-029 §3: el ASIGNADO lleva la hoja, su vehículo (R34) y su repartidor (la ficha)."""
    return {
        "hoja_ruta_id": str(h.id),
        "vehiculo_id": str(h.vehiculo_id),
        "repartidor_id": str(h.repartidor_id),
    }


def _evento(
    s: Session,
    *,
    id_: uuid.UUID,
    tipo: TipoEvento,
    actor: uuid.UUID,
    envio_id: uuid.UUID,
    bulto_id: uuid.UUID,
    payload: dict[str, Any],
    hora_dispositivo: datetime,
) -> uuid.UUID:
    registrado = registrar_evento(
        s,
        EventoNuevo(
            id=id_,
            envio_id=envio_id,
            bulto_id=bulto_id,
            tipo=tipo,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=actor,
            hora_dispositivo=hora_dispositivo,
            ubicacion_id=bodega_principal(s),
            payload=payload,
        ),
    )
    return registrado.evento_id


def _escribir[M: BaseModel](
    s: Session,
    principal: Principal,
    *,
    ambito: str,
    clave: str,
    hoja_id: uuid.UUID,
    bulto_id: uuid.UUID,
    salida: type[M],
    ejecutar: Callable[[uuid.UUID], M],
) -> M:
    """Envoltorio común: contexto e idempotencia (regla 4). El cuerpo canónico es (hoja, bulto): la hora del
    dispositivo no entra en la comparación y vale la de la primera vez. Reenviar con la misma clave y cuerpo
    devuelve la misma respuesta sin otro evento; con otro cuerpo, 422 IDEMPOTENCY_KEY_REUTILIZADA."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s,
        ambito=ambito,
        clave=clave,
        cuerpo={"hoja_ruta_id": str(hoja_id), "bulto_id": str(bulto_id)},
        ejecutar=lambda: ejecutar(actor).model_dump(mode="json"),
    )
    return salida.model_validate(respuesta)


def asignar(
    s: Session, principal: Principal, hoja_id: uuid.UUID, datos: AsignacionIn, clave: str
) -> AsignacionOut:
    """Asigna el bulto leído a la hoja (D-09): ASIGNADO con la hoja, su vehículo y su repartidor. La hoja
    puede estar EN_CURSO (recarga, D-06), nunca CERRADA."""
    return _escribir(
        s,
        principal,
        ambito="hojas_ruta.asignaciones",
        clave=clave,
        hoja_id=hoja_id,
        bulto_id=datos.bulto_id,
        salida=AsignacionOut,
        ejecutar=lambda actor: _asignar(s, actor, hoja_id, datos, clave),
    )


def _asignar(
    s: Session, actor: uuid.UUID, hoja_id: uuid.UUID, datos: AsignacionIn, clave: str
) -> AsignacionOut:
    h = _hoja_que_admite_bultos(s, hoja_id)
    b = _bulto_bloqueado(s, datos.bulto_id)
    evento_id: uuid.UUID | None = None
    # Ya en esta hoja (otra consola u otra clave): nada que registrar. Solo si sigue en su trabajo; un
    # REPROGRAMADO conserva la hoja y se vuelve a asignar con evento (WR-01).
    if b.hoja_ruta_id != h.id or b.estado not in ACTIVOS_EN_HOJA:
        if b.estado == _ASIGNADO and b.hoja_ruta_id is not None:
            raise YaAsignado(b.hoja_ruta_id, movible=True)  # otra consola lo asignó a otra hoja
        if b.estado == _ASIGNADO:
            # Sin hoja vigente (CORRECCION o sembrado sin payload): se libera sin hoja y se asigna, en el
            # mismo savepoint de `idempotente` (WR-03; ADR-029 §3 y A5).
            _evento(
                s,
                id_=uuid.uuid5(NAMESPACE_RUTAS, f"asignaciones:{clave}:{datos.bulto_id}:desasignado"),
                tipo=TipoEvento.DESASIGNADO,
                actor=actor,
                envio_id=b.envio_id,
                bulto_id=datos.bulto_id,
                payload={},
                hora_dispositivo=datos.hora_dispositivo,
            )
        evento_id = _evento(
            s,
            id_=uuid.uuid5(NAMESPACE_RUTAS, f"asignaciones:{clave}:{datos.bulto_id}"),
            tipo=TipoEvento.ASIGNADO,
            actor=actor,
            envio_id=b.envio_id,
            bulto_id=datos.bulto_id,
            payload=_payload_asignado(h),
            hora_dispositivo=datos.hora_dispositivo,
        )
    return AsignacionOut(
        resultado="EN_ESTA_HOJA" if evento_id is None else "ASIGNADO",
        evento_id=evento_id,
        bulto_id=datos.bulto_id,
        envio_id=b.envio_id,
        hoja_ruta_id=h.id,
        estado_bulto=EstadoOperativo(_leer_bulto(s, datos.bulto_id).estado),
        en_esta_hoja=_en_hoja(s, h.id),
        capacidad=h.capacidad,
    )


def desasignar(
    s: Session, principal: Principal, hoja_id: uuid.UUID, datos: DesasignacionIn, clave: str
) -> DesasignacionOut:
    """Quita de la hoja un bulto que sigue ASIGNADO (D-07): DESASIGNADO → DISPONIBLE_ASIGNACION sin hoja. Uno
    EN_PODER_REPARTIDOR responde TRANSICION_INVALIDA (vuelve por RETORNO_BODEGA en 3.4); uno de otra hoja,
    HOJA_INVALIDA; un envío sin zona, ZONA_REQUERIDA (invariante de 2.5)."""
    return _escribir(
        s,
        principal,
        ambito="hojas_ruta.desasignaciones",
        clave=clave,
        hoja_id=hoja_id,
        bulto_id=datos.bulto_id,
        salida=DesasignacionOut,
        ejecutar=lambda actor: _desasignar(s, actor, hoja_id, datos, clave),
    )


def _desasignar(
    s: Session, actor: uuid.UUID, hoja_id: uuid.UUID, datos: DesasignacionIn, clave: str
) -> DesasignacionOut:
    hoja_compartida(s, hoja_id)
    b = _bulto_bloqueado(s, datos.bulto_id)
    # Sin hoja vigente (ASIGNADO por CORRECCION o sembrado sin payload) se libera sin `hoja_ruta_id`
    # (ADR-029 §3, WR-03); con otra hoja, el servicio responde HOJA_INVALIDA.
    evento_id = _evento(
        s,
        id_=uuid.uuid5(NAMESPACE_RUTAS, f"desasignaciones:{clave}:{datos.bulto_id}"),
        tipo=TipoEvento.DESASIGNADO,
        actor=actor,
        envio_id=b.envio_id,
        bulto_id=datos.bulto_id,
        payload={} if b.hoja_ruta_id is None else {"hoja_ruta_id": str(hoja_id)},
        hora_dispositivo=datos.hora_dispositivo,
    )
    return DesasignacionOut(
        evento_id=evento_id,
        bulto_id=datos.bulto_id,
        envio_id=b.envio_id,
        estado_bulto=EstadoOperativo(_leer_bulto(s, datos.bulto_id).estado),
        en_esta_hoja=_en_hoja(s, hoja_id),
    )


def mover(
    s: Session, principal: Principal, hoja_id: uuid.UUID, datos: MovimientoIn, clave: str
) -> MovimientoOut:
    """Mueve a esta hoja un bulto ASIGNADO en otra (D-12, con confirmación): DESASIGNADO de la hoja de origen
    y ASIGNADO a esta, en ese orden y en la misma transacción. Si el ASIGNADO falla (p. ej. HOJA_CERRADA) no
    queda el DESASIGNADO."""
    return _escribir(
        s,
        principal,
        ambito="hojas_ruta.movimientos",
        clave=clave,
        hoja_id=hoja_id,
        bulto_id=datos.bulto_id,
        salida=MovimientoOut,
        ejecutar=lambda actor: _mover(s, actor, hoja_id, datos, clave),
    )


def _mover(
    s: Session, actor: uuid.UUID, hoja_id: uuid.UUID, datos: MovimientoIn, clave: str
) -> MovimientoOut:
    h = _hoja_que_admite_bultos(s, hoja_id)
    b = _bulto_bloqueado(s, datos.bulto_id)
    if b.hoja_ruta_id == h.id:
        raise HojaInvalida("El bulto ya está en esta hoja de ruta")
    if b.estado != _ASIGNADO:
        raise TransicionInvalida(
            EstadoOperativo(b.estado),
            TipoEvento.DESASIGNADO,
            ActorTipo.USUARIO,
            "solo se mueve un bulto asignado",
        )
    origen = b.hoja_ruta_id
    if origen is None:
        raise HojaInvalida("El bulto no está en otra hoja de ruta")
    comun: dict[str, Any] = {
        "actor": actor,
        "envio_id": b.envio_id,
        "bulto_id": datos.bulto_id,
        "hora_dispositivo": datos.hora_dispositivo,
    }
    desasignado = _evento(
        s,
        id_=uuid.uuid5(NAMESPACE_RUTAS, f"movimientos:{clave}:{datos.bulto_id}:desasignado"),
        tipo=TipoEvento.DESASIGNADO,
        payload={"hoja_ruta_id": str(origen)},
        **comun,
    )
    asignado = _evento(
        s,
        id_=uuid.uuid5(NAMESPACE_RUTAS, f"movimientos:{clave}:{datos.bulto_id}:asignado"),
        tipo=TipoEvento.ASIGNADO,
        payload=_payload_asignado(h),
        **comun,
    )
    return MovimientoOut(
        desasignado_id=desasignado,
        asignado_id=asignado,
        bulto_id=datos.bulto_id,
        envio_id=b.envio_id,
        hoja_origen_id=origen,
        hoja_ruta_id=h.id,
        en_esta_hoja=_en_hoja(s, h.id),
        capacidad=h.capacidad,
    )
