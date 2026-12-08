"""CLI de recalculo de calidad (D-11, disparador a mano): mismo servicio, en el acto y solo conteos.

Las importaciones confirman datos de verdad (app.eventos no admite DELETE): cada prueba usa su propia cuenta.
"""

import uuid
from datetime import date
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.modules.conectores.imile import cli_calidad, lectura
from tests.conectores.imile.conftest import DATO_PERSONAL, error_de_base, fixture_bytes, importar_fixture
from tests.fabricas import versionar_reglas

DIA = date(2026, 11, 4)


@pytest.fixture
def con_entregas(cuenta_confirmada: uuid.UUID, storage_falso: dict[str, bytes]) -> uuid.UUID:
    with SessionLocal() as s:
        importar_fixture(s, cuenta_confirmada, "entregas_dia.xlsx")
    return cuenta_confirmada


def _calculos(engine: Engine, cuenta: uuid.UUID) -> dict[date, tuple[int, int]]:
    with engine.connect() as con:
        sql = "select dia, entregas, hallazgos from app.calculos_calidad where cuenta_id = :c"
        filas = con.execute(text(sql), {"c": cuenta})
        return {d: (e, h) for d, e, h in filas}


def _hallazgos(engine: Engine, cuenta: uuid.UUID) -> int:
    with engine.connect() as con:
        sql = "select count(*) from app.hallazgos_calidad where cuenta_id = :c"
        return int(con.execute(text(sql), {"c": cuenta}).scalar_one())


def _textos_de_celdas() -> set[str]:
    _, filas = lectura.leer(fixture_bytes("entregas_dia.xlsx"))
    valores: list[Any] = [x for f in filas for x in f.valores.values()]
    return {str(x) for x in valores if isinstance(x, str | int | float) and len(str(x)) >= 5}


def test_cli_recalcula_e_imprime_solo_conteos(
    con_entregas: uuid.UUID, engine_admin: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    codigo = cli_calidad.main(["--cuenta", str(con_entregas)])

    salida = capsys.readouterr()
    assert codigo == 0
    calculos = _calculos(engine_admin, con_entregas)
    assert set(calculos) == {DIA}
    entregas, hallazgos = calculos[DIA]
    assert hallazgos > 0
    assert _hallazgos(engine_admin, con_entregas) == hallazgos
    assert salida.out.splitlines() == [
        f"calidad 2026-11-04: entregas={entregas} hallazgos={hallazgos}",
        f"calidad: dias=1 hallazgos={hallazgos}",
    ]
    for texto in _textos_de_celdas():
        assert texto not in salida.out + salida.err


def test_cli_rango_recalcula_solo_esos_dias(
    con_entregas: uuid.UUID, engine_admin: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    cuenta = ["--cuenta", str(con_entregas)]
    assert cli_calidad.main([*cuenta, "--desde", "2026-11-05", "--hasta", "2026-11-30"]) == 0
    assert capsys.readouterr().out.splitlines() == ["calidad: dias=0 hallazgos=0"]
    assert _calculos(engine_admin, con_entregas) == {}

    assert cli_calidad.main([*cuenta, "--desde", "2026-11-04", "--hasta", "2026-11-04"]) == 0
    assert set(_calculos(engine_admin, con_entregas)) == {DIA}


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--cuenta", "no-es-uuid"],
        ["--cuenta", str(uuid.uuid4()), "--desde", "04/11/2026"],
        ["--cuenta", str(uuid.uuid4()), "--desde", "2026-11-05", "--hasta", "2026-11-04"],
    ],
)
def test_cli_argumentos_invalidos_salen_con_1(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_calidad.main(argv) == 1
    assert capsys.readouterr().out == ""


def test_cli_reglas_invalidas_sale_con_1_y_solo_el_codigo(
    con_entregas: uuid.UUID, engine_admin: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    reglas = {"controles_calidad": {"MISMO_PUNTO": {"radio_m": -5}}}
    with Session(engine_admin) as s:
        versionar_reglas(s, con_entregas, reglas)
        s.commit()

    codigo = cli_calidad.main(["--cuenta", str(con_entregas)])

    salida = capsys.readouterr()
    assert codigo == 1
    assert salida.err.strip() == "imile: REGLAS_CONTRATO_INVALIDAS"
    assert "-5" not in salida.out + salida.err
    assert _calculos(engine_admin, con_entregas) == {}


def test_cli_error_de_base_sale_con_1_y_solo_el_tipo(
    con_entregas: uuid.UUID, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli_calidad, "recalcular_dia", error_de_base)

    codigo = cli_calidad.main(["--cuenta", str(con_entregas)])

    salida = capsys.readouterr()
    assert codigo == 1
    assert salida.err.strip() == "imile: calidad sin recalcular (OperationalError)"
    assert DATO_PERSONAL not in salida.out + salida.err
