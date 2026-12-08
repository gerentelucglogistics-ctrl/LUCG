"""CLI de generación y cierre de periodo (fase 1.4; D-03, D-16).

Mismo aislamiento que `test_cli_carga`: el `SessionLocal` del módulo del CLI es una sesión en savepoint sobre
la conexión compartida; el cierre de 2026-10 y los cargos se revierten al terminar cada prueba.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.modules.liquidacion import cli_liquidacion
from tests.fabricas import crear_usuario
from tests.liquidacion.conftest import (
    T1,
    DatosLiquidacion,
    confirmar_da,
    crear_repartidor,
    crear_tarifa,
    sufijo,
)
from tests.liquidacion.test_cli_carga import lineas


@pytest.fixture
def cuenta(datos_liquidacion: DatosLiquidacion) -> uuid.UUID:
    return datos_liquidacion.cuenta


@pytest.fixture
def cli_en_savepoint(conexion_compartida: Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        cli_liquidacion,
        "SessionLocal",
        lambda: Session(bind=conexion_compartida, join_transaction_mode="create_savepoint"),
    )


@pytest.fixture
def coordinador(sesion_lucg: Session) -> uuid.UUID:
    return crear_usuario(sesion_lucg, roles=["coordinador"])


def fijar_ahora(monkeypatch: pytest.MonkeyPatch, *args: int) -> None:
    monkeypatch.setattr(cli_liquidacion, "_ahora", lambda: datetime(*args, tzinfo=UTC))


def generar(cuenta: uuid.UUID) -> int:
    return cli_liquidacion.main(["generar", "--cuenta", str(cuenta)])


def cerrar(periodo: str, actor: uuid.UUID) -> int:
    return cli_liquidacion.main(["cerrar", "--periodo", periodo, "--actor", str(actor)])


def test_generar_sin_repartidores_y_repetido(
    cli_en_savepoint: None, cuenta: uuid.UUID, capsys: pytest.CaptureFixture[str]
) -> None:
    esperado = "cargos: generados=0 sin_tarifa=0 no_liquidables=0 pendientes=516 inconsistentes=0"
    for _ in range(2):
        assert generar(cuenta) == 0
        salida, err = lineas(capsys)
        assert salida == [esperado] and err == ""


def test_generar_con_tarifa_genera_en_el_acto(
    cli_en_savepoint: None, cuenta: uuid.UUID, sesion_lucg: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    a = crear_repartidor(sesion_lucg, f"Ana generar {sufijo()}")
    crear_tarifa(sesion_lucg, a, T1, date(2026, 10, 1))
    confirmar_da(sesion_lucg, cuenta, "repartidor 01", a)
    assert generar(cuenta) == 0
    salida, _ = lineas(capsys)
    assert salida[0].startswith("cargos: generados=15 sin_tarifa=0 no_liquidables=0 ")


def test_cerrar_periodo_y_repetir(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    sesion_lucg: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    a = crear_repartidor(sesion_lucg, f"Ana cierre {sufijo()}")
    crear_tarifa(sesion_lucg, a, T1, date(2026, 10, 1))
    confirmar_da(sesion_lucg, cuenta, "repartidor 02", a)
    assert generar(cuenta) == 0
    capsys.readouterr()
    fijar_ahora(monkeypatch, 2026, 11, 15, 12)
    cierre_sin_bloqueos(sesion_lucg)  # el cierre es global: ningún DA pendiente en ninguna cuenta

    assert cerrar("2026-10", coordinador) == 0
    primera, err = lineas(capsys)
    assert err == "" and len(primera) == 1
    assert primera[0].startswith("liquidacion: periodo=2026-10 estado=CERRADO huella=")
    huella, reportes = primera[0].rsplit("huella=", 1)[1].split(" reportes=")
    assert len(huella) == 64 and int(reportes) >= 1

    assert cerrar("2026-10", coordinador) == 0
    assert lineas(capsys)[0] == primera


def test_cerrar_exige_actor(cli_en_savepoint: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_liquidacion.main(["cerrar", "--periodo", "2026-10"]) == 1
    capsys.readouterr()


def test_cerrar_actor_sin_permiso(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    sesion_lucg: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fijar_ahora(monkeypatch, 2026, 11, 15, 12)
    for actor in (uuid.uuid4(), crear_usuario(sesion_lucg, roles=["repartidor"])):
        assert cerrar("2026-10", actor) == 1
        salida, err = lineas(capsys)
        assert salida == [] and err == "liquidacion: ACTOR_SIN_PERMISO\n"


def test_cerrar_periodo_invalido(
    cli_en_savepoint: None, coordinador: uuid.UUID, capsys: pytest.CaptureFixture[str]
) -> None:
    for periodo in ("2026-13", "26-10", "octubre", "2026-1"):
        assert cerrar(periodo, coordinador) == 1
    capsys.readouterr()


def test_cerrar_periodo_no_terminado(
    cli_en_savepoint: None,
    coordinador: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fijar_ahora(monkeypatch, 2026, 10, 20, 12)
    assert cerrar("2026-10", coordinador) == 1
    salida, err = lineas(capsys)
    assert salida == [] and err == "liquidacion: PERIODO_NO_TERMINADO\n"


@pytest.mark.parametrize("orden", ["generar", "cerrar"])
def test_error_de_base_solo_el_tipo(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    orden: str,
) -> None:
    def falla(*_a: Any, **_k: Any) -> None:
        raise OperationalError("select dato-secreto", {"p": "dato-secreto"}, Exception("dato-secreto"))

    monkeypatch.setattr(cli_liquidacion, "generar_cargos_cuenta", falla)
    monkeypatch.setattr(cli_liquidacion, "cerrar_mes", falla)
    fijar_ahora(monkeypatch, 2026, 11, 15, 12)
    codigo = generar(cuenta) if orden == "generar" else cerrar("2026-10", coordinador)
    salida, err = lineas(capsys)
    assert codigo == 1 and salida == []
    assert err == "liquidacion: operación interrumpida (OperationalError)\n"


def _reporte_congelado(s: Session, cuenta: uuid.UUID, periodo: str) -> Any:
    return (
        s.execute(
            text(
                "select r.reporte, r.huella, p.totales -> 'reportes_imile' ->> cast(:c as text) as encadenada"
                " from app.reportes_cierre_imile r join app.periodos_liquidacion p on p.periodo = r.periodo"
                " where r.cuenta_id = :c and r.periodo = :p"
            ),
            {"c": cuenta, "p": periodo},
        )
        .mappings()
        .one()
    )


def test_cerrar_congela_el_reporte_imile_del_mes(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    sesion_lucg: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    """El CLI pasa por cierre_mes: el periodo y el reporte IMILE de la cuenta quedan congelados juntos."""
    superadmin = crear_usuario(sesion_lucg, roles=["superadministrador"])
    fijar_ahora(monkeypatch, 2026, 12, 1, 12)
    cierre_sin_bloqueos(sesion_lucg)
    assert cerrar("2026-10", superadmin) == 0
    assert cerrar("2026-11", superadmin) == 0
    salida, err = lineas(capsys)
    assert err == "" and all(" reportes=" in linea for linea in salida)
    for periodo in ("2026-10", "2026-11"):
        fila = _reporte_congelado(sesion_lucg, cuenta, periodo)
        assert fila["encadenada"] == fila["huella"]
        esperadas = sesion_lucg.execute(
            text(
                "select count(*) from (select distinct on (envio_id) hora_dispositivo from app.eventos"
                " where cuenta_id = :c and tipo = 'IMILE_ENTREGA' and (payload -> '_servidor') is null"
                " order by envio_id, hora_dispositivo desc, id desc) x"
                " where to_char(x.hora_dispositivo at time zone 'America/Bogota', 'YYYY-MM') = :p"
            ),
            {"c": cuenta, "p": periodo},
        ).scalar_one()
        assert fila["reporte"]["entregas"]["total"] == esperadas
