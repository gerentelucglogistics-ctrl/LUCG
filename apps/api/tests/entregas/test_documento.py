"""El documento del receptor no sale por ninguna vía de lectura (fase 3.3; D-10, Pitfall 3; ADR-031 §6;
T-3.3-42, T-3.3-43).

Una ENTREGA real por la cola (`POST /sync/eventos`) siembra el documento en el payload del INTENTO_EXITOSO;
`GET /envios/{id}` (vista interna y de cuenta), `GET /envios/{id}/custodia`, `/seguimiento/...` y
`/hojas-ruta/mia/descarga` no lo devuelven ni traen la clave. Solo `/envios/{id}/entregas` lo muestra, y
enmascarado (plan 10).
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.consulta import PAYLOAD_PRUEBA, PAYLOAD_SENSIBLE, sin_prueba, sin_sensibles
from tests.entregas.conftest import (  # noqa: F401 (fixtures de pytest)
    EnPoder,
    EntregaLista,
    FabricaEntrega,
    Salida,
    en_poder,
    entrega_lista,
    registrar_salida,
)
from tests.sync.conftest import contexto_coordinador, enviar, item, lote, resultados

DOCUMENTO = "98765432"
SENSIBLES = ("receptor_documento", "receptor_documento_tipo")
PRUEBA = ("receptor_tipo", "receptor_nombre", "observaciones", "evidencias", "gps", "ubicacion_falta")
#: La nota de la novedad (fase 3.4, Hallazgo 5) también es parte de la prueba.
NOTA = ("nota",)


@pytest.fixture
def entregado(
    api: TestClient,
    sesion_lucg: Session,
    telefono_registrado: Callable[[str], dict[str, str]],
    entrega_lista: FabricaEntrega,  # noqa: F811
) -> tuple[EntregaLista, dict[str, str]]:
    """Envío de un bulto entregado por la app con el documento sembrado; devuelve también las cabeceras del
    teléfono del repartidor A."""
    tel = telefono_registrado("repartidor_a")
    lista = entrega_lista(bultos=1)
    payload: dict[str, Any] = {
        "envio_id": str(lista.envio_id),
        "bultos": [str(b) for b in lista.bultos],
        "receptor": {
            "tipo": "DESTINATARIO",
            "nombre": "Ana Pérez",
            "documento_tipo": "CC",
            "documento": DOCUMENTO,
        },
        "observaciones": "Portón azul",
        "evidencias": [{"id": str(uuid.uuid4()), "clase": "FOTO", "sha256": "a" * 64, "bytes": 2048}],
        "ubicacion": {"lat": 7.88, "lon": -76.63, "precision_m": 10, "hora": datetime.now(UTC).isoformat()},
    }
    i = item(tipo="ENTREGA", payload=payload).model_dump(mode="json")
    assert resultados(enviar(api, tel, lote([i]))) == [("aceptado", None)]
    contexto_coordinador(sesion_lucg)
    guardado = sesion_lucg.execute(
        text("select payload from app.eventos where envio_id = :e and tipo = 'INTENTO_EXITOSO'"),
        {"e": lista.envio_id},
    ).scalar_one()
    assert guardado["receptor_documento"] == DOCUMENTO  # el documento sí se guarda (D-10)
    return lista, tel


def _sin_documento(texto: str) -> None:
    assert DOCUMENTO not in texto
    assert not any(clave in texto for clave in SENSIBLES)


def _intento(cuerpo: dict[str, Any]) -> dict[str, Any]:
    [ev] = [ev for ev in cuerpo["eventos"] if ev["tipo"] == "INTENTO_EXITOSO"]
    return ev


@pytest.mark.parametrize("rol", ["coordinador", "bodega", "repartidor"])
def test_detalle_interno_sin_prueba_de_entrega(
    api: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    entregado: tuple[EntregaLista, dict[str, str]],
    rol: str,
) -> None:
    """WR-06 (A7, ADR-031 §6): ningún rol con `envios.ver` ve en `/envios/{id}` quién recibió, las notas, las
    evidencias ni el GPS; solo `entrega_id` como enlace a `/entregas` ({S, C})."""
    lista, _ = entregado
    r = api.get(f"/api/v1/envios/{lista.envio_id}", headers=cabeceras_lectura([rol]))
    assert r.status_code == 200, r.text
    _sin_documento(r.text)
    assert "Ana Pérez" not in r.text and "Portón azul" not in r.text
    payload = _intento(r.json())["payload"]
    assert not set(PRUEBA) & set(payload)
    assert set(payload) >= {"entrega_id", "hoja_ruta_id"}


def test_detalle_de_cuenta_sin_prueba_de_entrega(
    api: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    entregado: tuple[EntregaLista, dict[str, str]],
) -> None:
    lista, _ = entregado
    h = cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=lista.cuenta_id)
    r = api.get(f"/api/v1/envios/{lista.envio_id}", headers=h)
    assert r.status_code == 200, r.text
    _sin_documento(r.text)
    assert "Ana Pérez" not in r.text and "Portón azul" not in r.text
    payload = _intento(r.json())["payload"]
    assert not (set(PRUEBA) | {"entrega_id"}) & set(payload)


def test_sin_prueba_solo_en_la_entrega() -> None:
    """Las claves de la prueba solo se quitan del INTENTO_EXITOSO y del INTENTO_FALLIDO (Hallazgo 5): las
    observaciones de otro evento siguen."""
    assert set(PAYLOAD_PRUEBA) == set(PRUEBA) | set(NOTA)
    payload = {**dict.fromkeys(PRUEBA, "x"), **dict.fromkeys(SENSIBLES, "x"), "entrega_id": "e", "n": 1}
    assert sin_prueba("INTENTO_EXITOSO", payload) == {"entrega_id": "e", "n": 1}
    fallido = {"causa": "AUSENTE", "nota": "x", "evidencias": [], "gps": {}, "novedad_id": "n"}
    assert sin_prueba("INTENTO_FALLIDO", fallido) == {"causa": "AUSENTE", "novedad_id": "n"}
    assert sin_prueba("DESBLOQUEADO", {"observaciones": "ok", "receptor_documento": "x"}) == {
        "observaciones": "ok"
    }


@pytest.mark.parametrize("org_tipo", ["lucg", "cuenta"])
def test_custodia_sin_documento(
    api: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    entregado: tuple[EntregaLista, dict[str, str]],
    org_tipo: str,
) -> None:
    lista, _ = entregado
    h = (
        cabeceras_lectura(["coordinador"])
        if org_tipo == "lucg"
        else cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=lista.cuenta_id)
    )
    r = api.get(f"/api/v1/envios/{lista.envio_id}/custodia", headers=h)
    assert r.status_code == 200, r.text
    _sin_documento(r.text)
    assert r.json()["envio"][-1]["evento_tipo"] == "INTENTO_EXITOSO"


@pytest.mark.parametrize("ruta", ["resumen", "pendientes", "vencimientos"])
def test_seguimiento_sin_documento(
    api: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    sesion_lucg: Session,
    entregado: tuple[EntregaLista, dict[str, str]],
    ruta: str,
) -> None:
    lista, _ = entregado
    # El seguimiento solo responde a cuentas con conector (3.5.1) y la de `entrega_lista` es DIRECTO.
    contexto_coordinador(sesion_lucg)
    sesion_lucg.execute(
        text("update app.cuentas set tipo = 'ALIADO', nombre = :n where id = :c"),
        {"n": f"IMILE {uuid.uuid4().hex[:8]}", "c": lista.cuenta_id},
    )
    h = cabeceras_lectura(["coordinador"])
    r = api.get(f"/api/v1/seguimiento/{ruta}", params={"cuenta_id": str(lista.cuenta_id)}, headers=h)
    assert r.status_code == 200, r.text
    _sin_documento(r.text)


def test_descarga_de_la_ruta_sin_receptor(
    api: TestClient, entregado: tuple[EntregaLista, dict[str, str]]
) -> None:
    lista, tel = entregado
    r = api.get("/api/v1/hojas-ruta/mia/descarga", headers=tel)
    assert r.status_code == 200, r.text
    assert any(p["envio_id"] == str(lista.envio_id) for p in r.json()["paradas"])
    assert DOCUMENTO not in r.text and "Ana Pérez" not in r.text
    assert '"receptor_' not in r.text


def test_sin_sensibles_solo_quita_el_documento() -> None:
    assert set(PAYLOAD_SENSIBLE) == set(SENSIBLES)
    payload = {"receptor_tipo": "FAMILIAR", "receptor_nombre": "B", **dict.fromkeys(SENSIBLES, "x"), "n": 1}
    assert sin_sensibles(payload) == {"receptor_tipo": "FAMILIAR", "receptor_nombre": "B", "n": 1}
