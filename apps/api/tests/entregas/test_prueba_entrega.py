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
from app.modules.entregas.esquemas import EvidenciaDeclarada
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.conftest import StorageFalso
from tests.entregas.conftest import (  # noqa: F401 (fixtures de pytest)
    EntregaLista,
    FabricaEntrega,
    en_poder,
    entrega_lista,
    entregar,
    registrar_salida,
)
from tests.envios.conftest import Actores
from tests.sync.conftest import Cabeceras, Contexto, contexto_coordinador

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


# --- entrega aplicada desde la bandeja: CORRECCION de conflicto (fase 3.5; D-06, D-07; ADR-034 §7, §8) -----

PRUEBA_CORRECCION = ("receptor_tipo", "receptor_nombre", "observaciones", "evidencias", "gps")


def _aplicar_conflicto(
    s: Session,
    lista: EntregaLista,
    coordinador: uuid.UUID,
    bultos: list[uuid.UUID] | None = None,
    *,
    hora: datetime | None = None,
    con_conflicto: bool = True,
) -> tuple[uuid.UUID, uuid.UUID]:
    """CORRECCION por bulto como la registra «Aplicar» (ADR-034 §7) con una foto declarada; devuelve el
    `entrega_id` (= id del ítem) y el id de la foto."""
    contexto_coordinador(s)
    entrega_id, foto = uuid.uuid4(), uuid.uuid4()
    payload: dict[str, Any] = {
        "estado_destino": "ENTREGADO",
        "custodia": {"tipo": "DESTINATARIO"},
        "motivo": "Entrega aplicada desde la bandeja",
        "entrega_id": str(entrega_id),
        "hoja_ruta_id": str(lista.hoja_id),
        "receptor_tipo": "DESTINATARIO",
        "receptor_nombre": "Luis Mora",
        "receptor_documento_tipo": "CC",
        "receptor_documento": DOCUMENTO,
        "observaciones": "Casa esquinera",
        "evidencias": [{"id": str(foto), "clase": "FOTO", "sha256": "b" * 64, "bytes": 2048}],
        "gps": {"lat": 7.8839, "lon": -76.6273, "precision_m": 20},
    }
    if con_conflicto:
        payload["conflicto_id"] = str(uuid.uuid4())
    eventos = []
    for b in lista.bultos if bultos is None else bultos:
        ev = EventoNuevo(
            id=uuid.uuid4(),
            envio_id=lista.envio_id,
            bulto_id=b,
            tipo=TipoEvento.CORRECCION,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=coordinador,
            hora_dispositivo=hora or datetime.now(UTC),
            payload=payload,
        )
        registrar_evento(s, ev)
        eventos.append(ev.id)
    declarada = EvidenciaDeclarada(id=foto, clase="FOTO", sha256="b" * 64, bytes=2048)
    evidencias.declarar(
        s,
        entrega_id=entrega_id,
        envio_id=lista.envio_id,
        cuenta_id=lista.cuenta_id,
        evento_id=eventos[0],
        declaradas=[declarada],
        usuario=coordinador,
    )
    return entrega_id, foto


def test_correccion_de_conflicto_es_una_prueba(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, operacion: Actores
) -> None:
    hora = datetime.now(UTC) - timedelta(hours=2)
    entrega_id, foto = _aplicar_conflicto(sesion_lucg, lista, operacion["coordinador"], hora=hora)
    (p,) = _consultar(api, cabeceras, lista.envio_id)
    assert p["entrega_id"] == str(entrega_id)
    assert sorted(p["bultos"]) == sorted(str(b) for b in lista.bultos)
    assert (p["receptor_tipo"], p["receptor_nombre"]) == ("DESTINATARIO", "Luis Mora")
    assert p["documento"] == "CC ••••5678"
    assert p["observaciones"] == "Casa esquinera"
    assert (p["precision_m"], p["marca_ubicacion"]) == (20, "SIN_COORDENADAS")
    assert datetime.fromisoformat(p["hora_dispositivo"]) == hora  # la del teléfono del ítem (regla 7)
    assert datetime.fromisoformat(p["hora"]) == hora  # hora efectiva: el teléfono, dentro de la ventana
    [d] = p["evidencias"]
    assert (d["id"], d["clase"], d["subida"]) == (str(foto), "FOTO", False)
    assert p["evidencias_pendientes"] == 1


def test_correccion_de_conflicto_junto_a_entrega_de_la_app(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    lista: EntregaLista,
    contexto: Contexto,
    operacion: Actores,
) -> None:
    b1, b2 = lista.bultos
    primera = entregar(sesion_lucg, contexto(hoja=None), lista, bultos=[b1])
    aplicada, _ = _aplicar_conflicto(sesion_lucg, lista, operacion["coordinador"], [b2])
    pruebas = _consultar(api, cabeceras, lista.envio_id)
    assert [(p["entrega_id"], p["bultos"]) for p in pruebas] == [
        (str(primera.entrega_id), [str(b1)]),
        (str(aplicada), [str(b2)]),
    ]


def test_correccion_sin_conflicto_id_no_es_prueba(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, lista: EntregaLista, operacion: Actores
) -> None:
    _aplicar_conflicto(sesion_lucg, lista, operacion["coordinador"], con_conflicto=False)
    assert _consultar(api, cabeceras, lista.envio_id) == []


def _correcciones(cuerpo: dict[str, Any]) -> list[dict[str, Any]]:
    return [ev["payload"] for ev in cuerpo["eventos"] if ev["tipo"] == "CORRECCION"]


@pytest.mark.parametrize("rol", ["coordinador", "bodega", "repartidor"])
def test_correccion_de_conflicto_sin_prueba_en_el_detalle_interno(
    api: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    sesion_lucg: Session,
    lista: EntregaLista,
    operacion: Actores,
    rol: str,
) -> None:
    """D-07 (Pitfall 3): `/envios/{id}` no muestra la prueba de la entrega aplicada a ningún rol interno; el
    coordinador ve el motivo y los enlaces (`entrega_id`, `conflicto_id`)."""
    _aplicar_conflicto(sesion_lucg, lista, operacion["coordinador"])
    r = api.get(f"/api/v1/envios/{lista.envio_id}", headers=cabeceras_lectura([rol]))
    assert r.status_code == 200, r.text
    assert DOCUMENTO not in r.text and "receptor_documento" not in r.text
    assert "Luis Mora" not in r.text and "Casa esquinera" not in r.text
    payloads = _correcciones(r.json())
    assert len(payloads) == len(lista.bultos)
    for payload in payloads:
        assert not set(PRUEBA_CORRECCION) & set(payload)
        assert payload["motivo"] == "Entrega aplicada desde la bandeja"
        assert set(payload) >= {"estado_destino", "entrega_id", "conflicto_id"}


def test_correccion_de_conflicto_sin_prueba_para_la_cuenta(
    api: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    sesion_lucg: Session,
    lista: EntregaLista,
    operacion: Actores,
) -> None:
    _aplicar_conflicto(sesion_lucg, lista, operacion["coordinador"])
    h = cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=lista.cuenta_id)
    r = api.get(f"/api/v1/envios/{lista.envio_id}", headers=h)
    assert r.status_code == 200, r.text
    assert DOCUMENTO not in r.text and "receptor_documento" not in r.text
    assert "Luis Mora" not in r.text and "Casa esquinera" not in r.text
    for payload in _correcciones(r.json()):
        assert not (set(PRUEBA_CORRECCION) | {"entrega_id", "conflicto_id", "hoja_ruta_id"}) & set(payload)
