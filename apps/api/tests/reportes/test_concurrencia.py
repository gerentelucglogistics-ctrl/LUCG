"""Ni un worker repetido ni un commit tardío rompen D-09 (4.2, T-4.2-27, ADR-036 §1, §3).

Conexiones reales de `lucg_api` sobre datos confirmados de verdad: ni los eventos ni los reportes se borran,
así que cada prueba usa una cuenta nueva (`cuenta_confirmada`, que la deja INACTIVA) y su coordinador queda
INACTIVO. El orden entre conexiones es explícito: o van en sentencias sucesivas de un solo hilo, o un hilo no
confirma hasta ver en `pg_stat_activity` que el otro espera su bloqueo. Las entregas son CORRECCION a
ENTREGADO, para no dejar meses de liquidación.
"""

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.db import CONTEXTO_SISTEMA, SessionLocal, conexion_caida
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.reportes import diario
from app.modules.reportes.contenido import CodigoMovimiento, ContenidoDiario
from app.modules.reportes.diario import Emision, emitir, recontar_pendiente, sesion_de_foto
from tests.envios.conftest import UBICACION, datos_envio, nuevo_evento
from tests.fabricas import CONTEXTO_COORDINADOR, crear_usuario
from tests.reportes.conftest import DIA, ahora_de, registrar_en
from tests.reportes.test_calculo_diario import hora
from tests.reportes.test_diario import dia_

_PID = text("select pg_backend_pid()")
_ESPERA = text("select wait_event_type from pg_stat_activity where pid = :pid")
_LIMITE = text("set local lock_timeout = '10s'")
_COINCIDE: dict[str, Any] = {"estado": "COINCIDE", "diferencias": []}


@dataclass(frozen=True)
class Caso:
    """Una cuenta confirmada con un envío recibido el `DIA` a las 09:00."""

    cuenta: uuid.UUID
    coordinador: uuid.UUID
    envio: uuid.UUID
    llegada: uuid.UUID


def _sesion() -> Session:
    s = SessionLocal()
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    s.execute(_LIMITE)
    return s


@pytest.fixture
def caso(cuenta_confirmada: Callable[..., uuid.UUID], engine_admin: Engine) -> Iterator[Caso]:
    cuenta = cuenta_confirmada()
    with Session(engine_admin) as s:
        coordinador = crear_usuario(s, ["coordinador"])
        s.commit()
    with _sesion() as s:
        guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
        llegada = registrar_en(
            s,
            nuevo_evento(TipoEvento.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
            hecho_en=hora(0, 9),
            registrado_en=hora(0, 9),
            envio_nuevo=datos_envio(cuenta, guia),
        )
        s.commit()
    yield Caso(cuenta, coordinador, llegada.envio_id, llegada.evento_id)
    with Session(engine_admin) as s:
        s.execute(text("update app.usuarios set estado = 'INACTIVO' where id = :u"), {"u": coordinador})
        s.commit()


def _entregar(s: Session, caso: Caso, cuando: datetime) -> uuid.UUID:
    """Entrega sin confirmar, con hecho y registro en `cuando`."""
    ev = nuevo_evento(
        TipoEvento.CORRECCION,
        ActorTipo.USUARIO,
        actor_id=caso.coordinador,
        envio_id=caso.envio,
        payload={"estado_destino": EstadoOperativo.ENTREGADO.value, "motivo": "Prueba"},
    )
    return registrar_en(s, ev, hecho_en=cuando, registrado_en=cuando).evento_id


def _emitir(caso: Caso, n: int = 0) -> Emision:
    with sesion_de_foto() as s:
        s.execute(_LIMITE)
        e = emitir(s, caso.cuenta, dia_(n), ahora=ahora_de(dia_(n)))
    assert e is not None
    return e


def _reportes(engine: Engine, caso: Caso) -> list[tuple[uuid.UUID, ContenidoDiario, Any, Any]]:
    """(id, contenido, reconteo, reconteo_en) de la cuenta, leídos desde otra conexión."""
    consulta = text(
        "select id, contenido, reconteo, reconteo_en from app.reportes_diarios where cuenta_id = :c"
        " order by dia"
    )
    with engine.connect() as con:
        return [
            (f.id, ContenidoDiario.model_validate(f.contenido), f.reconteo, f.reconteo_en)
            for f in con.execute(consulta, {"c": caso.cuenta})
        ]


def _informados(engine: Engine, caso: Caso) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """(reporte, evento) informados de la cuenta."""
    consulta = text("select reporte_id, evento_id from app.reporte_diario_eventos where cuenta_id = :c")
    with engine.connect() as con:
        return [(f.reporte_id, f.evento_id) for f in con.execute(consulta, {"c": caso.cuenta})]


def _visible(engine: Engine, evento: uuid.UUID) -> bool:
    with engine.connect() as con:
        return bool(con.execute(text("select 1 from app.eventos where id = :e"), {"e": evento}).first())


def test_la_sesion_de_foto_es_repeatable_read_y_de_sistema() -> None:
    consulta = text(
        "select current_user, current_setting('transaction_isolation'), app.org_tipo(), app.org_id(),"
        " app.usuario_id(), current_setting('app.roles')"
    )
    with sesion_de_foto() as s:
        fila = s.execute(consulta).one()

    tipo, org, roles = CONTEXTO_SISTEMA
    assert tuple(fila) == ("lucg_api", "repeatable read", tipo, org, None, ",".join(roles))


def test_dos_hilos_emiten_el_mismo_dia_y_queda_un_reporte(caso: Caso, engine_admin: Engine) -> None:
    salida = threading.Barrier(2)
    pids: list[int] = []
    terminados: set[int] = set()

    def esperar_al_otro(pid: int) -> None:
        """Hasta que la otra transacción espere un bloqueo o termine."""
        limite = time.monotonic() + 10
        with engine_admin.connect().execution_options(isolation_level="AUTOCOMMIT") as con:
            while pid not in terminados and con.execute(_ESPERA, {"pid": pid}).scalar_one_or_none() != "Lock":
                if time.monotonic() > limite:
                    raise TimeoutError("la otra transacción no llegó a esperar")
                time.sleep(0.01)

    def emitir_en_hilo(_: int) -> Emision | Exception:
        mio = 0
        try:
            with sesion_de_foto() as s:
                s.execute(_LIMITE)
                mio = s.execute(_PID).scalar_one()
                pids.append(mio)
                salida.wait(timeout=10)  # las dos fotos están tomadas y ninguna ha escrito
                e = emitir(s, caso.cuenta, DIA, ahora=ahora_de(DIA))
                assert e is not None
                # Quien inserta primero no confirma hasta ver a la otra esperando su fila.
                esperar_al_otro(next(p for p in pids if p != mio))
            return e
        except Exception as error:
            return error
        finally:
            terminados.add(mio)

    with ThreadPoolExecutor(max_workers=2) as hilos:
        resultados = list(hilos.map(emitir_en_hilo, range(2)))

    (ganador,) = [r for r in resultados if isinstance(r, Emision) and r.nuevo]
    (perdedor,) = [r for r in resultados if r is not ganador]
    if isinstance(perdedor, Exception):
        assert conexion_caida(perdedor), repr(perdedor)
    else:
        assert (perdedor.reporte_id, perdedor.nuevo) == (ganador.reporte_id, False)
    repetido = _emitir(caso)
    assert (repetido.reporte_id, repetido.nuevo) == (ganador.reporte_id, False)
    assert [r[0] for r in _reportes(engine_admin, caso)] == [ganador.reporte_id]
    assert _informados(engine_admin, caso) == [(ganador.reporte_id, caso.llegada)]


def test_un_commit_tardio_sale_una_sola_vez_en_el_reporte_siguiente(caso: Caso, engine_admin: Engine) -> None:
    with _sesion() as tardia:
        entrega = _entregar(tardia, caso, hora(0, 15))  # registrada antes de `ahora` y sin confirmar
        assert not _visible(engine_admin, entrega)
        primero = _emitir(caso)
        assert not _visible(engine_admin, entrega)
        tardia.commit()
    assert _visible(engine_admin, entrega)

    ((_, contenido, reconteo, reconteo_en),) = _reportes(engine_admin, caso)
    assert [f.movimiento for f in contenido.movimientos] == [CodigoMovimiento.RECIBIDO]
    assert [f.envio_id for f in contenido.pendientes] == [caso.envio]
    assert _informados(engine_admin, caso) == [(primero.reporte_id, caso.llegada)]
    assert reconteo == _COINCIDE

    with sesion_de_foto() as s:
        recontar_pendiente(s, primero.reporte_id)
    assert _reportes(engine_admin, caso)[0][2:] == (reconteo, reconteo_en)

    segundo = _emitir(caso, 1)

    (_, (_, siguiente, reconteo_siguiente, _)) = _reportes(engine_admin, caso)
    (fila,) = siguiente.movimientos
    assert (fila.envio_id, fila.movimiento) == (caso.envio, CodigoMovimiento.ENTREGADO)
    assert (fila.hecho_en, fila.registrada_despues) == (hora(0, 15), True)
    assert siguiente.pendientes == []
    assert reconteo_siguiente == _COINCIDE
    assert sorted(_informados(engine_admin, caso)) == sorted(
        [(primero.reporte_id, caso.llegada), (segundo.reporte_id, entrega)]
    )


def test_lo_confirmado_entre_el_calculo_y_el_reconteo_no_da_diferencias(
    caso: Caso, engine_admin: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    contar = diario.recontar
    entregas: list[uuid.UUID] = []

    def confirmar_y_contar(*args: Any, **kwargs: Any) -> Any:
        # Hecho y registro anteriores a `datos_hasta`: solo la foto la deja fuera.
        with _sesion() as otra:
            entregas.append(_entregar(otra, caso, hora(0, 16)))
            otra.commit()
        return contar(*args, **kwargs)

    monkeypatch.setattr(diario, "recontar", confirmar_y_contar)
    _emitir(caso)

    assert len(entregas) == 1 and _visible(engine_admin, entregas[0])
    ((_, contenido, reconteo, _),) = _reportes(engine_admin, caso)
    assert [f.envio_id for f in contenido.pendientes] == [caso.envio]
    assert reconteo == _COINCIDE
