"""Propiedades del modelo contra Postgres (D-01, D-03, R12, R14; T-01.1-26).

1. La proyección guardada en `envios` y en cada bulto == `derivar_estado` de los eventos guardados, leídos en
   orden (hora_servidor, id).
2. Ningún evento distinto de CORRECCION saca un envío de un estado terminal.
3. D-05 de 2.2 (`test_propiedad_por_bulto_igual_a_derivacion`): con envíos de 1 a 3 bultos y eventos con y
   sin `bulto_id`, tras cada registro aceptado o rechazado cada bulto guardado == su EstadoBulto de
   `derivar_envio` y el envío == su vista agregada; con un bulto, además == `derivar_estado`. La propiedad 1
   sigue siendo el caso sin `bulto_id` (dos bultos iguales).
4. D-14 de 2.3: la primera RECEPCION_ESCANEO fija `fecha_limite` y las siguientes no la mueven (propiedad
   pura sobre la derivación y `plazos`, y un ejemplo contra Postgres).

Cada ejemplo corre en un SAVEPOINT de `sesion_lucg` que se revierte al final (los eventos no se borran);
la transacción externa del fixture se revierte al terminar la prueba. hypothesis está justificada en el
plan 03.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from hypothesis import HealthCheck, event, example, given, settings
from hypothesis import strategies as st
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.derivacion import (
    EventoAplicable,
    aplicar,
    aplicar_envio,
    derivar_estado,
    inicial,
    inicial_envio,
)
from app.modules.envios.errores import (
    BultoNoEncontrado,
    CustodioInvalido,
    EventoSinPermiso,
    HojaCerrada,
    HojaDeOtroRepartidor,
    HojaInvalida,
    HojaSinSalida,
    NoLoTienes,
    TransicionInvalida,
)
from app.modules.envios.estados import TERMINALES, ActorTipo, EstadoOperativo, TipoCustodia, TipoEvento
from app.modules.envios.plazos import BOGOTA, calcular_fecha_limite
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.errores import SalidaSinBultos
from tests.envios.conftest import (
    PAYLOAD_SINIESTRO,
    UBICACION,
    Actores,
    actor_para,
    bultos_detalle,
    bultos_guardados,
    datos_envio,
    derivar_guardado,
    eventos_aplicables,
    hoja_de,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    proyeccion_guardada,
    registrar_salida_prueba,
    zona_de_catalogo,
)
from tests.fabricas import crear_contrato, crear_cuenta

T = TipoEvento
CONECTOR, USUARIO, SISTEMA = ActorTipo.CONECTOR, ActorTipo.USUARIO, ActorTipo.SISTEMA

PASOS_CONECTOR: tuple[tuple[TipoEvento, ActorTipo], ...] = (
    (T.IMILE_LLEGADA, CONECTOR),
    (T.IMILE_ENTREGA, CONECTOR),
)
PASOS: tuple[tuple[TipoEvento, ActorTipo], ...] = (
    (T.SINIESTRO, USUARIO),
    (T.CLASIFICADO, USUARIO),
    (T.BLOQUEADO, USUARIO),
    (T.DESBLOQUEADO, USUARIO),
    (T.ASIGNADO, USUARIO),
    (T.CUSTODIA_REPARTIDOR, USUARIO),
    (T.RUTA_INICIADA, USUARIO),
    (T.INTENTO_FALLIDO, USUARIO),
    (T.INTENTO_EXITOSO, USUARIO),
    (T.RECAUDO_COBRADO, USUARIO),
    (T.CARGO_GENERADO, SISTEMA),
)

# D-08 de 1.2: el conector trae (o no) el indicador fuera_cobertura; la marca se deriva de él.
_payload_conector = st.one_of(st.none(), st.fixed_dictionaries({"fuera_cobertura": st.booleans()}))
_paso_conector = st.tuples(st.sampled_from(PASOS_CONECTOR), _payload_conector)
_paso_simple = st.tuples(st.sampled_from(PASOS), st.just(None))
# La custodia de la corrección trae solo el tipo; `_custodia` pone el id del custodio real (D-11).
_correccion = st.tuples(
    st.just((T.CORRECCION, USUARIO)),
    st.fixed_dictionaries(
        {
            "estado_destino": st.sampled_from(EstadoOperativo).map(str),
            "motivo": st.just("prueba de propiedades"),
        },
        optional={"custodia": st.fixed_dictionaries({"tipo": st.sampled_from(TipoCustodia).map(str)})},
    ),
)
Paso = tuple[tuple[TipoEvento, ActorTipo], dict[str, Any] | None]
# `_paso_simple` va dos veces a propósito: pesa la mitad, para que haya secuencias largas.
SECUENCIAS = st.lists(
    st.one_of(_paso_conector, _paso_simple, _paso_simple, _correccion), min_size=1, max_size=12
)
# El envío lo crea la llegada o la entrega (D-09 de 1.2: los archivos pueden importarse en otro orden).
PRIMEROS = st.tuples(st.sampled_from([T.IMILE_LLEGADA, T.IMILE_ENTREGA]), _payload_conector)
Primero = tuple[TipoEvento, dict[str, Any] | None]
LLEGADA: Primero = (T.IMILE_LLEGADA, None)
FACTURABLES = st.sampled_from(["ENTREGADO", "RECIBIDO_BODEGA", "EN_RUTA"])
MONTOS = st.sampled_from([None, Decimal("0"), Decimal("45000")])


def _custodia(custodia: dict[str, Any], actores: Actores) -> dict[str, Any]:
    """Custodia de una CORRECCION con el custodio real: la bodega del catálogo o el repartidor con ficha."""
    ids = {TipoCustodia.BODEGA: UBICACION, TipoCustodia.REPARTIDOR: actores["repartidor"]}
    custodio = ids.get(TipoCustodia(custodia["tipo"]))
    return custodia if custodio is None else {**custodia, "id": str(custodio)}


#: Tipos cuyo payload lleva la hoja de hoy del repartidor de `actores`.
_CON_HOJA = frozenset({T.ASIGNADO, T.CUSTODIA_REPARTIDOR, T.RUTA_INICIADA, T.INTENTO_EXITOSO})
#: Rechazos de rutas (ADR-029 §3, D-02 de 3.3): las secuencias al azar llegan a orígenes de ruta por
#: CORRECCION (sin hoja vigente), con el bulto en otras manos o antes de la salida.
_RECHAZOS_RUTA = (HojaInvalida, HojaDeOtroRepartidor, HojaCerrada, HojaSinSalida, NoLoTienes)


def _salida_si_cabe(s: Session, actores: Actores, tipo: TipoEvento) -> None:
    """Antes de RUTA_INICIADA, bodega registra la salida de la hoja de hoy del repartidor si tiene algún bulto
    en su poder (D-02 de 3.3); si no, la hoja sigue ABIERTA y el evento da HojaSinSalida."""
    if tipo is T.RUTA_INICIADA:
        try:
            registrar_salida_prueba(s, hoja_de(s, actores["repartidor"]))
        except SalidaSinBultos:
            pass


def _payload(
    tipo: TipoEvento, payload: dict[str, Any] | None, actores: Actores, zona: uuid.UUID, s: Session
) -> dict[str, Any]:
    """Payload válido para el servicio: SINIESTRO (D-09), bodega (ADR-028) y CORRECCION con custodio real y
    `zona_id` (una corrección a DISPONIBLE_ASIGNACION deja zona; siempre la misma). CLASIFICADO confirma la
    diferencia de recepción (D-05): las secuencias pasan por CON_DIFERENCIA_RECEPCION. ASIGNADO,
    CUSTODIA_REPARTIDOR, RUTA_INICIADA e INTENTO_EXITOSO llevan la hoja de hoy del repartidor de `actores`
    (ADR-029 §3, D-02 de 3.3)."""
    if tipo in _CON_HOJA:
        return payload_rutas(tipo, hoja_de(s, actores["repartidor"]))
    if tipo is T.SINIESTRO:
        return dict(PAYLOAD_SINIESTRO)
    if tipo is T.CLASIFICADO:
        return {**payload_bodega(tipo, zona), "confirma_diferencia": True}
    if tipo is T.CORRECCION and payload is not None:
        payload = {**payload, "zona_id": str(zona)}
    if payload and "custodia" in payload:
        return {**payload, "custodia": _custodia(payload["custodia"], actores)}
    return payload or payload_bodega(tipo, zona)


def _registrar_secuencia(s: Session, envio_id: uuid.UUID, pasos: Sequence[Paso], actores: Actores) -> None:
    zona = zona_de_catalogo(s)
    for (tipo, actor), payload in pasos:
        ev = nuevo_evento(
            tipo,
            actor,
            envio_id=envio_id,
            actor_id=actor_para(actores, tipo) if actor is USUARIO else None,
            ubicacion_id=UBICACION,
            payload=_payload(tipo, payload, actores, zona, s),
        )
        _salida_si_cabe(s, actores, tipo)
        try:
            registrar_evento(s, ev)
        except (TransicionInvalida, *_RECHAZOS_RUTA):
            # D-05: el rechazo no inserta nada; la secuencia sigue. ADR-029 §3: las secuencias al azar llegan
            # a ASIGNADO por CORRECCION (sin hoja vigente) y ahí la ruta pide hoja (HojaInvalida).
            pass


def _verificar(s: Session, envio_id: uuid.UUID, monto: Decimal | None, facturable: str) -> None:
    eventos = eventos_aplicables(s, envio_id)
    derivada = derivar_estado(eventos, monto_recaudo=monto, evento_facturable=facturable)
    assert derivada == proyeccion_guardada(s, envio_id)
    assert derivada.estado is not None
    custodia = (derivada.estado.value, derivada.custodia_tipo.value, derivada.custodia_id)
    assert bultos_guardados(s, envio_id) == [custodia] * 2

    # R14: desde un terminal solo una CORRECCION cambia el estado.
    p = inicial(monto)
    for e in eventos:
        siguiente = aplicar(p, e, evento_facturable=facturable).proyeccion
        if p.estado in TERMINALES and siguiente.estado != p.estado:
            assert e.tipo is T.CORRECCION, f"{e.tipo} sacó el envío de {p.estado}"
        p = siguiente


def _caso(
    s: Session,
    actores: Actores,
    pasos: Sequence[Paso],
    monto: Decimal | None,
    facturable: str,
    primero: Primero = LLEGADA,
) -> uuid.UUID:
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta, {"evento_facturable": facturable})
    guia = f"PROP{uuid.uuid4().hex[:10].upper()}"
    tipo, payload = primero
    r = registrar_evento(
        s,
        nuevo_evento(tipo, CONECTOR, ubicacion_id=UBICACION, payload=payload or {}),
        envio_nuevo=datos_envio(cuenta, guia, bultos=[guia, f"{guia}-2"], monto_recaudo=monto),
    )
    _registrar_secuencia(s, r.envio_id, pasos, actores)
    _verificar(s, r.envio_id, monto, facturable)
    return r.envio_id


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(pasos=SECUENCIAS, monto=MONTOS, facturable=FACTURABLES, primero=PRIMEROS)
@example(
    pasos=[((T.IMILE_LLEGADA, CONECTOR), {"fuera_cobertura": True})],
    monto=None,
    facturable="ENTREGADO",
    primero=(T.IMILE_ENTREGA, None),
)
@example(
    pasos=[
        ((T.CUSTODIA_REPARTIDOR, USUARIO), None),
        (
            (T.CORRECCION, USUARIO),
            {"estado_destino": "RECIBIDO_BODEGA", "motivo": "x", "custodia": {"tipo": "BODEGA"}},
        ),
        ((T.SINIESTRO, USUARIO), None),
    ],
    monto=None,
    facturable="ENTREGADO",
    primero=LLEGADA,
)
def test_propiedad_proyeccion_igual_a_derivacion(
    sesion_lucg: Session,
    actores: Actores,
    pasos: list[Paso],
    monto: Decimal | None,
    facturable: str,
    primero: Primero,
) -> None:
    savepoint = sesion_lucg.begin_nested()
    try:
        envio_id = _caso(sesion_lucg, actores, pasos, monto, facturable, primero)
        # Estadística (--hypothesis-show-statistics): cuántos eventos quedaron y en qué estado terminó.
        event(f"eventos: {len(eventos_aplicables(sesion_lucg, envio_id))}")
        event(f"estado: {proyeccion_guardada(sesion_lucg, envio_id).estado}")
    finally:
        savepoint.rollback()


# --- D-05 de 2.2: por bulto, con envíos de 1 a 3 bultos y eventos con y sin bulto_id ---------------------

#: Paso por bulto: el paso de `SECUENCIAS` y el índice del bulto (None = todo el envío). El índice se toma
#: módulo el número de bultos; los tipos del envío (RECAUDO_*, CARGO_GENERADO) van siempre sin bulto_id.
PasoBulto = tuple[Paso, int | None]
SECUENCIAS_BULTOS = st.lists(
    st.tuples(
        st.one_of(_paso_conector, _paso_simple, _paso_simple, _correccion),
        st.one_of(st.none(), st.integers(min_value=0, max_value=2)),
    ),
    min_size=1,
    max_size=12,
)
_DEL_ENVIO = frozenset({T.RECAUDO_COBRADO, T.RECAUDO_LEGALIZADO, T.RECAUDO_GIRADO, T.CARGO_GENERADO})
#: Rechazos de la conducta (D-05): no insertan nada y la secuencia sigue.
#: ADR-029 §3: rutas antes que custodio (HojaInvalida sin hoja vigente, HojaDeOtroRepartidor).
_RECHAZOS = (TransicionInvalida, EventoSinPermiso, CustodioInvalido, BultoNoEncontrado, *_RECHAZOS_RUTA)


def _verificar_bultos(s: Session, envio_id: uuid.UUID, monto: Decimal | None) -> None:
    """Cada bulto guardado == su EstadoBulto de `derivar_guardado` y el envío == su vista agregada."""
    derivada = derivar_guardado(s, envio_id)
    guardados = [
        (b["id"], b["estado"], b["custodia_tipo"], b["custodia_id"]) for b in bultos_detalle(s, envio_id)
    ]
    assert guardados == [
        (b.id, b.estado.value if b.estado else None, b.custodia_tipo.value, b.custodia_id)
        for b in derivada.bultos
    ]
    assert proyeccion_guardada(s, envio_id) == derivada.como_proyeccion()
    if len(guardados) == 1:  # regresión: con un bulto, el envío == derivar_estado de los eventos
        unidad = derivar_estado(eventos_aplicables(s, envio_id), monto_recaudo=monto)
        assert proyeccion_guardada(s, envio_id) == unidad


def _caso_bultos(
    s: Session, actores: Actores, n_bultos: int, pasos: Sequence[PasoBulto], monto: Decimal | None
) -> uuid.UUID:
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta)
    guia = f"PROPB{uuid.uuid4().hex[:10].upper()}"
    codigos = [guia, *(f"{guia}-{i}" for i in range(2, n_bultos + 1))]
    r = registrar_evento(
        s,
        nuevo_evento(T.IMILE_LLEGADA, CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(cuenta, guia, bultos=codigos, monto_recaudo=monto),
    )
    ids = [b["id"] for b in bultos_detalle(s, r.envio_id)]
    zona = zona_de_catalogo(s)
    _verificar_bultos(s, r.envio_id, monto)
    for ((tipo, actor), payload), indice in pasos:
        bulto_id = None if indice is None or tipo in _DEL_ENVIO else ids[indice % n_bultos]
        ev = nuevo_evento(
            tipo,
            actor,
            envio_id=r.envio_id,
            bulto_id=bulto_id,
            actor_id=actor_para(actores, tipo) if actor is USUARIO else None,
            ubicacion_id=UBICACION,
            payload=_payload(tipo, payload, actores, zona, s),
        )
        _salida_si_cabe(s, actores, tipo)
        antes = bultos_detalle(s, r.envio_id), proyeccion_guardada(s, r.envio_id)
        try:
            registrar_evento(s, ev)
        except _RECHAZOS:
            assert (bultos_detalle(s, r.envio_id), proyeccion_guardada(s, r.envio_id)) == antes
        _verificar_bultos(s, r.envio_id, monto)
    return r.envio_id


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(n_bultos=st.integers(min_value=1, max_value=3), pasos=SECUENCIAS_BULTOS, monto=MONTOS)
@example(
    n_bultos=2,
    pasos=[
        (((T.CLASIFICADO, USUARIO), None), 0),
        (((T.ASIGNADO, USUARIO), None), 0),
        (((T.CUSTODIA_REPARTIDOR, USUARIO), None), 0),
        (((T.RUTA_INICIADA, USUARIO), None), 0),
        (((T.INTENTO_EXITOSO, USUARIO), None), 0),
        (((T.IMILE_ENTREGA, CONECTOR), None), None),
    ],
    monto=Decimal("45000"),
)
def test_propiedad_por_bulto_igual_a_derivacion(
    sesion_lucg: Session,
    actores: Actores,
    n_bultos: int,
    pasos: list[PasoBulto],
    monto: Decimal | None,
) -> None:
    savepoint = sesion_lucg.begin_nested()
    try:
        envio_id = _caso_bultos(sesion_lucg, actores, n_bultos, pasos, monto)
        event(f"bultos: {n_bultos}")
        event(f"estado: {proyeccion_guardada(sesion_lucg, envio_id).estado}")
    finally:
        savepoint.rollback()


def test_propiedad_ejemplo_terminal_corregido_y_reentregado(sesion_lucg: Session, actores: Actores) -> None:
    """Ejemplo explícito: entrega, intento de salir sin corrección, corrección y nueva entrega."""
    pasos: list[Paso] = [
        ((T.IMILE_ENTREGA, CONECTOR), None),
        ((T.CLASIFICADO, USUARIO), None),  # rechazado: ENTREGADO es terminal
        ((T.CORRECCION, USUARIO), {"estado_destino": "EN_RUTA", "motivo": "x"}),
        ((T.IMILE_ENTREGA, CONECTOR), None),
        ((T.IMILE_LLEGADA, CONECTOR), None),  # conflicto del conector
    ]
    _caso(sesion_lucg, actores, pasos, Decimal("45000"), "ENTREGADO")


def test_propiedad_ejemplo_entrega_antes_que_llegada(sesion_lucg: Session, actores: Actores) -> None:
    """D-09 de 1.2: la llegada tardía quita sin_llegada_registrada sin conflicto; D-08: la cobertura queda."""
    pasos: list[Paso] = [
        ((T.IMILE_LLEGADA, CONECTOR), {"fuera_cobertura": True}),
        ((T.IMILE_LLEGADA, CONECTOR), None),  # ahora sí es conflicto
    ]
    envio_id = _caso(sesion_lucg, actores, pasos, None, "ENTREGADO", (T.IMILE_ENTREGA, None))
    p = proyeccion_guardada(sesion_lucg, envio_id)
    assert p.estado is EstadoOperativo.ENTREGADO
    assert p.marcas == frozenset({"fuera_cobertura", "CONFLICTO_CONECTOR"})


# --- D-14 de 2.3: la primera recepción fija fecha_limite; las siguientes no la mueven -------------------

_BASE_RECEPCION = datetime(2026, 12, 7, 8, 0, tzinfo=BOGOTA)
_REGLAS_PLAZO = st.sampled_from(
    [
        {"plazo_dias": 2},
        {"plazo_dias": 1, "plazo_corte": "horas"},
        {"plazo_dias": 3, "plazo_habiles": True},
    ]
)


def _recepcion(bulto_id: uuid.UUID, hora: datetime) -> EventoAplicable:
    return EventoAplicable(
        uuid.uuid4(), T.RECEPCION_ESCANEO, USUARIO, hora, ubicacion_id=UBICACION, bulto_id=bulto_id
    )


@settings(max_examples=200, deadline=None)
@given(
    orden=st.integers(min_value=1, max_value=5).flatmap(lambda n: st.permutations(range(n))),
    saltos=st.lists(st.integers(min_value=1, max_value=72 * 60), min_size=5, max_size=5),
    reglas=_REGLAS_PLAZO,
)
def test_propiedad_fecha_limite_de_la_primera_recepcion(
    orden: list[int], saltos: list[int], reglas: dict[str, Any]
) -> None:
    """Sin base: el modelo del servicio (calcula el plazo solo con `completa_llegada`; un valor no nulo pisa
    el anterior, el coalesce de `_actualizar_proyeccion`) da siempre el plazo de la primera recepción."""
    bultos = [(uuid.UUID(int=500 + i), f"B-{i + 1}") for i in range(len(orden))]
    relacion = EventoAplicable(uuid.uuid4(), T.RELACION_IMPORTADA, USUARIO, _BASE_RECEPCION)
    p = aplicar_envio(inicial_envio(bultos, None), relacion).proyeccion
    hora = _BASE_RECEPCION
    horas: list[datetime] = []
    fecha_limite: datetime | None = None
    for i, salto in zip(orden, saltos, strict=False):
        hora += timedelta(minutes=salto)
        horas.append(hora)
        r = aplicar_envio(p, _recepcion(bultos[i][0], hora))
        if r.completa_llegada:
            fecha_limite = calcular_fecha_limite(hora, reglas) or fecha_limite
        p = r.proyeccion
    assert p.estado is EstadoOperativo.RECIBIDO_BODEGA
    assert fecha_limite == calcular_fecha_limite(horas[0], reglas)


def _fecha_limite(s: Session, envio_id: uuid.UUID) -> datetime | None:
    valor: datetime | None = s.execute(
        text("select fecha_limite from app.envios where id = :id"), {"id": envio_id}
    ).scalar_one()
    return valor


def _primera_recepcion(s: Session, envio_id: uuid.UUID) -> datetime:
    """`hora_servidor` de la primera RECEPCION_ESCANEO guardada del envío (orden de la derivación)."""
    hora: datetime = s.execute(
        text(
            "select hora_servidor from app.eventos where envio_id = :id and tipo = 'RECEPCION_ESCANEO'"
            " order by hora_servidor, id limit 1"
        ),
        {"id": envio_id},
    ).scalar_one()
    return hora


def test_fecha_limite_de_la_primera_recepcion_en_postgres(sesion_lucg: Session, actores: Actores) -> None:
    """Con el servicio: tres bultos leídos con la hora del dispositivo en tres días; el plazo es el de la
    hora del servidor de la primera recepción (D-06 de 2.3.1) y las siguientes no lo mueven."""
    cuenta = crear_cuenta(sesion_lucg)
    reglas = {"plazo_dias": 2, "plazo_corte": "fin_de_dia"}
    crear_contrato(sesion_lucg, cuenta, reglas)
    guia = f"REL{uuid.uuid4().hex[:10].upper()}"
    r = registrar_evento(
        sesion_lucg,
        nuevo_evento(T.RELACION_IMPORTADA, USUARIO, actor_id=actor_para(actores, T.RELACION_IMPORTADA)),
        envio_nuevo=datos_envio(cuenta, guia, bultos=[guia, f"{guia}-2", f"{guia}-3"]),
    )
    assert _fecha_limite(sesion_lucg, r.envio_id) is None
    esperada: datetime | None = None
    receptor = actor_para(actores, T.RECEPCION_ESCANEO)
    for dia, b in enumerate(bultos_detalle(sesion_lucg, r.envio_id)):
        ev = nuevo_evento(
            T.RECEPCION_ESCANEO,
            USUARIO,
            actor_id=receptor,
            envio_id=r.envio_id,
            bulto_id=b["id"],
            ubicacion_id=UBICACION,
            hora_dispositivo=_BASE_RECEPCION + timedelta(days=dia),
        )
        registrado = registrar_evento(sesion_lucg, ev)
        if esperada is None:
            esperada = calcular_fecha_limite(_primera_recepcion(sesion_lucg, r.envio_id), reglas)
            assert esperada == calcular_fecha_limite(registrado.hora_servidor, reglas)
        assert _fecha_limite(sesion_lucg, r.envio_id) == esperada
    assert proyeccion_guardada(sesion_lucg, r.envio_id).estado is EstadoOperativo.RECIBIDO_BODEGA
