"""Lista «Pendientes» de todas las cuentas y contador del menú (fase 4.3, plan 12; D-07, D-08, D-15)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, get_args

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import GRUPO_PANEL, NO_TERMINALES
from app.modules.envios.semaforo import nivel_de
from app.modules.operacion import consulta
from app.modules.operacion.esquemas import GrupoPendiente, PendienteOperacionOut, PlazoPendientes
from tests.fabricas_devoluciones import sembrar_por_devolver
from tests.fabricas_rutas import ActoresRutas
from tests.operacion.ayudas_tablero import (
    E,
    Tablero,
    actores,  # noqa: F401 (fixture de pytest)
    asignar,
    crear_tablero,
    dentro,
    envio,
    por_vencer,
    sesion_lucg,  # noqa: F401 (fixture de pytest)
    vencido,
)


@pytest.fixture
def tablero(sesion_lucg: Session, actores: ActoresRutas) -> Tablero:  # noqa: F811
    return crear_tablero(sesion_lucg, actores)


@pytest.fixture
def ahora() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _filas(t: Tablero, ahora: datetime, **filtros: Any) -> list[PendienteOperacionOut]:
    filtros.setdefault("cuenta_id", t.de_24)
    filtros.setdefault("plazo", "todos")
    pagina = consulta.pendientes(t.s, t.coordinador, limite=500, ahora=ahora, **filtros)
    assert pagina.total == len(pagina.filas)
    return pagina.filas


def _ids(t: Tablero, ahora: datetime, **filtros: Any) -> set[uuid.UUID]:
    return {f.envio_id for f in _filas(t, ahora, **filtros)}


@pytest.fixture
def sembrado(tablero: Tablero, ahora: datetime) -> dict[str, uuid.UUID]:
    """Uno de cada situación en `de_24`."""
    t = tablero
    c = t.de_24
    ids = {
        "vencido": envio(t, c, limite=vencido(ahora)).envio_id,
        "por_vencer": envio(t, c, limite=por_vencer(ahora)).envio_id,
        "dentro": envio(t, c, limite=dentro(ahora)).envio_id,
        "sin_plazo": envio(t, c).envio_id,
        "devolucion_vencida": envio(t, c, estado=E.EN_DEVOLUCION, limite=vencido(ahora)).envio_id,
        "devolucion_a_tiempo": envio(t, c, limite=dentro(ahora)).envio_id,
    }
    sembrar_por_devolver(t.s, ids["devolucion_a_tiempo"], t.operacion["coordinador"])
    asignado = envio(t, c, limite=por_vencer(ahora))
    asignar(t, asignado)
    ids["por_vencer_asignado"] = asignado.envio_id
    return ids


@pytest.mark.parametrize(
    ("plazo", "esperados"),
    [
        ("por_atender", ["vencido", "por_vencer"]),
        (
            "todos",
            [
                "vencido",
                "por_vencer",
                "por_vencer_asignado",
                "dentro",
                "sin_plazo",
                "devolucion_vencida",
                "devolucion_a_tiempo",
            ],
        ),
        ("vencidos", ["vencido"]),
        ("por_vencer", ["por_vencer", "por_vencer_asignado"]),
        ("dentro", ["dentro"]),
        ("sin_plazo", ["sin_plazo"]),
        ("vencidos_en_devolucion", ["devolucion_vencida"]),
    ],
)
def test_cada_plazo(
    tablero: Tablero,
    ahora: datetime,
    sembrado: dict[str, uuid.UUID],
    plazo: PlazoPendientes,
    esperados: list[str],
) -> None:
    assert _ids(tablero, ahora, plazo=plazo) == {sembrado[k] for k in esperados}


def test_los_plazos_cubiertos_son_todos() -> None:
    assert len(get_args(PlazoPendientes)) == 7


def test_plazo_cruzado_con_asignacion_grupo_y_cuenta(
    tablero: Tablero, ahora: datetime, sembrado: dict[str, uuid.UUID]
) -> None:
    t = tablero
    sin = _ids(t, ahora, plazo="por_vencer", asignacion="sin_asignar")
    assert sin == {sembrado["por_vencer"]}
    assert _ids(t, ahora, grupo="asignados") == {sembrado["por_vencer_asignado"]}
    assert _ids(t, ahora, plazo="vencidos", grupo="asignados") == set()
    assert _ids(t, ahora, grupo="en-devolucion") == {sembrado["devolucion_vencida"]}
    assert _ids(t, ahora, cuenta_id=t.de_6) == set()
    # Sin cuenta salen también los de la base compartida: se recorren todas las páginas.
    todos: set[uuid.UUID] = set()
    total, posicion = 1, 0
    while posicion < total:
        pagina = consulta.pendientes(
            t.s, t.coordinador, plazo="todos", posicion=posicion, limite=500, ahora=ahora
        )
        total, posicion = pagina.total, posicion + 500
        todos |= {f.envio_id for f in pagina.filas}
    assert set(sembrado.values()) <= todos


def test_los_grupos_son_los_no_terminales_del_panel() -> None:
    assert set(get_args(GrupoPendiente)) == {GRUPO_PANEL[e] for e in NO_TERMINALES}


def test_umbral_de_cada_cuenta(tablero: Tablero, ahora: datetime) -> None:
    """El mismo límite a 10 h: por vencer con 24 h (también sin contrato) y dentro del plazo con 6 h."""
    t = tablero
    limite = ahora + timedelta(hours=10)
    ids = {c: envio(t, c, limite=limite).envio_id for c in t.cuentas}
    assert _ids(t, ahora, plazo="por_vencer") == {ids[t.de_24]}
    assert _ids(t, ahora, plazo="por_vencer", cuenta_id=t.sin_contrato) == {ids[t.sin_contrato]}
    assert _ids(t, ahora, plazo="por_vencer", cuenta_id=t.de_6) == set()
    assert _ids(t, ahora, plazo="dentro", cuenta_id=t.de_6) == {ids[t.de_6]}


def test_bordes(tablero: Tablero, ahora: datetime) -> None:
    t = tablero
    justo = envio(t, t.de_24, limite=ahora).envio_id
    entra = envio(t, t.de_24, limite=ahora + timedelta(hours=24)).envio_id
    paso = envio(t, t.de_24, limite=ahora - timedelta(seconds=1)).envio_id
    assert _ids(t, ahora, plazo="vencidos") == {paso}
    assert _ids(t, ahora, plazo="por_vencer") == {justo, entra}


def test_el_nivel_coincide_con_la_situacion(
    tablero: Tablero, ahora: datetime, sembrado: dict[str, uuid.UUID]
) -> None:
    for plazo, nivel in (("vencidos", "error"), ("por_vencer", "alerta"), ("dentro", "ok")):
        assert {f.nivel for f in _filas(tablero, ahora, plazo=plazo)} == {nivel}
    assert {f.nivel for f in _filas(tablero, ahora, plazo="sin_plazo")} == {None}
    for f in _filas(tablero, ahora):
        assert f.nivel == nivel_de(f.fecha_limite, 24, ahora)


def test_datos_de_la_fila(tablero: Tablero, ahora: datetime) -> None:
    t = tablero
    e = envio(t, t.de_24, limite=vencido(ahora))
    asignar(t, e)
    t.s.execute(
        text(
            "insert into app.referencias_externas (envio_id, cuenta_id, tipo, valor)"
            " values (:e, :c, 'guia_aliado', :v)"
        ),
        {"e": e.envio_id, "c": t.de_24, "v": f"0-{e.envio_id.hex}"},
    )
    nombre = t.s.execute(
        text("select nombre from app.repartidores where usuario_id = :u"), {"u": t.operacion["repartidor"]}
    ).scalar_one()
    [fila] = _filas(t, ahora)
    assert fila.guia_lucg.startswith("LUCG")
    assert fila.referencia == f"0-{e.envio_id.hex}"
    assert (fila.cuenta_id, fila.repartidor, fila.sin_asignar) == (t.de_24, nombre, False)
    assert fila.municipio == "APARTADÓ"
    assert (fila.estado_nombre, fila.grupo_panel) == ("Asignado al repartidor", "asignados")
    assert fila.por_devolver is False


def test_orden_y_paginas(tablero: Tablero, ahora: datetime) -> None:
    t = tablero
    for limite in (None, dentro(ahora), vencido(ahora), dentro(ahora), None, vencido(ahora)):
        envio(t, t.de_24, limite=limite)
    completas = _filas(t, ahora)
    claves = [(f.fecha_limite is None, f.fecha_limite or ahora, f.envio_id) for f in completas]
    assert claves == sorted(claves)

    paginadas = []
    for posicion in range(0, 8, 2):
        pagina = consulta.pendientes(
            t.s,
            t.coordinador,
            cuenta_id=t.de_24,
            plazo="todos",
            posicion=posicion,
            limite=2,
            ahora=ahora,
        )
        assert (pagina.total, pagina.calculado_en) == (6, ahora)
        paginadas += [f.envio_id for f in pagina.filas]
    assert paginadas == [f.envio_id for f in completas]


def test_cuenta_inexistente(tablero: Tablero, ahora: datetime) -> None:
    assert _filas(tablero, ahora, cuenta_id=uuid.uuid4()) == []


def test_contador_es_el_total_por_atender(
    tablero: Tablero, ahora: datetime, sembrado: dict[str, uuid.UUID]
) -> None:
    t = tablero
    total = consulta.pendientes(t.s, t.coordinador, ahora=ahora).total
    assert total >= 2
    assert consulta.contador(t.s, t.coordinador, ahora=ahora).por_atender == total
