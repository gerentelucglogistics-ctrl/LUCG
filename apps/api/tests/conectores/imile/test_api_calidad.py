"""API de hallazgos de calidad: GET /api/v1/calidad/hallazgos (R25; D-14, D-15, D-16 de 1.3).

Los endpoints usan `sesion_lucg` (rollback al final) con el contexto RLS del token (`api_lectura`).
Las fixtures se importan y se recalculan todos los días con entregas, como en `test_calidad_servicio.py`.
"""

import json
import uuid
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.conectores.imile import router_calidad
from app.modules.conectores.imile.calidad import ControlCalidad
from app.modules.conectores.imile.calidad_servicio import dias_con_entregas, recalcular_dia
from tests.conectores.imile.conftest import importar_fixture
from tests.envios.conftest import fijar_contexto

URL = "/api/v1/calidad/hallazgos"
DIA = date(2026, 11, 4)

Cabeceras = Callable[..., dict[str, str]]


@pytest.fixture
def con_hallazgos(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> uuid.UUID:
    for nombre in ("llegada.xlsx", "entregas_dia.xlsx", "entregas_mes.xlsx"):
        importar_fixture(sesion_lucg, cuenta_imile, nombre)
    for dia in dias_con_entregas(sesion_lucg, cuenta_imile):
        recalcular_dia(sesion_lucg, cuenta_imile, dia)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    return cuenta_imile


def _get(api: TestClient, cuenta: uuid.UUID | str, h: dict[str, str], **params: Any) -> Any:
    return api.get(URL, params={"cuenta_id": str(cuenta), **params}, headers=h)


def _todos(api: TestClient, cuenta: uuid.UUID, h: dict[str, str], **params: Any) -> list[dict[str, Any]]:
    r = _get(api, cuenta, h, limite=500, **params)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    items: list[dict[str, Any]] = cuerpo["items"]
    posicion = 500
    while posicion < cuerpo["total"]:
        items += _get(api, cuenta, h, limite=500, posicion=posicion, **params).json()["items"]
        posicion += 500
    return items


def test_hallazgos_api_lista_y_filtros(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, con_hallazgos: uuid.UUID
) -> None:
    h, c = cabeceras_lectura(), con_hallazgos
    r = _get(api_lectura, c, h)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["total"] > 0 and (cuerpo["posicion"], cuerpo["limite"]) == (0, 100)
    assert set(cuerpo["conteos_por_control"]) == {x.value for x in ControlCalidad}
    assert cuerpo["total"] == sum(cuerpo["conteos_por_control"].values())
    assert cuerpo["calculado_hasta"].endswith("Z") and cuerpo["dias_calculados"] > 0
    assert all(i["calculado_en"].endswith("Z") for i in cuerpo["items"])

    todos = _todos(api_lectura, c, h)
    assert len(todos) == cuerpo["total"]

    rafaga = _todos(api_lectura, c, h, control="RAFAGA")
    assert rafaga and {i["control"] for i in rafaga} == {"RAFAGA"}
    assert rafaga == [i for i in todos if i["control"] == "RAFAGA"]

    del_dia = _todos(api_lectura, c, h, dia=DIA.isoformat())
    assert del_dia and {i["dia"] for i in del_dia} == {DIA.isoformat()}

    rango = _todos(api_lectura, c, h, fecha_desde="2026-10-25", fecha_hasta="2026-10-31")
    assert rango == [i for i in todos if "2026-10-25" <= i["dia"] <= "2026-10-31"]

    da = next(i["da_normalizado"] for i in todos if i["da_normalizado"])
    variante = f"  {da.upper().replace(' ', '   ')} "
    assert _todos(api_lectura, c, h, da=variante) == _todos(api_lectura, c, h, da=da)
    assert _todos(api_lectura, c, h, da=da) == [i for i in todos if i["da_normalizado"] == da]
    assert _get(api_lectura, c, h, da="   ").json()["total"] == cuerpo["total"]  # DA vacío = sin filtro


def test_hallazgos_api_paginacion(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, con_hallazgos: uuid.UUID
) -> None:
    h, c = cabeceras_lectura(), con_hallazgos
    primera = _get(api_lectura, c, h, posicion=0, limite=5).json()
    segunda = _get(api_lectura, c, h, posicion=5, limite=5).json()
    diez = _get(api_lectura, c, h, posicion=0, limite=10).json()
    assert (primera["posicion"], primera["limite"], len(primera["items"])) == (0, 5, 5)
    assert primera["items"] + segunda["items"] == diez["items"]
    assert _get(api_lectura, c, h, posicion=primera["total"], limite=5).json()["items"] == []


@pytest.mark.parametrize("roles", [["coordinador"], ["superadministrador"]])
def test_hallazgos_permisos_internos_200(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID, roles: list[str]
) -> None:
    r = _get(api_lectura, cuenta_imile, cabeceras_lectura(roles))
    assert r.status_code == 200, r.text
    assert (r.json()["total"], r.json()["calculado_hasta"]) == (0, None)


def test_hallazgos_permisos_cuenta_repartidor_y_sin_token(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID
) -> None:
    de_cuenta = cabeceras_lectura(["coordinador"], org_tipo="cuenta", org_id=cuenta_imile)
    assert _get(api_lectura, cuenta_imile, de_cuenta).status_code == 403
    assert _get(api_lectura, cuenta_imile, cabeceras_lectura(["repartidor"])).status_code == 403
    assert _get(api_lectura, cuenta_imile, {}).status_code == 401


@pytest.mark.parametrize(
    "params",
    [
        {"control": "OTRO"},
        {"limite": 0},
        {"limite": 501},
        {"posicion": -1},
        {"dia": "x"},
        {"fecha_desde": "2026-02-30"},
        {"da": "a" * 201},
    ],
)
def test_hallazgos_validacion_422(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID, params: dict[str, Any]
) -> None:
    assert _get(api_lectura, cuenta_imile, cabeceras_lectura(), **params).status_code == 422


def test_hallazgos_validacion_cuenta_id(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    assert _get(api_lectura, "no-es-uuid", cabeceras_lectura()).status_code == 422
    assert api_lectura.get(URL, headers=cabeceras_lectura()).status_code == 422


def test_hallazgos_privacidad(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, con_hallazgos: uuid.UUID
) -> None:
    items = _todos(api_lectura, con_hallazgos, cabeceras_lectura())
    assert items
    texto = json.dumps([i["detalle"] for i in items]).lower()
    for prohibida in ("coord", "latitud", "longitud", "firmante", "consignatario", "signer", "consignee"):
        assert prohibida not in texto, prohibida
    claves_item = {k for i in items for k in i}
    assert claves_item == {
        "id",
        "envio_id",
        "evento_id",
        "guia",
        "dia",
        "control",
        "da_normalizado",
        "detalle",
        "calculado_en",
    }


def test_hallazgos_solo_lectura_d14() -> None:
    """D-14: en 1.3 no hay revisión ni descarte; el router solo expone GET /calidad/hallazgos."""
    metodos = {(r.path, m) for r in router_calidad.router.routes for m in getattr(r, "methods", set())}
    assert metodos == {("/calidad/hallazgos", "GET")}
