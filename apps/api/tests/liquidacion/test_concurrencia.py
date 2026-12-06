"""Bloqueos entre cambios de tarifa y generadores de cargos (fase 1.4; ADR-016 § Enmienda).

Dos conexiones reales de `lucg_api` y ningún commit de liquidación: las transacciones se revierten. Solo el
repartidor se confirma de verdad (las dos conexiones deben verlo) y se borra al final con el rol de admin.
Cada espera tiene `lock_timeout` o `statement_timeout`: ninguna prueba puede colgarse.
"""

import os
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.modules.liquidacion.cargos_servicio import tomar_bloqueos
from app.modules.liquidacion.esquemas import TarifaIn, TarifaOut
from app.modules.liquidacion.repartidores import crear_tarifa
from tests.fabricas import fijar_contexto
from tests.liquidacion.conftest import sufijo

ESPERA = "300ms"
ACTOR = uuid.uuid4()
TARIFA = TarifaIn(valor=Decimal("1000.00"), vigente_desde=date(2099, 1, 1))


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    e = create_engine(os.environ["DATABASE_URL"])
    yield e
    e.dispose()


@pytest.fixture
def repartidor(engine_admin: Engine) -> Iterator[uuid.UUID]:
    """Repartidor confirmado (visible a las dos conexiones); se borra al final."""
    nombre = f"Repartidor concurrencia {sufijo()}"
    with engine_admin.begin() as con:
        rid = con.execute(
            text(
                "insert into app.repartidores (nombre, nombre_normalizado)"
                " values (:n, lower(:n)) returning id"
            ),
            {"n": nombre},
        ).scalar_one()
    yield uuid.UUID(str(rid))
    with engine_admin.begin() as con:
        con.execute(text("delete from app.repartidores where id = :id"), {"id": rid})


def _sesion(engine: Engine, *, espera: str | None = None, limite: str = "5s") -> Session:
    s = Session(engine)
    s.begin()
    fijar_contexto(s, "lucg", None, ["coordinador"])
    s.execute(text(f"set local statement_timeout = '{limite}'"))
    if espera:
        s.execute(text(f"set local lock_timeout = '{espera}'"))
    return s


def _cerrar(*sesiones: Session) -> None:
    for s in sesiones:
        s.rollback()
        s.close()


def test_una_tarifa_espera_al_generador_de_una_cuenta_sin_cargos_del_repartidor(
    engine: Engine, repartidor: uuid.UUID
) -> None:
    """Un generador que ya leyó las tarifas (bloqueos de su cuenta tomados) crearía cargos con la tarifa
    vieja que el cambio no vería: el cambio de tarifa espera a todos los generadores, tengan o no cargos del
    repartidor en su cuenta."""
    generador, tarifa = _sesion(engine), _sesion(engine, espera=ESPERA)
    try:
        tomar_bloqueos(generador, uuid.uuid4())
        with pytest.raises(OperationalError):
            crear_tarifa(tarifa, repartidor, TARIFA, actor_id=ACTOR)
    finally:
        _cerrar(generador, tarifa)


def _esperando_o_terminada(engine_admin: Engine, pid: int, futuro: Future[TarifaOut]) -> None:
    fin = time.monotonic() + 5
    while time.monotonic() < fin and not futuro.done():
        with engine_admin.connect() as con:
            if con.execute(
                text("select exists (select 1 from pg_locks where pid = :p and not granted)"), {"p": pid}
            ).scalar_one():
                return
        time.sleep(0.05)


def test_un_cambio_de_tarifa_en_espera_no_bloquea_los_cargos_del_generador(
    engine: Engine, engine_admin: Engine, repartidor: uuid.UUID
) -> None:
    """Sin interbloqueo: el cambio de tarifa no toma la fila del repartidor antes de los bloqueos de
    liquidación; el generador que los tiene inserta cargos del repartidor (la FK pide FOR KEY SHARE)."""
    generador, tarifa = _sesion(engine), _sesion(engine)
    pid = tarifa.execute(text("select pg_backend_pid()")).scalar_one()
    try:
        tomar_bloqueos(generador, uuid.uuid4())
        with ThreadPoolExecutor(1) as ex:
            futuro = ex.submit(crear_tarifa, tarifa, repartidor, TARIFA, actor_id=ACTOR)
            _esperando_o_terminada(engine_admin, pid, futuro)
            generador.execute(text(f"set local lock_timeout = '{ESPERA}'"))
            generador.execute(
                text("select 1 from app.repartidores where id = :r for key share"), {"r": repartidor}
            )
            generador.rollback()
            assert futuro.result(timeout=5).repartidor_id == repartidor
    finally:
        _cerrar(generador, tarifa)
