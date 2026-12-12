"""Rutas /api/v1/vehiculos (fase 3.1, R34, D-14, D-18; T-3.1-27, T-3.1-28, T-3.1-30)."""

import uuid
from collections.abc import Callable
from datetime import timedelta
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.exportacion import MIME_XLSX
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.fabricas_rutas import ActoresRutas, placa_sintetica
from tests.vehiculos.conftest import Cabeceras

URL = "/api/v1/vehiculos"
LECTURAS = ["", "/catalogos", "/relacion.xlsx", "/{id}"]


def _cuerpo(**cambios: Any) -> dict[str, Any]:
    vence = (hoy_bogota() + timedelta(days=200)).isoformat()
    return {
        "placa": placa_sintetica(),
        "tipo": "MOTO",
        "capacidad": 20,
        "categoria_licencia_requerida": "A1",
        "soat_vence": vence,
        "rtm_vence": vence,
        **cambios,
    }


def _problema(r: Any, status: int, titulo: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["title"] == titulo


def _cuantos(s: Session, placa: str) -> int:
    return int(
        s.execute(text("select count(*) from app.vehiculos where placa = :p"), {"p": placa}).scalar_one()
    )


# --- permisos ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["superadministrador", "coordinador", "bodega"])
@pytest.mark.parametrize("ruta", LECTURAS)
def test_lecturas_para_internos(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas, rol: str, ruta: str
) -> None:
    r = api.get(URL + ruta.format(id=actores.vehiculo_a), headers=cabeceras(rol, clave=None))
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("ruta", LECTURAS)
def test_lecturas_prohibidas_a_repartidor_y_cuenta(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_lectura: Callable[..., dict[str, str]],
    actores: ActoresRutas,
    ruta: str,
) -> None:
    url = URL + ruta.format(id=actores.vehiculo_a)
    assert api.get(url, headers=cabeceras("repartidor", clave=None)).status_code == 403
    for rol in ("administrador", "operador", "consulta"):
        h = cabeceras_lectura([rol], org_tipo="cuenta")
        assert api.get(url, headers=h).status_code == 403


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_escrituras_prohibidas(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas, rol: str
) -> None:
    h = cabeceras(rol)
    assert api.post(URL, json=_cuerpo(), headers=h).status_code == 403
    assert api.patch(f"{URL}/{actores.vehiculo_a}", json={"capacidad": 9}, headers=h).status_code == 403


# --- alta e idempotencia ---------------------------------------------------------------------------------


def test_crear_e_idempotencia(api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session) -> None:
    cuerpo = _cuerpo()
    _problema(api.post(URL, json=cuerpo, headers=cabeceras(clave=None)), 400, "IDEMPOTENCY_KEY_REQUERIDA")

    h = cabeceras()
    r = api.post(URL, json=cuerpo, headers=h)
    assert r.status_code == 201, r.text
    creado = r.json()
    assert (creado["placa"], creado["soat_estado"], creado["conductores"]) == (cuerpo["placa"], "VIGENTE", [])

    reenvio = api.post(URL, json=cuerpo, headers=h)
    assert (reenvio.status_code, reenvio.json()) == (201, creado)
    assert _cuantos(sesion_lucg, cuerpo["placa"]) == 1
    guardada = sesion_lucg.execute(
        text("select respuesta from app.idempotencia where clave = :c"),
        {"c": f"vehiculos.crear:{h['Idempotency-Key']}"},
    ).scalar_one()
    assert guardada == {"id": creado["id"]}  # sin nombres ni placa en app.idempotencia

    _problema(api.post(URL, json=_cuerpo(), headers=h), 422, "IDEMPOTENCY_KEY_REUTILIZADA")


def test_crear_errores_de_dominio(api: TestClient, cabeceras: Cabeceras) -> None:
    cuerpo = _cuerpo()
    assert api.post(URL, json=cuerpo, headers=cabeceras()).status_code == 201
    r = api.post(URL, json={**cuerpo, "placa": cuerpo["placa"].lower()}, headers=cabeceras())
    _problema(r, 409, "PLACA_DUPLICADA")
    assert cuerpo["placa"] not in r.text  # el mensaje no lleva la placa (T-3.1-30)
    _problema(api.post(URL, json=_cuerpo(tipo="AVION"), headers=cabeceras()), 422, "CATALOGO_INVALIDO")
    assert api.post(URL, json=_cuerpo(placa="AB12"), headers=cabeceras()).status_code == 422
    assert api.post(URL, json=_cuerpo(extra=1), headers=cabeceras()).status_code == 422


# --- edición -------------------------------------------------------------------------------------------


def test_editar_desactivar_e_idempotencia(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas
) -> None:
    url = f"{URL}/{actores.vehiculo_a}"
    h = cabeceras("superadministrador")
    r = api.patch(url, json={"activo": False}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["activo"] is False
    assert api.patch(url, json={"activo": False}, headers=h).json() == r.json()
    _problema(api.patch(url, json={"activo": True}, headers=h), 422, "IDEMPOTENCY_KEY_REUTILIZADA")

    lista = api.get(URL, params={"estado": "activo"}, headers=cabeceras(clave=None)).json()
    assert str(actores.vehiculo_a) not in {v["id"] for v in lista}
    _problema(api.patch(f"{URL}/{uuid.uuid4()}", json={}, headers=cabeceras()), 404, "VEHICULO_NO_ENCONTRADO")


def test_detalle_y_filtro_de_documentos(api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas) -> None:
    h = cabeceras(clave=None)
    d = api.get(f"{URL}/{actores.vehiculo_b}", headers=h).json()
    assert d["conductores"][0]["repartidor_id"] == str(actores.repartidor_b.repartidor_id)
    assert d["conductores"][0]["por_defecto"] is True
    sin_soat = api.post(URL, json=_cuerpo(soat_vence=None), headers=cabeceras()).json()
    ids = {v["id"] for v in api.get(URL, params={"documentos": "por_vencer"}, headers=h).json()}
    assert sin_soat["id"] in ids and str(actores.vehiculo_b) not in ids
    assert api.get(URL, params={"documentos": "otro"}, headers=h).status_code == 422


# --- relación XLSX ---------------------------------------------------------------------------------------


def test_relacion_xlsx(api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas) -> None:
    r = api.get(f"{URL}/relacion.xlsx", headers=cabeceras("bodega", clave=None))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == MIME_XLSX
    disposicion = r.headers["content-disposition"]
    assert disposicion == f'attachment; filename="relacion-vehiculos-{hoy_bogota().isoformat()}.xlsx"'
    filas = list(load_workbook(BytesIO(r.content))["vehiculos"].iter_rows(values_only=True))
    assert filas[1][0] == "Placa"
    assert len(filas) >= 4  # generación, cabecera y al menos los dos vehículos de los actores
