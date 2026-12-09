"""Propiedades del modelo contra Postgres (D-01, D-03, R12, R14; T-01.1-26).

1. La proyección guardada en `envios` y en cada bulto == `derivar_estado` de los eventos guardados, leídos en
   orden (hora_servidor, id).
2. Ningún evento distinto de CORRECCION saca un envío de un estado terminal.

Cada ejemplo corre en un SAVEPOINT de `sesion_lucg` que se revierte al final (los eventos no se borran);
la transacción externa del fixture se revierte al terminar la prueba. hypothesis está justificada en el
plan 03.
"""

import uuid
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from hypothesis import HealthCheck, event, example, given, settings
from hypothesis import strategies as st
from sqlalchemy.orm import Session

from app.modules.envios.derivacion import aplicar, derivar_estado, inicial
from app.modules.envios.errores import TransicionInvalida
from app.modules.envios.estados import TERMINALES, ActorTipo, EstadoOperativo, TipoCustodia, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    PAYLOAD_SINIESTRO,
    UBICACION,
    Actores,
    actor_para,
    bultos_guardados,
    datos_envio,
    eventos_aplicables,
    nuevo_evento,
    proyeccion_guardada,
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


def _payload(tipo: TipoEvento, payload: dict[str, Any] | None, actores: Actores) -> dict[str, Any]:
    if tipo is T.SINIESTRO:
        return dict(PAYLOAD_SINIESTRO)
    if payload and "custodia" in payload:
        return {**payload, "custodia": _custodia(payload["custodia"], actores)}
    return payload or {}


def _registrar_secuencia(s: Session, envio_id: uuid.UUID, pasos: Sequence[Paso], actores: Actores) -> None:
    for (tipo, actor), payload in pasos:
        ev = nuevo_evento(
            tipo,
            actor,
            envio_id=envio_id,
            actor_id=actor_para(actores, tipo) if actor is USUARIO else None,
            ubicacion_id=UBICACION,
            payload=_payload(tipo, payload, actores),
        )
        try:
            registrar_evento(s, ev)
        except TransicionInvalida:
            pass  # D-05: el rechazo no inserta nada; la secuencia sigue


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
