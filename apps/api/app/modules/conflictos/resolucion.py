"""Resolución de un conflicto desde la bandeja (fase 3.5; D-05..D-08; ADR-034 §7, §9; Pitfalls 5, 6 y 7).

`resolver` aplica o descarta un conflicto ABIERTO, siempre con motivo, dentro de `idempotente` (ámbito
`conflictos.resolucion`, regla 4): misma clave y cuerpo → misma respuesta sin escribir; otro cuerpo → 422.
El conflicto se lee `FOR UPDATE`: resolver uno ya resuelto (otra clave, otra pestaña) → 409
CONFLICTO_RESUELTO.

- DESCARTAR: el conflicto queda DESCARTADO con quién, cuándo y motivo; el documento del receptor pasa a
  null en la misma sentencia (D-07). Sin eventos; fotos, nota y causa se conservan con el conflicto.
- APLICAR (solo ENTREGA; si no, 409 NO_APLICABLE): con el envío bloqueado (`bodega.comun.bloquear_envio`),
  por cada bulto del conflicto que no esté ENTREGADO, una CORRECCION por `registrar_evento` (regla 3) con
  id `uuid5(NAMESPACE_CONFLICTOS, "aplicar:<conflicto>:<bulto>")`, `estado_destino` ENTREGADO, custodia
  DESTINATARIO, el motivo, `conflicto_id`, `entrega_id` (= id del ítem: las evidencias declaradas contra
  el conflicto salen en la prueba de entrega), `hoja_ruta_id`, las claves de prueba de la entrega del
  teléfono (receptor con documento, evidencias, gps o ubicacion_falta, observaciones), `corrige_evento_id`
  del FALTANTE si el bulto está FALTANTE, y la hora, el punto y el dispositivo del ítem (regla 7). Con
  todos los bultos ENTREGADO → 409 NADA_QUE_APLICAR. El evento de entrega del teléfono no se registra:
  sobre la hoja CERRADA `registrar_evento` lo rechaza; la CORRECCION parte de `*`.
- Recaudo (D-08, ADR-034 §9, Pitfall 7): si el ítem traía `recaudo`, el recaudo del envío está PENDIENTE
  y el conflicto tiene hoja del repartidor que reportó (CR-01), RECAUDO_COBRADO con el valor reportado (el
  dinero real), medio EFECTIVO y la hoja del conflicto: queda en poder del repartidor de esa hoja aunque
  esté CERRADA (no se reabre) y se legaliza por `POST /hojas-ruta/{id}/legalizaciones`. Si difiere del
  monto, o si no se cobra, `aviso_recaudo` lo dice.
- El conflicto queda APLICADO y el documento pasa a null en la misma sentencia: ya va en el payload de la
  CORRECCION (D-07), que solo `/envios/{id}/entregas` muestra, enmascarado.

Un payload de ENTREGA que no valida (p. ej. rechazado antes de validar) no se aplica (409 NO_APLICABLE):
se descarta.
"""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.modules.bodega.comun import bloquear_envio
from app.modules.conflictos.consulta import SIN_RELACION, EstadoBulto, avisos_y_acciones
from app.modules.conflictos.errores import (
    CONFLICTO_RESUELTO,
    NADA_QUE_APLICAR,
    NO_APLICABLE,
    ConflictoNoEncontrado,
    ConflictoResolucion,
)
from app.modules.conflictos.esquemas import BultoResueltoOut, ResolucionConflictoIn, ResolucionConflictoOut
from app.modules.entregas.esquemas import PayloadEntrega
from app.modules.entregas.servicio import payload_tolerante
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, EstadoRecaudo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.sync.comun import hora_absurda
from app.modules.sync.errores import PayloadInvalidoSync

#: Ids de los eventos de la resolución: `uuid5(NAMESPACE_CONFLICTOS, "aplicar:<conflicto>:<bulto>")`.
NAMESPACE_CONFLICTOS = uuid.uuid5(uuid.NAMESPACE_URL, "lucg/conflictos")

_E = EstadoOperativo
_EFECTIVO = "EFECTIVO"

_CONFLICTO = text(
    "select id, item_id, envio_id, bultos, hoja_ruta_id, tipo, motivo, estado, repartidor_usuario_id,"
    " dispositivo_id, hora_dispositivo, hora_servidor, payload, receptor_documento_tipo, receptor_documento"
    " from app.conflictos_sync where id = :id for update"
)
# Los bultos del conflicto en su orden, con su estado y hoja de hoy (releídos con el envío bloqueado).
_BULTOS = text(
    "select b.id, b.estado::text as estado, b.hoja_ruta_id,"  # noqa: S608 (constante del módulo)
    f" {SIN_RELACION.format(u='cast(:u as uuid)')} as sin_relacion"
    " from unnest(cast(:b as uuid[])) with ordinality as p(id, n)"
    " join app.bultos b on b.id = p.id order by p.n"
)
_FALTANTE = text(
    "select id from app.eventos where bulto_id = :b and tipo = 'FALTANTE'"
    " order by hora_servidor desc, id desc limit 1"
)
_RECAUDO = text("select monto_recaudo, estado_recaudo::text as estado_recaudo from app.envios where id = :e")
# La hoja del conflicto es del repartidor que reportó (CR-01; defensa para los registrados antes).
_HOJA_DEL_REPARTIDOR = text(
    "select exists (select 1 from app.hojas_ruta h join app.repartidores r on r.id = h.repartidor_id"
    " where h.id = :h and r.usuario_id = :u)"
)
_RESOLVER = text(
    "update app.conflictos_sync set estado = :estado, resuelto_por = :u, resuelto_en = now(),"
    " motivo_resolucion = :m, receptor_documento = null, receptor_documento_tipo = null where id = :id"
)


def resolver(
    s: Session, principal: Principal, conflicto_id: uuid.UUID, datos: ResolucionConflictoIn, clave: str
) -> ResolucionConflictoOut:
    """Aplica o descarta el conflicto; reenviar con la misma clave y cuerpo devuelve la misma respuesta sin
    escribir; con otro cuerpo, 422 IDEMPOTENCY_KEY_REUTILIZADA."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s,
        ambito="conflictos.resolucion",
        clave=clave,
        cuerpo={"conflicto_id": str(conflicto_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: _resolver(s, actor, conflicto_id, datos).model_dump(mode="json"),
    )
    return ResolucionConflictoOut.model_validate(respuesta)


def _resolver(
    s: Session, actor: uuid.UUID, conflicto_id: uuid.UUID, datos: ResolucionConflictoIn
) -> ResolucionConflictoOut:
    c = s.execute(_CONFLICTO, {"id": conflicto_id}).mappings().one_or_none()
    if c is None:
        raise ConflictoNoEncontrado()
    if c["estado"] != "ABIERTO":
        raise ConflictoResolucion(CONFLICTO_RESUELTO)

    recaudo_cobrado, aviso_recaudo = False, None
    if datos.accion == "APLICAR":
        if c["tipo"] != "ENTREGA":
            raise ConflictoResolucion(NO_APLICABLE)
        bloquear_envio(s, c["envio_id"])
    filas = s.execute(_BULTOS, {"b": c["bultos"], "u": c["repartidor_usuario_id"]})
    bultos = [EstadoBulto(f.id, f.estado, f.hoja_ruta_id, f.sin_relacion) for f in filas]
    avisos, _ = avisos_y_acciones(
        c["tipo"], c["estado"], bultos, hoja_ruta_id=c["hoja_ruta_id"], motivo=c["motivo"]
    )
    if datos.accion == "APLICAR":
        recaudo_cobrado, aviso_recaudo = _aplicar(s, actor, c, bultos, datos.motivo)

    estado = "APLICADO" if datos.accion == "APLICAR" else "DESCARTADO"
    s.execute(_RESOLVER, {"estado": estado, "u": actor, "m": datos.motivo, "id": conflicto_id})
    releidos = s.execute(_BULTOS, {"b": c["bultos"], "u": c["repartidor_usuario_id"]}).all()
    return ResolucionConflictoOut(
        conflicto_id=conflicto_id,
        estado=estado,
        accion=datos.accion,
        bultos=[BultoResueltoOut(bulto_id=f.id, estado=_E(f.estado)) for f in releidos],
        avisos=avisos,
        recaudo_cobrado=recaudo_cobrado,
        aviso_recaudo=aviso_recaudo,
    )


def _entrega(c: RowMapping) -> PayloadEntrega:
    """El payload del ítem con el documento de vuelta (D-07); NO_APLICABLE si no es una entrega válida."""
    payload = dict(c["payload"])
    receptor = payload.get("receptor")
    if isinstance(receptor, dict):
        payload["receptor"] = {
            **receptor,
            "documento_tipo": c["receptor_documento_tipo"],
            "documento": c["receptor_documento"],
        }
    try:
        return payload_tolerante(PayloadEntrega, payload)
    except PayloadInvalidoSync:
        raise ConflictoResolucion(NO_APLICABLE) from None


def _prueba(datos: PayloadEntrega) -> dict[str, Any]:
    """Las claves de prueba que llevaría la entrega del ítem (`entregas.servicio.registrar_entrega`)."""
    prueba: dict[str, Any] = {
        "receptor_tipo": datos.receptor.tipo,
        "receptor_nombre": datos.receptor.nombre,
        "receptor_documento_tipo": datos.receptor.documento_tipo,
        "receptor_documento": datos.receptor.documento,  # solo aquí (D-07): nunca en la respuesta
        "evidencias": [{"id": str(e.id), "clase": e.clase, "sha256": e.sha256} for e in datos.evidencias],
    }
    if datos.observaciones is not None:
        prueba["observaciones"] = datos.observaciones
    if datos.ubicacion is not None:
        prueba["gps"] = {"precision_m": datos.ubicacion.precision_m, "hora": datos.ubicacion.hora.isoformat()}
    else:
        prueba["ubicacion_falta"] = datos.ubicacion_falta
    return prueba


def _aplicar(
    s: Session, actor: uuid.UUID, c: RowMapping, bultos: list[EstadoBulto], motivo: str
) -> tuple[bool, str | None]:
    """CORRECCION por bulto no entregado y el recaudo; (recaudo cobrado, aviso del recaudo)."""
    pendientes = [b for b in bultos if b.estado != _E.ENTREGADO.value]
    if not pendientes:
        raise ConflictoResolucion(NADA_QUE_APLICAR)
    datos = _entrega(c)
    hoja = None if c["hoja_ruta_id"] is None else str(c["hoja_ruta_id"])
    comun = {
        "estado_destino": _E.ENTREGADO.value,
        "custodia": {"tipo": "DESTINATARIO"},
        "motivo": motivo,
        "conflicto_id": str(c["id"]),
        "entrega_id": str(c["item_id"]),
        "hoja_ruta_id": hoja,
        **_prueba(datos),
    }
    coordenadas = None if datos.ubicacion is None else (datos.ubicacion.lat, datos.ubicacion.lon)
    for b in pendientes:
        corrige = None
        if b.estado == _E.FALTANTE.value:
            corrige = s.execute(_FALTANTE, {"b": b.bulto_id}).scalar_one_or_none()
        registrar_evento(
            s,
            EventoNuevo(
                id=uuid.uuid5(NAMESPACE_CONFLICTOS, f"aplicar:{c['id']}:{b.bulto_id}"),
                envio_id=c["envio_id"],
                bulto_id=b.bulto_id,
                tipo=TipoEvento.CORRECCION,
                actor_tipo=ActorTipo.USUARIO,
                actor_id=actor,
                hora_dispositivo=c["hora_dispositivo"],
                coordenadas=coordenadas,
                dispositivo_id=c["dispositivo_id"],
                payload=comun,
                corrige_evento_id=corrige,
            ),
            anotaciones=_hora_absurda(s, c, b.bulto_id),
        )
    return _cobrar(s, actor, c, datos.recaudo, hoja)


def _hora_absurda(s: Session, c: RowMapping, bulto_id: uuid.UUID) -> dict[str, Any]:
    """La hora del teléfono juzgada como al rechazar el ítem (WR-04, regla 7): contra la `hora_servidor` del
    conflicto y los ASIGNADO registrados hasta entonces. Una reasignación posterior del bulto no la descarta
    (la entrega no queda con la hora del clic del coordinador)."""
    llegada = c["hora_servidor"]
    return hora_absurda(s, c["hora_dispositivo"], bulto_id, llegada, hasta=llegada)


def _cobrar(
    s: Session, actor: uuid.UUID, c: RowMapping, valor: Decimal | None, hoja: str | None
) -> tuple[bool, str | None]:
    """RECAUDO_COBRADO del valor reportado si el envío lo tiene PENDIENTE y hay hoja del repartidor que
    reportó (D-08, Pitfall 7, CR-01)."""
    envio = s.execute(_RECAUDO, {"e": c["envio_id"]}).mappings().one()
    if valor is None:  # WR-01: sin cobro reportado, el recaudo PENDIENTE no puede pasar en silencio
        if envio["estado_recaudo"] == EstadoRecaudo.PENDIENTE.value:
            return False, "No se cobró el recaudo: el teléfono no lo reportó y el del envío está PENDIENTE"
        return False, None
    if envio["estado_recaudo"] != EstadoRecaudo.PENDIENTE.value:
        return False, f"No se cobró el recaudo: el del envío está {envio['estado_recaudo']}"
    if hoja is None:
        return False, "No se cobró el recaudo: el conflicto no tiene hoja de ruta"
    if not s.execute(_HOJA_DEL_REPARTIDOR, {"h": hoja, "u": c["repartidor_usuario_id"]}).scalar_one():
        return False, "No se cobró el recaudo: la hoja del conflicto es de otro repartidor"
    registrar_evento(
        s,
        EventoNuevo(
            id=uuid.uuid5(NAMESPACE_CONFLICTOS, f"aplicar:{c['id']}:RECAUDO_COBRADO"),
            envio_id=c["envio_id"],
            tipo=TipoEvento.RECAUDO_COBRADO,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=actor,
            hora_dispositivo=c["hora_dispositivo"],
            dispositivo_id=c["dispositivo_id"],
            payload={
                "hoja_ruta_id": hoja,
                "entrega_id": str(c["item_id"]),
                "conflicto_id": str(c["id"]),
                "valor": str(valor),
                "medio": _EFECTIVO,
            },
        ),
        anotaciones=_hora_absurda(s, c, c["bultos"][0]),
    )
    monto = envio["monto_recaudo"]
    if monto != valor:
        return True, f"Se cobró lo reportado por el teléfono ({valor}), distinto del monto ({monto})"
    return True, None
