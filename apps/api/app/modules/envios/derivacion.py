"""Derivación pura del estado del envío y de sus bultos (R12, R13, R14; ADR-004, ADR-023).

`aplicar` es la única función de transición y trabaja sobre **una unidad**: un bulto, con el recaudo,
la facturación y las marcas del envío. `aplicar_envio` decide a qué bultos se aplica un evento y deriva
el envío de sus bultos (`agregar_estado`, `indice_representante`); `derivar_envio` es su fold. Las usan
`registrar_evento` en vivo y la re-derivación, así proyección y derivación coinciden por construcción.
Sin I/O ni reloj. `derivar_estado` (una unidad) queda como referencia: con un bulto,
`derivar_envio(...).como_proyeccion()` es idéntica (todo IMILE).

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
- Por bulto (D-01..D-05 de 2.2, ADR-023): un evento con `bulto_id` se aplica solo a ese bulto y, si no
  lo admite, se rechaza; sin `bulto_id`, a todos los bultos que lo admiten (los demás quedan igual). Si
  ninguno lo admite: conflicto del CONECTOR sobre un envío existente (marca, bultos iguales) o
  `TransicionInvalida` con el estado agregado como origen. Un bulto en conflicto mientras otro admite el
  evento no marca nada (Pitfall 2). RECAUDO_* y CARGO_GENERADO son del envío: se aplican sobre la vista
  agregada, no tocan bultos y no admiten `bulto_id`. `bulto_id` en el primer evento (bultos sin estado) es
  inválido: ese evento crea todos los bultos.
- Marcas del envío: se agregan y quitan las que agrega o quita algún bulto que admitió el evento.
  Facturación: sobre el estado agregado y solo si el evento transita (matriz o CORRECCION con destino).
- `custodia_id` (A5): REPARTIDOR → `payload["custodia_id"]` o, sin él, `actor_id`. BODEGA →
  `ubicacion_id`; cualquier otra custodia → None; `(igual)` conserva tipo e id. Que el custodio exista y
  esté activo (D-11) y que sea el actor (D-12 de 2.2) lo exige el servicio a los eventos nuevos, no esta
  función: así los eventos guardados antes de 2.2 se siguen derivando igual (D-05, WR-02).
- CORRECCION sin `estado_destino` (Pitfall 3, A8): no cambia estado ni custodia (p. ej., el reverso de un
  cargo); con `custodia` y sin destino solo mueve la custodia. Con destino conserva D-09 de 1.1.
- Facturación (Pitfall 6, Open Question 5): `evento_facturable` llega como parámetro (el del contrato
  vigente a la `hora_servidor` del evento; sin contrato, «ENTREGADO»). FACTURABLE es pegajoso: una vez
  alcanzado no vuelve atrás, ni con una CORRECCION. Cambiar `evento_facturable` a mitad de vida no
  re-deriva: límite aceptado.
- Llegada tardía (D-09 de 1.2): IMILE_LLEGADA del CONECTOR sobre un ENTREGADO con `MARCA_SIN_LLEGADA`
  (los archivos se importaron en otro orden) no cambia el estado ni marca conflicto: quita la marca y
  `completa_llegada` le dice a `registrar_evento` que fije la fecha límite. Va antes de la matriz y no es una
  fila de ella (ningún terminal sale por la matriz). Sin la marca, la regla genérica de conflicto.
- Entrega propia confirmada por IMILE (D-21 de 3.3, ADR-032): un INTENTO_EXITOSO de USUARIO admitido por la
  matriz agrega `MARCA_ENTREGA_PROPIA`. Una IMILE_ENTREGA del CONECTOR sobre un ENTREGADO con esa marca no
  cambia estado, custodia, recaudo, facturación ni marcas, no marca conflicto y no transita (no factura otra
  vez): es la confirmación del aliado. Va antes de la matriz, como la llegada tardía. Sin la marca, la regla
  genérica de conflicto. La marca sale del tipo y el actor; además la pone la CORRECCION de USUARIO que aplica
  una entrega desde la bandeja de conflictos (`es_entrega_de_conflicto`: `conflicto_id` y destino ENTREGADO;
  ADR-034 §8, enmienda de ADR-032). Ninguna otra clave del payload la pone ni la quita: re-derivar da
  lo mismo, y ningún evento anterior a 3.5 trae `conflicto_id`.
- IMILE_LLEGADA sobre GUIA_CREADA (D-10 de 1.2, D-03 de 2.3): sin cambio y en conflicto, como defensa; no
  ocurre porque la importación de relaciones rechaza cuentas con conector IMILE.
- Primera recepción (D-14 de 2.3): una RECEPCION_ESCANEO admitida cuando ningún bulto había salido de por
  recibir (`POR_RECIBIR`) marca `completa_llegada` en `aplicar_envio`; las siguientes del mismo envío no.
  Si una CORRECCION devuelve todos los bultos a por recibir, la siguiente es otra primera llegada.
- `MARCA_FUERA_COBERTURA` (D-08 de 1.2): la agrega un evento del CONECTOR cuyo payload trae
  `fuera_cobertura` igual a true, en la rama de matriz o de llegada tardía; nunca en conflicto ni en
  CORRECCION. Es determinista porque sale del payload del origen, no de lo que agrega el servidor.
- Zona del envío (D-01, D-06, D-17 de 2.5; ADR-028): la fijan CLASIFICADO, DESBLOQUEADO o CORRECCION con
  `zona_id` y admitidos por algún bulto; los demás eventos la conservan. Sin validar catálogo: un CLASIFICADO
  guardado sin zona se deriva igual que antes, con zona None.
- Hoja vigente del bulto (ADR-029 §2): ASIGNADO o TRANSFERENCIA la fijan con `payload["hoja_ruta_id"]`
  (ausente o mal formado → None); DESASIGNADO, RETORNO_BODEGA (D-10 de 3.4) o un estado nuevo en
  EN_INVENTARIO o POR_RECIBIR la limpian; cualquier otro evento la conserva. La CORRECCION nunca fija hoja.
  Sin validar: los ASIGNADO y CUSTODIA_REPARTIDOR guardados sin hoja se derivan con hoja None.
- Ninguna regla depende del nombre de una cuenta; `IMILE_*` son solo valores de TipoEvento.
"""

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from functools import reduce
from typing import Any

from app.modules.envios.errores import (
    BultoNoEncontrado,
    CorreccionInvalida,
    PayloadInvalido,
    TransicionInvalida,
)
from app.modules.envios.estados import (
    EN_INVENTARIO,
    EVENTOS_SIN_CAMBIO,
    IGUAL,
    MARCA_CONFLICTO,
    MARCA_ENTREGA_PROPIA,
    MARCA_FUERA_COBERTURA,
    MARCA_SIN_LLEGADA,
    MATRIZ,
    POR_RECIBIR,
    ActorTipo,
    Destino,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
    agregar_estado,
    indice_representante,
)

EVENTO_FACTURABLE_DEFECTO = EstadoOperativo.ENTREGADO.value

# Secuencia del recaudo (D-15): cada RECAUDO_* exige el estado anterior. NO_APLICA rechaza cualquiera.
_RECAUDO: Mapping[TipoEvento, tuple[EstadoRecaudo, EstadoRecaudo]] = {
    TipoEvento.RECAUDO_COBRADO: (EstadoRecaudo.PENDIENTE, EstadoRecaudo.COBRADO),
    TipoEvento.RECAUDO_LEGALIZADO: (EstadoRecaudo.COBRADO, EstadoRecaudo.LEGALIZADO),
    TipoEvento.RECAUDO_GIRADO: (EstadoRecaudo.LEGALIZADO, EstadoRecaudo.GIRADO),
}

# Eventos del envío, no de un bulto: se aplican sobre la vista agregada y no tocan bultos (ADR-023).
_DE_ENVIO: frozenset[TipoEvento] = frozenset({*_RECAUDO, TipoEvento.CARGO_GENERADO})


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
    """Lo que la derivación necesita de un evento. `hora_dispositivo` no participa: nunca cambia el orden.

    `bulto_id` None = el evento es del envío (D-03); si no, solo de ese bulto.
    """

    id: uuid.UUID
    tipo: TipoEvento
    actor_tipo: ActorTipo
    hora_servidor: datetime
    actor_id: uuid.UUID | None = None
    ubicacion_id: uuid.UUID | None = None
    payload: Mapping[str, Any] = field(default_factory=dict)
    bulto_id: uuid.UUID | None = None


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
    """Payload validado de un evento CORRECCION (D-09). `estado_destino` None = sin cambio de estado (A8).

    `zona_id` None = sin cambio de zona (D-06 de 2.5).
    """

    estado_destino: EstadoOperativo | None
    custodia_tipo: TipoCustodia | None
    custodia_id: uuid.UUID | None
    motivo: str
    corrige_evento_id: uuid.UUID | None
    zona_id: uuid.UUID | None = None


@dataclass(frozen=True)
class EstadoBulto:
    """Estado, custodia y hoja vigente de un bulto; `estado` None = el envío todavía no existe.

    `hoja_ruta_id`: hoja de ruta en la que está el bulto (ADR-029 §2); solo entra por eventos.
    """

    id: uuid.UUID
    codigo: str
    estado: EstadoOperativo | None
    custodia_tipo: TipoCustodia
    custodia_id: uuid.UUID | None
    hoja_ruta_id: uuid.UUID | None = None


@dataclass(frozen=True)
class ProyeccionEnvio:
    """Proyección de un envío por bultos (D-01, D-02).

    Estado y custodia del envío se calculan, nunca se guardan aparte: `estado` con `agregar_estado`, custodia
    del bulto representante. Los bultos quedan ordenados por (codigo, id), el orden de `indice_representante`.
    `zona_id` es del envío y solo entra por eventos (D-01, D-06 de 2.5; ADR-028 §1, §2).
    """

    bultos: tuple[EstadoBulto, ...]
    estado_recaudo: EstadoRecaudo
    estado_facturacion: EstadoFacturacion
    marcas: frozenset[str]
    zona_id: uuid.UUID | None = None

    def __post_init__(self) -> None:
        if not self.bultos:
            raise ValueError("un envío sin bultos no tiene proyección")
        ordenados = tuple(sorted(self.bultos, key=lambda b: (b.codigo, b.id)))
        if ordenados != self.bultos:
            object.__setattr__(self, "bultos", ordenados)

    def _representante(self) -> EstadoBulto:
        estados = [b.estado for b in self.bultos]
        if all(e is None for e in estados):
            return self.bultos[0]
        presentes = [e for e in estados if e is not None]
        if len(presentes) != len(estados):
            raise ValueError("bultos con y sin estado en el mismo envío")
        return self.bultos[indice_representante(presentes)]

    @property
    def estado(self) -> EstadoOperativo | None:
        if all(b.estado is None for b in self.bultos):
            return None
        return agregar_estado([b.estado for b in self.bultos if b.estado is not None])

    @property
    def custodia_tipo(self) -> TipoCustodia:
        return self._representante().custodia_tipo

    @property
    def custodia_id(self) -> uuid.UUID | None:
        return self._representante().custodia_id

    def como_proyeccion(self) -> Proyeccion:
        """Vista agregada del envío, con la forma de la proyección de una unidad."""
        r = self._representante()
        return Proyeccion(
            self.estado,
            r.custodia_tipo,
            r.custodia_id,
            self.estado_recaudo,
            self.estado_facturacion,
            self.marcas,
        )


@dataclass(frozen=True)
class AplicacionEnvio:
    """Resultado de `aplicar_envio`.

    `afectados`: bultos a los que se aplicó el evento, en orden; `previos`: su EstadoBulto antes del
    evento (el responsable del FALTANTE, D-13, sale de ahí). `completa_llegada`: la de algún bulto o la
    primera recepción del envío (D-14 de 2.3).
    """

    proyeccion: ProyeccionEnvio
    conflicto: str | None
    completa_llegada: bool
    afectados: tuple[uuid.UUID, ...]
    previos: Mapping[uuid.UUID, EstadoBulto]


def inicial(monto_recaudo: Decimal | None) -> Proyeccion:
    """Proyección antes del primer evento: recaudo PENDIENTE solo si hay monto mayor que cero."""
    recaudo = EstadoRecaudo.PENDIENTE if monto_recaudo and monto_recaudo > 0 else EstadoRecaudo.NO_APLICA
    return Proyeccion(
        None, TipoCustodia.REMITENTE, None, recaudo, EstadoFacturacion.NO_FACTURABLE, frozenset()
    )


def inicial_envio(bultos: Sequence[tuple[uuid.UUID, str]], monto_recaudo: Decimal | None) -> ProyeccionEnvio:
    """Proyección por bultos antes del primer evento; `bultos` = (id, código). Sin bultos → ValueError."""
    p = inicial(monto_recaudo)
    return ProyeccionEnvio(
        tuple(EstadoBulto(i, c, None, p.custodia_tipo, p.custodia_id) for i, c in bultos),
        p.estado_recaudo,
        p.estado_facturacion,
        p.marcas,
    )


def _uuid(valor: Any) -> uuid.UUID | None:
    """None o un UUID; lanza ValueError si el valor no es un UUID válido."""
    if valor is None or isinstance(valor, uuid.UUID):
        return valor
    return uuid.UUID(str(valor))


def leer_correccion(payload: Mapping[str, Any]) -> Correccion:
    """Valida el payload de CORRECCION: motivo no vacío; estado_destino opcional, del enum; resto opcional."""
    valor = payload.get("estado_destino")
    try:
        destino = None if valor is None else EstadoOperativo(valor)
    except ValueError:
        raise CorreccionInvalida("estado_destino fuera del catálogo de estados") from None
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
        zona = _uuid(payload.get("zona_id"))
    except ValueError:
        raise CorreccionInvalida("custodia, corrige_evento_id o zona_id mal formados") from None
    return Correccion(destino, custodia_tipo, custodia_id, motivo.strip(), corrige, zona)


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
    estado = p.estado if c.estado_destino is None else c.estado_destino
    if c.custodia_tipo is None:
        return replace(p, estado=estado)
    return replace(p, estado=estado, custodia_tipo=c.custodia_tipo, custodia_id=c.custodia_id)


def es_entrega_de_conflicto(tipo: TipoEvento, payload: Mapping[str, Any]) -> bool:
    """La «CORRECCION de conflicto»: la entrega que el coordinador aplica desde la bandeja (ADR-034 §8).

    CORRECCION con `conflicto_id` y `estado_destino = ENTREGADO`. Lleva `MARCA_ENTREGA_PROPIA` (enmienda de
    ADR-032) y los lectores de entrega la cuentan como entrega. Determinista por el payload guardado.
    """
    return (
        tipo is TipoEvento.CORRECCION
        and payload.get("conflicto_id") is not None
        and payload.get("estado_destino") == EstadoOperativo.ENTREGADO.value
    )


def _custodia_id(custodia: TipoCustodia, e: EventoAplicable) -> uuid.UUID | None:
    """A5: id del custodio por tipo de custodia; REPARTIDOR → `payload["custodia_id"]` o, sin él, el actor.

    Tolerante con lo guardado (D-05): un evento anterior a 2.2 con un `custodia_id` distinto del actor
    deriva lo que se proyectó entonces. «El actor es quien recibe» (D-12) lo exige el servicio a los
    eventos nuevos (`servicio._verificar_custodios`), no esta función: re-derivar no lo vuelve a exigir.
    """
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


def _entrega_confirmada(p: Proyeccion, e: EventoAplicable) -> bool:
    """D-21 de 3.3 (ADR-032): la entrega del archivo IMILE sobre una entrega hecha en la app de LUCG."""
    return (
        e.tipo is TipoEvento.IMILE_ENTREGA
        and e.actor_tipo is ActorTipo.CONECTOR
        and p.estado is EstadoOperativo.ENTREGADO
        and MARCA_ENTREGA_PROPIA in p.marcas
    )


def _sin_cambio_permitido(p: Proyeccion, e: EventoAplicable) -> bool:
    permitidos = EVENTOS_SIN_CAMBIO.get((e.tipo, e.actor_tipo))
    return permitidos is not None and p.estado in permitidos


def _transita(p: Proyeccion, e: EventoAplicable) -> bool:
    """La rama de `aplicar` que mueve el estado (CORRECCION con destino o MATRIZ): la única que factura.

    Solo tiene sentido para un evento que `aplicar` admitió sin conflicto.
    """
    if e.tipo is TipoEvento.CORRECCION:
        return e.payload.get("estado_destino") is not None
    return not (_sin_cambio_permitido(p, e) or _llegada_tardia(p, e) or _entrega_confirmada(p, e))


def _con_cobertura(nueva: Proyeccion, e: EventoAplicable) -> Proyeccion:
    """D-08 de 1.2: marca fuera_cobertura solo si el conector la indica con un booleano true."""
    if e.actor_tipo is ActorTipo.CONECTOR and e.payload.get("fuera_cobertura") is True:
        return replace(nueva, marcas=nueva.marcas | {MARCA_FUERA_COBERTURA})
    return nueva


def aplicar(
    p: Proyeccion, e: EventoAplicable, *, evento_facturable: str = EVENTO_FACTURABLE_DEFECTO
) -> Aplicacion:
    """Aplica un evento a una unidad. Lanza TransicionInvalida, CorreccionInvalida o PayloadInvalido si no
    se admite."""
    if e.tipo is TipoEvento.CORRECCION:
        corregida = _corregir(p, e)  # solo USUARIO: otro actor ya se rechazó
        if es_entrega_de_conflicto(e.tipo, e.payload):
            corregida = replace(corregida, marcas=corregida.marcas | {MARCA_ENTREGA_PROPIA})
        if not _transita(p, e):  # sin estado_destino: no factura (A8)
            return Aplicacion(corregida, None)
        return Aplicacion(_facturar(corregida, evento_facturable), None)

    if _sin_cambio_permitido(p, e):
        return Aplicacion(_sin_cambio(p, e), None)

    if _llegada_tardia(p, e):
        sin_marca = replace(p, marcas=p.marcas - {MARCA_SIN_LLEGADA})
        return Aplicacion(_con_cobertura(sin_marca, e), None, completa_llegada=True)

    if _entrega_confirmada(p, e):
        return Aplicacion(p, None)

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
    if e.tipo is TipoEvento.INTENTO_EXITOSO and e.actor_tipo is ActorTipo.USUARIO:
        nueva = replace(nueva, marcas=nueva.marcas | {MARCA_ENTREGA_PROPIA})
    crea_por_llegada = p.estado is None and e.tipo is TipoEvento.IMILE_LLEGADA
    return Aplicacion(
        _facturar(_con_cobertura(nueva, e), evento_facturable), None, completa_llegada=crea_por_llegada
    )


def _unidad(p: ProyeccionEnvio, b: EstadoBulto) -> Proyeccion:
    """Un bulto con los campos del envío (recaudo, facturación, marcas): lo que `aplicar` transita."""
    return Proyeccion(
        b.estado, b.custodia_tipo, b.custodia_id, p.estado_recaudo, p.estado_facturacion, p.marcas
    )


def _del_envio(p: ProyeccionEnvio, e: EventoAplicable, evento_facturable: str) -> AplicacionEnvio:
    """RECAUDO_* y CARGO_GENERADO: sobre la vista agregada; los bultos no cambian."""
    if e.bulto_id is not None:
        raise PayloadInvalido(f"{e.tipo.value} es del envío y no admite bulto_id")
    r = aplicar(p.como_proyeccion(), e, evento_facturable=evento_facturable)
    nueva = replace(
        p,
        estado_recaudo=r.proyeccion.estado_recaudo,
        estado_facturacion=r.proyeccion.estado_facturacion,
        marcas=r.proyeccion.marcas,
    )
    return AplicacionEnvio(nueva, r.conflicto, r.completa_llegada, (), {})


def _objetivos(p: ProyeccionEnvio, e: EventoAplicable) -> tuple[EstadoBulto, ...]:
    if e.bulto_id is None:
        return p.bultos
    if p.estado is None:
        raise PayloadInvalido("El primer evento de un envío crea todos sus bultos y no admite bulto_id")
    objetivo = tuple(b for b in p.bultos if b.id == e.bulto_id)
    if not objetivo:
        raise BultoNoEncontrado()
    return objetivo


def _primera_recepcion(p: ProyeccionEnvio, e: EventoAplicable) -> bool:
    """D-14 de 2.3: la RECEPCION_ESCANEO admitida cuando ningún bulto había salido de por recibir.

    Es del envío, no del bulto (por eso no está en `aplicar`): las recepciones siguientes no la cumplen.
    """
    return e.tipo is TipoEvento.RECEPCION_ESCANEO and all(b.estado in POR_RECIBIR for b in p.bultos)


_CON_ZONA: frozenset[TipoEvento] = frozenset(
    {TipoEvento.CLASIFICADO, TipoEvento.DESBLOQUEADO, TipoEvento.CORRECCION}
)


def _zona_del_evento(e: EventoAplicable) -> uuid.UUID | None:
    """`payload["zona_id"]` de CLASIFICADO, DESBLOQUEADO o CORRECCION (D-01, D-06, D-17 de 2.5).

    Tolerante: un valor mal formado se ignora (sin zona). Validar la zona (activa, de la cuenta) es del
    servicio para los eventos nuevos; re-derivar lo guardado nunca falla por la zona (WR-02, ADR-028 §3).
    Una CORRECCION con zona mal formada ya la rechazó `leer_correccion` en `aplicar`.
    """
    if e.tipo not in _CON_ZONA:
        return None
    try:
        return _uuid(e.payload.get("zona_id"))
    except ValueError:
        return None


_FIJAN_HOJA: frozenset[TipoEvento] = frozenset({TipoEvento.ASIGNADO, TipoEvento.TRANSFERENCIA})
_LIMPIAN_HOJA: frozenset[TipoEvento] = frozenset({TipoEvento.DESASIGNADO, TipoEvento.RETORNO_BODEGA})


def _hoja_tras(e: EventoAplicable, previo: EstadoBulto, nuevo: Proyeccion) -> uuid.UUID | None:
    """Hoja vigente de un bulto que admitió el evento (ADR-029 §2).

    ASIGNADO o TRANSFERENCIA la fijan con `payload["hoja_ruta_id"]`; DESASIGNADO, RETORNO_BODEGA o un estado
    nuevo en EN_INVENTARIO o POR_RECIBIR la limpian; el resto (CUSTODIA_REPARTIDOR, FALTANTE, novedades,
    terminales, CORRECCION a otro estado) la conserva. RETORNO_BODEGA la limpia: D-10, ADR-033 §2, enmienda de
    ADR-029 §2; los retornados de una hoja se cuentan por el payload del evento.

    Tolerante: lo guardado nunca falla por la hoja (WR-02, ADR-029 §2); un valor ausente o mal formado deja la
    hoja en None, y RETORNO_BODEGA la limpia sin mirar su payload. Validar la hoja es del servicio para los
    eventos nuevos.
    """
    if e.tipo in _FIJAN_HOJA:
        try:
            return _uuid(e.payload.get("hoja_ruta_id"))
        except ValueError:
            return None
    if e.tipo in _LIMPIAN_HOJA or nuevo.estado in EN_INVENTARIO or nuevo.estado in POR_RECIBIR:
        return None
    return previo.hoja_ruta_id


def aplicar_envio(
    p: ProyeccionEnvio, e: EventoAplicable, *, evento_facturable: str = EVENTO_FACTURABLE_DEFECTO
) -> AplicacionEnvio:
    """Aplica un evento a los bultos que corresponde y deriva el envío (D-01..D-04, ADR-023).

    La zona del envío cambia solo con un evento de `_CON_ZONA` que trae zona y que admitió al menos un bulto;
    sin zona en el evento, se conserva la anterior (D-01, D-06 de 2.5).
    """
    if e.tipo in _DE_ENVIO:
        return _del_envio(p, e, evento_facturable)

    objetivos = _objetivos(p, e)
    admitidos: dict[uuid.UUID, Aplicacion] = {}
    rechazo: TransicionInvalida | None = None
    en_conflicto = False
    for b in objetivos:
        try:
            r = aplicar(_unidad(p, b), e, evento_facturable=evento_facturable)
        except TransicionInvalida as err:
            if e.bulto_id is not None:
                raise  # evento dirigido: sin tolerancia
            rechazo = err
            continue
        if r.conflicto is None:
            admitidos[b.id] = r
        else:  # el conflicto del conector cuenta como «no admitido» (Pitfall 2)
            en_conflicto = True

    agregado = p.estado
    if not admitidos:  # D-03: ningún bulto lo admite
        if en_conflicto and agregado is not None:
            motivo = f"{e.tipo.value} no aplica sobre {agregado.value}: se registra sin cambiar el estado"
            return AplicacionEnvio(replace(p, marcas=p.marcas | {MARCA_CONFLICTO}), motivo, False, (), {})
        if rechazo is not None and len(objetivos) == 1:
            raise rechazo  # un solo bulto: el mismo error (y motivo) que la unidad
        raise TransicionInvalida(agregado, e.tipo, e.actor_tipo)

    agregadas = frozenset().union(*(r.proyeccion.marcas - p.marcas for r in admitidos.values()))
    quitadas = frozenset().union(*(p.marcas - r.proyeccion.marcas for r in admitidos.values()))
    bultos = tuple(
        replace(
            b,
            estado=admitidos[b.id].proyeccion.estado,
            custodia_tipo=admitidos[b.id].proyeccion.custodia_tipo,
            custodia_id=admitidos[b.id].proyeccion.custodia_id,
            hoja_ruta_id=_hoja_tras(e, b, admitidos[b.id].proyeccion),
        )
        if b.id in admitidos
        else b
        for b in p.bultos
    )
    nueva = replace(p, bultos=bultos, marcas=(p.marcas - quitadas) | agregadas)
    zona = _zona_del_evento(e)  # aquí `admitidos` no está vacío
    if zona is not None:
        nueva = replace(nueva, zona_id=zona)
    if any(_transita(_unidad(p, b), e) for b in objetivos if b.id in admitidos):
        facturada = _facturar(nueva.como_proyeccion(), evento_facturable)
        nueva = replace(nueva, estado_facturacion=facturada.estado_facturacion)
    afectados = tuple(b.id for b in p.bultos if b.id in admitidos)
    return AplicacionEnvio(
        nueva,
        None,
        any(r.completa_llegada for r in admitidos.values()) or _primera_recepcion(p, e),
        afectados,
        {b.id: b for b in p.bultos if b.id in admitidos},
    )


def derivar_envio(
    bultos: Sequence[tuple[uuid.UUID, str]],
    eventos: Iterable[EventoAplicable],
    *,
    monto_recaudo: Decimal | None,
    evento_facturable: str = EVENTO_FACTURABLE_DEFECTO,
) -> ProyeccionEnvio:
    """Fold de `aplicar_envio` desde `inicial_envio`, en orden (hora_servidor, id) (D-05).

    No tolera lo que en vivo se rechazó: un evento inválido en la secuencia lanza TransicionInvalida.
    """
    ordenados = sorted(eventos, key=lambda e: (e.hora_servidor, e.id))
    return reduce(
        lambda p, e: aplicar_envio(p, e, evento_facturable=evento_facturable).proyeccion,
        ordenados,
        inicial_envio(bultos, monto_recaudo),
    )


def derivar_estado(
    eventos: Iterable[EventoAplicable],
    *,
    monto_recaudo: Decimal | None,
    evento_facturable: str = EVENTO_FACTURABLE_DEFECTO,
) -> Proyeccion:
    """Fold de `aplicar` sobre una unidad, en orden (hora_servidor, id) (D-03 de 1.1).

    Referencia de la regresión: con un bulto es igual a `derivar_envio(...).como_proyeccion()`.
    """
    ordenados = sorted(eventos, key=lambda e: (e.hora_servidor, e.id))
    return reduce(
        lambda p, e: aplicar(p, e, evento_facturable=evento_facturable).proyeccion,
        ordenados,
        inicial(monto_recaudo),
    )
