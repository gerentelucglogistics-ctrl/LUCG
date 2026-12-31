"""API de la captura rápida (D-01 de 2.4; R30; ADR-027): «Nuevo envío» y sobrante con envío.

Los endpoints usan `sesion_lucg` (transacción externa que se revierte) por `api_lectura`; el Storage es
`storage_falso`. Permisos: `envios.capturar` (coordinador, superadministrador) para `/capturas` y
`envios.recibir` (además de `relaciones.ver`) para el sobrante con envío; externos y repartidor, 403.
"""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.idempotency import _hash
from app.modules.recepcion.esquemas import CapturaIn, RelacionOut
from tests.conftest import StorageFalso
from tests.fabricas import crear_usuario
from tests.recepcion.conftest import fila_csv, importar_relacion

URL_CAPTURAS = "/api/v1/capturas"
URL_RELACIONES = "/api/v1/relaciones"
PROBLEMA = "application/problem+json"
HORA = "2026-12-11T10:00:00-05:00"
Cabeceras = Callable[..., dict[str, str]]


@pytest.fixture
def api(api_lectura: TestClient, storage_falso: StorageFalso) -> TestClient:
    return api_lectura


@pytest.fixture
def cabeceras(emitir_token: Callable[..., str], sesion_lucg: Session) -> Cabeceras:
    """Token de un usuario nuevo con los roles dados e Idempotency-Key nueva (o la dada; None la omite)."""

    def _cabeceras(
        roles: list[str] | None = None,
        org_tipo: str = "lucg",
        org_id: uuid.UUID | None = None,
        clave: str | None = "",
    ) -> dict[str, str]:
        usuario = crear_usuario(sesion_lucg, roles or ["coordinador"], org_tipo=org_tipo, cuenta_id=org_id)
        h = {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}
        if clave is not None:
            h["Idempotency-Key"] = clave or str(uuid.uuid4())
        return h

    return _cabeceras


def _datos(**cambios: Any) -> dict[str, Any]:
    return {
        "bultos": 2,
        "destinatario": "Destinatario Prueba",
        "telefono": "3000000000",
        "direccion": "Calle 1",
        "municipio": "Apartadó",
        "hora_dispositivo": HORA,
        **cambios,
    }


def _captura(cuenta: uuid.UUID, **cambios: Any) -> dict[str, Any]:
    return {"cuenta_id": str(cuenta), "caja_aqui": True, **_datos(**cambios)}


def _problema(r: Any, status: int, codigo: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith(PROBLEMA)
    assert r.json()["title"] == codigo


def _sin_datos_personales(r: Any) -> None:
    for dato in ("Destinatario Prueba", "3000000000", "Calle 1"):
        assert dato not in r.text


def _envios(s: Session, cuenta: uuid.UUID) -> int:
    return int(
        s.execute(text("select count(*) from app.envios where cuenta_id = :c"), {"c": cuenta}).scalar_one()
    )


# --- POST /capturas («Nuevo envío») -------------------------------------------------------------------


def test_coordinador_captura_201_con_etiquetas(
    api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    r = api.post(URL_CAPTURAS, json=_captura(cuenta_directo), headers=cabeceras())
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    # Lo que lleva `precio` lo prueba `test_precio_captura.py`.
    campos = {"id", "guia_lucg", "relacion_id", "estado_operativo", "recibido", "bultos", "precio"}
    assert set(cuerpo) == campos
    assert (cuerpo["recibido"], cuerpo["estado_operativo"]) == (True, "RECIBIDO_BODEGA")
    guia = cuerpo["guia_lucg"]
    assert [b["codigo_etiqueta"] for b in cuerpo["bultos"]] == [f"{guia}-01", f"{guia}-02"]
    _sin_datos_personales(r)


def test_captura_misma_clave_mismo_envio(
    api: TestClient, sesion_lucg: Session, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    h = cabeceras()
    primera = api.post(URL_CAPTURAS, json=_captura(cuenta_directo), headers=h)
    otra_hora = _captura(cuenta_directo, hora_dispositivo="2026-12-11T10:03:00-05:00")
    segunda = api.post(URL_CAPTURAS, json=otra_hora, headers=h)
    assert (primera.status_code, segunda.status_code) == (201, 201), segunda.text
    assert segunda.json() == primera.json()
    assert _envios(sesion_lucg, cuenta_directo) == 1


@pytest.mark.parametrize(
    ("roles", "org_tipo"),
    [
        (["bodega"], "lucg"),
        (["repartidor"], "lucg"),
        (["administrador"], "cuenta"),
        (["operador"], "cuenta"),
    ],
)
def test_captura_sin_permiso_es_403(
    api: TestClient,
    sesion_lucg: Session,
    cabeceras: Cabeceras,
    cuenta_directo: uuid.UUID,
    roles: list[str],
    org_tipo: str,
) -> None:
    org_id = cuenta_directo if org_tipo == "cuenta" else None
    h = cabeceras(roles, org_tipo=org_tipo, org_id=org_id)
    assert api.post(URL_CAPTURAS, json=_captura(cuenta_directo), headers=h).status_code == 403
    assert _envios(sesion_lucg, cuenta_directo) == 0


def test_captura_sin_clave_es_400(api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID) -> None:
    r = api.post(URL_CAPTURAS, json=_captura(cuenta_directo), headers=cabeceras(clave=None))
    _problema(r, 400, "IDEMPOTENCY_KEY_REQUERIDA")


def test_captura_con_campo_extra_es_422(
    api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    r = api.post(URL_CAPTURAS, json=_captura(cuenta_directo, intruso="x"), headers=cabeceras())
    assert r.status_code == 422, r.text


def test_captura_con_peso_invalido_es_422_y_no_crea_nada(
    api: TestClient, sesion_lucg: Session, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    r = api.post(URL_CAPTURAS, json=_captura(cuenta_directo, peso="4.500"), headers=cabeceras())
    _problema(r, 422, "PESO_INVALIDO")
    assert "4.500" not in r.text
    assert _envios(sesion_lucg, cuenta_directo) == 0


def test_captura_misma_clave_con_otro_peso_es_conflicto(
    api: TestClient, sesion_lucg: Session, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    h = cabeceras()
    primera = api.post(URL_CAPTURAS, json=_captura(cuenta_directo, peso="7,2"), headers=h)
    assert primera.status_code == 201, primera.text
    r = api.post(URL_CAPTURAS, json=_captura(cuenta_directo, peso="8"), headers=h)
    _problema(r, 422, "IDEMPOTENCY_KEY_REUTILIZADA")
    assert _envios(sesion_lucg, cuenta_directo) == 1


def test_captura_sin_peso_guarda_la_huella_de_antes_del_campo(
    api: TestClient, sesion_lucg: Session, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    """Una captura enviada a la API anterior y reenviada a esta devuelve su envío, no un conflicto."""
    h, cuerpo = cabeceras(), _captura(cuenta_directo)
    assert api.post(URL_CAPTURAS, json=cuerpo, headers=h).status_code == 201
    sin_peso = CapturaIn.model_validate(cuerpo).model_dump(mode="json", exclude={"hora_dispositivo", "peso"})
    guardada = text("select hash_cuerpo from app.idempotencia where clave like '%:' || :k")
    assert sesion_lucg.execute(guardada, {"k": h["Idempotency-Key"]}).scalar_one() == _hash(sin_peso)


def test_captura_cuenta_imile_es_409(api: TestClient, cabeceras: Cabeceras, cuenta_imile: uuid.UUID) -> None:
    _problema(
        api.post(URL_CAPTURAS, json=_captura(cuenta_imile), headers=cabeceras()), 409, "CUENTA_CON_CONECTOR"
    )


def test_captura_ocasional_sin_remitente_es_422(
    api: TestClient, cabeceras: Cabeceras, cuenta_ocasional: uuid.UUID
) -> None:
    r = api.post(URL_CAPTURAS, json=_captura(cuenta_ocasional), headers=cabeceras())
    _problema(r, 422, "REMITENTE_OBLIGATORIO")
    _sin_datos_personales(r)


# --- POST /relaciones/{r}/sobrantes/{n}/envio (sobrante con envío) -------------------------------------


@pytest.fixture
def relacion(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> RelacionOut:
    return importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("A1"))


def _sobrante(api: TestClient, relacion_id: uuid.UUID, h: dict[str, str]) -> uuid.UUID:
    r = api.post(f"{URL_RELACIONES}/{relacion_id}/sobrantes", json={"codigo": "AJENO-1"}, headers=h)
    assert r.status_code == 201, r.text
    return uuid.UUID(r.json()["id"])


def _url_envio(relacion_id: uuid.UUID, novedad_id: uuid.UUID) -> str:
    return f"{URL_RELACIONES}/{relacion_id}/sobrantes/{novedad_id}/envio"


def test_bodega_convierte_el_sobrante_en_envio_201(
    api: TestClient, sesion_lucg: Session, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    novedad = _sobrante(api, relacion.id, cabeceras(["bodega"]))
    h = cabeceras(["bodega"])
    r = api.post(_url_envio(relacion.id, novedad), json=_datos(), headers=h)
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert (cuerpo["relacion_id"], cuerpo["recibido"]) == (str(relacion.id), True)
    assert len(cuerpo["bultos"]) == 2
    _sin_datos_personales(r)
    otra_vez = api.post(_url_envio(relacion.id, novedad), json=_datos(), headers=h)
    assert (otra_vez.status_code, otra_vez.json()) == (201, cuerpo)
    envio_de_la_novedad = sesion_lucg.execute(
        text("select envio_id from app.recepcion_novedades where id = :n"), {"n": novedad}
    ).scalar_one()
    assert str(envio_de_la_novedad) == cuerpo["id"]


@pytest.mark.parametrize(
    ("roles", "org_tipo"),
    [(["repartidor"], "lucg"), (["administrador"], "cuenta"), (["operador"], "cuenta")],
)
def test_sobrante_con_envio_sin_permiso_es_403(
    api: TestClient,
    relacion: RelacionOut,
    cabeceras: Cabeceras,
    cuenta_directo: uuid.UUID,
    roles: list[str],
    org_tipo: str,
) -> None:
    novedad = _sobrante(api, relacion.id, cabeceras(["bodega"]))
    org_id = cuenta_directo if org_tipo == "cuenta" else None
    h = cabeceras(roles, org_tipo=org_tipo, org_id=org_id)
    assert api.post(_url_envio(relacion.id, novedad), json=_datos(), headers=h).status_code == 403


def test_sobrante_con_envio_sin_clave_o_con_campo_extra(
    api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    novedad = _sobrante(api, relacion.id, cabeceras(["bodega"]))
    sin_clave = api.post(
        _url_envio(relacion.id, novedad), json=_datos(), headers=cabeceras(["bodega"], clave=None)
    )
    _problema(sin_clave, 400, "IDEMPOTENCY_KEY_REQUERIDA")
    extra = api.post(
        _url_envio(relacion.id, novedad),
        json=_datos(cuenta_id=str(uuid.uuid4())),
        headers=cabeceras(["bodega"]),
    )
    assert extra.status_code == 422, extra.text
