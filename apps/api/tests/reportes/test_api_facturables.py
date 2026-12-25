"""API de la lista de facturables (D-14, D-16 de 4.2, ADR-036): permisos por rol, lecturas, Excel y
confirmación por HTTP.

Todo corre en `sesion_lucg`, que se revierte. Los hechos se registran en 2040 y el reloj de la ruta se
reemplaza, así el mes de las pruebas está terminado.
"""

import uuid
from collections.abc import Callable, Iterator
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo
from app.modules.reportes import libro, router_facturables
from tests.envios.conftest import Actores
from tests.fabricas import crear_contrato, crear_cuenta
from tests.reportes.test_facturables import (
    CENTINELAS,
    DIC,
    ENE,
    NOV,
    _corregir,
    _devuelto,
    _en,
    _entregado,
)

E = EstadoOperativo
BASE = "/api/v1/facturables"
NADIE = "00000000-0000-4000-8000-0000000000ff"
#: Reloj de las pruebas: noviembre y diciembre de 2040 ya terminaron.
AHORA = _en(1, 15, anio=2041)

CabecerasRol = Callable[..., dict[str, str]]


@pytest.fixture(autouse=True)
def reloj() -> Iterator[None]:
    from app.main import app

    app.dependency_overrides[router_facturables.hora_actual] = lambda: AHORA
    try:
        yield
    finally:
        app.dependency_overrides.pop(router_facturables.hora_actual, None)


def _cuenta(s: Session, nombre: str | None = None) -> uuid.UUID:
    cuenta = crear_cuenta(s, nombre, tipo="DIRECTO")
    crear_contrato(s, cuenta)
    return cuenta


@pytest.fixture
def cuenta(sesion_lucg: Session) -> uuid.UUID:
    return _cuenta(sesion_lucg)


def _get(api: TestClient, cabeceras: CabecerasRol, ruta: str, **params: Any) -> Any:
    r = api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador"), params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _lecturas(cuenta: uuid.UUID | str, periodo: str = NOV) -> list[str]:
    mes = f"/{cuenta}/{periodo}"
    return ["/cuentas", f"/{cuenta}/meses", mes, f"{mes}/por-revisar", f"{mes}/excel"]


# --- permisos ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["superadministrador", "coordinador"])
def test_con_permiso_lee_las_cinco_rutas(
    api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, rol: str
) -> None:
    for ruta in _lecturas(cuenta):
        assert api.get(f"{BASE}{ruta}", headers=cabeceras(rol)).status_code == 200, ruta


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_interno_sin_permiso_403(
    api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, rol: str
) -> None:
    for ruta in _lecturas(cuenta):
        assert api.get(f"{BASE}{ruta}", headers=cabeceras(rol)).status_code == 403, ruta


@pytest.mark.parametrize("rol", ["administrador", "operador", "consulta"])
@pytest.mark.parametrize("propia", [True, False], ids=["su-cuenta", "otra-cuenta"])
def test_externo_403_aunque_sea_su_cuenta(
    api: TestClient,
    cabeceras_lectura: CabecerasRol,
    cuenta: uuid.UUID,
    rol: str,
    propia: bool,
) -> None:
    h = cabeceras_lectura(roles=[rol], org_tipo="cuenta", org_id=cuenta if propia else None)
    for ruta in _lecturas(cuenta):
        assert api.get(f"{BASE}{ruta}", headers=h).status_code == 403, ruta


def test_sin_sesion_401(api: TestClient, cuenta: uuid.UUID) -> None:
    for ruta in _lecturas(cuenta):
        assert api.get(f"{BASE}{ruta}").status_code == 401, ruta


# --- entradas ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("periodo", ["9999-12", "2026-13", "abc", "2019-12", "2100-01", "2026-1", "%00"])
def test_periodo_invalido_422(
    api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, periodo: str
) -> None:
    for ruta in _lecturas(cuenta, periodo)[2:]:
        r = api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador"))
        assert r.status_code == 422, ruta


def test_cuenta_inexistente_404(api: TestClient, cabeceras: CabecerasRol) -> None:
    for ruta in _lecturas(NADIE)[1:]:
        r = api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador"))
        assert (r.status_code, r.json()["title"]) == (404, "CUENTA_NO_ENCONTRADA"), ruta


def test_cuenta_que_no_es_uuid_422(api: TestClient, cabeceras: CabecerasRol) -> None:
    for ruta in _lecturas("abc")[1:]:
        assert api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador")).status_code == 422, ruta


@pytest.mark.parametrize(
    ("params", "esperado"),
    [
        ({"posicion": 2**63 - 1, "limite": 500}, 200),
        ({"posicion": 2**63}, 422),
        ({"posicion": -1}, 422),
        ({"limite": 0}, 422),
        ({"limite": 501}, 422),
    ],
)
def test_paginacion_extrema(
    api: TestClient,
    cabeceras: CabecerasRol,
    cuenta: uuid.UUID,
    params: dict[str, int],
    esperado: int,
) -> None:
    r = api.get(f"{BASE}/{cuenta}/{NOV}/por-revisar", headers=cabeceras("coordinador"), params=params)
    assert r.status_code == esperado, r.text


# --- lecturas ---------------------------------------------------------------------------------------------


def test_cuentas_con_contrato_solo_id_y_nombre(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    sin_contrato = crear_cuenta(sesion_lucg)

    filas = _get(api, cabeceras, "/cuentas")

    ids = [f["id"] for f in filas]
    assert str(cuenta) in ids and str(sin_contrato) not in ids
    assert all(set(f) == {"id", "nombre"} for f in filas)


def test_meses_con_estado_y_periodo_inicial(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    _entregado(sesion_lucg, cuenta, _en(11, 5))
    _entregado(sesion_lucg, cuenta, _en(12, 5))

    r = _get(api, cabeceras, f"/{cuenta}/meses")

    assert r["periodo_inicial"] == NOV
    por_mes = {m["periodo"]: (m["estado"], m["facturables"]) for m in r["meses"]}
    assert por_mes[NOV] == por_mes[DIC] == ("BORRADOR", 1)
    assert por_mes[ENE] == ("BORRADOR", 0)  # el actual, según el reloj de la ruta


def test_detalle_del_borrador(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    _entregado(sesion_lucg, cuenta, _en(11, 5))
    # Lo de otra cuenta no entra.
    _entregado(sesion_lucg, _cuenta(sesion_lucg), _en(11, 5))

    r = _get(api, cabeceras, f"/{cuenta}/{NOV}")

    assert (r["cuenta"]["id"], r["periodo"], r["estado"]) == (str(cuenta), NOV, "BORRADOR")
    assert len(r["huella"]) == 64
    assert r["hecho_facturado"] == {"codigo": "ENTREGADO", "nombre": "Entregado", "es_entrega": True}
    assert (r["totales"]["envios"], r["totales"]["bultos_entregados"]) == (1, 1)
    assert r["por_municipio"] == [{"municipio": "APARTADÓ", "envios": 1, "bultos_entregados": 1}]
    assert [i["codigo"] for i in r["verificacion"]] == [
        "MES_NO_TERMINADO",
        "MES_ANTERIOR_SIN_CONFIRMAR",
        "CONFLICTOS_ABIERTOS",
        "ENVIOS_POR_REVISAR",
    ]
    assert set(r["verificacion"][0]) == {"codigo", "cumplido", "bloquea", "conteo", "periodo"}
    assert (r["puede_confirmar"], r["confirmacion"], r["corregidos_despues"]) == (True, None, [])


def test_hecho_facturado_que_no_es_la_entrega(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session
) -> None:
    cuenta = crear_cuenta(sesion_lucg, tipo="DIRECTO")
    crear_contrato(sesion_lucg, cuenta, reglas={"evento_facturable": E.RECIBIDO_BODEGA.value})

    r = _get(api, cabeceras, f"/{cuenta}/{NOV}")

    assert r["hecho_facturado"] == {
        "codigo": "RECIBIDO_BODEGA",
        "nombre": "Recibido en bodega",
        "es_entrega": False,
    }
    assert r["puede_confirmar"] is False


def test_por_revisar_pagina_con_total_y_motivo(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta: uuid.UUID,
) -> None:
    envios = []
    for dia in (5, 6):
        envio = _entregado(sesion_lucg, cuenta, _en(11, dia))
        _corregir(sesion_lucg, actores, envio, E.RECIBIDO_BODEGA, _en(11, dia + 2))
        envios.append(str(envio))

    r = api.get(
        f"{BASE}/{cuenta}/{NOV}/por-revisar",
        headers=cabeceras("coordinador"),
        params={"posicion": 1, "limite": 1},
    )

    assert r.status_code == 200, r.text
    pagina = r.json()
    assert (pagina["total"], pagina["posicion"], pagina["limite"]) == (2, 1, 1)
    (fila,) = pagina["items"]
    assert fila["envio_id"] == envios[1]
    assert (fila["motivo"], fila["motivo_texto"]) == ("HECHO_CORREGIDO", "Se corrigió: Entregado")
    assert fila["hecho_en"] and fila["corregido_en"]
    assert not any(c in r.text for c in CENTINELAS)


def _hojas(contenido: bytes) -> dict[str, list[tuple[Any, ...]]]:
    wb = load_workbook(BytesIO(contenido))
    return {n: list(wb[n].iter_rows(values_only=True)) for n in wb.sheetnames}


def test_excel_del_borrador(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, actores: Actores
) -> None:
    cuenta = _cuenta(sesion_lucg, f"Cuenta Zapote {uuid.uuid4().hex[:6]}")
    _entregado(sesion_lucg, cuenta, _en(11, 5))
    _devuelto(sesion_lucg, actores, cuenta, _en(11, 9))

    r = api.get(f"{BASE}/{cuenta}/{NOV}/excel", headers=cabeceras("coordinador"))

    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    disposicion = r.headers["content-disposition"]
    assert disposicion == f'attachment; filename="facturables-{NOV}-borrador.xlsx"'
    hojas = _hojas(r.content)
    assert len(hojas["Facturables"]) == len(hojas["Devueltos"]) == 2


def test_excel_con_demasiadas_filas_422(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _entregado(sesion_lucg, cuenta, _en(11, 5))
    monkeypatch.setattr(libro, "MAX_FILAS_XLSX", 0)

    r = api.get(f"{BASE}/{cuenta}/{NOV}/excel", headers=cabeceras("coordinador"))

    assert (r.status_code, r.json()["title"]) == (422, "EXPORTACION_DEMASIADO_GRANDE")


# --- contrato ---------------------------------------------------------------------------------------------


def _referidos(nodo: Any, componentes: dict[str, Any], vistos: dict[str, Any]) -> None:
    if isinstance(nodo, dict):
        nombre = str(nodo.get("$ref", "")).rpartition("/")[2]
        if nombre and nombre not in vistos:
            vistos[nombre] = componentes[nombre]
            _referidos(componentes[nombre], componentes, vistos)
        for hijo in nodo.values():
            _referidos(hijo, componentes, vistos)
    elif isinstance(nodo, list):
        for hijo in nodo:
            _referidos(hijo, componentes, vistos)


def test_el_openapi_no_habla_de_montos() -> None:
    from app.main import app

    documento = app.openapi()
    rutas = {r: v for r, v in documento["paths"].items() if r.startswith(BASE)}
    operaciones = [o for v in rutas.values() for o in v.values()]
    assert operaciones and all(o["operationId"].startswith("facturables_") for o in operaciones)
    vistos: dict[str, Any] = {}
    _referidos(rutas, documento["components"]["schemas"], vistos)
    # El 422 de FastAPI es común a toda la API y no es de estas rutas.
    vistos.pop("ValidationError", None)
    texto = f"{rutas} {vistos}".lower()
    for palabra in ("monto", "valor", "flete"):
        assert palabra not in texto, palabra
