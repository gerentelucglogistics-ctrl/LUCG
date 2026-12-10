"""API de la sesión de recepción: lecturas, sobrantes, fotos, anulaciones y estado (R31; D-05, D-07..D-10).

Los endpoints usan `sesion_lucg` (transacción externa que se revierte) por `api_lectura`; el Storage es
`storage_falso`.
"""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.recepcion.esquemas import RelacionOut
from tests.conftest import StorageFalso
from tests.fabricas import crear_usuario
from tests.recepcion.conftest import JPEG, fila_csv, importar_relacion, poner_foto

URL = "/api/v1/relaciones"
PROBLEMA = "application/problem+json"
HORA = "2026-12-09T14:30:00-05:00"
Cabeceras = Callable[..., dict[str, str]]


@pytest.fixture
def api(api_lectura: TestClient, storage_falso: StorageFalso) -> TestClient:
    return api_lectura


@pytest.fixture
def relacion(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> RelacionOut:
    """Relación ABIERTA: A1 con un bulto y A2 con dos bultos."""
    return importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("A1"), fila_csv("A2", 2)
    )


@pytest.fixture
def cabeceras(emitir_token: Callable[..., str], sesion_lucg: Session) -> Cabeceras:
    """Token de un usuario nuevo con los roles dados e Idempotency-Key nueva (o la dada; None la omite)."""

    def _cabeceras(
        roles: list[str] | None = None,
        org_tipo: str = "lucg",
        org_id: uuid.UUID | None = None,
        clave: str | None = "",
    ) -> dict[str, str]:
        usuario = crear_usuario(sesion_lucg, roles or ["bodega"], org_tipo=org_tipo, cuenta_id=org_id)
        h = {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}
        if clave is not None:
            h["Idempotency-Key"] = clave or str(uuid.uuid4())
        return h

    return _cabeceras


def _problema(r: Any, status: int, codigo: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith(PROBLEMA)
    assert r.json()["title"] == codigo


def _leer(api: TestClient, relacion_id: uuid.UUID, h: dict[str, str], codigo: str, **extra: Any) -> Any:
    return api.post(
        f"{URL}/{relacion_id}/lecturas", json={"codigo": codigo, "hora_dispositivo": HORA, **extra}, headers=h
    )


def _contar(s: Session, cuenta: uuid.UUID, tipo: str) -> int:
    return int(
        s.execute(
            text("select count(*) from app.eventos where cuenta_id = :c and tipo::text = :t"),
            {"c": cuenta, "t": tipo},
        ).scalar_one()
    )


# --- lecturas ----------------------------------------------------------------------------------------


def test_lectura_de_bodega_recibe_y_devuelve_avance(
    api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    r = _leer(api, relacion.id, cabeceras(), "A2")
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["resultado"] == "RECIBIDO"
    assert cuerpo["codigo_bulto"] == "A2#1"
    assert cuerpo["posicion"] == "1 de 2"
    assert cuerpo["avance"] == {"esperados": 3, "recibidos": 1, "faltantes": 2, "sobrantes": 0, "danados": 0}


def test_lectura_sin_clave_es_400(api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras) -> None:
    _problema(_leer(api, relacion.id, cabeceras(clave=None), "A1"), 400, "IDEMPOTENCY_KEY_REQUERIDA")


def test_lectura_de_administrador_de_cuenta_es_403(
    api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    h = cabeceras(["administrador"], org_tipo="cuenta", org_id=cuenta_directo)
    assert _leer(api, relacion.id, h, "A1").status_code == 403


def test_lectura_misma_clave_misma_respuesta_sin_otro_evento(
    api: TestClient,
    sesion_lucg: Session,
    relacion: RelacionOut,
    cabeceras: Cabeceras,
    cuenta_directo: uuid.UUID,
) -> None:
    h = cabeceras()
    primera = _leer(api, relacion.id, h, "A2")
    segunda = _leer(api, relacion.id, h, "A2")
    assert primera.status_code == segunda.status_code == 200
    assert segunda.json() == primera.json()
    assert _contar(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO") == 1


def test_lectura_invalida_es_422(api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras) -> None:
    assert _leer(api, relacion.id, cabeceras(), "   ").status_code == 422
    assert _leer(api, relacion.id, cabeceras(), "A1", otro="x").status_code == 422
    sin_zona = api.post(
        f"{URL}/{relacion.id}/lecturas",
        json={"codigo": "A1", "hora_dispositivo": "2026-12-09T14:30:00"},
        headers=cabeceras(),
    )
    assert sin_zona.status_code == 422


def test_lectura_danado_sin_foto_es_foto_obligatoria(
    api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    r = _leer(api, relacion.id, cabeceras(), "A1", danado={"causa": "DANO", "origen": "EXTERNO"})
    _problema(r, 422, "FOTO_OBLIGATORIA")


def test_lectura_en_relacion_inexistente_es_404(api: TestClient, cabeceras: Cabeceras) -> None:
    _problema(_leer(api, uuid.uuid4(), cabeceras(), "A1"), 404, "RELACION_NO_ENCONTRADA")


# --- sobrantes ---------------------------------------------------------------------------------------


def test_sobrante_201_y_estado_de_la_recepcion(
    api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    _leer(api, relacion.id, cabeceras(), "A1")
    r = api.post(
        f"{URL}/{relacion.id}/sobrantes",
        json={"codigo": " EXTRA-9 ", "observacion": "Sin rótulo"},
        headers=cabeceras(),
    )
    assert r.status_code == 201, r.text
    assert r.json()["codigo_leido"] == "EXTRA-9"
    assert r.json()["avance"]["sobrantes"] == 1

    estado = api.get(f"{URL}/{relacion.id}/recepcion", headers=cabeceras(clave=None))
    assert estado.status_code == 200, estado.text
    cuerpo = estado.json()
    assert cuerpo["relacion"]["estado"] == "EN_RECEPCION"
    assert cuerpo["avance"]["recibidos"] == 1
    assert [lec["codigo_bulto"] for lec in cuerpo["lecturas"]] == ["A1"]
    assert [s["codigo_leido"] for s in cuerpo["sobrantes"]] == ["EXTRA-9"]


def test_sobrante_repetido_con_otra_clave_no_duplica(
    api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    """Compuerta H2: el mismo código fuera de acta devuelve el sobrante ya registrado (201, mismo id)."""
    url = f"{URL}/{relacion.id}/sobrantes"
    primero = api.post(url, json={"codigo": "EXTRA-9"}, headers=cabeceras())
    segundo = api.post(url, json={"codigo": "EXTRA-9"}, headers=cabeceras())
    assert (primero.status_code, segundo.status_code) == (201, 201), segundo.text
    assert primero.json()["ya_registrado"] is False
    assert segundo.json()["ya_registrado"] is True
    assert segundo.json()["id"] == primero.json()["id"]
    assert segundo.json()["avance"]["sobrantes"] == 1


def test_sobrante_sin_clave_es_400(api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras) -> None:
    r = api.post(f"{URL}/{relacion.id}/sobrantes", json={"codigo": "X"}, headers=cabeceras(clave=None))
    _problema(r, 400, "IDEMPOTENCY_KEY_REQUERIDA")


# --- fotos -------------------------------------------------------------------------------------------


def _subir(api: TestClient, relacion_id: uuid.UUID, h: dict[str, str], datos: bytes) -> Any:
    return api.post(
        f"{URL}/{relacion_id}/fotos", files={"archivo": ("foto.jpg", datos, "image/jpeg")}, headers=h
    )


def test_fotos_jpeg_201_mismo_id_y_rechazos(
    api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    h = cabeceras(clave=None)
    datos = JPEG + b"foto-api"
    primera = _subir(api, relacion.id, h, datos)
    assert primera.status_code == 201, primera.text
    assert _subir(api, relacion.id, h, datos).json() == primera.json()

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 60
    _problema(_subir(api, relacion.id, h, png), 422, "FOTO_INVALIDA")
    _problema(_subir(api, relacion.id, h, JPEG + b"\x00" * 600 * 1024), 413, "FOTO_DEMASIADO_GRANDE")


def test_fotos_de_administrador_de_cuenta_es_403(
    api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    h = cabeceras(["administrador"], org_tipo="cuenta", org_id=cuenta_directo, clave=None)
    assert _subir(api, relacion.id, h, JPEG).status_code == 403


def test_url_de_foto_solo_si_la_relacion_la_referencia(
    api: TestClient,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cabeceras: Cabeceras,
    cuenta_directo: uuid.UUID,
) -> None:
    referenciada = poner_foto(storage_falso, cuenta_directo)
    suelta = poner_foto(storage_falso, cuenta_directo)
    dano = {"causa": "DANO", "origen": "LUCG", "foto_id": referenciada}
    assert _leer(api, relacion.id, cabeceras(), "A1", danado=dano).status_code == 200

    h = cabeceras(clave=None)
    r = api.get(f"{URL}/{relacion.id}/fotos/{referenciada}/url", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["expira_en_segundos"] == 300
    assert referenciada in r.json()["url"]
    _problema(api.get(f"{URL}/{relacion.id}/fotos/{suelta}/url", headers=h), 404, "FOTO_NO_ENCONTRADA")
    assert api.get(f"{URL}/{relacion.id}/fotos/no-es-sha/url", headers=h).status_code == 422


# --- anulaciones -------------------------------------------------------------------------------------


def test_anulaciones_bodega_403_coordinador_201_e_idempotente(
    api: TestClient,
    sesion_lucg: Session,
    relacion: RelacionOut,
    cabeceras: Cabeceras,
    cuenta_directo: uuid.UUID,
) -> None:
    bulto_id = _leer(api, relacion.id, cabeceras(), "A1").json()["bulto_id"]
    cuerpo = {"bulto_id": bulto_id, "motivo": "Lectura repetida"}
    url = f"{URL}/{relacion.id}/anulaciones"

    assert api.post(url, json=cuerpo, headers=cabeceras()).status_code == 403

    h = cabeceras(["coordinador"])
    primera = api.post(url, json=cuerpo, headers=h)
    assert primera.status_code == 201, primera.text
    assert primera.json()["bulto_id"] == bulto_id
    assert primera.json()["avance"]["recibidos"] == 0
    segunda = api.post(url, json=cuerpo, headers=h)
    assert segunda.status_code == 201
    assert segunda.json()["evento_id"] == primera.json()["evento_id"]
    assert _contar(sesion_lucg, cuenta_directo, "CORRECCION") == 1
    _problema(api.post(url, json=cuerpo, headers=cabeceras(["coordinador"])), 409, "LECTURA_NO_ANULABLE")
