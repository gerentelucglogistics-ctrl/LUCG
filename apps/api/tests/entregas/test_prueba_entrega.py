"""Prueba de entrega para la consola: `GET /api/v1/envios/{id}/entregas` (fase 3.3; D-03, D-04, D-10, D-20;
ADR-031 §7, §8; T-3.3-38, T-3.3-39).

Las entregas se registran por el manejador de la cola (`entregar`) y las evidencias se suben con el servicio
sobre `storage_falso`; la consulta se hace por HTTP con el coordinador.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.entregas import evidencias
from app.modules.entregas.consulta import enmascarar_documento
from tests.conftest import StorageFalso
from tests.entregas.conftest import (  # noqa: F401 (fixtures de pytest)
    EntregaLista,
    FabricaEntrega,
    en_poder,
    entrega_lista,
    entregar,
    registrar_salida,
)
from tests.sync.conftest import Cabeceras, Contexto

URL = "/api/v1/envios/{}/entregas"
DOCUMENTO = "12345678"


@pytest.fixture
def lista(entrega_lista: FabricaEntrega) -> EntregaLista:  # noqa: F811
    return entrega_lista(bultos=2)


def _consultar(api: TestClient, cabeceras: Cabeceras, envio_id: uuid.UUID, rol: str = "coordinador") -> Any:
    r = api.get(URL.format(envio_id), headers=cabeceras(rol, clave=None))
    assert r.status_code == 200, r.text
    assert DOCUMENTO not in r.text  # D-10: el número completo nunca sale
    return r.json()


def _ubicacion(precision: float) -> dict[str, Any]:
    return {"lat": 7.8839, "lon": -76.6273, "precision_m": precision, "hora": datetime.now(UTC).isoformat()}


def test_entrega_completa_con_foto_subida_y_firma_pendiente(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    lista: EntregaLista,
    contexto: Contexto,
    storage_falso: StorageFalso,
) -> None:
    e = entregar(
        sesion_lucg, contexto(hoja=None), lista, clases=("FOTO", "FIRMA"), observaciones="Portón azul"
    )
    (foto,) = e.de_clase("FOTO")
    evidencias.subir(sesion_lucg, evidencia_id=foto, usuario_id=lista.actor, datos=e.archivos[foto][1])

    (p,) = _consultar(api, cabeceras, lista.envio_id)
    assert p["entrega_id"] == str(e.entrega_id)
    assert sorted(p["bultos"]) == sorted(str(b) for b in lista.bultos)
    assert (p["receptor_tipo"], p["receptor_nombre"]) == ("DESTINATARIO", "Ana Pérez")
    assert p["receptor_tipo_nombre"]
    assert p["documento"] == "CC ••••5678"
    assert p["observaciones"] == "Portón azul"
    assert p["mapa"] == "https://www.google.com/maps/search/?api=1&query=7.8839%2C-76.6273"
    assert (p["precision_m"], p["marca_ubicacion"]) == (12, None)
    assert p["hora"] and p["hora_dispositivo"]
    subida, pendiente = p["evidencias"]
    assert (subida["id"], subida["clase"], subida["subida"]) == (str(foto), "FOTO", True)
    assert subida["url"].endswith("?token=firma-falsa") and subida["expira_en_segundos"] == 300
    assert (pendiente["clase"], pendiente["subida"], pendiente["url"]) == ("FIRMA", False, None)
    assert p["evidencias_pendientes"] == 1


def test_precision_baja(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    entregar(sesion_lucg, contexto(hoja=None), lista, ubicacion=_ubicacion(150))
    (p,) = _consultar(api, cabeceras, lista.envio_id)
    assert (p["precision_m"], p["marca_ubicacion"]) == (150, "PRECISION_BAJA")
    assert p["mapa"] is not None


def test_sin_coordenadas(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    entregar(sesion_lucg, contexto(hoja=None), lista, ubicacion=None, ubicacion_falta="SIN_POSICION")
    (p,) = _consultar(api, cabeceras, lista.envio_id)
    assert (p["mapa"], p["precision_m"], p["marca_ubicacion"]) == (None, None, "SIN_COORDENADAS")


def test_dos_entregas_parciales_por_hora(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    ctx = contexto(hoja=None)
    b1, b2 = lista.bultos
    primera = entregar(sesion_lucg, ctx, lista, bultos=[b1])
    segunda = entregar(sesion_lucg, ctx, lista, bultos=[b2])
    pruebas = _consultar(api, cabeceras, lista.envio_id)
    assert [(p["entrega_id"], p["bultos"]) for p in pruebas] == [
        (str(primera.entrega_id), [str(b1)]),
        (str(segunda.entrega_id), [str(b2)]),
    ]
    assert pruebas[0]["hora"] <= pruebas[1]["hora"]


def test_documento_corto_sin_digitos_visibles(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    entregar(sesion_lucg, contexto(hoja=None), lista, documento="1234")
    (p,) = _consultar(api, cabeceras, lista.envio_id)
    assert p["documento"] == "CC ••••"
    assert enmascarar_documento("NIT", "900123456") == "NIT ••••3456"


def test_hora_descartada_usa_la_del_servidor(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    ctx = contexto(hoja=None)
    futura = ctx.ahora + timedelta(hours=1)
    entregar(sesion_lucg, ctx, lista, hora=futura)
    servidor = sesion_lucg.execute(
        text("select min(hora_servidor) from app.eventos where envio_id = :e and tipo = 'INTENTO_EXITOSO'"),
        {"e": lista.envio_id},
    ).scalar_one()
    (p,) = _consultar(api, cabeceras, lista.envio_id)
    assert datetime.fromisoformat(p["hora"]) == servidor
    assert datetime.fromisoformat(p["hora_dispositivo"]) == futura


def test_envio_sin_entregas_lista_vacia(api: TestClient, cabeceras: Cabeceras, lista: EntregaLista) -> None:
    assert _consultar(api, cabeceras, lista.envio_id) == []


def test_envio_inexistente_404(api: TestClient, cabeceras: Cabeceras) -> None:
    r = api.get(URL.format(uuid.uuid4()), headers=cabeceras("coordinador", clave=None))
    assert r.status_code == 404


@pytest.mark.parametrize("rol", ["bodega", "repartidor_a"])
def test_bodega_y_repartidor_403(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    lista: EntregaLista,
    contexto: Contexto,
    rol: str,
) -> None:
    entregar(sesion_lucg, contexto(hoja=None), lista)
    r = api.get(URL.format(lista.envio_id), headers=cabeceras(rol, clave=None))
    assert r.status_code == 403
    assert DOCUMENTO not in r.text


def test_usuario_de_cuenta_403(
    api: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    sesion_lucg: Session,
    lista: EntregaLista,
    contexto: Contexto,
) -> None:
    entregar(sesion_lucg, contexto(hoja=None), lista)
    r = api.get(
        URL.format(lista.envio_id),
        headers=cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=lista.cuenta_id),
    )
    assert r.status_code == 403
    assert DOCUMENTO not in r.text


def test_ni_documento_ni_coordenadas_crudas(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    entregar(sesion_lucg, contexto(hoja=None), lista)
    crudas = sesion_lucg.execute(
        text(
            "select coordenadas::text from app.eventos"
            " where envio_id = :e and tipo = 'INTENTO_EXITOSO' limit 1"
        ),
        {"e": lista.envio_id},
    ).scalar_one()
    r = api.get(URL.format(lista.envio_id), headers=cabeceras("superadministrador", clave=None))
    assert r.status_code == 200, r.text
    assert crudas and crudas not in r.text
    assert DOCUMENTO not in r.text and "receptor_documento" not in r.text
