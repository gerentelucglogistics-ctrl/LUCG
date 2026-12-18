"""Pantalla del repartidor, en línea (fase 3.1, R40, R34; D-01..D-04; ADR-029 §3).

- La hoja es siempre la **de hoy** (Bogotá) y no CERRADA del repartidor de la sesión, resuelta por
  `repartidores.usuario_id = principal.user_id` (Pitfall 12: la custodia guarda `usuarios.id`, la hoja
  `repartidores.id`). Ninguna ruta recibe el id de una hoja del cliente (T-3.1-44).
- `mi_hoja` (D-01): la hoja con «Por recibir» (ASIGNADO) y «Recibidos» (el resto), o `hoja = None`.
- `recibir` (D-02): una lectura, una llamada. Identifica el bulto con `identificar_bulto(...,
  elegir_por_guia=False)` (el repartidor certifica caja por caja: la guía de un envío de varios bultos pide la
  etiqueta del bulto) y, si está ASIGNADO en su hoja, registra CUSTODIA_REPARTIDOR con el repartidor como
  actor y `{hoja_ruta_id, vehiculo_id}` (R34). EN_PODER suyo → YA_RECIBIDO; EN_PODER de otro → TRANSFERIBLE
  con el nombre de quien lo tiene; cualquier otro → NO_EN_TU_HOJA. Nada de eso escribe (D-04).
- `transferir` (D-03): la escanea quien recibe. TRANSFERENCIA con actor = quien recibe y `{hoja_ruta_id de su
  hoja de hoy, vehiculo_id, entrega_repartidor_id}` (el `usuarios.id` que tenía el bulto), nunca con la clave
  de custodia (Pitfall 6): la custodia y la hoja vigente pasan a quien recibe; quien entrega no hace nada.
  Solo desde EN_PODER_REPARTIDOR de otro repartidor (Pitfall 5: un bulto en GUIA_CREADA nunca entra al viaje
  troncal por aquí).
- `recibir_bulto` (fase 3.2, T-3.2-32): la única escritura de CUSTODIA_REPARTIDOR, que usan la lectura en
  línea y la cola de `/sync/eventos`. Los eventos guardan el `dispositivo_id` del teléfono activo (T-3.2-31).
  `hoja_de_hoy` es pública: la usan la descarga y la cola.

No hay rechazo ni dato de rechazo (D-04, PR-11). Escrituras con `Idempotency-Key` (regla 4; ámbitos
`hojas_ruta.recepciones` y `.transferencias`, cuerpo sin la hora del dispositivo) e ids
`uuid5(NAMESPACE_RUTAS, "<ámbito>:<clave>:<bulto>")`. Candados hoja (FOR SHARE) → envío (FOR UPDATE), y el
bulto se re-lee con el envío bloqueado (Pitfall 8). El servicio de eventos vuelve a comprobar custodio = actor
y los payloads de ruta (`_verificar_custodios`, `_validar_rutas`). Salidas sin datos del destinatario
(T-3.1-47). Todas las consultas son constantes.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.modules.bodega.comun import bloquear_envio
from app.modules.bodega.errores import BultoNoEncontrado
from app.modules.envios.esquemas import EventoNuevo, EventoRegistrado
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.resolver import Terminal, identificar_bulto
from app.modules.envios.servicio import registrar_evento
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.hojas_ruta.comun import NAMESPACE_RUTAS, Hoja, hoja_compartida, hoja_sin_candado
from app.modules.hojas_ruta.errores import NoTransferible, SinHojaHoy
from app.modules.hojas_ruta.esquemas import (
    HojaRepartidorOut,
    MiHojaOut,
    RecepcionIn,
    RecepcionOut,
    TransferenciaIn,
    TransferenciaOut,
)
from app.modules.hojas_ruta.hojas import bultos_de_hoja
from app.modules.liquidacion.repartidores import hoy_bogota

_ASIGNADO = EstadoOperativo.ASIGNADO.value
_EN_PODER = EstadoOperativo.EN_PODER_REPARTIDOR.value
_CERRADA = "CERRADA"
_REPARTIDOR = "REPARTIDOR"
#: Lo que el repartidor puede leer con sentido; solo cuenta para elegir por guía, que aquí no se usa.
_ADMITE = frozenset({_ASIGNADO, _EN_PODER})

_HOJA_DE_HOY_TODAS = (
    "select h.id from app.hojas_ruta h join app.repartidores r on r.id = h.repartidor_id"
    " where r.usuario_id = :u and h.fecha = :f"
)
_HOJA_DE_HOY = text(f"{_HOJA_DE_HOY_TODAS} and h.estado <> 'CERRADA'")
_HOJA_DE_HOY_CON_CERRADA = text(_HOJA_DE_HOY_TODAS)
_ENVIO_DEL_BULTO = text("select envio_id from app.bultos where id = :b")
# El bulto tal como está ahora, con lo que muestra la pantalla (sin datos del destinatario). Sin relación
# (IMILE) la posición es el orden por (codigo, id) dentro del envío;
# `de_captura`, como en bodega/clasificacion.py.
_BULTO = text(
    "select b.envio_id, e.guia_lucg, b.codigo, b.estado::text as estado,"
    " b.custodia_tipo::text as custodia_tipo, b.custodia_id as custodio_id, b.hoja_ruta_id,"
    " m.nombre as municipio,"
    " coalesce(rel.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
    " coalesce(rb.posicion, (select count(*) from app.bultos x where x.envio_id = b.envio_id"
    "   and (x.codigo, x.id) <= (b.codigo, b.id))) as posicion,"
    " (select count(*) from app.bultos x where x.envio_id = b.envio_id) as total"
    " from app.bultos b join app.envios e on e.id = b.envio_id"
    " left join app.municipios m on m.codigo = e.municipio_codigo"
    " left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " left join app.relaciones rel on rel.id = rb.relacion_id"
    " where b.id = :b"
)
# Quien tiene el bulto ahora (TRANSFERIBLE): el nombre de su ficha, por `usuarios.id` (Pitfall 12).
_NOMBRE_CUSTODIO = text(
    "select rp.nombre from app.bultos b join app.repartidores rp on rp.usuario_id = b.custodia_id"
    " where b.id = :b and b.custodia_tipo = 'REPARTIDOR'"
)
_CONTEOS = text(
    "select count(*) filter (where estado::text <> :asignado) as recibidos, count(*) as total"
    " from app.bultos where hoja_ruta_id = :h"
)


@dataclass(frozen=True)
class _Bulto:
    id: uuid.UUID
    envio_id: uuid.UUID
    estado: str
    custodia_tipo: str
    custodia_id: uuid.UUID | None
    hoja_ruta_id: uuid.UUID | None
    vista: dict[str, Any]  # lo que la salida muestra del bulto


def _leer_bulto(s: Session, bulto_id: uuid.UUID) -> _Bulto:
    f = s.execute(_BULTO, {"b": bulto_id}).mappings().one()
    posicion = int(f["posicion"])
    return _Bulto(
        id=bulto_id,
        envio_id=f["envio_id"],
        estado=f["estado"],
        custodia_tipo=f["custodia_tipo"],
        custodia_id=f["custodio_id"],
        hoja_ruta_id=f["hoja_ruta_id"],
        vista={
            "bulto_id": bulto_id,
            "envio_id": f["envio_id"],
            "guia_lucg": f["guia_lucg"],
            "codigo_mostrado": codigo_mostrado(
                f["codigo"], de_captura=bool(f["de_captura"]), guia=f["guia_lucg"], posicion=posicion
            ),
            "posicion": f"{posicion} de {f['total']}",
            "municipio": f["municipio"],
            "estado_bulto": EstadoOperativo(f["estado"]),
        },
    )


def _bulto_bloqueado(s: Session, bulto_id: uuid.UUID) -> _Bulto | None:
    """El bulto re-leído con su envío bloqueado FOR UPDATE (después del candado de la hoja, Pitfall 8); None
    si no existe o no es visible."""
    envio = s.execute(_ENVIO_DEL_BULTO, {"b": bulto_id}).scalar_one_or_none()
    if envio is None:
        return None
    bloquear_envio(s, uuid.UUID(str(envio)))
    return _leer_bulto(s, bulto_id)


def hoja_de_hoy(
    s: Session, usuario_id: uuid.UUID, *, bloquear: bool = False, con_cerrada: bool = False
) -> Hoja | None:
    """La hoja de hoy (Bogotá) no CERRADA del repartidor cuyo usuario es `usuario_id`; con `bloquear`, con
    candado compartido (y vuelta a mirar el estado ya con el candado). Con `con_cerrada` (solo lectura: la
    ruta descargada, D-12 de 3.4) también la CERRADA, para que el teléfono vea que se cerró."""
    consulta = _HOJA_DE_HOY_CON_CERRADA if con_cerrada else _HOJA_DE_HOY
    hoja_id = s.execute(consulta, {"u": usuario_id, "f": hoy_bogota()}).scalar_one_or_none()
    if hoja_id is None:
        return None
    hoja_id = uuid.UUID(str(hoja_id))
    h = hoja_compartida(s, hoja_id) if bloquear else hoja_sin_candado(s, hoja_id)
    return None if h.estado == _CERRADA and not con_cerrada else h


# --- mi hoja (D-01) ---------------------------------------------------------------------------------------


def mi_hoja(s: Session, principal: Principal) -> MiHojaOut:
    """La hoja de hoy del repartidor de la sesión con sus bultos por recibir y recibidos; `hoja = None` si no
    tiene (o si la de hoy ya se cerró)."""
    fijar_contexto(s, principal)
    hoy = hoy_bogota()
    h = hoja_de_hoy(s, uuid.UUID(principal.user_id))
    if h is None:
        return MiHojaOut(fecha=hoy, hoja=None)
    bultos = bultos_de_hoja(s, h.id)
    return MiHojaOut(
        fecha=hoy,
        hoja=HojaRepartidorOut(
            id=h.id,
            numero=h.numero,
            fecha=h.fecha,
            estado=h.estado,
            vehiculo_placa=h.vehiculo_placa,
            por_recibir=[b for b in bultos if b.estado == EstadoOperativo.ASIGNADO],
            recibidos=[b for b in bultos if b.estado != EstadoOperativo.ASIGNADO],
        ),
    )


# --- recibir (D-02, D-04) ---------------------------------------------------------------------------------


def recibir(
    s: Session,
    principal: Principal,
    datos: RecepcionIn,
    clave: str,
    *,
    dispositivo_id: str | None = None,
) -> RecepcionOut:
    """Lee un bulto y, si está ASIGNADO en la hoja de hoy del repartidor, lo recibe en la misma llamada.
    Reenviar con la misma clave y código devuelve la misma respuesta sin otro evento; con otro código, 422
    IDEMPOTENCY_KEY_REUTILIZADA. La hora del dispositivo no entra en la comparación.

    `app.idempotencia` no guarda nombres (WR-05): el de quien tiene un bulto TRANSFERIBLE se lee al
    responder."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s,
        ambito="hojas_ruta.recepciones",
        clave=clave,
        cuerpo={"codigo": datos.codigo},
        ejecutar=lambda: _recibir(s, actor, datos, clave, dispositivo_id).model_dump(mode="json"),
    )
    salida = RecepcionOut.model_validate(respuesta)
    if salida.resultado == "TRANSFERIBLE":
        nombre = s.execute(_NOMBRE_CUSTODIO, {"b": salida.bulto_id}).scalar_one_or_none()
        salida = salida.model_copy(update={"entrega_repartidor_nombre": nombre})
    return salida


def _conteos(s: Session, hoja_id: uuid.UUID) -> dict[str, int]:
    f = s.execute(_CONTEOS, {"h": hoja_id, "asignado": _ASIGNADO}).one()
    return {"recibidos": int(f.recibidos), "total": int(f.total)}


def recibir_bulto(
    s: Session,
    actor: uuid.UUID,
    hoja: Hoja,
    bulto: _Bulto,
    *,
    evento_id: uuid.UUID,
    hora_dispositivo: datetime | None,
    dispositivo_id: str | None,
    anotaciones: Mapping[str, Any] | None = None,
) -> EventoRegistrado:
    """La única forma de recibir (T-3.2-32): CUSTODIA_REPARTIDOR del bulto ASIGNADO en `hoja` con el
    repartidor como actor, `{hoja_ruta_id, vehiculo_id}` (R34) y el teléfono que lo leyó (T-3.2-31). La usan
    la lectura en línea y la cola de `/sync/eventos`; quien llama ya tiene la hoja (FOR SHARE) y el envío
    (FOR UPDATE) bloqueados y comprobó que el bulto está ASIGNADO en esa hoja. `anotaciones` son marcas del
    servidor (D-15) que `registrar_evento` valida."""
    return registrar_evento(
        s,
        EventoNuevo(
            id=evento_id,
            envio_id=bulto.envio_id,
            bulto_id=bulto.id,
            tipo=TipoEvento.CUSTODIA_REPARTIDOR,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=actor,
            hora_dispositivo=hora_dispositivo,
            dispositivo_id=dispositivo_id,
            payload={"hoja_ruta_id": str(hoja.id), "vehiculo_id": str(hoja.vehiculo_id)},
        ),
        anotaciones=anotaciones,
    )


def _recibir(
    s: Session, actor: uuid.UUID, datos: RecepcionIn, clave: str, dispositivo_id: str | None
) -> RecepcionOut:
    h = hoja_de_hoy(s, actor, bloquear=True)
    if h is None:
        return RecepcionOut(resultado="SIN_HOJA")
    identificado = identificar_bulto(s, datos.codigo, admite=_ADMITE, elegir_por_guia=False)
    if isinstance(identificado, Terminal):
        return _terminal(identificado, _conteos(s, h.id))
    b = _bulto_bloqueado(s, identificado.bulto_id)
    if b is None:  # borrado entre la identificación y el candado: no hay nada que recibir
        return RecepcionOut(resultado="NO_ENCONTRADO", **_conteos(s, h.id))

    if b.estado == _ASIGNADO and b.hoja_ruta_id == h.id:
        evento = recibir_bulto(
            s,
            actor,
            h,
            b,
            evento_id=uuid.uuid5(NAMESPACE_RUTAS, f"recepciones:{clave}:{b.id}"),
            hora_dispositivo=datos.hora_dispositivo,
            dispositivo_id=dispositivo_id,
        )
        recibido = _leer_bulto(s, b.id)
        return RecepcionOut(
            resultado="RECIBIDO", evento_id=evento.evento_id, **recibido.vista, **_conteos(s, h.id)
        )

    conteos = _conteos(s, h.id)
    if b.estado == _EN_PODER and b.custodia_tipo == _REPARTIDOR:
        if b.custodia_id == actor:
            return RecepcionOut(resultado="YA_RECIBIDO", **b.vista, **conteos)
        return RecepcionOut(resultado="TRANSFERIBLE", **b.vista, **conteos)
    # ASIGNADO en otra hoja o cualquier otro estado: «Este bulto no está en tu hoja; pídelo al coordinador».
    return RecepcionOut(resultado="NO_EN_TU_HOJA", **b.vista, **conteos)


def _terminal(t: Terminal, conteos: dict[str, int]) -> RecepcionOut:
    """Lo leído no señala un bulto único. AMBIGUO va sin candidatos: el repartidor no elige entre bultos que
    pueden ser de otros (T-3.1-44); lee la etiqueta del bulto. Con `elegir_por_guia=False` no hay AGOTADO
    (la guía de varios bultos ya es LEER_CODIGO_BULTO); por si acaso, pide lo mismo."""
    resultado = "LEER_CODIGO_BULTO" if t.resultado == "AGOTADO" else t.resultado
    return RecepcionOut(resultado=resultado, **conteos)


# --- transferir (D-03) ------------------------------------------------------------------------------------


def transferir(
    s: Session,
    principal: Principal,
    datos: TransferenciaIn,
    clave: str,
    *,
    dispositivo_id: str | None = None,
) -> TransferenciaOut:
    """Quien recibe registra la transferencia de un bulto que tiene otro repartidor (después de una lectura
    TRANSFERIBLE). Reenviar con la misma clave y bulto devuelve la misma respuesta sin otro evento."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s,
        ambito="hojas_ruta.transferencias",
        clave=clave,
        cuerpo={"bulto_id": str(datos.bulto_id)},
        ejecutar=lambda: _transferir(s, actor, datos, clave, dispositivo_id).model_dump(mode="json"),
    )
    return TransferenciaOut.model_validate(respuesta)


def _transferir(
    s: Session, actor: uuid.UUID, datos: TransferenciaIn, clave: str, dispositivo_id: str | None
) -> TransferenciaOut:
    h = hoja_de_hoy(s, actor, bloquear=True)
    if h is None:
        raise SinHojaHoy()
    b = _bulto_bloqueado(s, datos.bulto_id)
    if b is None:
        raise BultoNoEncontrado()
    # Solo EN_PODER_REPARTIDOR de otro (Pitfall 5: la matriz también admite TRANSFERENCIA desde GUIA_CREADA,
    # el viaje troncal, que nunca entra por aquí).
    if b.estado != _EN_PODER or b.custodia_tipo != _REPARTIDOR or b.custodia_id in (None, actor):
        raise NoTransferible()
    evento = registrar_evento(
        s,
        EventoNuevo(
            id=uuid.uuid5(NAMESPACE_RUTAS, f"transferencias:{clave}:{b.id}"),
            envio_id=b.envio_id,
            bulto_id=b.id,
            tipo=TipoEvento.TRANSFERENCIA,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=actor,
            hora_dispositivo=datos.hora_dispositivo,
            dispositivo_id=dispositivo_id,
            # Sin la clave de custodia (Pitfall 6): la custodia queda con el actor, quien recibe.
            payload={
                "hoja_ruta_id": str(h.id),
                "vehiculo_id": str(h.vehiculo_id),
                "entrega_repartidor_id": str(b.custodia_id),
            },
        ),
    )
    despues = _leer_bulto(s, b.id)
    return TransferenciaOut(
        evento_id=evento.evento_id,
        bulto_id=b.id,
        envio_id=b.envio_id,
        hoja_ruta_id=h.id,
        estado_bulto=EstadoOperativo(despues.estado),
    )
