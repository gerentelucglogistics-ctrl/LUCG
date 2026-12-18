"""Rutas de lectura de la bandeja de conflictos (fase 3.5, plan 08; D-04, D-07; T-3.5-25, T-3.5-26, T-3.5-28).

Permisos por rol (solo superadministrador y coordinador leen la bandeja) y «el documento del receptor nunca
sale»: ni en la lista, ni en el resumen, ni en el detalle (que solo trae la máscara), ni como propiedad de un
esquema de salida del OpenAPI.
"""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.conflictos.ayudas_consola import Registrado, conflicto_entrega
from tests.conflictos.conftest import DOCUMENTO, Cabeceras, EntregaLista
from tests.entregas.conftest import FabricaEntrega
from tests.sync.conftest import Contexto

URL = "/api/v1/conflictos"
SENSIBLES = ("receptor_documento", "receptor_documento_tipo")


@pytest.fixture
def conflicto(
    sesion_lucg: Session, entrega_lista: FabricaEntrega, contexto: Contexto
) -> tuple[EntregaLista, Registrado]:
    lista = entrega_lista(bultos=1)
    return lista, conflicto_entrega(sesion_lucg, contexto("repartidor_a", hoja=None), lista)


def _rutas(lista: EntregaLista, c: Registrado) -> list[tuple[str, dict[str, str]]]:
    filtro = {"envio_id": str(lista.envio_id)}
    return [(URL, filtro), (f"{URL}/resumen", filtro), (f"{URL}/{c.id}", {})]


def _sin_documento(texto: str) -> None:
    assert DOCUMENTO not in texto
    assert not any(clave in texto for clave in SENSIBLES)


@pytest.mark.parametrize("rol", ["coordinador", "superadministrador"])
def test_lectores_leen_la_bandeja_sin_documento(
    api: TestClient, cabeceras: Cabeceras, conflicto: tuple[EntregaLista, Registrado], rol: str
) -> None:
    lista, c = conflicto
    for url, params in _rutas(lista, c):
        r = api.get(url, params=params, headers=cabeceras(rol, None))
        assert r.status_code == 200, (url, r.text)
        _sin_documento(r.text)
    [fila] = api.get(URL, params=_rutas(lista, c)[0][1], headers=cabeceras(rol, None)).json()
    assert fila["id"] == str(c.id) and fila["acciones_permitidas"] == ["APLICAR", "DESCARTAR"]
    assert "documento" not in fila  # la lista no trae ni la máscara


def test_detalle_trae_la_mascara(
    api: TestClient, cabeceras: Cabeceras, conflicto: tuple[EntregaLista, Registrado]
) -> None:
    _, c = conflicto
    r = api.get(f"{URL}/{c.id}", headers=cabeceras("coordinador", None))
    assert r.status_code == 200, r.text
    assert r.json()["documento"] == f"CC ••••{DOCUMENTO[-4:]}"


def test_resumen_no_se_lee_como_id(
    api: TestClient, cabeceras: Cabeceras, conflicto: tuple[EntregaLista, Registrado]
) -> None:
    lista, _ = conflicto
    r = api.get(
        f"{URL}/resumen", params={"envio_id": str(lista.envio_id)}, headers=cabeceras("coordinador", None)
    )
    assert (r.status_code, r.json()) == (200, {"abiertos": 1})


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_bodega_y_repartidor_no_leen(
    api: TestClient, cabeceras: Cabeceras, conflicto: tuple[EntregaLista, Registrado], rol: str
) -> None:
    lista, c = conflicto
    for url, params in _rutas(lista, c):
        r = api.get(url, params=params, headers=cabeceras(rol, None))
        assert r.status_code == 403, (url, r.text)
        _sin_documento(r.text)


def test_cuenta_no_lee(
    api: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    conflicto: tuple[EntregaLista, Registrado],
) -> None:
    lista, c = conflicto
    h = cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=lista.cuenta_id)
    for url, params in _rutas(lista, c):
        assert api.get(url, params=params, headers=h).status_code == 403, url


def test_inexistente_y_no_uuid(api: TestClient, cabeceras: Cabeceras) -> None:
    h = cabeceras("coordinador", None)
    r = api.get(f"{URL}/{uuid.uuid4()}", headers=h)
    assert (r.status_code, r.json()["title"]) == (404, "CONFLICTO_NO_ENCONTRADO")
    assert api.get(f"{URL}/no-uuid", headers=h).status_code == 422
    assert api.get(URL, params={"estado": "OTRO"}, headers=h).status_code == 422


def _referencias(nodo: Any) -> set[str]:
    """Nombres de los esquemas referenciados (`$ref`) dentro de `nodo`."""
    if isinstance(nodo, dict):
        propias = {nodo["$ref"].rsplit("/", 1)[-1]} if isinstance(nodo.get("$ref"), str) else set()
        return propias.union(*(_referencias(v) for v in nodo.values()))
    if isinstance(nodo, list):
        return set().union(*(_referencias(v) for v in nodo))
    return set()


def test_openapi_sin_documento_en_las_salidas() -> None:
    from app.main import app

    doc = app.openapi()
    esquemas = doc["components"]["schemas"]
    operaciones = {
        op["operationId"]: op
        for path, ops in doc["paths"].items()
        if path.startswith(URL)
        for op in ops.values()
    }
    assert {"conflictos_listar", "conflictos_resumen", "conflictos_detalle"} <= set(operaciones)
    assert "404" in operaciones["conflictos_detalle"]["responses"]
    pendientes = set().union(*(_referencias(op["responses"]) for op in operaciones.values()))
    vistos: set[str] = set()
    while pendientes:
        nombre = pendientes.pop()
        if nombre in vistos:
            continue
        vistos.add(nombre)
        esquema = esquemas[nombre]
        assert not set(SENSIBLES) & set(esquema.get("properties", {})), nombre
        pendientes |= _referencias(esquema)
    assert {"ConflictoOut", "ConflictoDetalleOut", "ResumenConflictosOut"} <= vistos
