"""Cadena de custodia de un envío y de sus bultos, derivada de los eventos (D-14, D-15 de 2.2; R13).

Solo lectura (regla 3): no hay tabla de tramos ni SQL con ventanas. `cadena_custodia` re-ejecuta
`aplicar_envio` (la misma función de `registrar_evento`) sobre los eventos guardados y abre un tramo cada vez
que cambia la custodia (tipo e id) de un bulto o la del envío agregado; así el último tramo coincide con la
proyección por construcción. El primer evento que crea el envío abre siempre el primer tramo.

- La facturación no mueve la custodia: se deriva con el `evento_facturable` por defecto del módulo.
- D-15: una custodia BODEGA con id nulo (eventos del conector anteriores a 0014) se presenta como la bodega
  principal con `supuesto = True`; se compara con el id presentado, así la principal explícita que le sigue
  no abre un tramo nuevo.
- Vista de cuenta: mismo esquema con `actor_id`, `custodio_id` y el nombre del repartidor en null
  (T-2.2-36); el nombre de la bodega sí se muestra.
- Cada tramo lleva la hora del teléfono cruda (`hora_dispositivo`, regla 7) y la hora efectiva
  (`hora_efectiva`, D-17 de 3.3): la que se muestra como hora del hecho; vale `hora_servidor` si el servidor
  descartó la del teléfono (`payload._servidor.hora_dispositivo_descartada`).
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Any

import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.envios.consulta import sin_sensibles
from app.modules.envios.derivacion import EventoAplicable, aplicar_envio, inicial_envio
from app.modules.envios.errores import CadenaNoDerivable, EnvioNoEncontrado
from app.modules.envios.estados import ActorTipo, TipoCustodia, TipoEvento
from app.modules.envios.horas import hora_efectiva


@dataclass(frozen=True)
class Tramo:
    """Un custodio y desde cuándo; `hasta` None = vigente. Evento y actor son los que abrieron el tramo."""

    custodia_tipo: TipoCustodia
    custodio_id: uuid.UUID | None
    supuesto: bool
    desde: datetime
    hasta: datetime | None
    evento_id: uuid.UUID
    evento_tipo: TipoEvento
    actor_tipo: ActorTipo
    actor_id: uuid.UUID | None
    hora_dispositivo: datetime | None
    hora_efectiva: datetime | None


@dataclass(frozen=True)
class CadenaBulto:
    bulto_id: uuid.UUID
    codigo: str
    tramos: tuple[Tramo, ...]


@dataclass(frozen=True)
class CadenaCustodia:
    """Tramos del envío agregado (custodia del bulto representante) y de cada bulto en orden (codigo, id)."""

    envio: tuple[Tramo, ...]
    bultos: tuple[CadenaBulto, ...]


_Clave = tuple[TipoCustodia, uuid.UUID | None]
_Apertura = tuple[_Clave, bool, EventoAplicable]


def _presentar(
    tipo: TipoCustodia, custodio: uuid.UUID | None, principal: uuid.UUID | None
) -> tuple[_Clave, bool]:
    """D-15: BODEGA sin id es la bodega principal, marcada como supuesta."""
    if tipo is TipoCustodia.BODEGA and custodio is None:
        return (tipo, principal), True
    return (tipo, custodio), False


def _abrir(
    aperturas: list[_Apertura],
    tipo: TipoCustodia,
    custodio: uuid.UUID | None,
    principal: uuid.UUID | None,
    e: EventoAplicable,
) -> None:
    clave, supuesto = _presentar(tipo, custodio, principal)
    if not aperturas or aperturas[-1][0] != clave:
        aperturas.append((clave, supuesto, e))


def _tramos(
    aperturas: Sequence[_Apertura], horas_dispositivo: Mapping[uuid.UUID, datetime | None]
) -> tuple[Tramo, ...]:
    hastas = [e.hora_servidor for _, _, e in aperturas[1:]] + [None]
    return tuple(
        Tramo(
            custodia_tipo=tipo,
            custodio_id=custodio,
            supuesto=supuesto,
            desde=e.hora_servidor,
            hasta=hasta,
            evento_id=e.id,
            evento_tipo=e.tipo,
            actor_tipo=e.actor_tipo,
            actor_id=e.actor_id,
            hora_dispositivo=horas_dispositivo.get(e.id),
            hora_efectiva=hora_efectiva(horas_dispositivo.get(e.id), e.hora_servidor, e.payload),
        )
        for ((tipo, custodio), supuesto, e), hasta in zip(aperturas, hastas, strict=True)
    )


def cadena_custodia(
    bultos: Sequence[tuple[uuid.UUID, str]],
    eventos: Sequence[EventoAplicable],
    *,
    bodega_principal: uuid.UUID | None,
    monto_recaudo: Decimal | None = None,
    horas_dispositivo: Mapping[uuid.UUID, datetime | None] | None = None,
) -> CadenaCustodia:
    """Fold de `aplicar_envio` en orden (hora_servidor, id) que registra los cambios de custodia. Sin I/O.

    `bultos` = (id, código); `horas_dispositivo` = hora del dispositivo por id de evento. Lanza los errores de
    dominio de `aplicar_envio` si los eventos no derivan (TransicionInvalida, …).
    """
    p = inicial_envio(bultos, monto_recaudo)
    del_envio: list[_Apertura] = []
    por_bulto: dict[uuid.UUID, list[_Apertura]] = {b.id: [] for b in p.bultos}
    for e in sorted(eventos, key=lambda e: (e.hora_servidor, e.id)):
        nueva = aplicar_envio(p, e).proyeccion
        for b in nueva.bultos:
            if b.estado is not None:
                _abrir(por_bulto[b.id], b.custodia_tipo, b.custodia_id, bodega_principal, e)
        if nueva.estado is not None:
            _abrir(del_envio, nueva.custodia_tipo, nueva.custodia_id, bodega_principal, e)
        p = nueva
    horas = horas_dispositivo or {}
    return CadenaCustodia(
        _tramos(del_envio, horas),
        tuple(CadenaBulto(b.id, b.codigo, _tramos(por_bulto[b.id], horas)) for b in p.bultos),
    )


# --- lectura ------------------------------------------------------------------------------------------

# Una sola sentencia (misma instantánea, como `consulta._DETALLE`) bajo la RLS de la sesión: monto del
# recaudo, bodega principal (por `principal`, nunca por id fijo), bultos en orden (codigo, id) y eventos en el
# orden de la derivación (hora_servidor, id).
_DATOS = text(
    "select e.monto_recaudo, (select b.id from app.bodegas b where b.principal) as principal,"
    " coalesce((select json_agg(json_build_object('id', u.id, 'codigo', u.codigo) order by u.codigo, u.id)"
    "  from app.bultos u where u.envio_id = e.id), '[]'::json) as bultos,"
    " coalesce((select json_agg(json_build_object("
    "   'id', v.id, 'tipo', v.tipo, 'actor_tipo', v.actor_tipo, 'actor_id', v.actor_id,"
    "   'bulto_id', v.bulto_id, 'hora_servidor', v.hora_servidor, 'hora_dispositivo', v.hora_dispositivo,"
    "   'ubicacion_id', v.ubicacion_id, 'payload', v.payload) order by v.hora_servidor, v.id)"
    "  from app.eventos v where v.envio_id = e.id), '[]'::json) as eventos"
    " from app.envios e where e.id = :id"
)

_NOMBRES = text(
    "select 'BODEGA' as tipo, id, nombre from app.bodegas where id = any(:bodegas)"
    " union all select 'REPARTIDOR', usuario_id, nombre from app.repartidores"
    " where usuario_id = any(:repartidores)"
)


def _id(valor: Any) -> uuid.UUID | None:
    return None if valor is None else uuid.UUID(str(valor))


def _hora(valor: Any) -> datetime | None:
    return None if valor is None else datetime.fromisoformat(valor)


def _aplicable(ev: Mapping[str, Any]) -> EventoAplicable:
    # D-10: el payload entra sin `PAYLOAD_SENSIBLE` (documento del receptor); la derivación no lo usa y así
    # ningún tramo ni campo futuro puede sacarlo.
    return EventoAplicable(
        id=uuid.UUID(ev["id"]),
        tipo=TipoEvento(ev["tipo"]),
        actor_tipo=ActorTipo(ev["actor_tipo"]),
        hora_servidor=datetime.fromisoformat(ev["hora_servidor"]),
        actor_id=_id(ev["actor_id"]),
        ubicacion_id=_id(ev["ubicacion_id"]),
        payload=sin_sensibles(ev["payload"]),
        bulto_id=_id(ev["bulto_id"]),
    )


def _nombres(s: Session, tramos: Sequence[Tramo], *, interno: bool) -> dict[tuple[str, uuid.UUID], str]:
    """Nombre de cada bodega y repartidor de los tramos; en la vista de cuenta, solo bodegas (T-2.2-36)."""
    ids: dict[TipoCustodia, set[uuid.UUID]] = {TipoCustodia.BODEGA: set(), TipoCustodia.REPARTIDOR: set()}
    for t in tramos:
        if t.custodio_id is not None and t.custodia_tipo in ids:
            ids[t.custodia_tipo].add(t.custodio_id)
    if not interno:
        ids[TipoCustodia.REPARTIDOR].clear()
    if not any(ids.values()):
        return {}
    filas = s.execute(
        _NOMBRES,
        {"bodegas": list(ids[TipoCustodia.BODEGA]), "repartidores": list(ids[TipoCustodia.REPARTIDOR])},
    )
    return {(tipo, i): nombre for tipo, i, nombre in filas}


def _salida(t: Tramo, nombres: Mapping[tuple[str, uuid.UUID], str], *, interno: bool) -> dict[str, Any]:
    nombre = None if t.custodio_id is None else nombres.get((t.custodia_tipo.value, t.custodio_id))
    tramo = {
        "custodia_tipo": t.custodia_tipo,
        "custodio_id": t.custodio_id,
        "custodio_nombre": nombre,
        "supuesto": t.supuesto,
        "desde": t.desde,
        "hasta": t.hasta,
        "evento_id": t.evento_id,
        "evento_tipo": t.evento_tipo,
        "actor_tipo": t.actor_tipo,
        "actor_id": t.actor_id,
        "hora_dispositivo": t.hora_dispositivo,
        "hora_efectiva": t.hora_efectiva,
    }
    if interno:
        return tramo
    # Vista de cuenta: sin ids internos ni quién es el repartidor; la bodega sí se nombra.
    reducido = {**tramo, "custodio_id": None, "actor_id": None}
    if t.custodia_tipo is TipoCustodia.REPARTIDOR:
        reducido["custodio_nombre"] = None
    return reducido


def obtener_cadena(
    s: Session, envio_id: uuid.UUID, *, interno: bool, bulto_id: uuid.UUID | None = None
) -> dict[str, Any]:
    """Cadena de custodia del envío visible en el contexto de `s` (con `bulto_id`, solo ese bulto).

    Envío invisible o inexistente, o `bulto_id` que no es del envío → EnvioNoEncontrado (404 uniforme,
    T-2.2-37). Eventos que no derivan → CadenaNoDerivable (409), con aviso a Sentry sin valores.
    """
    fila = s.execute(_DATOS, {"id": envio_id}).mappings().one_or_none()
    if fila is None:
        raise EnvioNoEncontrado(envio_id)
    bultos = [(uuid.UUID(b["id"]), b["codigo"]) for b in fila["bultos"]]
    if bulto_id is not None and bulto_id not in {i for i, _ in bultos}:
        raise EnvioNoEncontrado(envio_id)
    try:
        cadena = cadena_custodia(
            bultos,
            [_aplicable(ev) for ev in fila["eventos"]],
            bodega_principal=fila["principal"],
            monto_recaudo=fila["monto_recaudo"],
            horas_dispositivo={uuid.UUID(ev["id"]): _hora(ev["hora_dispositivo"]) for ev in fila["eventos"]},
        )
    except (ErrorDominio, ValueError) as err:
        sentry_sdk.capture_message(
            "envios: cadena de custodia no deriva", level="error", tags={"error": type(err).__name__}
        )
        raise CadenaNoDerivable() from err
    if bulto_id is not None:
        cadena = replace(cadena, bultos=tuple(b for b in cadena.bultos if b.bulto_id == bulto_id))
    todos = [*cadena.envio, *(t for b in cadena.bultos for t in b.tramos)]
    nombres = _nombres(s, todos, interno=interno)
    return {
        "envio_id": envio_id,
        "envio": [_salida(t, nombres, interno=interno) for t in cadena.envio],
        "bultos": [
            {
                "bulto_id": b.bulto_id,
                "codigo": b.codigo,
                "tramos": [_salida(t, nombres, interno=interno) for t in b.tramos],
            }
            for b in cadena.bultos
        ],
    }
