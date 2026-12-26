"""Rutas del tablero «Operación» y de los indicadores (fase 4.3; D-09 y D-13; T-4.3-39 y T-4.3-40): quién
puede pedirlas, qué entradas rechazan y que por HTTP las cifras sean las de las listas y las del Excel."""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app.core.permisos import PERMISOS
from app.modules.envios.exportacion import MIME_XLSX
from app.modules.operacion import router as router_operacion
from app.modules.operacion.lectura import MAX_DIAS_INDICADORES
from tests.fabricas_rutas import ActoresRutas
from tests.operacion.ayudas_tablero import (
    Tablero,
    actores,  # noqa: F401 (fixture de pytest)
    crear_tablero,
    envio,
    sesion_lucg,  # noqa: F401 (fixture de pytest)
    vencido,
)
from tests.operacion.conftest import DIA, en, imile_entrega, llegada, mas, sembrar

URL = "/api/v1/operacion"
_NADIE = str(uuid.UUID(int=0))
_RANGO = f"desde={DIA}&hasta={mas(3)}"

#: Las cinco rutas, con una consulta válida, y su permiso.
RUTAS: list[tuple[str, str]] = [
    ("/resumen", "operacion.ver"),
    ("/pendientes", "operacion.ver"),
    ("/contador", "operacion.ver"),
    (f"/indicadores?{_RANGO}", "indicadores.ver"),
    (f"/indicadores/excel?{_RANGO}", "indicadores.ver"),
]

Pedir = Callable[..., httpx.Response]


@pytest.fixture
def pedir(api_lectura: TestClient, cabeceras_lectura: Callable[..., dict[str, str]]) -> Iterator[Pedir]:
    """`(ruta, rol=)` bajo `/operacion`, con el reloj de las rutas después de los días sembrados."""
    from app.main import app

    cabeceras: dict[str, dict[str, str]] = {}
    app.dependency_overrides[router_operacion.hora_actual] = lambda: en(mas(10))

    def _pedir(ruta: str, *, rol: str = "coordinador") -> httpx.Response:
        if rol not in cabeceras:
            externo = rol == "administrador"
            cabeceras[rol] = cabeceras_lectura(roles=[rol], org_tipo="cuenta" if externo else "lucg")
        return api_lectura.get(URL + ruta, headers=cabeceras[rol])

    try:
        yield _pedir
    finally:
        app.dependency_overrides.pop(router_operacion.hora_actual, None)


@pytest.fixture
def tablero(sesion_lucg: Session, actores: ActoresRutas) -> Tablero:  # noqa: F811
    return crear_tablero(sesion_lucg, actores)


def _ok(r: httpx.Response) -> Any:
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize(("ruta", "permiso"), RUTAS)
def test_solo_coordinacion_ve_el_tablero_y_los_indicadores(pedir: Pedir, ruta: str, permiso: str) -> None:
    assert PERMISOS[permiso] == {"superadministrador", "coordinador"}
    assert pedir(ruta).status_code == 200
    for rol in ("bodega", "repartidor", "administrador"):
        assert pedir(ruta, rol=rol).status_code == 403, rol


@pytest.mark.parametrize(
    "consulta",
    [
        "plazo=abc",
        "plazo=%00",
        "grupo=entregados",
        "grupo=abc",
        "asignacion=todas",
        "cuenta_id=abc",
        "posicion=-1",
        f"posicion={2**63}",
        "limite=0",
        "limite=501",
    ],
)
def test_filtro_no_admitido_de_los_pendientes_422(pedir: Pedir, consulta: str) -> None:
    assert pedir(f"/pendientes?{consulta}").status_code == 422


def test_la_posicion_maxima_de_los_pendientes(pedir: Pedir) -> None:
    pagina = _ok(pedir(f"/pendientes?posicion={2**63 - 1}&limite=500&plazo=todos"))

    assert pagina["filas"] == []


@pytest.mark.parametrize("ruta", ["/indicadores", "/indicadores/excel"])
@pytest.mark.parametrize(
    ("consulta", "codigo"),
    [
        (f"desde={mas(1)}&hasta={DIA}", "RANGO_INVALIDO"),
        (f"desde=0001-01-01&hasta={DIA}", "RANGO_INVALIDO"),
        (f"desde={DIA}&hasta={mas(MAX_DIAS_INDICADORES)}", "FECHA_FUTURA"),
        (f"desde={DIA}&hasta=9999-12-31", "FECHA_FUTURA"),
        (f"desde={mas(-MAX_DIAS_INDICADORES)}&hasta={DIA}", "RANGO_MUY_LARGO"),
        ("desde=abc&hasta=2026-13-45", None),
        (f"desde={DIA}", None),
        (f"{_RANGO}&cuenta_id=%00", None),
    ],
)
def test_rango_que_no_se_consulta_422(pedir: Pedir, ruta: str, consulta: str, codigo: str | None) -> None:
    r = pedir(f"{ruta}?{consulta}")

    assert r.status_code == 422, r.text
    if codigo is not None:
        assert r.json()["title"] == codigo


@pytest.mark.parametrize("de_una_cuenta", [False, True], ids=["todas", "una"])
def test_la_cifra_de_vencidos_es_el_total_de_la_lista(
    pedir: Pedir, tablero: Tablero, de_una_cuenta: bool
) -> None:
    ahora = datetime.now(UTC)
    for cuenta_id in (tablero.de_24, tablero.de_24, tablero.de_6):
        envio(tablero, cuenta_id, limite=vencido(ahora))
    from app.main import app

    app.dependency_overrides[router_operacion.hora_actual] = lambda: ahora
    filtro = f"cuenta_id={tablero.de_24}" if de_una_cuenta else ""

    cifras = _ok(pedir(f"/resumen?{filtro}"))
    lista = _ok(pedir(f"/pendientes?plazo=vencidos&{filtro}"))

    assert cifras["atencion"]["vencidos"] == lista["total"]
    assert lista["total"] == 2 if de_una_cuenta else lista["total"] >= 3
    assert _ok(pedir("/contador"))["por_atender"] >= 3


def test_una_cuenta_que_no_existe_da_todo_en_cero(pedir: Pedir) -> None:
    filtro = f"cuenta_id={_NADIE}"

    cifras = _ok(pedir(f"/resumen?{filtro}"))
    lista = _ok(pedir(f"/pendientes?plazo=todos&{filtro}"))
    informe = _ok(pedir(f"/indicadores?{_RANGO}&{filtro}"))

    for bloque in ("atencion", "estado", "aparte"):
        assert set(cifras[bloque].values()) == {0}, bloque
    assert (cifras["hay_envios"], cifras["cuenta_nombre"]) == (False, None)
    assert (lista["total"], lista["filas"]) == (0, [])
    assert [informe[t] for t in ("por_repartidor", "por_municipio", "por_cuenta")] == [[], [], []]
    assert pedir(f"/indicadores/excel?{_RANGO}&{filtro}").status_code == 200


def test_el_excel_trae_el_rango_la_cuenta_y_las_cifras_de_la_consulta(pedir: Pedir, tablero: Tablero) -> None:
    for _ in range(2):
        sembrar(tablero.s, tablero.de_24, [*llegada(), *imile_entrega(mas(1))])
    consulta = f"{_RANGO}&cuenta_id={tablero.de_24}"

    informe = _ok(pedir(f"/indicadores?{consulta}"))
    r = pedir(f"/indicadores/excel?{consulta}")

    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == MIME_XLSX
    assert r.headers["content-disposition"] == f'attachment; filename="indicadores-{DIA}-a-{mas(3)}.xlsx"'
    assert r.headers["cache-control"] == "no-store"
    libro = load_workbook(BytesIO(r.content), read_only=True)
    [fila] = informe["por_cuenta"]
    encabezado, datos = list(libro["Por cuenta"].iter_rows(values_only=True))
    celdas = dict(zip(encabezado, datos, strict=True))
    assert (celdas["Cuenta"], celdas["Entregados"]) == (fila["nombre"], fila["entregados"])
    assert (fila["entregados"], celdas["Pendientes al cierre"]) == (2, fila["pendientes_cierre"])
    como = {f[0]: f[1] for f in libro["Cómo se calcula"].iter_rows(values_only=True) if len(f) > 1}
    assert como["Cuenta"] == informe["cuenta_nombre"]
    assert (como["Desde"].date(), como["Hasta"].date()) == (DIA, mas(3))
