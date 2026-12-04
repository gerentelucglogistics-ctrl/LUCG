"""Serialización por envío con dos conexiones reales (D-04; T-01.1-27).

Estas pruebas hacen COMMIT: es la única forma de que dos transacciones compitan por el mismo bloqueo.
Los eventos son inmutables (ni DELETE ni UPDATE, ni siquiera para postgres), así que lo sembrado queda en la
base local. Para que nunca choque con otras pruebas, cada prueba crea su propia cuenta y guía con un sufijo
uuid4 y nada cuenta filas globales; la base local se limpia con `supabase db reset`.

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

from app.modules.envios.derivacion import EventoAplicable, Proyeccion, derivar_estado
from app.modules.envios.esquemas import EventoRegistrado
from app.modules.envios.estados import (
    ActorTipo,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import crear_cuenta, datos_envio, fijar_contexto, nuevo_evento

CONECTOR, USUARIO = ActorTipo.CONECTOR, ActorTipo.USUARIO
ESPERA = "300ms"


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    e = create_engine(os.environ["DATABASE_URL"])  # rol lucg_api, sin BYPASSRLS
    yield e
    e.dispose()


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
        s, nuevo_evento(TipoEvento.IMILE_LLEGADA, CONECTOR), envio_nuevo=datos_envio(cuenta, guia)
    )


def _proyeccion_y_derivacion(engine: Engine, envio_id: uuid.UUID) -> tuple[Proyeccion, Proyeccion]:
    with _sesion(engine) as s:
        e = s.execute(text("select * from app.envios where id = :id"), {"id": envio_id}).mappings().one()
        eventos = [
            EventoAplicable(
                id=f["id"],
                tipo=TipoEvento(f["tipo"]),
                actor_tipo=ActorTipo(f["actor_tipo"]),
                hora_servidor=f["hora_servidor"],
                actor_id=f["actor_id"],
                ubicacion_id=f["ubicacion_id"],
                payload=f["payload"],
            )
            for f in s.execute(
                text(
                    "select id, tipo, actor_tipo, hora_servidor, actor_id, ubicacion_id, payload"
                    " from app.eventos where envio_id = :id order by hora_servidor, id"
                ),
                {"id": envio_id},
            ).mappings()
        ]
        guardada = Proyeccion(
            EstadoOperativo(e["estado_operativo"]),
            TipoCustodia(e["custodia_tipo"]),
            e["custodia_id"],
            EstadoRecaudo(e["estado_recaudo"]),
            EstadoFacturacion(e["estado_facturacion"]),
            frozenset(e["marcas"]),
        )
        return guardada, derivar_estado(eventos, monto_recaudo=e["monto_recaudo"])


def test_concurrencia_for_update_serializa_el_envio(engine: Engine) -> None:
    cuenta, guia = _sembrar(engine)
    with _sesion(engine) as s:
        envio_id = _llegada(s, cuenta, guia).envio_id
        s.commit()

    a = _sesion(engine)
    try:
        registrar_evento(a, nuevo_evento(TipoEvento.CLASIFICADO, USUARIO, envio_id=envio_id))
        # A tiene el envío bloqueado sin commit: B espera el FOR UPDATE hasta el lock_timeout.
        segundo = nuevo_evento(TipoEvento.BLOQUEADO, USUARIO, envio_id=envio_id)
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
