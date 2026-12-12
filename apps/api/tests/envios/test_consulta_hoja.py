"""Hoja vigente de cada bulto en el detalle del envío (R34: el historial conserva el vehículo; ADR-029 §2).

GET /api/v1/envios/{id} devuelve en cada bulto `hoja_ruta` con id, número, fecha, nombre del repartidor y
placa del vehículo, o null si no tiene. La vista de cuenta nunca la ve (T-3.1-16).
"""

import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.envios.consulta import obtener_envio
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    Actores,
    HojaPrueba,
    crear_hoja_ruta,
    de_usuario,
    envio_dos_bultos,
    hoja_de,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    zona_de_catalogo,
)
from tests.fabricas import crear_actor, crear_cuenta

_T = TipoEvento


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def interno(cabeceras_lectura: Callable[..., dict[str, str]]) -> dict[str, str]:
    return cabeceras_lectura(["coordinador"])


def _envio_con_hoja(s: Session, actores: Actores, hoja: HojaPrueba, cuenta: uuid.UUID) -> uuid.UUID:
    """Dos bultos clasificados; el primero asignado a `hoja` y recibido por el repartidor."""
    envio, bultos = envio_dos_bultos(s, cuenta)
    zona = zona_de_catalogo(s)
    registrar_evento(
        s, de_usuario(actores, _T.CLASIFICADO, envio_id=envio, payload=payload_bodega(_T.CLASIFICADO, zona))
    )
    asignado = payload_rutas(_T.ASIGNADO, hoja)
    registrar_evento(
        s, de_usuario(actores, _T.ASIGNADO, envio_id=envio, bulto_id=bultos[0], payload=asignado)
    )
    recibe = nuevo_evento(
        _T.CUSTODIA_REPARTIDOR,
        ActorTipo.USUARIO,
        actor_id=actores["repartidor"],
        envio_id=envio,
        bulto_id=bultos[0],
        payload=payload_rutas(_T.CUSTODIA_REPARTIDOR, hoja),
    )
    registrar_evento(s, recibe)
    return envio


def test_detalle_con_hoja_vigente_por_bulto(
    api_lectura: TestClient, sesion_lucg: Session, interno: dict[str, str], actores: Actores
) -> None:
    hoja = crear_hoja_ruta(sesion_lucg, actores["repartidor"])
    envio = _envio_con_hoja(sesion_lucg, actores, hoja, crear_cuenta(sesion_lucg))
    r = api_lectura.get(f"/api/v1/envios/{envio}", headers=interno)
    assert r.status_code == 200, r.text
    bultos = r.json()["bultos"]
    assert bultos[0]["hoja_ruta"] == {
        "id": str(hoja.id),
        "numero": hoja.numero,
        "fecha": hoja.fecha.isoformat(),
        "repartidor_nombre": hoja.repartidor_nombre,
        "vehiculo_placa": hoja.vehiculo_placa,
    }
    assert bultos[0]["estado"] == "EN_PODER_REPARTIDOR"
    assert bultos[1]["hoja_ruta"] is None


def test_detalle_sin_hoja_da_null(
    api_lectura: TestClient, sesion_lucg: Session, interno: dict[str, str]
) -> None:
    envio, _ = envio_dos_bultos(sesion_lucg, crear_cuenta(sesion_lucg))
    r = api_lectura.get(f"/api/v1/envios/{envio}", headers=interno)
    assert r.status_code == 200, r.text
    assert [b["hoja_ruta"] for b in r.json()["bultos"]] == [None, None]


def test_detalle_de_cuenta_no_ve_la_hoja(
    api_lectura: TestClient,
    sesion_lucg: Session,
    cabeceras_lectura: Callable[..., dict[str, str]],
    actores: Actores,
) -> None:
    """T-3.1-16: la hoja (repartidor y placa) es interna; para la cuenta dueña del envío es null."""
    cuenta = crear_cuenta(sesion_lucg)
    hoja = crear_hoja_ruta(sesion_lucg, actores["repartidor"])
    envio = _envio_con_hoja(sesion_lucg, actores, hoja, cuenta)
    cabeceras = cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=cuenta)
    r = api_lectura.get(f"/api/v1/envios/{envio}", headers=cabeceras)
    assert r.status_code == 200, r.text
    assert [b["hoja_ruta"] for b in r.json()["bultos"]] == [None, None]
    assert hoja.vehiculo_placa not in r.text and hoja.repartidor_nombre not in r.text


_CLAVES_DE_RUTA = {"hoja_ruta_id", "vehiculo_id", "repartidor_id", "entrega_repartidor_id"}


def test_detalle_de_cuenta_sin_ids_de_ruta_en_los_payloads(
    api_lectura: TestClient,
    sesion_lucg: Session,
    cabeceras_lectura: Callable[..., dict[str, str]],
    actores: Actores,
) -> None:
    """CR-01 (revisión 3.1): ASIGNADO, CUSTODIA_REPARTIDOR y TRANSFERENCIA llevan ids internos de LUCG (hoja,
    vehículo, ficha y usuario del repartidor, ADR-029 §1 y §3); la cuenta dueña no los ve en ningún payload.
    La vista interna sí."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    hoja = crear_hoja_ruta(s, actores["repartidor"])
    envio = _envio_con_hoja(s, actores, hoja, cuenta)
    bulto = obtener_envio(s, envio)["bultos"][0]["id"]
    otro = crear_actor(s, "repartidor")
    hoja_otro = hoja_de(s, otro)
    transferencia = nuevo_evento(
        _T.TRANSFERENCIA,
        ActorTipo.USUARIO,
        actor_id=otro,
        envio_id=envio,
        bulto_id=uuid.UUID(bulto),
        payload=payload_rutas(_T.TRANSFERENCIA, hoja_otro, entrega=actores["repartidor"]),
    )
    registrar_evento(s, transferencia)

    interna = obtener_envio(s, envio)
    tipos = {ev["tipo"] for ev in interna["eventos"] if _CLAVES_DE_RUTA & set(ev["payload"])}
    assert tipos == {"ASIGNADO", "CUSTODIA_REPARTIDOR", "TRANSFERENCIA"}

    cabeceras = cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=cuenta)
    r = api_lectura.get(f"/api/v1/envios/{envio}", headers=cabeceras)
    assert r.status_code == 200, r.text
    for ev in r.json()["eventos"]:
        assert not _CLAVES_DE_RUTA & set(ev["payload"]), ev["tipo"]
    for valor in (hoja.id, hoja.vehiculo_id, hoja.repartidor_ficha_id, hoja_otro.id, actores["repartidor"]):
        assert str(valor) not in r.text


def test_obtener_envio_de_cuenta_anula_la_hoja(sesion_lucg: Session, actores: Actores) -> None:
    """La vista reducida anula la hoja aunque la consulta la traiga (lectura interna, `interno=False`)."""
    hoja = crear_hoja_ruta(sesion_lucg, actores["repartidor"])
    envio = _envio_con_hoja(sesion_lucg, actores, hoja, crear_cuenta(sesion_lucg))
    assert obtener_envio(sesion_lucg, envio)["bultos"][0]["hoja_ruta"]["id"] == str(hoja.id)
    reducida = obtener_envio(sesion_lucg, envio, interno=False)
    assert [b["hoja_ruta"] for b in reducida["bultos"]] == [None, None]
