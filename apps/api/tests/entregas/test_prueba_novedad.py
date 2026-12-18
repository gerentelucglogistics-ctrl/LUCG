"""Prueba de la novedad para la consola: `GET /api/v1/envios/{id}/novedades` (fase 3.4; D-02, D-15, Hallazgo
5, Pitfall 9; ADR-033 §9; regla 6; T-3.4-44, T-3.4-45).

Las novedades se registran por el manejador de la cola (`novedad`, plan 08) y sus fotos se suben con el
servicio sobre `storage_falso`; la consulta se hace por HTTP. Misma forma que la prueba de entrega
(`test_prueba_entrega.py`): enlace del mapa, marcas de ubicación y URL firmada de 300 s.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.entregas import evidencias
from tests.conftest import StorageFalso
from tests.entregas.conftest import (  # noqa: F401 (fixtures de pytest)
    EntregaLista,
    FabricaEntrega,
    en_poder,
    entrega_lista,
    registrar_salida,
)
from tests.novedades.conftest import PUNTO, novedad
from tests.sync.conftest import Cabeceras, Contexto

URL = "/api/v1/envios/{}/novedades"
NOTA = "Perro bravo en la entrada"


@pytest.fixture
def lista(entrega_lista: FabricaEntrega) -> EntregaLista:  # noqa: F811
    return entrega_lista(bultos=2)


def _consultar(api: TestClient, cabeceras: Cabeceras, envio_id: uuid.UUID, rol: str = "coordinador") -> Any:
    r = api.get(URL.format(envio_id), headers=cabeceras(rol, clave=None))
    assert r.status_code == 200, r.text
    return r.json()


def _ubicacion(precision: float) -> dict[str, Any]:
    return {**PUNTO, "precision_m": precision, "hora": datetime.now(UTC).isoformat()}


def _nombre_causa(s: Session, codigo: str) -> str:
    return str(
        s.execute(text("select nombre from app.causas_novedad where codigo = :c"), {"c": codigo}).scalar_one()
    )


def test_novedad_completa_con_foto_pendiente_y_luego_subida(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    lista: EntregaLista,
    contexto: Contexto,
    storage_falso: StorageFalso,
) -> None:
    hecha = novedad(sesion_lucg, contexto(hoja=None), lista, causa="OTRO", nota=NOTA)
    [(foto, datos)] = hecha.archivos.items()

    (p,) = _consultar(api, cabeceras, lista.envio_id)
    assert p["novedad_id"] == str(hecha.novedad_id)
    assert sorted(p["bultos"]) == sorted(str(b) for b in lista.bultos)
    assert (p["causa"], p["causa_nombre"]) == ("OTRO", _nombre_causa(sesion_lucg, "OTRO"))
    assert p["nota"] == NOTA
    assert p["repartidor_nombre"]
    assert p["hora"] and p["hora_dispositivo"]
    assert p["mapa"] == "https://www.google.com/maps/search/?api=1&query=7.8839%2C-76.6273"
    assert (p["precision_m"], p["marca_ubicacion"]) == (12, None)
    [ev] = p["evidencias"]
    assert (ev["id"], ev["clase"], ev["subida"], ev["url"]) == (str(foto), "FOTO", False, None)
    assert p["evidencias_pendientes"] == 1  # «faltan 1»

    evidencias.subir(sesion_lucg, evidencia_id=foto, usuario_id=lista.actor, datos=datos)
    (p,) = _consultar(api, cabeceras, lista.envio_id)
    [ev] = p["evidencias"]
    assert ev["subida"] is True
    assert ev["url"].endswith("?token=firma-falsa") and ev["expira_en_segundos"] == 300
    assert p["evidencias_pendientes"] == 0


def test_novedad_sin_nota_ni_fotos(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    novedad(sesion_lucg, contexto(hoja=None), lista, causa="REPROGRAMADO_DESTINATARIO", fotos=0)
    (p,) = _consultar(api, cabeceras, lista.envio_id)
    assert (p["causa"], p["nota"], p["evidencias"], p["evidencias_pendientes"]) == (
        "REPROGRAMADO_DESTINATARIO",
        None,
        [],
        0,
    )


def test_novedad_precision_baja(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    novedad(sesion_lucg, contexto(hoja=None), lista, ubicacion=_ubicacion(150))
    (p,) = _consultar(api, cabeceras, lista.envio_id)
    assert (p["precision_m"], p["marca_ubicacion"]) == (150, "PRECISION_BAJA")
    assert p["mapa"] is not None


def test_novedad_sin_coordenadas(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    novedad(sesion_lucg, contexto(hoja=None), lista, ubicacion=None, ubicacion_falta="SIN_PERMISO")
    (p,) = _consultar(api, cabeceras, lista.envio_id)
    assert (p["mapa"], p["precision_m"], p["marca_ubicacion"]) == (None, None, "SIN_COORDENADAS")


def test_dos_novedades_del_mismo_envio_por_hora(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    ctx = contexto(hoja=None)
    primera = novedad(sesion_lucg, ctx, lista)
    segunda = novedad(sesion_lucg, ctx, lista, causa="NO_CONTACTABLE")
    pruebas = _consultar(api, cabeceras, lista.envio_id)
    assert [(p["novedad_id"], p["causa"]) for p in pruebas] == [
        (str(primera.novedad_id), "AUSENTE"),
        (str(segunda.novedad_id), "NO_CONTACTABLE"),
    ]
    assert pruebas[0]["hora"] <= pruebas[1]["hora"]
    # cada novedad trae solo sus fotos
    assert {e["id"] for e in pruebas[0]["evidencias"]} == {str(i) for i in primera.archivos}
    assert {e["id"] for e in pruebas[1]["evidencias"]} == {str(i) for i in segunda.archivos}


def test_novedad_parcial_solo_sus_bultos(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    b1, _ = lista.bultos
    novedad(sesion_lucg, contexto(hoja=None), lista, bultos=[b1])
    (p,) = _consultar(api, cabeceras, lista.envio_id)
    assert p["bultos"] == [str(b1)]


def test_envio_sin_novedades_lista_vacia(api: TestClient, cabeceras: Cabeceras, lista: EntregaLista) -> None:
    assert _consultar(api, cabeceras, lista.envio_id) == []


def test_envio_inexistente_404(api: TestClient, cabeceras: Cabeceras) -> None:
    r = api.get(URL.format(uuid.uuid4()), headers=cabeceras("coordinador", clave=None))
    assert r.status_code == 404


def test_superadministrador_ve_la_prueba_sin_coordenadas_crudas(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, contexto: Contexto
) -> None:
    novedad(sesion_lucg, contexto(hoja=None), lista, causa="OTRO", nota=NOTA)
    crudas = sesion_lucg.execute(
        text(
            "select coordenadas::text from app.eventos"
            " where envio_id = :e and tipo = 'INTENTO_FALLIDO' limit 1"
        ),
        {"e": lista.envio_id},
    ).scalar_one()
    r = api.get(URL.format(lista.envio_id), headers=cabeceras("superadministrador", clave=None))
    assert r.status_code == 200, r.text
    assert NOTA in r.text
    assert crudas and crudas not in r.text


@pytest.mark.parametrize("rol", ["bodega", "repartidor_a"])
def test_bodega_y_repartidor_403(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    lista: EntregaLista,
    contexto: Contexto,
    rol: str,
) -> None:
    novedad(sesion_lucg, contexto(hoja=None), lista, causa="OTRO", nota=NOTA)
    r = api.get(URL.format(lista.envio_id), headers=cabeceras(rol, clave=None))
    assert r.status_code == 403
    assert NOTA not in r.text


def test_usuario_de_cuenta_403(
    api: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    sesion_lucg: Session,
    lista: EntregaLista,
    contexto: Contexto,
) -> None:
    novedad(sesion_lucg, contexto(hoja=None), lista, causa="OTRO", nota=NOTA)
    r = api.get(
        URL.format(lista.envio_id),
        headers=cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=lista.cuenta_id),
    )
    assert r.status_code == 403
    assert NOTA not in r.text
