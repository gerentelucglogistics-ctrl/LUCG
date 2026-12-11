"""Serialización por envío con dos conexiones reales (D-04; T-01.1-27).

Estas pruebas hacen COMMIT: es la única forma de que dos transacciones compitan por el mismo bloqueo.
Los eventos son inmutables (ni DELETE ni UPDATE, ni siquiera para postgres), así que lo sembrado queda en la
base local. Para que nunca choque con otras pruebas, cada prueba crea su propia cuenta y guía con un sufijo
uuid4 (el módulo, sus propios actores) y nada cuenta filas globales; la base local se limpia con
`supabase db reset`.

`lock_timeout` convierte la espera de la segunda transacción en un error observable (LockNotAvailable): así se
prueba que espera al `FOR UPDATE` del envío (registrar) o al advisory lock de la referencia (crear).
"""

import os
import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.modules.envios.derivacion import Proyeccion, derivar_estado
from app.modules.envios.esquemas import EventoNuevo, EventoRegistrado
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    UBICACION,
    Actores,
    actor_para,
    datos_envio,
    eventos_aplicables,
    nuevo_evento,
    payload_bodega,
    proyeccion_guardada,
    zona_de_catalogo,
)
from tests.fabricas import crear_actor, crear_cuenta, fijar_contexto

CONECTOR, USUARIO = ActorTipo.CONECTOR, ActorTipo.USUARIO
ESPERA = "300ms"


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    e = create_engine(os.environ["DATABASE_URL"])  # rol lucg_api, sin BYPASSRLS
    yield e
    e.dispose()


@pytest.fixture(scope="module")
def actores(engine: Engine) -> Actores:
    """Actor real confirmado (commit) antes de abrir las transacciones que compiten: las dos lo ven.

    Solo `bodega` (CLASIFICADO y BLOQUEADO): lo confirmado queda en la base y un repartidor activo de más
    rompería las pruebas de liquidación que cuentan repartidores."""
    with _sesion(engine) as s:
        creados = {"bodega": crear_actor(s, "bodega")}
        s.commit()
    return creados


def _de_usuario(s: Session, actores: Actores, tipo: TipoEvento, envio_id: uuid.UUID) -> EventoNuevo:
    """Evento de bodega con el payload que exige el servicio (ADR-028)."""
    payload = payload_bodega(tipo, zona_de_catalogo(s))
    return nuevo_evento(tipo, USUARIO, envio_id=envio_id, actor_id=actor_para(actores, tipo), payload=payload)


def _sesion(engine: Engine, *, espera: bool = False) -> Session:
    """Sesión con transacción abierta y contexto interno coordinador; `espera` fija lock_timeout."""
    s = Session(engine)
    s.begin()
    fijar_contexto(s, "lucg", None, ["coordinador"])
    if espera:
        s.execute(text(f"set local lock_timeout = '{ESPERA}'"))
    return s


def _sembrar(engine: Engine) -> tuple[uuid.UUID, str]:
    """Cuenta propia de la prueba (commit); la guía es única por ejecución."""
    with _sesion(engine) as s:
        cuenta = crear_cuenta(s, f"Concurrencia {uuid.uuid4().hex[:8]}")
        s.commit()
    return cuenta, f"CONC{uuid.uuid4().hex[:10].upper()}"


def _llegada(s: Session, cuenta: uuid.UUID, guia: str) -> EventoRegistrado:
    return registrar_evento(
        s,
        nuevo_evento(TipoEvento.IMILE_LLEGADA, CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(cuenta, guia),
    )


def _proyeccion_y_derivacion(engine: Engine, envio_id: uuid.UUID) -> tuple[Proyeccion, Proyeccion]:
    with _sesion(engine) as s:
        monto = s.execute(
            text("select monto_recaudo from app.envios where id = :id"), {"id": envio_id}
        ).scalar_one()
        return proyeccion_guardada(s, envio_id), derivar_estado(
            eventos_aplicables(s, envio_id), monto_recaudo=monto
        )


def test_concurrencia_for_update_serializa_el_envio(engine: Engine, actores: Actores) -> None:
    cuenta, guia = _sembrar(engine)
    with _sesion(engine) as s:
        envio_id = _llegada(s, cuenta, guia).envio_id
        s.commit()

    a = _sesion(engine)
    try:
        registrar_evento(a, _de_usuario(a, actores, TipoEvento.CLASIFICADO, envio_id))
        # A tiene el envío bloqueado sin commit: B espera el FOR UPDATE hasta el lock_timeout.
        segundo = _de_usuario(a, actores, TipoEvento.BLOQUEADO, envio_id)
        with _sesion(engine, espera=True) as b, pytest.raises(OperationalError, match="lock timeout"):
            registrar_evento(b, segundo)
        a.commit()
    finally:
        a.close()

    with _sesion(engine, espera=True) as b:
        r = registrar_evento(b, segundo)
        b.commit()
    assert r.estado_operativo is EstadoOperativo.BLOQUEADO_BODEGA and not r.duplicado

    guardada, derivada = _proyeccion_y_derivacion(engine, envio_id)
    assert guardada == derivada
    assert guardada.estado is EstadoOperativo.BLOQUEADO_BODEGA


def test_concurrencia_creacion_misma_guia_un_solo_envio(engine: Engine) -> None:
    cuenta, guia = _sembrar(engine)

    a = _sesion(engine)
    try:
        primero = _llegada(a, cuenta, guia)
        # A creó el envío de la guía sin commit: B espera el advisory lock de la referencia.
        with _sesion(engine, espera=True) as b, pytest.raises(OperationalError, match="lock timeout"):
            _llegada(b, cuenta, guia)
        a.commit()
    finally:
        a.close()

    with _sesion(engine, espera=True) as b:
        segundo = _llegada(b, cuenta, guia)
        b.commit()
    assert segundo.envio_id == primero.envio_id

    with _sesion(engine) as s:
        conteo = s.execute(
            text(
                "select (select count(*) from app.envios e where e.cuenta_id = :c and exists"
                "   (select 1 from app.referencias_externas r where r.envio_id = e.id and r.valor = :g)),"
                " (select count(*) from app.bultos where cuenta_id = :c and codigo = :g),"
                " (select count(*) from app.eventos where envio_id = :e)"
            ),
            {"c": cuenta, "g": guia, "e": primero.envio_id},
        ).one()
    assert tuple(conteo) == (1, 1, 2)
    guardada, derivada = _proyeccion_y_derivacion(engine, primero.envio_id)
    assert guardada == derivada
