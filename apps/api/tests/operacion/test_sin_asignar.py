"""La definición única de «sin asignar» (fase 4.3, plan 12; D-08; ADR-037 §9)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo
from app.modules.operacion import consulta
from tests.envios.conftest import entregar_bulto, llevar_a_ruta
from tests.fabricas_bodega import EnvioBultos
from tests.fabricas_devoluciones import sembrar_por_devolver
from tests.fabricas_rutas import ActoresRutas
from tests.novedades.ayudas_consola import devuelto
from tests.operacion.ayudas_tablero import (
    E,
    Tablero,
    actores,  # noqa: F401 (fixture de pytest)
    asignar,
    crear_tablero,
    envio,
    sesion_lucg,  # noqa: F401 (fixture de pytest)
)


@pytest.fixture
def tablero(sesion_lucg: Session, actores: ActoresRutas) -> Tablero:  # noqa: F811
    return crear_tablero(sesion_lucg, actores)


def _sin_asignar(t: Tablero, e: EnvioBultos) -> bool | None:
    """La marca de la fila del envío, o None si no sale entre los pendientes."""
    pagina = consulta.pendientes(
        t.s, t.coordinador, cuenta_id=t.de_24, plazo="todos", limite=500, ahora=datetime.now(UTC)
    )
    return next((f.sin_asignar for f in pagina.filas if f.envio_id == e.envio_id), None)


def test_un_bulto_de_tres_sin_hoja(tablero: Tablero) -> None:
    e = envio(tablero, tablero.de_24, n=3)
    asignar(tablero, e, e.bultos[:2])
    assert _sin_asignar(tablero, e) is True


def test_todos_los_bultos_con_hoja(tablero: Tablero) -> None:
    e = envio(tablero, tablero.de_24, n=2)
    asignar(tablero, e)
    assert _sin_asignar(tablero, e) is False


@pytest.mark.parametrize("estado", [E.BLOQUEADO_BODEGA, E.GUIA_CREADA])
def test_retenido_y_por_llegar(tablero: Tablero, estado: EstadoOperativo) -> None:
    assert _sin_asignar(tablero, envio(tablero, tablero.de_24, estado=estado)) is True


def test_volvio_a_bodega(tablero: Tablero) -> None:
    e = devuelto(tablero.s, tablero.operacion, tablero.de_24)
    assert _sin_asignar(tablero, e) is True


def test_por_devolver(tablero: Tablero) -> None:
    e = envio(tablero, tablero.de_24)
    sembrar_por_devolver(tablero.s, e.envio_id, tablero.operacion["coordinador"])
    assert _sin_asignar(tablero, e) is False


def test_faltante(tablero: Tablero) -> None:
    assert _sin_asignar(tablero, envio(tablero, tablero.de_24, estado=E.FALTANTE)) is False


def test_uno_entregado_y_dos_sin_hoja(tablero: Tablero) -> None:
    e = envio(tablero, tablero.de_24, n=3)
    llevar_a_ruta(tablero.s, tablero.operacion, e.envio_id, e.bultos[0])
    entregar_bulto(tablero.s, tablero.operacion, e.envio_id, e.bultos[0])
    assert _sin_asignar(tablero, e) is True


def test_terminal_no_sale(tablero: Tablero) -> None:
    assert _sin_asignar(tablero, envio(tablero, tablero.de_24, estado=E.ENTREGADO)) is None
