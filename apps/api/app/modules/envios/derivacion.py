"""Derivación pura del estado del envío (D-01, D-03, D-05, D-09, D-12, D-15; R12, R13, R14; ADR-004).

`aplicar` es la única función de transición: la usan `registrar_evento` en vivo y `derivar_estado` al
reconstruir desde los eventos, así proyección y derivación coinciden por construcción. Sin I/O ni reloj.

Orden de evaluación en `aplicar`:
1. CORRECCION (solo USUARIO, sobre un envío existente): va al `estado_destino` sin revalidar la matriz (D-09).
2. EVENTOS_SIN_CAMBIO, si el estado de origen está permitido: recaudo con su propia secuencia, TRANSFERENCIA
   entre repartidores, RECEPCION_CERRADA y CARGO_GENERADO.
3. MATRIZ.
4. Sin fila: un evento CONECTOR sobre un envío existente deja la proyección igual y agrega `MARCA_CONFLICTO`
   (D-12); sobre un envío nuevo, o de cualquier otro actor, lanza `TransicionInvalida` (D-05).
   La marca la decide esta función, nunca la lectura del payload, de
   modo que en vivo y en la re-derivación sale lo mismo (Pitfall 5).

Decisiones registradas:
- `custodia_id` (A5, Open Question 3): REPARTIDOR → `payload["custodia_id"]` o `actor_id`; BODEGA →
  `ubicacion_id`; cualquier otra custodia → None; `(igual)` conserva tipo e id.
- Facturación (Pitfall 6, Open Question 5): `evento_facturable` llega como parámetro (el del contrato
  vigente a la `hora_servidor` del evento; sin contrato, «ENTREGADO»). FACTURABLE es pegajoso: una vez
  alcanzado no vuelve atrás, ni con una CORRECCION. Cambiar `evento_facturable` a mitad de vida no
  re-deriva: límite aceptado.
- Llegada tardía (D-09 de 1.2): IMILE_LLEGADA del CONECTOR sobre un ENTREGADO con `MARCA_SIN_LLEGADA`
  (los archivos se importaron en otro orden) no cambia el estado ni marca conflicto: quita la marca y
  `completa_llegada` le dice a `registrar_evento` que fije la fecha límite. Va antes de la matriz y no es una
  fila de ella (ningún terminal sale por la matriz). Sin la marca, la regla genérica de conflicto.
- IMILE_LLEGADA sobre GUIA_CREADA (D-10 de 1.2): sigue en conflicto hasta la fase 2.3.
- `MARCA_FUERA_COBERTURA` (D-08 de 1.2): la agrega un evento del CONECTOR cuyo payload trae
  `fuera_cobertura` igual a true, en la rama de matriz o de llegada tardía; nunca en conflicto ni en
  CORRECCION. Es determinista porque sale del payload del origen, no de lo que agrega el servidor.
- Ninguna regla depende del nombre de una cuenta; `IMILE_*` son solo valores de TipoEvento.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from functools import reduce
from typing import Any

from app.modules.envios.errores import CorreccionInvalida, PayloadInvalido, TransicionInvalida
from app.modules.envios.estados import (
    EVENTOS_SIN_CAMBIO,
    IGUAL,
    MARCA_CONFLICTO,
    MARCA_FUERA_COBERTURA,
    MARCA_SIN_LLEGADA,
    MATRIZ,
    ActorTipo,
    Destino,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)

EVENTO_FACTURABLE_DEFECTO = EstadoOperativo.ENTREGADO.value

# Secuencia del recaudo (D-15): cada RECAUDO_* exige el estado anterior. NO_APLICA rechaza cualquiera.
_RECAUDO: Mapping[TipoEvento, tuple[EstadoRecaudo, EstadoRecaudo]] = {
    TipoEvento.RECAUDO_COBRADO: (EstadoRecaudo.PENDIENTE, EstadoRecaudo.COBRADO),
    TipoEvento.RECAUDO_LEGALIZADO: (EstadoRecaudo.COBRADO, EstadoRecaudo.LEGALIZADO),
    TipoEvento.RECAUDO_GIRADO: (EstadoRecaudo.LEGALIZADO, EstadoRecaudo.GIRADO),
}


@dataclass(frozen=True)
class Proyeccion:
    """Lo que `envios` guarda como proyección; `estado` None = el envío todavía no existe."""

    estado: EstadoOperativo | None
    custodia_tipo: TipoCustodia
    custodia_id: uuid.UUID | None
    estado_recaudo: EstadoRecaudo
    estado_facturacion: EstadoFacturacion
    marcas: frozenset[str]


@dataclass(frozen=True)
class EventoAplicable:
    """Lo que la derivación necesita de un evento. `hora_dispositivo` no participa: nunca cambia el orden."""

    id: uuid.UUID
    tipo: TipoEvento
    actor_tipo: ActorTipo
    hora_servidor: datetime
    actor_id: uuid.UUID | None = None
    ubicacion_id: uuid.UUID | None = None
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Aplicacion:
    """Resultado de aplicar un evento; `conflicto` explica en español un conflicto del conector (D-12).

    `completa_llegada`: la llegada fija el plazo; crea el envío o completa una entrega sin llegada
    (D-09 de 1.2).
    """

    proyeccion: Proyeccion
    conflicto: str | None
    completa_llegada: bool = False


@dataclass(frozen=True)
class Correccion:
    """Payload validado de un evento CORRECCION (D-09)."""

    estado_destino: EstadoOperativo
    custodia_tipo: TipoCustodia | None
    custodia_id: uuid.UUID | None
    motivo: str
    corrige_evento_id: uuid.UUID | None


def inicial(monto_recaudo: Decimal | None) -> Proyeccion:
    """Proyección antes del primer evento: recaudo PENDIENTE solo si hay monto mayor que cero."""
    recaudo = EstadoRecaudo.PENDIENTE if monto_recaudo and monto_recaudo > 0 else EstadoRecaudo.NO_APLICA
    return Proyeccion(
        None, TipoCustodia.REMITENTE, None, recaudo, EstadoFacturacion.NO_FACTURABLE, frozenset()
    )


def _uuid(valor: Any) -> uuid.UUID | None:
    """None o un UUID; lanza ValueError si el valor no es un UUID válido."""
    if valor is None or isinstance(valor, uuid.UUID):
        return valor
    return uuid.UUID(str(valor))


def leer_correccion(payload: Mapping[str, Any]) -> Correccion:
    """Valida el payload de CORRECCION: estado_destino en el enum, motivo no vacío, resto opcional."""
    try:
        destino = EstadoOperativo(payload.get("estado_destino", ""))
    except ValueError:
        raise CorreccionInvalida("estado_destino ausente o fuera del catálogo de estados") from None
    motivo = payload.get("motivo")
    if not isinstance(motivo, str) or not motivo.strip():
        raise CorreccionInvalida("La corrección exige un motivo")
    custodia = payload.get("custodia")
    custodia_tipo: TipoCustodia | None = None
    custodia_id: uuid.UUID | None = None
    try:
        if custodia is not None:
            if not isinstance(custodia, Mapping):
                raise ValueError
            custodia_tipo = TipoCustodia(custodia.get("tipo", ""))
            custodia_id = _uuid(custodia.get("id"))
        corrige = _uuid(payload.get("corrige_evento_id"))
    except ValueError:
        raise CorreccionInvalida("custodia o corrige_evento_id mal formados") from None
    return Correccion(destino, custodia_tipo, custodia_id, motivo.strip(), corrige)


def _facturar(p: Proyeccion, evento_facturable: str) -> Proyeccion:
    """D-15: pasa a FACTURABLE al llegar al evento facturable; nunca retrocede (pegajoso)."""
    if p.estado == evento_facturable and p.estado_facturacion is EstadoFacturacion.NO_FACTURABLE:
        return replace(p, estado_facturacion=EstadoFacturacion.FACTURABLE)
    return p


def _corregir(p: Proyeccion, e: EventoAplicable) -> Proyeccion:
    if e.actor_tipo is not ActorTipo.USUARIO or p.estado is None:
        motivo = "la corrección es de un usuario y sobre un envío existente"
        raise TransicionInvalida(p.estado, e.tipo, e.actor_tipo, motivo)
    c = leer_correccion(e.payload)
    if c.custodia_tipo is None:
        return replace(p, estado=c.estado_destino)
    return replace(p, estado=c.estado_destino, custodia_tipo=c.custodia_tipo, custodia_id=c.custodia_id)


def _custodia_id(custodia: TipoCustodia, e: EventoAplicable) -> uuid.UUID | None:
    """A5: id del custodio según el tipo de custodia."""
    if custodia is TipoCustodia.REPARTIDOR:
        try:
            return _uuid(e.payload.get("custodia_id")) or e.actor_id
        except ValueError:
            raise PayloadInvalido("custodia_id no es un UUID válido") from None
    if custodia is TipoCustodia.BODEGA:
        return e.ubicacion_id
    return None


def _sin_cambio(p: Proyeccion, e: EventoAplicable) -> Proyeccion:
    """Eventos que no mueven el estado operativo."""
    if e.tipo in _RECAUDO:
        requerido, siguiente = _RECAUDO[e.tipo]
        if p.estado_recaudo is not requerido:
            raise TransicionInvalida(
                p.estado, e.tipo, e.actor_tipo, f"el recaudo está en {p.estado_recaudo.value}"
            )
        return replace(p, estado_recaudo=siguiente)
    if e.tipo is TipoEvento.TRANSFERENCIA:  # entre repartidores: solo cambia el custodio
        return replace(
            p, custodia_tipo=TipoCustodia.REPARTIDOR, custodia_id=_custodia_id(TipoCustodia.REPARTIDOR, e)
        )
    return p  # RECEPCION_CERRADA, CARGO_GENERADO


def _elegir(destinos: tuple[Destino, ...], e: EventoAplicable) -> Destino:
    """La única clave con dos destinos es (nuevo)·ENVIO_CREADO: decide `payload["incluye_recogida"]`."""
    if len(destinos) == 1:
        return destinos[0]
    quiere = (
        EstadoOperativo.PENDIENTE_RECOGIDA
        if e.payload.get("incluye_recogida") is True
        else EstadoOperativo.GUIA_CREADA
    )
    return next(d for d in destinos if d.hacia is quiere)


def _llegada_tardia(p: Proyeccion, e: EventoAplicable) -> bool:
    """D-09 de 1.2: la llegada del conector sobre una entrega importada antes que su llegada."""
    return (
        e.tipo is TipoEvento.IMILE_LLEGADA
        and e.actor_tipo is ActorTipo.CONECTOR
        and p.estado is EstadoOperativo.ENTREGADO
        and MARCA_SIN_LLEGADA in p.marcas
    )


def _con_cobertura(nueva: Proyeccion, e: EventoAplicable) -> Proyeccion:
    """D-08 de 1.2: marca fuera_cobertura solo si el conector la indica con un booleano true."""
    if e.actor_tipo is ActorTipo.CONECTOR and e.payload.get("fuera_cobertura") is True:
        return replace(nueva, marcas=nueva.marcas | {MARCA_FUERA_COBERTURA})
    return nueva


def aplicar(
    p: Proyeccion, e: EventoAplicable, *, evento_facturable: str = EVENTO_FACTURABLE_DEFECTO
) -> Aplicacion:
    """Aplica un evento a la proyección. Lanza TransicionInvalida o CorreccionInvalida si no se admite."""
    if e.tipo is TipoEvento.CORRECCION:
        return Aplicacion(_facturar(_corregir(p, e), evento_facturable), None)

    permitidos = EVENTOS_SIN_CAMBIO.get((e.tipo, e.actor_tipo))
    if permitidos is not None and p.estado in permitidos:
        return Aplicacion(_sin_cambio(p, e), None)

    if _llegada_tardia(p, e):
        sin_marca = replace(p, marcas=p.marcas - {MARCA_SIN_LLEGADA})
        return Aplicacion(_con_cobertura(sin_marca, e), None, completa_llegada=True)

    destinos = MATRIZ.get((p.estado, e.tipo, e.actor_tipo))
    if destinos is None:
        # Sin envío no hay proyección que marcar: el conflicto del conector solo aplica a envíos existentes.
        if e.actor_tipo is ActorTipo.CONECTOR and p.estado is not None:
            motivo = f"{e.tipo.value} no aplica sobre {p.estado.value}: se registra sin cambiar el estado"
            return Aplicacion(replace(p, marcas=p.marcas | {MARCA_CONFLICTO}), motivo)
        raise TransicionInvalida(p.estado, e.tipo, e.actor_tipo)

    d = _elegir(destinos, e)
    if d.custodia is IGUAL:
        nueva = replace(p, estado=d.hacia)
    else:
        nueva = replace(p, estado=d.hacia, custodia_tipo=d.custodia, custodia_id=_custodia_id(d.custodia, e))
    if p.estado is None and e.tipo is TipoEvento.IMILE_ENTREGA:
        nueva = replace(nueva, marcas=nueva.marcas | {MARCA_SIN_LLEGADA})
    crea_por_llegada = p.estado is None and e.tipo is TipoEvento.IMILE_LLEGADA
    return Aplicacion(
        _facturar(_con_cobertura(nueva, e), evento_facturable), None, completa_llegada=crea_por_llegada
    )


def derivar_estado(
    eventos: Iterable[EventoAplicable],
    *,
    monto_recaudo: Decimal | None,
    evento_facturable: str = EVENTO_FACTURABLE_DEFECTO,
) -> Proyeccion:
    """Fold de `aplicar` desde la proyección inicial, en orden (hora_servidor, id) (D-03).

    No tolera lo que en vivo se rechazó: un evento inválido en la secuencia lanza TransicionInvalida.
    """
    ordenados = sorted(eventos, key=lambda e: (e.hora_servidor, e.id))
    return reduce(
        lambda p, e: aplicar(p, e, evento_facturable=evento_facturable).proyeccion,
        ordenados,
        inicial(monto_recaudo),
    )
