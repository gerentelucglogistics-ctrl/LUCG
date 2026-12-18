"""Descarga de la ruta por HTTP (fase 3.2, plan 07; D-06, D-07, D-12; ADR-030 §5; T-3.2-29, T-3.2-30).

`GET /api/v1/hojas-ruta/mia/descarga` con el teléfono activo (lo registra la fixture autouse del conftest):
la ruta de hoy del repartidor de la sesión, sin datos de más del envío (D-06). Sin teléfono o revocado → 403
con el código de la dependencia; sin `hojas_ruta.mia` → 403 por permiso. El contenido completo se prueba en
`test_descarga.py` (servicio directo).
"""

import json
import uuid
from collections.abc import Callable
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.envios.conftest import Actores, crear_actores
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.hojas_ruta.ayudas_ruta import asignar, disponible
from tests.hojas_ruta.conftest import Cabeceras
from tests.recepcion.conftest import crear_cuenta_relacion

URL = "/api/v1/hojas-ruta/mia/descarga"
_CLAVES = {"fecha", "generada_en", "version", "hoja", "paradas", "lecturas", "causas"}
_DATOS = {
    "destinatario": {"nombre": "Destinataria Prueba", "telefono": "3001234567"},
    "direccion": "Cra 100 # 20-30",
    "valor_declarado": Decimal("500000"),
    "remitente": {"nombre": "Remitente Prueba"},
}


@pytest.fixture
def hoja_a(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:
    return crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a
    )


def test_sin_hoja_hoy(api: TestClient, cabeceras: Cabeceras) -> None:
    r = api.get(URL, headers=cabeceras("repartidor_a", clave=None))
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert set(cuerpo) == _CLAVES
    assert cuerpo["fecha"] == hoy_bogota().isoformat()
    assert cuerpo["hoja"] is None and cuerpo["paradas"] == [] and cuerpo["lecturas"] == []
    assert cuerpo["version"].startswith("sha256:")


def test_ruta_de_hoy_sin_datos_de_mas(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    operacion: Actores = crear_actores(s)
    e = disponible(s, crear_cuenta_relacion(s, "DIRECTO"), operacion, n=1, datos=_DATOS)
    asignar(s, operacion, e.envio_id, e.bultos, hoja_a)

    r = api.get(URL, headers=cabeceras("repartidor_a", clave=None))
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["hoja"]["id"] == str(hoja_a)
    assert [p["envio_id"] for p in cuerpo["paradas"]] == [str(e.envio_id)]
    assert cuerpo["lecturas"]
    (parada,) = cuerpo["paradas"]
    # Fase 3.4 (D-05..D-08): los intentos de la parada, solo para mostrar.
    assert (parada["intentos_usados"], parada["intentos_maximo"]) == (0, 3)
    assert parada["intentos_agotados"] is False and parada["fecha_acordada"] is None
    # D-06, T-3.2-18: ni la clave ni el valor aparecen en el JSON crudo (sin el catálogo de causas, cuya
    # categoría «Debido al remitente» no es un dato del envío).
    crudo = json.dumps({k: v for k, v in cuerpo.items() if k != "causas"})
    for prohibido in ("valor_declarado", "remitente", "500000", "Remitente Prueba"):
        assert prohibido not in crudo, prohibido


def test_hoja_cerrada_con_su_estado(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    """D-12 de 3.4: tras el regreso la descarga trae la hoja con estado CERRADA (la app deja de pedir la
    ubicación); el regreso real y lo que sube después se prueban en `test_regreso.py`."""
    hoja = crear_hoja(
        sesion_lucg,
        repartidor_id=actores.repartidor_a.repartidor_id,
        vehiculo_id=actores.vehiculo_a,
        estado="CERRADA",
    )
    r = api.get(URL, headers=cabeceras("repartidor_a", clave=None))
    assert r.status_code == 200, r.text
    assert (r.json()["hoja"]["id"], r.json()["hoja"]["estado"]) == (str(hoja), "CERRADA")


def test_causas_con_la_evidencia_exigida(api: TestClient, cabeceras: Cabeceras) -> None:
    """Fase 3.4 (D-02): el catálogo activo viaja con la ruta, también sin hoja, con `exige_foto` y
    `exige_nota` por causa."""
    r = api.get(URL, headers=cabeceras("repartidor_a", clave=None))
    assert r.status_code == 200, r.text
    causas = {c["codigo"]: c for c in r.json()["causas"]}
    assert set(causas["AUSENTE"]) == {"codigo", "nombre", "categoria", "exige_foto", "exige_nota"}
    assert (causas["AUSENTE"]["exige_foto"], causas["OTRO"]["exige_nota"]) == (True, True)
    assert list(causas) == sorted(causas)


def test_otro_repartidor_no_ve_la_hoja(api: TestClient, cabeceras: Cabeceras, hoja_a: uuid.UUID) -> None:
    """T-3.2-30: la hoja se resuelve por el usuario de la sesión; B no recibe la de A."""
    r = api.get(URL, headers=cabeceras("repartidor_b", clave=None))
    assert r.status_code == 200 and r.json()["hoja"] is None


def test_sin_telefono_403(api: TestClient, cabeceras: Cabeceras) -> None:
    h = cabeceras("repartidor_a", clave=None)
    del h["X-Dispositivo-Id"]
    r = api.get(URL, headers=h)
    assert (r.status_code, r.json()["title"]) == (403, "DISPOSITIVO_NO_REGISTRADO")


def test_telefono_revocado_403(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas, hoja_a: uuid.UUID
) -> None:
    """T-3.2-29: tras la revocación del coordinador el teléfono no baja la ruta."""
    revocar = api.post(
        f"/api/v1/repartidores/{actores.repartidor_a.repartidor_id}/telefono/revocar",
        json={"motivo": "Teléfono perdido en ruta"},
        headers=cabeceras("coordinador"),
    )
    assert revocar.status_code == 200, revocar.text
    r = api.get(URL, headers=cabeceras("repartidor_a", clave=None))
    assert (r.status_code, r.json()["title"]) == (403, "DISPOSITIVO_REVOCADO")


def test_superadministrador_con_telefono(api: TestClient, cabeceras: Cabeceras) -> None:
    r = api.get(URL, headers=cabeceras("superadministrador", clave=None))
    assert r.status_code == 200 and r.json()["hoja"] is None


def test_coordinador_bodega_y_cuenta_403(
    api: TestClient, cabeceras: Cabeceras, cabeceras_lectura: Callable[..., dict[str, str]]
) -> None:
    externos = [
        cabeceras_lectura([rol], org_tipo="cuenta") for rol in ("administrador", "operador", "consulta")
    ]
    for h in [cabeceras("coordinador", clave=None), cabeceras("bodega", clave=None), *externos]:
        r = api.get(URL, headers=h | {"X-Dispositivo-Id": "tel-ajeno"})
        assert r.status_code == 403
        assert r.json().get("title") not in ("DISPOSITIVO_NO_REGISTRADO", "DISPOSITIVO_REVOCADO")


def test_operation_id_y_antes_que_hoja_id() -> None:
    """El cliente generado usa `hojas_mi_ruta_descarga`; `mia/descarga` no se lee como `{hoja_id}`."""
    operaciones = app.openapi()["paths"]["/api/v1/hojas-ruta/mia/descarga"]
    assert operaciones["get"]["operationId"] == "hojas_mi_ruta_descarga"
