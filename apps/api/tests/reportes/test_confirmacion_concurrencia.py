"""Confirmar a la vez no deja dos listas ni envíos repetidos (D-15 de 4.2, T-4.2-25), no espera un envío que
otra transacción tiene y no congela un precio que cambió (ADR-040 §8, T-5.1-34 y T-5.1-35).

Dos conexiones reales de `lucg_api` en hilos distintos sobre datos confirmados de verdad: una lista no se
puede borrar, así que cada prueba usa una cuenta nueva (`cuenta_confirmada`). El cruce se fuerza mirando
`pg_stat_activity`: la primera transacción no confirma hasta ver a la otra esperando un bloqueo, así que las
dos se solapan siempre. Las entregas son CORRECCION a ENTREGADO y no IMILE_ENTREGA, para no dejar meses de
liquidación; los usuarios quedan INACTIVOS al terminar. La tarifa de la cuenta queda: no se puede borrar.
"""

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.reportes import confirmacion
from app.modules.reportes.confirmacion import confirmar_lista, obtener_lista
from app.modules.reportes.errores import ListaCambio, ListaOcupada
from app.modules.tarifas import precios
from tests.envios.conftest import nuevo_evento
from tests.fabricas import CONTEXTO_COORDINADOR, crear_usuario
from tests.reportes.conftest import registrar_en, tarifa_hoy
from tests.reportes.test_facturables import DIC, NOV, _en, _llegada

AHORA = _en(1, 2, anio=2041)
_PID = text("select pg_backend_pid()")
_ESPERA = text("select wait_event_type from pg_stat_activity where pid = :pid")


@dataclass(frozen=True)
class Caso:
    cuenta: uuid.UUID
    coordinador: uuid.UUID


@pytest.fixture
def caso(cuenta_confirmada: Callable[..., uuid.UUID], engine_admin: Engine) -> Iterator[Caso]:
    cuenta = cuenta_confirmada()
    with Session(engine_admin) as s:
        coordinador = crear_usuario(s, ["coordinador"])
        s.commit()
    yield Caso(cuenta, coordinador)
    with Session(engine_admin) as s:
        s.execute(
            text(
                "update app.usuarios set estado = 'INACTIVO' where id = :u"
                " or id in (select creado_por from app.tarifas_cuenta where cuenta_id = :c)"
            ),
            {"u": coordinador, "c": cuenta},
        )
        s.commit()


def _sesion() -> Session:
    s = SessionLocal()
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    s.execute(text("set local lock_timeout = '10s'"))
    return s


def _entregar(caso: Caso, *fechas: datetime) -> list[uuid.UUID]:
    with _sesion() as s:
        envios = []
        for cuando in fechas:
            envio, _ = _llegada(s, caso.cuenta)
            ev = nuevo_evento(
                TipoEvento.CORRECCION,
                ActorTipo.USUARIO,
                actor_id=caso.coordinador,
                envio_id=envio,
                payload={"estado_destino": EstadoOperativo.ENTREGADO.value, "motivo": "Prueba"},
            )
            registrar_en(s, ev, hecho_en=cuando, registrado_en=cuando)
            envios.append(envio)
        s.commit()
    return envios


def _vista(caso: Caso, periodo: str) -> str:
    with _sesion() as s:
        return obtener_lista(s, caso.cuenta, periodo, ahora=AHORA).huella


def _confirmar(s: Session, caso: Caso, periodo: str, vista: str) -> uuid.UUID:
    return confirmar_lista(
        s, caso.cuenta, periodo, huella_vista=vista, actor_id=caso.coordinador, ahora=AHORA
    )


def _esperar_bloqueo(engine: Engine, pid: int, otro: Callable[[], bool]) -> None:
    """Hasta que `pid` espere un bloqueo o `otro` diga que ya terminó."""
    limite = time.monotonic() + 10
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as con:
        while not otro() and con.execute(_ESPERA, {"pid": pid}).scalar_one_or_none() != "Lock":
            if time.monotonic() > limite:
                raise TimeoutError("la otra transacción no llegó a esperar")
            time.sleep(0.01)


def _guardado(engine: Engine, caso: Caso) -> tuple[list[str], list[uuid.UUID]]:
    """(periodos confirmados, envíos de los renglones) de la cuenta."""
    with Session(engine) as s:
        parametros = {"c": caso.cuenta}
        periodos = s.execute(
            text("select periodo from app.listas_facturables where cuenta_id = :c order by periodo"),
            parametros,
        ).scalars()
        envios = s.execute(
            text("select envio_id from app.lista_facturable_envios where cuenta_id = :c order by hecho_en"),
            parametros,
        ).scalars()
        return list(periodos), list(envios)


def test_dos_hilos_confirman_la_misma_lista_y_queda_una(caso: Caso, engine_admin: Engine) -> None:
    envios = _entregar(caso, _en(11, 5), _en(11, 6))
    vista = _vista(caso, NOV)
    salida = threading.Barrier(2)
    pids: list[int] = []
    llego = threading.Event()

    def confirmar(yo: int) -> uuid.UUID:
        with _sesion() as s:
            mio = s.execute(_PID).scalar_one()
            pids.append(mio)
            salida.wait(timeout=10)
            otro_pid = next(p for p in pids if p != mio)
            lista = _confirmar(s, caso, NOV, vista)
            # Quien llega primero tiene el candado: no confirma hasta que la otra esté esperando. La segunda
            # en llegar ya no tiene a quién esperar.
            if not llego.is_set():
                llego.set()
                _esperar_bloqueo(engine_admin, otro_pid, lambda: False)
            s.commit()
            return lista

    with ThreadPoolExecutor(max_workers=2) as hilos:
        uno, dos = hilos.map(confirmar, range(2))

    assert uno == dos
    assert _guardado(engine_admin, caso) == ([NOV], envios)


def test_el_segundo_de_dos_meses_en_paralelo_ve_el_primero(caso: Caso, engine_admin: Engine) -> None:
    """Sin ver a noviembre confirmado, diciembre quedaría bloqueado por MES_ANTERIOR_SIN_CONFIRMAR."""
    envios = _entregar(caso, _en(11, 5), _en(12, 5))
    noviembre, diciembre = _vista(caso, NOV), _vista(caso, DIC)
    listo = threading.Barrier(2)
    pid_segundo: list[int] = []

    with _sesion() as primera, ThreadPoolExecutor(max_workers=1) as hilos:
        _confirmar(primera, caso, NOV, noviembre)

        def confirmar_diciembre() -> uuid.UUID:
            with _sesion() as s:
                pid_segundo.append(s.execute(_PID).scalar_one())
                listo.wait(timeout=10)
                lista = _confirmar(s, caso, DIC, diciembre)
                s.commit()
                return lista

        segunda: Future[uuid.UUID] = hilos.submit(confirmar_diciembre)
        listo.wait(timeout=10)
        _esperar_bloqueo(engine_admin, pid_segundo[0], segunda.done)
        primera.commit()
        segunda.result(timeout=10)

    assert _guardado(engine_admin, caso) == ([NOV, DIC], envios)


def _bloquear(s: Session, envio: uuid.UUID) -> None:
    """Como el evento de un teléfono en curso."""
    s.execute(text("select id from app.envios where id = :e for update"), {"e": envio})


def test_un_envio_en_uso_responde_ocupada_sin_esperar_ni_guardar(caso: Caso, engine_admin: Engine) -> None:
    envios = _entregar(caso, _en(11, 5), _en(11, 6))
    vista = _vista(caso, NOV)

    with _sesion() as telefono:
        _bloquear(telefono, envios[1])
        with _sesion() as s:
            inicio = time.monotonic()
            with pytest.raises(ListaOcupada):
                _confirmar(s, caso, NOV, vista)
            assert time.monotonic() - inicio < 2
            # Soltó el que alcanzó a tomar: el teléfono, que puede quererlo, no espera a nadie.
            telefono.execute(
                text("select id from app.envios where id = :e for update nowait"), {"e": envios[0]}
            )
            s.commit()

    assert _guardado(engine_admin, caso) == ([], [])


def test_si_el_envio_se_suelta_mientras_reintenta_confirma(
    caso: Caso, engine_admin: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    envios = _entregar(caso, _en(11, 5))
    vista = _vista(caso, NOV)
    pausas: list[float] = []

    with _sesion() as telefono, _sesion() as s:
        _bloquear(telefono, envios[0])

        def soltar(segundos: float) -> None:
            pausas.append(segundos)
            telefono.rollback()

        monkeypatch.setattr(confirmacion, "_pausar", soltar)
        _confirmar(s, caso, NOV, vista)
        s.commit()

    assert len(pausas) == 1
    assert _guardado(engine_admin, caso) == ([NOV], envios)


def test_un_precio_que_cambia_mientras_se_confirma_no_se_congela(caso: Caso, engine_admin: Engine) -> None:
    """Quien corrige una tarifa tiene el exclusivo: confirmar lo espera y vuelve a calcular."""
    with Session(engine_admin) as s:
        tarifa_hoy(s, caso.cuenta, base=8000)
        s.commit()
    envios = _entregar(caso, _en(11, 5))
    vista = _vista(caso, NOV)
    listo = threading.Barrier(2)
    pid: list[int] = []

    def confirmar() -> uuid.UUID:
        with _sesion() as s:
            pid.append(s.execute(_PID).scalar_one())
            listo.wait(timeout=10)
            return _confirmar(s, caso, NOV, vista)

    with _sesion() as correccion, ThreadPoolExecutor(max_workers=1) as hilos:
        precios.excluir(correccion, caso.cuenta)
        correccion.execute(
            text("update app.precios_envio set total = 9000, base = 9000 where envio_id = :e"),
            {"e": envios[0]},
        )
        confirmada = hilos.submit(confirmar)
        listo.wait(timeout=10)
        _esperar_bloqueo(engine_admin, pid[0], confirmada.done)
        assert not confirmada.done()
        correccion.commit()
        with pytest.raises(ListaCambio):
            confirmada.result(timeout=10)

    assert _guardado(engine_admin, caso) == ([], [])


@pytest.mark.parametrize("tabla", ["cuentas", "usuarios"])
def test_espera_la_cuenta_y_al_usuario_sin_tener_envios(caso: Caso, engine_admin: Engine, tabla: str) -> None:
    """Las llaves foráneas de la lista los piden: esperarlos al insertar sería con los envíos tomados."""
    envios = _entregar(caso, _en(11, 5))
    vista = _vista(caso, NOV)
    listo = threading.Barrier(2)
    pid: list[int] = []

    def confirmar() -> None:
        with _sesion() as s:
            pid.append(s.execute(_PID).scalar_one())
            listo.wait(timeout=10)
            _confirmar(s, caso, NOV, vista)
            s.commit()

    with _sesion() as edicion, ThreadPoolExecutor(max_workers=1) as hilos:
        fila = caso.cuenta if tabla == "cuentas" else caso.coordinador
        edicion.execute(text(f"select id from app.{tabla} where id = :id for update"), {"id": fila})  # noqa: S608
        confirmada = hilos.submit(confirmar)
        listo.wait(timeout=10)
        _esperar_bloqueo(engine_admin, pid[0], confirmada.done)
        edicion.execute(text("select id from app.envios where id = :e for update nowait"), {"e": envios[0]})
        edicion.commit()
        confirmada.result(timeout=10)

    assert _guardado(engine_admin, caso) == ([NOV], envios)
