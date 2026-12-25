"""Decisiones del coordinador sobre una novedad, desde la consola (fase 3.4, D-06, D-08, D-15, D-16).

`decidir` aplica una decisión a los bultos de un envío que la admiten, con un evento por bulto (siempre por
`registrar_evento`, regla 3), dentro de `idempotente` (ámbito `novedades.decision`, regla 4):

- REINTENTAR: NOVEDAD_DECISION `{decision}` sobre los bultos DEVUELTO_BODEGA (→ DISPONIBLE_ASIGNACION). Nunca
  sobre un bulto que sigue con el repartidor (Hallazgo 3, T-3.4-43): CON_NOVEDAD o REPROGRAMADO →
  NO_REINTENTABLE.
- INTENTO_EXTRA (motivo obligatorio, T-3.4-42): NOVEDAD_DECISION `{decision, motivo}` sobre los bultos
  DEVUELTO_BODEGA (→ DISPONIBLE_ASIGNACION) y DISPONIBLE_ASIGNACION (sin cambio de estado). Es la única salida
  del bloqueo de intentos agotados (D-06, D-16) y solo vale con el envío agotado (si no, NO_AGOTADO 409;
  WR-02 de la revisión de 3.4): la política cuenta una autorización por tramo entre fallidos, así que ni los
  eventos de varios bultos ni dos decisiones seguidas suben el máximo más de uno.
- REPROGRAMAR (fecha acordada obligatoria, D-08): REPROGRAMADO del coordinador (sin custodia) sobre los
  bultos CON_NOVEDAD, con `hoja_ruta_id` = la hoja vigente del bulto releído bajo el candado del envío
  (contrato de `_validar_reprogramado`, plan 05); NOVEDAD_DECISION `{decision, fecha_acordada}` sobre los
  DEVUELTO_BODEGA (→ DISPONIBLE_ASIGNACION) y DISPONIBLE_ASIGNACION (sin cambio). El rango de la fecha lo
  valida `registrar_evento` (FECHA_ACORDADA_INVALIDA, A6), y también que la política no la bloquee ese día
  (FECHA_FUERA_DE_VENTANA, WR-03 de la revisión de 3.4).

Antes de escribir (`validar_decision`, puro): un envío sin INTENTO_FALLIDO o sin bultos que admitan la
decisión → SIN_NOVEDAD (o NO_REINTENTABLE si los suyos siguen en la calle, para toda decisión); con los
intentos agotados (`politica_del_envio`), REINTENTAR y REPROGRAMAR → INTENTOS_AGOTADOS sin eventos (D-06,
D-16, T-3.4-43b): primero el intento extra con motivo. Un envío por devolver no admite ninguna
decisión (POR_DEVOLVER 409; D-01 de 4.1, ADR-035 §3): primero se cancela la devolución.
`decisiones_permitidas` aplica la misma validación a cada decisión y es lo que `GET /novedades` devuelve por
fila (WR-08 de la revisión de 3.4): la consola no repite estas reglas.

La consola no manda la hora del dispositivo y la API no la inventa (regla 7, WR-04 de la revisión de 3.4): los
eventos se guardan sin `hora_dispositivo` y su hora del hecho es la del servidor (la política la toma con
`coalesce(app.hora_efectiva(v), v.hora_servidor)`, como el FALTANTE del cierre). Ids
`uuid5(NAMESPACE_NOVEDADES, "decisiones:<clave>:<bulto>")`.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, get_args

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.modules.bodega.comun import bloquear_envio
from app.modules.envios.devolucion import por_devolver
from app.modules.envios.errores import EnvioNoEncontrado, IntentosAgotados, PorDevolver
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.intentos import INTENTO_EXTRA, PoliticaIntentos, politica_del_envio
from app.modules.envios.servicio import registrar_evento
from app.modules.novedades.errores import NO_AGOTADO, NO_REINTENTABLE, SIN_NOVEDAD, ConflictoNovedad
from app.modules.novedades.esquemas import BultoDecididoOut, Decision, DecisionNovedadIn, DecisionNovedadOut

#: Ids de los eventos de las decisiones: `uuid5(NAMESPACE_NOVEDADES, "decisiones:<clave>:<bulto>")`.
NAMESPACE_NOVEDADES = uuid.uuid5(uuid.NAMESPACE_URL, "lucg/novedades")

#: Las decisiones en el orden en que la consola las ofrece.
DECISIONES: tuple[Decision, ...] = get_args(Decision)

_E = EstadoOperativo
_CON_NOVEDAD = _E.CON_NOVEDAD.value
_DEVUELTO = _E.DEVUELTO_BODEGA.value
_DISPONIBLE = _E.DISPONIBLE_ASIGNACION.value
_EN_LA_CALLE = frozenset({_CON_NOVEDAD, _E.REPROGRAMADO.value})
#: Estados de bulto sobre los que cada decisión registra un evento.
_ADMITE: dict[str, frozenset[str]] = {
    "REINTENTAR": frozenset({_DEVUELTO}),
    INTENTO_EXTRA: frozenset({_DEVUELTO, _DISPONIBLE}),
    "REPROGRAMAR": frozenset({_CON_NOVEDAD, _DEVUELTO, _DISPONIBLE}),
}

_BULTOS = text(
    "select id, estado::text as estado, hoja_ruta_id from app.bultos where envio_id = :e order by codigo, id"
)
_ESTADOS = text("select id, estado::text as estado from app.bultos where id = any(:b) order by codigo, id")


def validar_decision(decision: Decision, estados: Sequence[str], politica: PoliticaIntentos) -> None:
    """Si la decisión aplica a un envío con bultos en `estados` y esa política; si no, el error que la
    rechaza, sin escribir nada. Puro: lo usan `decidir` (POST) y `decisiones_permitidas` (la lista), así la
    consola solo ofrece lo que el POST acepta (WR-08 de la revisión de 3.4, regla 5)."""
    elegibles = [e for e in estados if e in _ADMITE[decision]]
    if politica.usados == 0 or not elegibles:
        if politica.usados and any(e in _EN_LA_CALLE for e in estados):
            # Lo que queda está con el repartidor (CON_NOVEDAD o REPROGRAMADO): se decide cuando vuelva. Rige
            # para toda decisión, también REPROGRAMAR sobre lo ya reprogramado (WR-08).
            raise ConflictoNovedad(NO_REINTENTABLE)
        raise ConflictoNovedad(SIN_NOVEDAD)
    if politica.agotado and decision != INTENTO_EXTRA:
        raise IntentosAgotados()  # D-16: solo el intento extra con motivo saca del bloqueo
    if decision == INTENTO_EXTRA and not politica.agotado:
        # WR-02: el extra es la salida del bloqueo (D-06), no un aumento general del máximo. Con el envío
        # bloqueado en `_decidir`, un segundo extra (doble clic, otra clave) ya lo ve no agotado.
        raise ConflictoNovedad(NO_AGOTADO)


def decisiones_permitidas(estados: Sequence[str], politica: PoliticaIntentos) -> list[Decision]:
    """Las decisiones que `validar_decision` acepta hoy, en el orden de la consola (WR-08). La fecha concreta
    de REPROGRAMAR la valida el POST (A6, FECHA_FUERA_DE_VENTANA)."""
    permitidas: list[Decision] = []
    for decision in DECISIONES:
        try:
            validar_decision(decision, estados, politica)
        except (ConflictoNovedad, IntentosAgotados):
            continue
        permitidas.append(decision)
    return permitidas


def decidir(s: Session, principal: Principal, datos: DecisionNovedadIn, clave: str) -> DecisionNovedadOut:
    """Registra la decisión del coordinador; reenviar con la misma clave y cuerpo devuelve la misma respuesta
    sin otro evento; con otro cuerpo, 422 IDEMPOTENCY_KEY_REUTILIZADA."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s,
        ambito="novedades.decision",
        clave=clave,
        cuerpo=datos.model_dump(mode="json", exclude_none=True),
        ejecutar=lambda: _decidir(s, actor, datos, clave).model_dump(mode="json"),
    )
    return DecisionNovedadOut.model_validate(respuesta)


def _decidir(s: Session, actor: uuid.UUID, datos: DecisionNovedadIn, clave: str) -> DecisionNovedadOut:
    bloquear_envio(s, datos.envio_id)
    bultos = s.execute(_BULTOS, {"e": datos.envio_id}).all()  # releídos con el envío bloqueado
    if not bultos:
        raise EnvioNoEncontrado(datos.envio_id)
    if por_devolver(s, datos.envio_id):
        raise PorDevolver()
    politica = politica_del_envio(s, datos.envio_id, datetime.now(UTC))
    validar_decision(datos.decision, [b.estado for b in bultos], politica)
    elegidos = [b for b in bultos if b.estado in _ADMITE[datos.decision]]

    decision: dict[str, Any] = {"decision": datos.decision}
    if datos.motivo is not None:
        decision["motivo"] = datos.motivo
    if datos.fecha_acordada is not None:
        decision["fecha_acordada"] = datos.fecha_acordada.isoformat()
    for b in elegidos:
        if b.estado == _CON_NOVEDAD:  # solo con REPROGRAMAR: el coordinador reprograma sin custodia (D-08)
            tipo = TipoEvento.REPROGRAMADO
            payload = {k: v for k, v in decision.items() if k != "decision"}
            payload["hoja_ruta_id"] = None if b.hoja_ruta_id is None else str(b.hoja_ruta_id)
        else:
            tipo, payload = TipoEvento.NOVEDAD_DECISION, decision
        registrar_evento(
            s,
            EventoNuevo(
                id=uuid.uuid5(NAMESPACE_NOVEDADES, f"decisiones:{clave}:{b.id}"),
                envio_id=datos.envio_id,
                bulto_id=b.id,
                tipo=tipo,
                actor_tipo=ActorTipo.USUARIO,
                actor_id=actor,
                hora_dispositivo=None,  # WR-04, regla 7: la consola no la manda; no se inventa con el reloj
                payload=payload,
            ),
        )

    estados = s.execute(_ESTADOS, {"b": [b.id for b in elegidos]}).all()
    return DecisionNovedadOut(
        envio_id=datos.envio_id,
        decision=datos.decision,
        bultos=[BultoDecididoOut(bulto_id=f.id, estado=EstadoOperativo(f.estado)) for f in estados],
    )
