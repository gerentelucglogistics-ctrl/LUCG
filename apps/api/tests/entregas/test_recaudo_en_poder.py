"""Recaudo en efectivo en poder del repartidor por hoja (fase 3.3; D-16, D-24; ADR-031; T-3.3-45, T-3.3-46).

Los cobros se registran por el manejador de la cola (`entregar` con `recaudo`); la legalización, por
`registrar_evento` con el coordinador. La suma se lee con el servicio y por HTTP en la lista y el detalle
de `/hojas-ruta`, por rol.
"""

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.entregas.recaudo import (
    cobrados_de_hoja,
    recaudo_en_poder_por_hoja,
    recaudo_en_poder_por_repartidor,
)
from app.modules.envios.estados import TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.entregas.conftest import (  # noqa: F401 (fixtures de pytest)
    EntregaLista,
    FabricaEntrega,
    en_poder,
    entrega_lista,
    entregar,
    registrar_salida,
)
from tests.envios.conftest import Actores, de_usuario
from tests.fabricas_rutas import ActoresRutas
from tests.sync.conftest import Cabeceras, Contexto, contexto_coordinador

URL = "/api/v1/hojas-ruta"
_CON_RECAUDO = {"recaudo_permitido": True}


def _cobrada(
    fabrica: FabricaEntrega, s: Session, contexto: Contexto, valor: str, bultos: int = 1
) -> EntregaLista:
    """Envío con recaudo `valor` entregado y cobrado por el repartidor A en su hoja de hoy."""
    lista = fabrica(bultos=bultos, reglas=_CON_RECAUDO, monto_recaudo=Decimal(valor))
    entregar(s, contexto(hoja=None), lista, recaudo=valor)
    return lista


def _en_poder(s: Session, hoja: uuid.UUID) -> Decimal:
    contexto_coordinador(s)
    return recaudo_en_poder_por_hoja(s, [hoja])[hoja]


# --- servicio ---------------------------------------------------------------------------------------------


def test_suma_los_cobros_de_la_hoja(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    a = _cobrada(entrega_lista, sesion_lucg, contexto, "50000")
    _cobrada(entrega_lista, sesion_lucg, contexto, "20000")
    assert _en_poder(sesion_lucg, a.hoja_id) == Decimal("70000")


def test_sin_hojas_ni_cobros(sesion_lucg: Session, hoja_b: uuid.UUID) -> None:
    assert recaudo_en_poder_por_hoja(sesion_lucg, []) == {}
    assert _en_poder(sesion_lucg, hoja_b) == Decimal(0)


def test_no_se_multiplica_por_bultos(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = _cobrada(entrega_lista, sesion_lucg, contexto, "10000", bultos=3)
    assert _en_poder(sesion_lucg, lista.hoja_id) == Decimal("10000")


def test_cobro_en_conflicto_no_suma(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """Un RECAUDO_COBRADO en conflicto (`_servidor.conflicto`) sobre el mismo envío COBRADO no cuenta."""
    s = sesion_lucg
    lista = _cobrada(entrega_lista, s, contexto, "50000")
    contexto_coordinador(s)
    payload = {
        "hoja_ruta_id": str(lista.hoja_id),
        "entrega_id": str(uuid.uuid4()),
        "valor": "99999",
        "medio": "EFECTIVO",
        "_servidor": {"conflicto": "COBRADO"},
    }
    s.execute(
        text(
            "insert into app.eventos (id, envio_id, cuenta_id, tipo, actor_tipo, actor_id, hora_servidor,"
            " payload) values (:id, :e, :c, 'RECAUDO_COBRADO', 'USUARIO', :a, :hs, cast(:p as jsonb))"
        ),
        {
            "id": uuid.uuid4(),
            "e": lista.envio_id,
            "c": lista.cuenta_id,
            "a": lista.actor,
            "hs": datetime.now(UTC),
            "p": json.dumps(payload),
        },
    )
    assert _en_poder(s, lista.hoja_id) == Decimal("50000")


def test_legalizado_sale_de_la_suma(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    operacion: Actores,
) -> None:
    s = sesion_lucg
    legalizada = _cobrada(entrega_lista, s, contexto, "50000")
    _cobrada(entrega_lista, s, contexto, "20000")
    contexto_coordinador(s)
    registrar_evento(s, de_usuario(operacion, TipoEvento.RECAUDO_LEGALIZADO, envio_id=legalizada.envio_id))
    assert _en_poder(s, legalizada.hoja_id) == Decimal("20000")


def test_en_poder_por_repartidor_suma_sus_hojas_de_distintos_dias(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    operacion: Actores,
    actores: ActoresRutas,
    hoja_ayer_a: uuid.UUID,
) -> None:
    """D-13, D-14: lo COBRADO de la hoja de hoy (50 000) y de la de ayer (20 000) del repartidor A; lo
    legalizado sale; el repartidor B no tiene nada."""
    s = sesion_lucg
    hoy = _cobrada(entrega_lista, s, contexto, "50000")
    legalizada = _cobrada(entrega_lista, s, contexto, "5000")
    de_ayer = entrega_lista(bultos=1, reglas=_CON_RECAUDO, monto_recaudo=Decimal("20000"))
    contexto_coordinador(s)
    payload = {"hoja_ruta_id": str(hoja_ayer_a), "entrega_id": str(uuid.uuid4()), "valor": "20000"}
    registrar_evento(
        s, de_usuario(operacion, TipoEvento.RECAUDO_COBRADO, envio_id=de_ayer.envio_id, payload=payload)
    )
    registrar_evento(s, de_usuario(operacion, TipoEvento.RECAUDO_LEGALIZADO, envio_id=legalizada.envio_id))
    a, b = actores.repartidor_a.repartidor_id, actores.repartidor_b.repartidor_id
    assert recaudo_en_poder_por_repartidor(s, [a, b]) == {a: Decimal("70000"), b: Decimal(0)}
    assert recaudo_en_poder_por_repartidor(s, []) == {}
    assert [c.envio_id for c in cobrados_de_hoja(s, hoy.hoja_id)] == [hoy.envio_id]


# --- HTTP por rol (D-24, T-3.3-45) ------------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["superadministrador", "coordinador"])
def test_lista_y_detalle_con_recaudo_ver(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    hoja_b: uuid.UUID,
    rol: str,
) -> None:
    a = _cobrada(entrega_lista, sesion_lucg, contexto, "50000")
    _cobrada(entrega_lista, sesion_lucg, contexto, "20000")
    h = cabeceras(rol, clave=None)
    lista = api.get(URL, headers=h)
    assert lista.status_code == 200, lista.text
    por_hoja = {x["id"]: x["recaudo_en_poder"] for x in lista.json()}
    assert Decimal(por_hoja[str(a.hoja_id)]) == Decimal("70000")
    assert Decimal(por_hoja[str(hoja_b)]) == Decimal(0)
    detalle = api.get(f"{URL}/{a.hoja_id}", headers=h)
    assert detalle.status_code == 200, detalle.text
    assert Decimal(detalle.json()["recaudo_en_poder"]) == Decimal("70000")


def test_bodega_ve_la_hoja_sin_el_dinero(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    a = _cobrada(entrega_lista, sesion_lucg, contexto, "50000")
    h = cabeceras("bodega", clave=None)
    lista = api.get(URL, headers=h)
    assert lista.status_code == 200, lista.text
    assert [x["recaudo_en_poder"] for x in lista.json() if x["id"] == str(a.hoja_id)] == [None]
    detalle = api.get(f"{URL}/{a.hoja_id}", headers=h)
    assert detalle.status_code == 200, detalle.text
    assert detalle.json()["recaudo_en_poder"] is None
    assert "50000" not in detalle.text
