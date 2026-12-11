"""API de etiquetas: POST /api/v1/etiquetas responde PDF inline no-store con `etiquetas.imprimir`
(D-09, regla 6).

Usa `api_lectura` (la ruta corre en `sesion_lucg`, que se revierte) y `storage_falso` para importar la
relación.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.recepcion.esquemas import RelacionOut
from tests.conftest import StorageFalso
from tests.etiquetas.conftest import leer_etiquetas
from tests.fabricas import crear_usuario
from tests.recepcion.conftest import fila_csv, importar_relacion

URL = "/api/v1/etiquetas"
PROBLEMA = "application/problem+json"
Cabeceras = Callable[..., dict[str, str]]


@pytest.fixture
def relacion(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_etiquetas: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> RelacionOut:
    """Relación ABIERTA: E1 con dos bultos sin código."""
    return importar_relacion(sesion_lucg, usuario_coordinador, cuenta_etiquetas, fila_csv("E1", 2))


@pytest.fixture
def cabeceras(emitir_token: Callable[..., str], sesion_lucg: Session) -> Cabeceras:
    """Token de un usuario nuevo con un rol e Idempotency-Key nueva (None la omite)."""

    def _cabeceras(
        rol: str = "bodega", org_id: uuid.UUID | None = None, clave: str | None = ""
    ) -> dict[str, str]:
        org_tipo = "cuenta" if org_id is not None else "lucg"
        usuario = crear_usuario(sesion_lucg, [rol], org_tipo=org_tipo, cuenta_id=org_id)
        h = {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}
        if clave is not None:
            h["Idempotency-Key"] = clave or str(uuid.uuid4())
        return h

    return _cabeceras


def _problema(r: Any, status: int, codigo: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith(PROBLEMA)
    assert r.json()["title"] == codigo


@pytest.mark.parametrize("rol", ["coordinador", "bodega", "superadministrador"])
def test_internos_reciben_el_pdf_inline_no_store(
    api_lectura: TestClient, relacion: RelacionOut, cabeceras: Cabeceras, rol: str
) -> None:
    r = api_lectura.post(URL, json={"relacion_id": str(relacion.id)}, headers=cabeceras(rol))

    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert "no-store" in r.headers["cache-control"]
    assert r.headers["content-disposition"].startswith("inline")
    paginas = leer_etiquetas(r.content, 203)
    assert len(paginas) == 2
    assert all({f for f, _ in leidos} >= {"Code128", "QRCode"} for leidos in paginas)


def test_misma_clave_mismos_bytes(
    api_lectura: TestClient, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    h = cabeceras("coordinador")
    primero = api_lectura.post(URL, json={"relacion_id": str(relacion.id)}, headers=h)
    segundo = api_lectura.post(URL, json={"relacion_id": str(relacion.id)}, headers=h)

    assert primero.status_code == segundo.status_code == 200
    assert segundo.content == primero.content


def test_sin_idempotency_key_es_400(
    api_lectura: TestClient, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    r = api_lectura.post(URL, json={"relacion_id": str(relacion.id)}, headers=cabeceras(clave=None))
    _problema(r, 400, "IDEMPOTENCY_KEY_REQUERIDA")


def test_repartidor_es_403(api_lectura: TestClient, relacion: RelacionOut, cabeceras: Cabeceras) -> None:
    r = api_lectura.post(URL, json={"relacion_id": str(relacion.id)}, headers=cabeceras("repartidor"))
    assert r.status_code == 403


@pytest.mark.parametrize("rol", ["administrador", "operador"])
def test_externos_son_403(
    api_lectura: TestClient,
    relacion: RelacionOut,
    cabeceras: Cabeceras,
    cuenta_etiquetas: uuid.UUID,
    rol: str,
) -> None:
    h = cabeceras(rol, org_id=cuenta_etiquetas)
    r = api_lectura.post(URL, json={"relacion_id": str(relacion.id)}, headers=h)
    assert r.status_code == 403


def test_envio_imile_es_409(
    api_lectura: TestClient, sesion_lucg: Session, cuenta_imile: uuid.UUID, cabeceras: Cabeceras
) -> None:
    envio = sesion_lucg.execute(
        text("insert into app.envios (cuenta_id) values (:c) returning id"), {"c": cuenta_imile}
    ).scalar_one()
    r = api_lectura.post(URL, json={"envio_id": str(envio)}, headers=cabeceras("coordinador"))
    _problema(r, 409, "CUENTA_CON_CONECTOR")


def test_envio_y_relacion_a_la_vez_es_422(
    api_lectura: TestClient, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    cuerpo = {"envio_id": str(uuid.uuid4()), "relacion_id": str(relacion.id)}
    r = api_lectura.post(URL, json=cuerpo, headers=cabeceras())
    assert r.status_code == 422
