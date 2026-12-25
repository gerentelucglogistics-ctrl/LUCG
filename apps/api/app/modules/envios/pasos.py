"""Pasos de la historia de un envío: en qué evento ocurrió cada cosa (R52; D-10, D-11 de 4.2).

La derivación solo entrega el estado final y FACTURABLE no guarda cuándo. Aquí se repite paso a paso con
`aplicar_envio`, en el mismo orden (hora_servidor, id) y con el `evento_facturable` del día de Bogotá de
cada registro, como `registrar_evento`. Solo lectura y sin cambiar la derivación.

`hora_servidor` ordena y elige el contrato; `hecho_en` (la hora en que ocurrió) es la que fecha.

La lectura va por lotes, una sentencia cada `LOTE_HISTORIAS` envíos, siempre bajo la RLS de la sesión. El
payload entra sin `PAYLOAD_SENSIBLE` (`custodia._aplicable`).
"""

import uuid
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from itertools import batched

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.envios.custodia import _aplicable
from app.modules.envios.derivacion import (
    EstadoBulto,
    EventoAplicable,
    ProyeccionEnvio,
    aplicar_envio,
    inicial_envio,
)
from app.modules.envios.estados import EstadoFacturacion, EstadoOperativo, TipoEvento, agregar_estado
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.seguimiento import _HORA, _HORA_RECIBO
from app.modules.envios.servicio import _facturable, reglas_del_contrato

LOTE_HISTORIAS = 500


@dataclass(frozen=True)
class EventoHistoria:
    evento: EventoAplicable
    hecho_en: datetime


@dataclass(frozen=True)
class Historia:
    """Un envío y sus eventos; `bultos` = (id, código)."""

    envio_id: uuid.UUID
    cuenta_id: uuid.UUID
    monto_recaudo: Decimal | None
    bultos: tuple[tuple[uuid.UUID, str], ...]
    eventos: tuple[EventoHistoria, ...]


@dataclass(frozen=True)
class Paso:
    """Un evento aplicado: la proyección antes y después. Un paso en `conflicto` no cambió nada."""

    evento: EventoAplicable
    hecho_en: datetime
    antes: ProyeccionEnvio
    despues: ProyeccionEnvio
    afectados: tuple[uuid.UUID, ...]
    conflicto: bool
    evento_facturable: str


@dataclass(frozen=True)
class HechoFacturable:
    """`paso` = el hecho vigente. Sin él, `deshecho` y `correccion` dicen qué se deshizo y con qué."""

    paso: Paso | None
    deshecho: Paso | None
    correccion: Paso | None


@dataclass(frozen=True)
class EstadoAlCierre:
    """`bultos` en el orden de la proyección; `estado` None en el que aún no existía al cierre."""

    estado: EstadoOperativo
    bultos: tuple[EstadoBulto, ...]


class HistoriaNoDerivable(Exception):
    """Los eventos guardados no se pueden re-derivar. Solo lleva el tipo del error, sin guías ni valores."""

    def __init__(self, tipo: str) -> None:
        super().__init__(tipo)
        self.tipo = tipo


def pasos(h: Historia, evento_facturable_en: Callable[[date], str]) -> tuple[Paso, ...]:
    """Un paso por evento, en orden (hora_servidor, id). Secuencia inválida → HistoriaNoDerivable.

    Los errores de `evento_facturable_en` (reglas del contrato mal tipadas) salen tal cual: no son de la
    historia.
    """
    salida: list[Paso] = []
    try:
        p = inicial_envio(h.bultos, h.monto_recaudo)
    except ValueError as err:
        raise HistoriaNoDerivable(type(err).__name__) from None
    for eh in sorted(h.eventos, key=lambda x: (x.evento.hora_servidor, x.evento.id)):
        facturable = evento_facturable_en(eh.evento.hora_servidor.astimezone(BOGOTA).date())
        try:
            r = aplicar_envio(p, eh.evento, evento_facturable=facturable)
        except (ErrorDominio, ValueError) as err:
            raise HistoriaNoDerivable(type(err).__name__) from None
        conflicto = r.conflicto is not None
        salida.append(Paso(eh.evento, eh.hecho_en, p, r.proyeccion, r.afectados, conflicto, facturable))
        p = r.proyeccion
    return tuple(salida)


def _es_hecho(p: Paso) -> bool:
    """El agregado llega al evento facturable: antes era otro o la facturación recién pasa a FACTURABLE."""
    if p.conflicto or p.despues.estado != p.evento_facturable:
        return False
    recien_facturable = (
        p.antes.estado_facturacion is EstadoFacturacion.NO_FACTURABLE
        and p.despues.estado_facturacion is EstadoFacturacion.FACTURABLE
    )
    return p.antes.estado != p.evento_facturable or recien_facturable


def hecho_facturable(ps: tuple[Paso, ...]) -> HechoFacturable:
    """El último hecho (D-10). Lo deshace solo una CORRECCION que saca al envío del estado que dejó (D-11):
    avanzar a otro estado no lo deshace."""
    hecho: Paso | None = None
    deshecho: Paso | None = None
    correccion: Paso | None = None
    for p in ps:
        if _es_hecho(p):
            hecho, deshecho, correccion = p, None, None
        elif (
            hecho is not None
            and p.evento.tipo is TipoEvento.CORRECCION  # sin estado_destino no cambia el estado
            and p.antes.estado == hecho.evento_facturable
            and p.despues.estado != hecho.evento_facturable
        ):
            hecho, deshecho, correccion = None, hecho, p
    return HechoFacturable(hecho, deshecho, correccion)


def estado_al_cierre(ps: tuple[Paso, ...], cierre: datetime) -> EstadoAlCierre | None:
    """Estado según lo ocurrido hasta `cierre`; None si aún no había ocurrido nada.

    Cada bulto queda como lo dejó el último paso, en orden de registro, que lo afectó y cuyo hecho no es
    posterior al cierre. No se vuelve a plegar una historia filtrada: sin un evento intermedio, la matriz
    puede rechazar el siguiente.
    """
    if not ps:
        return None
    bultos = {b.id: b for b in ps[0].antes.bultos}
    for p in ps:
        # Un paso en conflicto no tiene `afectados`.
        if p.hecho_en <= cierre:
            bultos.update({b.id: b for b in p.despues.bultos if b.id in p.afectados})
    estados = [b.estado for b in bultos.values() if b.estado is not None]
    if not estados:
        return None
    return EstadoAlCierre(agregar_estado(estados), tuple(bultos.values()))


# --- lectura ------------------------------------------------------------------------------------------

# Como `custodia._DATOS`, por conjunto: una sola instantánea por lote. La hora del hecho es la efectiva y, en
# DEVUELTO, la fecha del recibo (las mismas de `seguimiento`).
_HISTORIAS = text(
    "select e.id, e.cuenta_id, e.monto_recaudo,"  # noqa: S608
    " coalesce((select json_agg(json_build_object('id', u.id, 'codigo', u.codigo) order by u.codigo, u.id)"
    "  from app.bultos u where u.envio_id = e.id), '[]'::json) as bultos,"
    " coalesce((select json_agg(json_build_object("
    "   'id', v.id, 'tipo', v.tipo, 'actor_tipo', v.actor_tipo, 'actor_id', v.actor_id,"
    "   'bulto_id', v.bulto_id, 'hora_servidor', v.hora_servidor,"
    "   'ubicacion_id', v.ubicacion_id, 'payload', v.payload,"
    f"   'hecho_en', case when v.tipo = 'DEVUELTO' then {_HORA_RECIBO} else {_HORA} end)"
    "   order by v.hora_servidor, v.id)"
    "  from app.eventos v where v.envio_id = e.id), '[]'::json) as eventos"
    " from app.envios e where e.id = any(:ids) order by e.id"
)

_CONTRATOS = text(
    "select vigente_desde, vigente_hasta, reglas from app.contratos where cuenta_id = :cuenta"
    " order by vigente_desde desc"
)


def leer_historias(s: Session, envio_ids: Sequence[uuid.UUID]) -> Iterator[Historia]:
    """Historias de los envíos visibles en el contexto de `s`, lote a lote; los demás no salen."""
    for lote in batched(dict.fromkeys(envio_ids), LOTE_HISTORIAS):
        for f in s.execute(_HISTORIAS, {"ids": list(lote)}).mappings():
            yield Historia(
                f["id"],
                f["cuenta_id"],
                f["monto_recaudo"],
                tuple((uuid.UUID(b["id"]), b["codigo"]) for b in f["bultos"]),
                tuple(
                    EventoHistoria(_aplicable(ev), datetime.fromisoformat(ev["hecho_en"]))
                    for ev in f["eventos"]
                ),
            )


def facturable_por_fecha(s: Session, cuenta_id: uuid.UUID) -> Callable[[date], str]:
    """`evento_facturable` de la cuenta en cada fecha, con los contratos leídos una sola vez.

    Misma regla que `servicio._CONTRATOS_VIGENTES`: el vigente en la fecha con el inicio más reciente; sin
    contrato, ENTREGADO.
    """
    contratos = s.execute(_CONTRATOS, {"cuenta": cuenta_id}).mappings().all()

    def en(dia: date) -> str:
        vigente = next(
            (
                c
                for c in contratos
                if c["vigente_desde"] <= dia and (c["vigente_hasta"] is None or dia <= c["vigente_hasta"])
            ),
            None,
        )
        return _facturable(reglas_del_contrato(vigente))

    return en
