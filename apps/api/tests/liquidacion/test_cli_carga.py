"""CLI de carga de repartidores desde CSV privado (fase 1.4; D-07, D-06, D-09, D-10).

Aislamiento: el CLI usa el `SessionLocal` de su módulo reemplazado por una sesión sobre la conexión compartida
(`create_savepoint`): sus commits liberan un savepoint y todo se revierte al terminar la prueba.
Todos los nombres, documentos y DA son sintéticos.
"""

import csv
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from imile_comun import dentro_del_repo as dentro_del_repo_scripts
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.modules.liquidacion import cli_carga
from app.modules.liquidacion.cli_carga import COLUMNAS
from tests.liquidacion.conftest import (
    DatosLiquidacion,
    confirmar_da,
    crear_repartidor,
    foto_liquidacion,
    sufijo,
)

EntornoCli = Callable[[list[dict[str, str]]], list[str]]


@pytest.fixture
def cuenta(datos_liquidacion: DatosLiquidacion) -> uuid.UUID:
    return datos_liquidacion.cuenta


@pytest.fixture
def cli_en_savepoint(conexion_compartida: Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        cli_carga,
        "SessionLocal",
        lambda: Session(bind=conexion_compartida, join_transaction_mode="create_savepoint"),
    )


def crear_usuario(
    s: Session,
    *,
    roles: list[str],
    org: str = "lucg",
    cuenta: uuid.UUID | None = None,
    estado: str = "ACTIVO",
) -> uuid.UUID:
    usuario = uuid.uuid4()
    s.execute(
        text(
            "insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)"
            " values (:i, :o, :c, 'Usuario de prueba', :r, :e)"
        ),
        {"i": usuario, "o": org, "c": cuenta, "r": roles, "e": estado},
    )
    return usuario


@pytest.fixture
def coordinador(sesion_lucg: Session) -> uuid.UUID:
    return crear_usuario(sesion_lucg, roles=["coordinador"])


def escribir_csv(carpeta: Path, filas: list[dict[str, str]]) -> Path:
    ruta = carpeta / f"carga_{uuid.uuid4().hex[:6]}.csv"
    with ruta.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNAS)
        w.writeheader()
        w.writerows({c: fila.get(c, "") for c in COLUMNAS} for fila in filas)
    return ruta


def correr(ruta: Path, cuenta: uuid.UUID, actor: uuid.UUID) -> int:
    return cli_carga.main([str(ruta), "--cuenta", str(cuenta), "--actor", str(actor)])


def lineas(capsys: pytest.CaptureFixture[str]) -> tuple[list[str], str]:
    salida = capsys.readouterr()
    return salida.out.splitlines(), salida.err


def escenario(suf: str) -> list[dict[str, str]]:
    """3 repartidores (uno con 2 DA, uno con documento), un DA no liquidable, un DA sin entregas, 1 tarifa."""
    return [
        {"nombre": f"Ana carga {suf}", "da": "repartidor 01", "tarifa": "1000", "tarifa_desde": "2026-10-01"},
        {"nombre": f"Ana carga {suf}", "da": "repartidor 02"},
        {
            "nombre": f"Beto carga {suf}",
            "tipo_documento": "CC",
            "numero_documento": f"8{uuid.uuid4().int % 10**9}",
            "da": "repartidor 03",
        },
        {"nombre": f"Carlos carga {suf}", "da": f"da inexistente {suf}"},
        {"da": "repartidor 05", "no_liquidable_motivo": "No es repartidor de la operación"},
    ]


def test_carga_primera_corrida(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ruta = escribir_csv(tmp_path, escenario(sufijo()))
    assert correr(ruta, cuenta, coordinador) == 0
    salida, err = lineas(capsys)
    assert salida[:4] == [
        "liquidacion: repartidores creados=3 actualizados=0 sin_cambio=0 conflictos=0",
        "liquidacion: equivalencias confirmadas=4 no_liquidables=1 sin_cambio=0 conflictos=0 da_sin_entregas=1",  # noqa: E501
        "liquidacion: tarifas creadas=1 sin_cambio=0 conflictos=0",
        "liquidacion: filas_con_error=0",
    ]
    assert salida[4].startswith("cargos: generados=95 sin_tarifa=")  # DA 01 (15) + DA 02 (80) con tarifa
    assert len(salida) == 5 and err == ""


def test_carga_idempotente(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    sesion_lucg: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ruta = escribir_csv(tmp_path, escenario(sufijo()))
    assert correr(ruta, cuenta, coordinador) == 0
    capsys.readouterr()
    antes = foto_liquidacion(sesion_lucg, cuenta)

    assert correr(ruta, cuenta, coordinador) == 0
    salida, _ = lineas(capsys)
    assert salida[:4] == [
        "liquidacion: repartidores creados=0 actualizados=0 sin_cambio=3 conflictos=0",
        "liquidacion: equivalencias confirmadas=0 no_liquidables=0 sin_cambio=5 conflictos=0 da_sin_entregas=1",  # noqa: E501
        "liquidacion: tarifas creadas=0 sin_cambio=1 conflictos=0",
        "liquidacion: filas_con_error=0",
    ]
    assert salida[4].startswith("cargos: generados=0 ")
    assert foto_liquidacion(sesion_lucg, cuenta) == antes


def test_carga_conflicto_no_reasigna(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    sesion_lucg: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    suf = sufijo()
    otro = crear_repartidor(sesion_lucg, f"Otro conflicto {suf}")
    confirmar_da(sesion_lucg, cuenta, "repartidor 03", otro)
    ruta = escribir_csv(tmp_path, [{"nombre": f"Beto conflicto {suf}", "da": "repartidor 03"}])

    assert correr(ruta, cuenta, coordinador) == 2
    salida, _ = lineas(capsys)
    assert salida[1] == (
        "liquidacion: equivalencias confirmadas=0 no_liquidables=0 sin_cambio=0 conflictos=1 da_sin_entregas=0"  # noqa: E501
    )
    destino = sesion_lucg.execute(
        text(
            "select repartidor_id from app.equivalencias_repartidor"
            " where cuenta_id = :c and nombre_externo_normalizado = 'repartidor 03'"
        ),
        {"c": cuenta},
    ).scalar_one()
    assert destino == otro


def test_carga_conflicto_de_tarifa_solapada(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    suf = sufijo()
    base = {"nombre": f"Ana tarifa {suf}", "da": f"da tarifa {suf}", "tarifa_desde": "2026-10-01"}
    filas = [{**base, "tarifa": "1000"}, {**base, "tarifa": "1500"}]
    assert correr(escribir_csv(tmp_path, filas), cuenta, coordinador) == 2
    salida, _ = lineas(capsys)
    assert salida[2] == "liquidacion: tarifas creadas=1 sin_cambio=0 conflictos=1"


def test_carga_ambiguo(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    sesion_lucg: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    nombre = f"Gemelo ambiguo {sufijo()}"
    crear_repartidor(sesion_lucg, nombre)
    crear_repartidor(sesion_lucg, nombre)
    ruta = escribir_csv(tmp_path, [{"nombre": nombre, "da": "repartidor 03"}])

    assert correr(ruta, cuenta, coordinador) == 2
    salida, _ = lineas(capsys)
    assert salida[0] == "liquidacion: repartidores creados=0 actualizados=0 sin_cambio=0 conflictos=1"
    assert salida[1].startswith(
        "liquidacion: equivalencias confirmadas=0 no_liquidables=0 sin_cambio=0 conflictos=0"
    )


def test_carga_completa_documento_faltante(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    sesion_lucg: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    nombre = f"Dora documento {sufijo()}"
    crear_repartidor(sesion_lucg, nombre)
    fila = {"nombre": nombre, "tipo_documento": "CC", "numero_documento": f"7{uuid.uuid4().int % 10**9}"}
    assert correr(escribir_csv(tmp_path, [fila]), cuenta, coordinador) == 0
    salida, _ = lineas(capsys)
    assert salida[0] == "liquidacion: repartidores creados=0 actualizados=1 sin_cambio=0 conflictos=0"


def test_carga_error_fila(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    suf = sufijo()
    filas = [
        {"nombre": f"Mala carga {suf}", "tipo_documento": "ZZZ", "numero_documento": "123456"},
        {"nombre": f"Buena carga {suf}", "da": "repartidor 03"},
        {"nombre": f"Tarifa mala {suf}", "tarifa": "valor-malo", "tarifa_desde": "2026-10-01"},
        {"nombre": f"Sin fecha {suf}", "tarifa": "100"},
        {"nombre": f"Fecha mala {suf}", "tarifa": "100", "tarifa_desde": "ayer"},
        {"da": "repartidor 05"},
        {"tarifa": "100", "da": "repartidor 05", "no_liquidable_motivo": "x"},
        {"nombre": f"Ambos {suf}", "da": "repartidor 05", "no_liquidable_motivo": "x"},
    ]
    assert correr(escribir_csv(tmp_path, filas), cuenta, coordinador) == 2
    salida, err = lineas(capsys)
    assert salida[0].startswith("liquidacion: repartidores creados=1 ")
    assert salida[3] == "liquidacion: filas_con_error=7"
    for valor in ("ZZZ", "123456", "valor-malo", "ayer"):
        assert valor not in err


def test_carga_dentro_del_repo(
    cli_en_savepoint: None, cuenta: uuid.UUID, coordinador: uuid.UUID, capsys: pytest.CaptureFixture[str]
) -> None:
    ruta = Path(__file__).parent / "fixtures_privadas" / "repartidores.csv"
    assert correr(ruta, cuenta, coordinador) == 1
    salida, err = lineas(capsys)
    assert salida == []
    assert err.startswith("liquidacion: ") and "fixtures_privadas" not in err


def test_carga_csv_ilegible_o_sin_cabecera(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert correr(tmp_path / "no_existe.csv", cuenta, coordinador) == 1
    sin_cabecera = tmp_path / "otra.csv"
    sin_cabecera.write_text("a,b\n1,2\n", encoding="utf-8")
    assert correr(sin_cabecera, cuenta, coordinador) == 1
    binario = tmp_path / "binario.csv"
    binario.write_bytes(b"\xff\xfe\x00\x80nombre")
    assert correr(binario, cuenta, coordinador) == 1
    _, err = lineas(capsys)
    assert err.count("liquidacion: ") == 3


def test_carga_argumentos_invalidos(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_carga.main(["x.csv", "--cuenta", "no-es-uuid", "--actor", str(uuid.uuid4())]) == 1
    capsys.readouterr()


def test_carga_actor_sin_permiso(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    sesion_lucg: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ruta = escribir_csv(tmp_path, [{"nombre": f"Nadie {sufijo()}"}])
    actores = [
        uuid.uuid4(),
        crear_usuario(sesion_lucg, roles=["repartidor"]),
        crear_usuario(sesion_lucg, roles=["administrador"], org="cuenta", cuenta=cuenta),
        crear_usuario(sesion_lucg, roles=["coordinador"], estado="INACTIVO"),
    ]
    for actor in actores:
        assert correr(ruta, cuenta, actor) == 1
        salida, err = lineas(capsys)
        assert salida == [] and err == "liquidacion: ACTOR_SIN_PERMISO\n"


def test_carga_superadministrador_es_actor_valido(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    sesion_lucg: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    actor = crear_usuario(sesion_lucg, roles=["superadministrador"])
    assert correr(escribir_csv(tmp_path, [{"nombre": f"Super {sufijo()}"}]), cuenta, actor) == 0
    capsys.readouterr()


def test_carga_error_inesperado_solo_el_tipo(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def falla(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("dato-secreto")

    monkeypatch.setattr(cli_carga, "generar_cargos_cuenta", falla)
    assert correr(escribir_csv(tmp_path, [{"nombre": f"Falla {sufijo()}"}]), cuenta, coordinador) == 1
    salida, err = lineas(capsys)
    assert salida == [] and err == "liquidacion: carga interrumpida (RuntimeError)\n"


def test_carga_sin_datos_en_la_salida(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    filas = escenario(sufijo())
    assert correr(escribir_csv(tmp_path, filas), cuenta, coordinador) == 0
    salida, err = lineas(capsys)
    todo = "\n".join(salida) + err
    for fila in filas:
        for columna in ("nombre", "numero_documento", "no_liquidable_motivo"):
            if fila.get(columna):
                assert fila[columna] not in todo
    assert "inexistente" not in todo and "repartidor 0" not in todo


def test_carga_auditoria_con_el_actor(
    cli_en_savepoint: None,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    sesion_lucg: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert correr(escribir_csv(tmp_path, escenario(sufijo())), cuenta, coordinador) == 0
    capsys.readouterr()
    cuentas = {
        accion: n
        for accion, n in sesion_lucg.execute(
            text("select accion, count(*) from app.auditoria where actor_id = :a group by accion"),
            {"a": coordinador},
        )
    }
    assert cuentas["REPARTIDOR_CREADO"] == 3
    assert cuentas["EQUIVALENCIA_CONFIRMADA"] == 4
    assert cuentas["EQUIVALENCIA_NO_LIQUIDABLE"] == 1
    assert cuentas["TARIFA_CREADA"] == 1
    por_actor = sesion_lucg.execute(
        text(
            "select count(*) from app.equivalencias_repartidor where cuenta_id = :c and confirmado_por = :a"
        ),
        {"c": cuenta, "a": coordinador},
    ).scalar_one()
    assert por_actor == 5


def test_paridad_dentro_del_repo(tmp_path: Path) -> None:
    repo = Path(cli_carga.__file__).resolve()
    for ruta in (repo, repo.parent / "no_existe.csv", tmp_path / "x.csv", Path("/var/otro.csv")):
        assert cli_carga.dentro_del_repo(ruta) == dentro_del_repo_scripts(ruta)
    assert cli_carga.dentro_del_repo(repo) and not cli_carga.dentro_del_repo(tmp_path / "x.csv")


def test_dentro_del_repo_falla_cerrado_sin_git(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def sin_git(*_a: Any, **_k: Any) -> None:
        raise FileNotFoundError

    monkeypatch.setattr(cli_carga.subprocess, "run", sin_git)
    assert cli_carga.dentro_del_repo(tmp_path / "x.csv") is True
