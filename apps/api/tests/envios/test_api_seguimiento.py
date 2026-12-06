"""API de seguimiento: /api/v1/seguimiento/* (R24; D-01, D-06, D-15, D-16 de 1.3).

Los endpoints usan `sesion_lucg` (rollback al final) con el contexto RLS del token (`api_lectura`). El reloj
es el real: las llegadas de las fixtures (2026-11-01) quedan muy atrás, así que las pruebas afirman conteos
y no rangos de antigüedad.
"""

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.conectores.imile.conftest import importar_fixture
from tests.envios.conftest import crear_contrato, crear_cuenta

BASE = "/api/v1/seguimiento"
PROBLEMA = "application/problem+json"
RUTAS = ("/resumen", "/pendientes", "/vencimientos")
PLAZO = {"plazo_dias": 2, "plazo_corte": "fin_de_dia"}

Cabeceras = Callable[..., dict[str, str]]


def _problema(r: Any, status: int, codigo: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith(PROBLEMA)
    assert r.json()["title"] == codigo


def _importar(s: Session, cuenta: uuid.UUID, *archivos: str) -> None:
    for nombre in archivos or ("llegada.xlsx", "entregas_dia.xlsx", "entregas_mes.xlsx"):
        importar_fixture(s, cuenta, nombre)


def _get(api: TestClient, ruta: str, cuenta: uuid.UUID | str, h: dict[str, str], **params: Any) -> Any:
    return api.get(f"{BASE}{ruta}", params={"cuenta_id": str(cuenta), **params}, headers=h)


# --- permisos (D-16) ---------------------------------------------------------------------------------


@pytest.mark.parametrize("ruta", RUTAS)
@pytest.mark.parametrize("roles", [["coordinador"], ["superadministrador"]])
def test_permisos_internos_200(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    cuenta_imile: uuid.UUID,
    ruta: str,
    roles: list[str],
) -> None:
    assert _get(api_lectura, ruta, cuenta_imile, cabeceras_lectura(roles)).status_code == 200


@pytest.mark.parametrize("ruta", RUTAS)
def test_permisos_cuenta_y_repartidor_403(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID, ruta: str
) -> None:
    de_cuenta = cabeceras_lectura(["coordinador"], org_tipo="cuenta", org_id=cuenta_imile)
    assert _get(api_lectura, ruta, cuenta_imile, de_cuenta).status_code == 403
    assert _get(api_lectura, ruta, cuenta_imile, cabeceras_lectura(["repartidor"])).status_code == 403


@pytest.mark.parametrize("ruta", RUTAS)
def test_permisos_sin_token_401(api_lectura: TestClient, cuenta_imile: uuid.UUID, ruta: str) -> None:
    assert _get(api_lectura, ruta, cuenta_imile, {}).status_code == 401


# --- aviso de D-01 y resumen --------------------------------------------------------------------------


def test_aviso_en_las_tres_respuestas(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
) -> None:
    _importar(sesion_lucg, cuenta_imile, "llegada.xlsx", "entregas_dia.xlsx")
    antes = datetime.now().astimezone()
    for ruta in RUTAS:
        cuerpo = _get(api_lectura, ruta, cuenta_imile, cabeceras_lectura()).json()
        for clave in ("calculado_en", "ultima_entrega_importada", "ultima_importacion_entregas"):
            assert cuerpo[clave].endswith("Z"), (ruta, clave, cuerpo[clave])
        assert datetime.fromisoformat(cuerpo["calculado_en"]) >= antes.replace(microsecond=0)


def test_aviso_sin_datos_null(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID
) -> None:
    cuerpo = _get(api_lectura, "/resumen", cuenta_imile, cabeceras_lectura()).json()
    assert cuerpo["calculado_en"].endswith("Z")
    assert (cuerpo["ultima_entrega_importada"], cuerpo["ultima_importacion_entregas"]) == (None, None)
    assert cuerpo["pendientes"] == 0


def test_resumen_api_fixtures(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
) -> None:
    _importar(sesion_lucg, cuenta_imile)
    r = _get(api_lectura, "/resumen", cuenta_imile, cabeceras_lectura())
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["pendientes"] == 206
    assert sum(cuerpo["pendientes_por_rango"].values()) == 206
    assert set(cuerpo["pendientes_por_rango"]) == {"0", "1", "2", "3-5", "6+"}
    assert (cuerpo["vencidos"], cuerpo["entregados_tarde"], cuerpo["sin_plazo"]) == (206, 13, 503)
    # Filtro de fechas: solo afecta a los vencimientos (2026-11-03 es la fecha límite de todos).
    fuera = _get(api_lectura, "/resumen", cuenta_imile, cabeceras_lectura(), fecha_desde="2026-11-04").json()
    assert (fuera["pendientes"], fuera["vencidos"], fuera["entregados_tarde"]) == (206, 0, 0)


def test_resumen_api_pendientes_paginados_y_filtros(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
) -> None:
    _importar(sesion_lucg, cuenta_imile, "llegada.xlsx", "entregas_dia.xlsx")
    h = cabeceras_lectura()
    pagina = _get(api_lectura, "/pendientes", cuenta_imile, h, posicion=200, limite=10).json()
    assert (pagina["total"], pagina["posicion"], pagina["limite"], len(pagina["items"])) == (206, 200, 10, 6)
    assert _get(api_lectura, "/pendientes", cuenta_imile, h, vencido="false").json()["total"] == 0
    assert _get(api_lectura, "/pendientes", cuenta_imile, h, rango="0").json()["total"] == 0
    tarde = _get(api_lectura, "/vencimientos", cuenta_imile, h, tipo="TARDE").json()
    assert tarde["total"] == 13 and {v["tipo"] for v in tarde["items"]} == {"TARDE"}


# --- validación (T-01.3-25) -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ruta", "params"),
    [
        ("/pendientes", {"limite": 0}),
        ("/pendientes", {"limite": 501}),
        ("/pendientes", {"posicion": -1}),
        ("/pendientes", {"rango": "7"}),
        ("/vencimientos", {"tipo": "OTRO"}),
        ("/vencimientos", {"limite": 501}),
        ("/resumen", {"fecha_desde": "ayer"}),
        ("/vencimientos", {"fecha_hasta": "2026-13-01"}),
    ],
)
def test_validacion_parametros_422(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    cuenta_imile: uuid.UUID,
    ruta: str,
    params: dict[str, Any],
) -> None:
    assert _get(api_lectura, ruta, cuenta_imile, cabeceras_lectura(), **params).status_code == 422


@pytest.mark.parametrize("ruta", RUTAS)
def test_validacion_cuenta_id(api_lectura: TestClient, cabeceras_lectura: Cabeceras, ruta: str) -> None:
    h = cabeceras_lectura()
    assert _get(api_lectura, ruta, "no-es-uuid", h).status_code == 422
    assert api_lectura.get(f"{BASE}{ruta}", headers=h).status_code == 422  # obligatorio


def test_validacion_reglas_invalidas_409(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {**PLAZO, "multa": {"tipo": "FIJO_POR_ENVIO", "valor": "x"}})
    r = _get(api_lectura, "/vencimientos", cuenta, cabeceras_lectura())
    _problema(r, 409, "REGLAS_CONTRATO_INVALIDAS")
    assert r.json()["detail"] == (
        "Reglas del contrato vigente inválidas: "
        "la multa, el flete o riesgo_perdido_dias del contrato están mal formados"
    )  # mensaje fijo, sin el valor recibido (T-01.3-13)


# --- multa (D-06) y origen de novedad (D-10) ---------------------------------------------------------


def test_multa_api_por_confirmar(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
) -> None:
    _importar(sesion_lucg, cuenta_imile, "llegada.xlsx", "entregas_dia.xlsx")
    cuerpo = _get(api_lectura, "/vencimientos", cuenta_imile, cabeceras_lectura(), limite=500).json()
    assert cuerpo["multa"] == {
        "estado": "POR_CONFIRMAR",
        "tipo": None,
        "total": None,
        "leyenda": "por confirmar: gerencia",
    }
    assert cuerpo["total"] == len(cuerpo["items"]) == 219  # siguen listados todos los vencidos
    assert {(v["multa_estado"], v["multa_monto"]) for v in cuerpo["items"]} == {("POR_CONFIRMAR", None)}


def test_multa_api_montos_como_string_decimal(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    storage_falso: dict[str, bytes],
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {**PLAZO, "multa": {"tipo": "FIJO_POR_ENVIO", "valor": 1000}})
    _importar(sesion_lucg, cuenta, "llegada.xlsx", "entregas_dia.xlsx")
    cuerpo = _get(api_lectura, "/vencimientos", cuenta, cabeceras_lectura(), limite=1).json()
    assert cuerpo["multa"]["estado"] == "CALCULADA"
    assert cuerpo["multa"]["total"] == "219000.00"
    assert cuerpo["items"][0]["multa_monto"] == "1000.00"
    resumen = _get(api_lectura, "/resumen", cuenta, cabeceras_lectura()).json()
    assert resumen["multa"]["total"] == "219000.00"


def test_origen_novedad_presente_y_null(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
) -> None:
    _importar(sesion_lucg, cuenta_imile, "llegada.xlsx", "entregas_dia.xlsx")
    items = _get(api_lectura, "/vencimientos", cuenta_imile, cabeceras_lectura(), limite=500).json()["items"]
    assert items and all("origen_novedad" in v and v["origen_novedad"] is None for v in items)
