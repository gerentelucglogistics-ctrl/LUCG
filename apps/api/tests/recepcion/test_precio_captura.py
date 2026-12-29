"""El precio en el resultado de la captura (D-10, D-16 de 5.1; ADR-040 §12): quién lo recibe y quién nunca.

Todo lo que mira el precio en `tests/recepcion` vive aquí: `sesion_lucg` es la de `tests/bodega/conftest.py`
(`postgres` con SET ROLE `lucg_api`), que permite apartar la tarifa general de la base local. Montos
ficticios.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import permisos
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.bodega.conftest import (  # noqa: F401 (fixtures de pytest)
    Cabeceras,
    actores,
    api,
    cabeceras,
    cuenta_directo,
    sesion_lucg,
)
from tests.conftest import StorageFalso
from tests.envios.conftest import Actores
from tests.fabricas import apartar_tarifa_general, crear_tarifa_cuenta
from tests.recepcion.conftest import fila_csv, importar_relacion

URL_CAPTURAS = "/api/v1/capturas"
URL_RELACIONES = "/api/v1/relaciones"
#: Un valor que no aparece por casualidad en una respuesta.
BASE = 7654321
VALORES = {"base": BASE, "kilos_incluidos": 5, "kilo_adicional": 500}


@pytest.fixture(autouse=True)
def sin_tarifa_general(sesion_lucg: Session) -> None:  # noqa: F811 (fixture importada)
    """El commit solo libera el savepoint: un rollback posterior de la prueba no trae la general de vuelta."""
    apartar_tarifa_general(sesion_lucg)
    sesion_lucg.commit()


@pytest.fixture
def con_tarifa(sesion_lucg: Session, cuenta_directo: uuid.UUID) -> None:  # noqa: F811
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES)


def _datos(**cambios: Any) -> dict[str, Any]:
    return {
        "bultos": 1,
        "destinatario": "Destinatario Prueba",
        "telefono": "3000000000",
        "direccion": "Calle 1",
        "municipio": "Apartadó",
        **cambios,
    }


def _captura(cuenta: uuid.UUID, **cambios: Any) -> dict[str, Any]:
    return {"cuenta_id": str(cuenta), "caja_aqui": True, **_datos(**cambios)}


def test_la_sesion_es_postgres_con_el_rol_de_la_api(sesion_lucg: Session) -> None:  # noqa: F811
    quien = sesion_lucg.execute(text("select session_user, current_user")).one()
    assert tuple(quien) == ("postgres", "lucg_api")


# --- «Nuevo envío» ----------------------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["coordinador", "superadministrador"])
def test_nuevo_envio_con_peso_trae_el_precio(
    api: TestClient,  # noqa: F811
    cabeceras: Cabeceras,  # noqa: F811
    cuenta_directo: uuid.UUID,  # noqa: F811
    con_tarifa: None,
    rol: str,
) -> None:
    r = api.post(URL_CAPTURAS, json=_captura(cuenta_directo, peso="7,2"), headers=cabeceras(rol))

    assert r.status_code == 201, r.text
    precio = r.json()["precio"]
    # 7,2 kg con 5 incluidos: 2,2 de más, que se cobran como 3 (D-18).
    assert (precio["situacion"], precio["total"], precio["sin_peso"]) == ("CON_PRECIO", BASE + 1500, False)
    detalle = api.get(f"/api/v1/envios/{r.json()['id']}", headers=cabeceras(rol))
    assert detalle.json()["precio"] == precio


def test_nuevo_envio_como_bodega_es_403(
    api: TestClient,  # noqa: F811
    cabeceras: Cabeceras,  # noqa: F811
    cuenta_directo: uuid.UUID,  # noqa: F811
    con_tarifa: None,
) -> None:
    r = api.post(URL_CAPTURAS, json=_captura(cuenta_directo, peso="7,2"), headers=cabeceras("bodega"))
    assert r.status_code == 403
    assert str(BASE) not in r.text


def test_nuevo_envio_en_una_cuenta_sin_tarifa(
    api: TestClient,  # noqa: F811
    cabeceras: Cabeceras,  # noqa: F811
    cuenta_directo: uuid.UUID,  # noqa: F811
) -> None:
    r = api.post(URL_CAPTURAS, json=_captura(cuenta_directo), headers=cabeceras("coordinador"))
    assert r.status_code == 201, r.text
    precio = r.json()["precio"]
    assert (precio["situacion"], precio["total"], precio["tarifa"]) == ("SIN_TARIFA", None, None)


def test_el_reenvio_filtra_el_precio_por_quien_lo_pide(
    api: TestClient,  # noqa: F811
    cabeceras: Cabeceras,  # noqa: F811
    cuenta_directo: uuid.UUID,  # noqa: F811
    con_tarifa: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hoy todo el que captura ve tarifas; se le quita el permiso al coordinador para probar el filtro."""
    monkeypatch.setitem(permisos.PERMISOS, "tarifas.ver", frozenset({"superadministrador"}))
    clave = str(uuid.uuid4())
    cuerpo = _captura(cuenta_directo)

    respuestas = [
        api.post(URL_CAPTURAS, json=cuerpo, headers=cabeceras(rol, clave))
        for rol in ("superadministrador", "coordinador", "superadministrador")
    ]

    assert [r.status_code for r in respuestas] == [201] * 3
    assert len({r.json()["id"] for r in respuestas}) == 1
    con, sin, otra_vez = (r.json()["precio"] for r in respuestas)
    assert con["total"] == BASE
    assert sin is None
    assert otra_vez == con


# --- sobrante con envío: nunca trae precio ----------------------------------------------------------


@pytest.mark.parametrize("tarifada", [True, False])
@pytest.mark.parametrize("rol", ["bodega", "coordinador", "superadministrador"])
def test_el_sobrante_no_trae_precio_para_nadie(
    api: TestClient,  # noqa: F811
    cabeceras: Cabeceras,  # noqa: F811
    sesion_lucg: Session,  # noqa: F811
    actores: Actores,  # noqa: F811
    cuenta_directo: uuid.UUID,  # noqa: F811
    storage_falso: StorageFalso,
    rol: str,
    tarifada: bool,
) -> None:
    if tarifada:
        crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES)
    relacion = importar_relacion(sesion_lucg, actores["coordinador"], cuenta_directo, fila_csv("A1"))
    url = f"{URL_RELACIONES}/{relacion.id}/sobrantes"
    novedad = api.post(url, json={"codigo": "AJENO-1"}, headers=cabeceras(rol))
    assert novedad.status_code == 201, novedad.text

    h = cabeceras(rol)
    for _ in range(2):  # la primera respuesta y su reenvío
        r = api.post(f"{url}/{novedad.json()['id']}/envio", json=_datos(peso="4,5"), headers=h)
        assert r.status_code == 201, r.text
        assert r.json()["precio"] is None
        assert "SIN_TARIFA" not in r.text
        assert str(BASE) not in r.text

    # El envío sí guardó su precio y su peso: lo que falta en la respuesta no es que no exista.
    guardado = sesion_lucg.execute(
        text(
            "select p.situacion_precio, p.total, e.peso_kg::text from app.precios_envio p"
            " join app.envios e on e.id = p.envio_id where e.id = :e"
        ),
        {"e": r.json()["id"]},
    ).one()
    assert tuple(guardado) == (("CON_PRECIO", BASE) if tarifada else ("SIN_TARIFA", None)) + ("4.500",)
