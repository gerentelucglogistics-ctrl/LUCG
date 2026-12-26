"""Lista de PQR y responsables (fase 4.3; D-02, D-05, D-08; T-4.3-32)."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.pqr import consulta, filtros, movimientos
from app.modules.pqr.consulta import FiltrosPqr
from app.modules.pqr.esquemas import PaginaPqr, PqrOut, RespuestaIn
from tests.envios.conftest import Actores
from tests.fabricas import crear_actor
from tests.fabricas_bodega import crear_envio_bultos
from tests.inventario.conftest import error_dominio
from tests.pqr.conftest import DESCRIPCION, HOY, NOMBRE, TELEFONO, Registrar

Listar = Callable[..., PaginaPqr]


@pytest.fixture
def listar(sesion_lucg: Session, coordinador: Principal) -> Listar:
    def _listar(posicion: int = 0, limite: int = 500, **campos: Any) -> PaginaPqr:
        return consulta.lista(sesion_lucg, coordinador, FiltrosPqr(**campos), posicion, limite, hoy=HOY)

    return _listar


@pytest.fixture
def cerrar(sesion_lucg: Session, coordinador: Principal) -> Callable[[PqrOut], PqrOut]:
    """Responde la PQR. `cerrada_en` se fija a mano: en una sola transacción `now()` no avanza."""

    def _cerrar(p: PqrOut) -> PqrOut:
        datos = RespuestaIn(version=p.version, texto="Nota de cierre irrepetible", fecha=HOY, canal="CORREO")
        return movimientos.responder(sesion_lucg, coordinador, p.id, datos, str(uuid.uuid4()), hoy=HOY)

    return _cerrar


def _ids(pagina: PaginaPqr) -> list[uuid.UUID]:
    return [f.id for f in pagina.filas]


def test_orden_y_paginas(
    registrar: Registrar,
    listar: Listar,
    cerrar: Callable[[PqrOut], PqrOut],
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
) -> None:
    cuenta = str(cuenta_directo)
    tarde = registrar(cuenta_id=cuenta, recibida_en="2026-12-14")
    pronto = registrar(cuenta_id=cuenta, recibida_en="2026-11-20")
    antigua = cerrar(registrar(cuenta_id=cuenta))
    reciente = cerrar(registrar(cuenta_id=cuenta))
    sesion_lucg.execute(
        text("update app.pqr set cerrada_en = cerrada_en - interval '1 day' where id = :p"),
        {"p": antigua.id},
    )

    assert _ids(listar(cuenta_id=cuenta_directo)) == [pronto.id, tarde.id]
    todas = [pronto.id, tarde.id, reciente.id, antigua.id]
    assert _ids(listar(cuenta_id=cuenta_directo, estado="todas")) == todas
    assert _ids(listar(cuenta_id=cuenta_directo, estado="cerradas")) == [reciente.id, antigua.id]
    paginas = [listar(i, 3, cuenta_id=cuenta_directo, estado="todas") for i in (0, 3, 6)]
    assert [i for p in paginas for i in _ids(p)] == todas
    assert [p.total for p in paginas] == [4, 4, 4]


def test_filtros(
    registrar: Registrar,
    listar: Listar,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    envio = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    queja = registrar(clase="QUEJA", cuenta_id=str(cuenta_directo))
    reclamo = registrar(clase="RECLAMO", motivo_reclamo="OTRO", envio_id=str(envio.envio_id))

    assert _ids(listar(clase="QUEJA", cuenta_id=cuenta_directo)) == [queja.id]
    del_envio = listar(envio_id=envio.envio_id)
    assert _ids(del_envio) == [reclamo.id]
    fila = del_envio.filas[0]
    assert fila.envio is not None and fila.envio.id == envio.envio_id
    assert listar(cuenta_id=cuenta_directo, plazo="vencidas").total == 0
    assert listar(cuenta_id=cuenta_directo, estado="cerradas").total == 0


def test_cuenta_con_sin_cuenta_422(listar: Listar, cuenta_directo: uuid.UUID) -> None:
    with error_dominio("FILTRO_CONTRADICTORIO", 422):
        listar(cuenta_id=cuenta_directo, sin_cuenta=True)


def test_sin_cuenta(
    pqr_sin_cuenta: PqrOut, listar: Listar, cuenta_directo: uuid.UUID, pqr_con_cuenta: PqrOut
) -> None:
    assert {pqr_sin_cuenta.id, pqr_con_cuenta.id} <= set(_ids(listar(estado="todas")))
    sueltas = listar(sin_cuenta=True)
    assert pqr_sin_cuenta.id in _ids(sueltas)
    assert all(f.cuenta_id is None and f.cuenta_nombre is None for f in sueltas.filas)
    assert pqr_sin_cuenta.id not in _ids(listar(cuenta_id=cuenta_directo, estado="todas"))


def test_el_total_por_plazo_es_la_cifra_del_tablero(
    registrar: Registrar,
    listar: Listar,
    cerrar: Callable[[PqrOut], PqrOut],
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
) -> None:
    cuenta = str(cuenta_directo)
    for recibida in ("2026-11-02", "2026-11-27", "2026-12-14"):  # vencida, por vencer y dentro del plazo
        registrar(cuenta_id=cuenta, recibida_en=recibida)
        registrar(recibida_en=recibida)
    cerrar(registrar(cuenta_id=cuenta, recibida_en="2026-11-02"))

    def _cifras(cuenta_id: uuid.UUID | None) -> tuple[int, int]:
        filas = filtros.contar_por_plazo(sesion_lucg, cuenta_id=cuenta_id, hoy=HOY)
        return sum(f.por_vencer_o_vencidas for f in filas), sum(f.vencidas for f in filas)

    def _totales(**campos: Any) -> tuple[int, int]:
        por_vencer = listar(plazo="por_vencer_o_vencidas", estado="todas", **campos)
        return por_vencer.total, listar(plazo="vencidas", **campos).total

    assert _totales(cuenta_id=cuenta_directo) == _cifras(cuenta_directo) == (2, 1)
    assert _totales() == _cifras(None)
    sueltas = [f for f in filtros.contar_por_plazo(sesion_lucg, cuenta_id=None, hoy=HOY) if not f.cuenta_id]
    assert _totales(sin_cuenta=True) == (sueltas[0].por_vencer_o_vencidas, sueltas[0].vencidas)


def test_la_fila_no_trae_datos_de_quien_la_presenta(
    registrar: Registrar, listar: Listar, cerrar: Callable[[PqrOut], PqrOut], cuenta_directo: uuid.UUID
) -> None:
    cerrada = cerrar(registrar(cuenta_id=str(cuenta_directo)))
    pagina = listar(cuenta_id=cuenta_directo, estado="todas")
    escrito = pagina.model_dump_json()
    for dato in (NOMBRE, TELEFONO, DESCRIPCION, "Nota de cierre irrepetible"):
        assert dato not in escrito
    fila = pagina.filas[0]
    assert (fila.id, fila.plazo.resultado, fila.plazo.nivel) == (cerrada.id, "A_TIEMPO", None)
    assert fila.responsable_nombre is not None


def test_responsables(sesion_lucg: Session, coordinador: Principal, actores: Actores) -> None:
    inactivo = crear_actor(sesion_lucg, "coordinador")
    sesion_lucg.execute(text("update app.usuarios set estado = 'INACTIVO' where id = :u"), {"u": inactivo})
    nombres = {"Zz Responsable": actores["coordinador"], "aa Responsable": actores["superadministrador"]}
    for nombre, usuario in nombres.items():
        sesion_lucg.execute(
            text("update app.usuarios set nombre = :n where id = :u"), {"n": nombre, "u": usuario}
        )

    salida = consulta.responsables(sesion_lucg, coordinador)

    ids = [r.id for r in salida]
    assert ids.index(actores["superadministrador"]) < ids.index(actores["coordinador"])
    assert not {inactivo, actores["bodega"], actores["repartidor"]} & set(ids)
    assert [r.nombre.lower() for r in salida] == sorted(r.nombre.lower() for r in salida)
    assert set(salida[0].model_dump()) == {"id", "nombre"}
