"""Paridad del reconteo independiente con el servicio (fase 1.5, plan 05; D-11, compuerta H1).

Las fixtures anonimizadas de `tests/fixtures/imile/` se importan en una cuenta de la base local (transacción
del módulo, se revierte) con equivalencias sintéticas confirmadas. El reconteo corre como subproceso aislado
(`python -I`, sin `app` ni base) sobre los mismos Excel y un CSV de equivalencias equivalente en `tmp_path`
(fuera del repo), y `comparar` contra el JSON del GET del reporte de cierre y del resumen de liquidación debe
dar `diferencias=0`, en los dos periodos de las fixtures (octubre: entregas; noviembre: llegadas, pendientes,
vencidos y tarde).

Dos escenarios del contrato del plan 02 (D-13): sin ninguna tarifa (todo lo de un repartidor confirmado sale
SIN_TARIFA, como en dev en la compuerta) y con tarifas sintéticas para parte de los repartidores (liquidadas
más sin tarifa más por generar).
"""

import csv
import json
import subprocess
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from app.modules.liquidacion import router as router_liquidacion
from app.modules.liquidacion.cargos_servicio import generar_cargos_cuenta
from tests.conectores.imile.conftest import ARCHIVOS_FIXTURES, FIXTURES, importar_todas
from tests.fabricas import CONTEXTO_COORDINADOR, crear_cuenta_imile, fijar_contexto, sesion_en
from tests.liquidacion.conftest import T1, confirmar_da, crear_repartidor, crear_tarifa, sufijo

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
PERIODOS = ("2026-10", "2026-11")
AHORA = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
# Corre el script sin el directorio del script en sys.path (-I) salvo el de las herramientas, explícito.
LANZADOR = (
    "import sys; sys.path.insert(0, sys.argv.pop(1)); import imile_reconteo;"
    " raise SystemExit(imile_reconteo.main(sys.argv[1:]))"
)
# DA de las fixtures → repartidor sintético (dos por repartidor), no liquidables y el resto pendientes.
LIQUIDABLES = {n: (n - 1) // 2 for n in range(1, 11)}
NO_LIQUIDABLES = (11, 12)
MOTIVO = "No es repartidor de la operación"


def da(n: int) -> str:
    return f"Repartidor {n:02d}"


@dataclass(frozen=True)
class Datos:
    cuenta: uuid.UUID
    repartidores: list[tuple[uuid.UUID, str]]


@pytest.fixture(scope="module")
def datos(conexion_compartida: Connection, storage_compartido: dict[str, bytes]) -> Datos:
    with sesion_en(conexion_compartida) as s:
        cuenta = crear_cuenta_imile(s)
        importar_todas(s, cuenta, *ARCHIVOS_FIXTURES)
        suf = sufijo()
        nombres = [f"Paridad {letra} {suf}" for letra in "ABCDE"]
        repartidores = [(crear_repartidor(s, n), n) for n in nombres]
        for n, i in LIQUIDABLES.items():
            confirmar_da(s, cuenta, da(n), repartidores[i][0])
        for n in NO_LIQUIDABLES:
            confirmar_da(s, cuenta, da(n), None, MOTIVO)
        s.commit()  # libera solo el savepoint: queda en la transacción del módulo, que se revierte
    return Datos(cuenta, repartidores)


@pytest.fixture
def sesion_lucg(sesion_compartida: Session) -> Session:
    return sesion_compartida


@pytest.fixture
def api(
    api_lectura: TestClient, emitir_token: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> tuple[TestClient, dict[str, str]]:
    monkeypatch.setattr(router_liquidacion, "hora_actual", lambda: AHORA)
    token = emitir_token(app_metadata={"org_tipo": "lucg", "roles": ["coordinador"]})
    return api_lectura, {"Authorization": f"Bearer {token}"}


def _equivalencias(ruta: Path, d: Datos) -> Path:
    """El mismo mapa confirmado en la base, como el CSV de la carga (nombre, da, no_liquidable_motivo)."""
    with ruta.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["nombre", "tipo_documento", "numero_documento", "da", "no_liquidable_motivo"])
        for n, i in LIQUIDABLES.items():
            w.writerow([d.repartidores[i][1], "", "", da(n), ""])
        for n in NO_LIQUIDABLES:
            w.writerow(["", "", "", da(n), "NO_REPARTIDOR"])
    return ruta


def _correr(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 (intérprete del entorno y argumentos propios)
        [sys.executable, "-I", "-c", LANZADOR, str(SCRIPTS), *argv],
        capture_output=True,
        text=True,
        cwd=cwd,
        check=False,
        timeout=120,
    )


def _escribir(ruta: Path, datos: Any) -> str:
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    return str(ruta)


def _resumen(api: TestClient, h: dict[str, str], periodo: str, cuenta: uuid.UUID) -> dict[str, Any]:
    r = api.get(
        f"/api/v1/liquidacion/periodos/{periodo}/resumen", params={"cuenta_id": str(cuenta)}, headers=h
    )
    assert r.status_code == 200, r.text
    datos: dict[str, Any] = r.json()
    return datos


def _paridad(
    api: TestClient, h: dict[str, str], d: Datos, tmp_path: Path, periodo: str
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any], dict[str, Any]]:
    """`contar` sobre los Excel y `comparar` contra el GET del reporte y del resumen de liquidación."""
    priv = tmp_path / periodo
    priv.mkdir()
    contado = _correr(
        [
            "contar",
            "--llegada",
            str(FIXTURES / "llegada.xlsx"),
            "--entregas",
            *(str(FIXTURES / n) for n in ARCHIVOS_FIXTURES if n.startswith("entregas")),
            "--equivalencias",
            str(_equivalencias(priv / "equivalencias.csv", d)),
            "--periodo",
            periodo,
            "--salida",
            str(priv / "reconteo.json"),
        ],
        tmp_path,
    )
    assert contado.returncode == 0, contado.stderr
    r = api.get(f"/api/v1/cierres/imile/{periodo}", params={"cuenta_id": str(d.cuenta)}, headers=h)
    assert r.status_code == 200, r.text
    reporte = r.json()
    resumen = _resumen(api, h, periodo, d.cuenta)
    comparado = _correr(
        [
            "comparar",
            "--reconteo",
            str(priv / "reconteo.json"),
            "--reporte-api",
            _escribir(priv / "reporte.json", reporte),
            "--liquidacion-api",
            _escribir(priv / "liquidacion.json", resumen),
        ],
        tmp_path,
    )
    return comparado, reporte, resumen


def _suma(resumen: dict[str, Any], campo: str) -> int:
    return sum(int(r[campo]) for r in resumen["por_repartidor"])


@pytest.mark.parametrize("periodo", PERIODOS)
def test_paridad_sin_tarifas(
    api: tuple[TestClient, dict[str, str]], datos: Datos, tmp_path: Path, periodo: str
) -> None:
    cliente, h = api
    comparado, reporte, resumen = _paridad(cliente, h, datos, tmp_path, periodo)
    assert comparado.stdout.splitlines()[0] == "diferencias=0", comparado.stdout + comparado.stderr
    assert comparado.returncode == 0
    # El escenario es el de dev en la compuerta: todo lo de un repartidor sale sin tarifa.
    assert _suma(resumen, "entregas_liquidadas") == _suma(resumen, "entregas_por_generar") == 0
    assert _suma(resumen, "entregas_sin_tarifa") > 0
    assert reporte["reporte"]["entregas"]["total"] > 0
    if periodo == "2026-11":  # el mes con llegadas: la comparación cubre pendientes, vencidos y tarde
        assert reporte["reporte"]["pendientes_al_corte"] > 0 and reporte["reporte"]["vencidos"]


@pytest.mark.parametrize("periodo", PERIODOS)
def test_paridad_con_tarifas(
    api: tuple[TestClient, dict[str, str]], datos: Datos, sesion_lucg: Session, tmp_path: Path, periodo: str
) -> None:
    cliente, h = api
    s = sesion_lucg
    # Tarifa sintética (no es cifra real) para la mitad de los repartidores; el resto sigue sin tarifa.
    for rep, _ in datos.repartidores[::2]:
        crear_tarifa(s, rep, T1, date(2026, 10, 1))
    # Espera acotada a que no quede nada por generar; el generador corre en línea como en las pruebas de 1.4.
    for _ in range(3):
        if _suma(_resumen(cliente, h, periodo, datos.cuenta), "entregas_por_generar") == 0:
            break
        generar_cargos_cuenta(s, datos.cuenta)
        fijar_contexto(s, CONTEXTO_COORDINADOR["t"], None, CONTEXTO_COORDINADOR["r"])  # type: ignore[arg-type]
    comparado, _, resumen = _paridad(cliente, h, datos, tmp_path, periodo)
    assert comparado.stdout.splitlines()[0] == "diferencias=0", comparado.stdout + comparado.stderr
    assert comparado.returncode == 0
    assert _suma(resumen, "entregas_por_generar") == 0
    assert _suma(resumen, "entregas_liquidadas") > 0
    if periodo == "2026-10":  # en noviembre solo entregan los DA 01 y 02 (un repartidor)
        assert _suma(resumen, "entregas_sin_tarifa") > 0
