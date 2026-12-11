"""Prueba humo de las fixtures de bodega y de `tests/fabricas_bodega.py` (ola 0 de la fase 2.5)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo
from tests.bodega.conftest import Cabeceras
from tests.envios.conftest import Actores, bultos_detalle, comparar_con_derivacion
from tests.fabricas_bodega import (
    APARTADO,
    crear_envio_bultos,
    crear_rotulo_repetido,
    crear_zona,
    envio_imile_legado,
    zona_de_municipio,
)

E = EstadoOperativo


def test_actores_y_cliente_por_rol(api: TestClient, cabeceras: Cabeceras, actores: Actores) -> None:
    for rol in ("superadministrador", "coordinador", "bodega"):
        r = api.get("/api/v1/yo", headers=cabeceras(rol, clave=None))
        assert r.status_code == 200, r.text
        assert r.json()["usuario"] == str(actores[rol]) and rol in r.json()["roles"]


def test_zonas(sesion_lucg: Session, zona_activa: uuid.UUID) -> None:
    assert zona_de_municipio(sesion_lucg, APARTADO) == zona_activa
    otra = crear_zona(sesion_lucg, APARTADO)
    activas = sesion_lucg.execute(
        text("select id from app.zonas where municipio_codigo = :m and activo"), {"m": APARTADO}
    ).scalars()
    assert set(activas) == {zona_activa, otra}
    assert zona_de_municipio(sesion_lucg, APARTADO) == zona_activa  # la sembrada sigue primera


@pytest.mark.parametrize(
    "estado",
    [
        E.GUIA_CREADA,
        E.RECIBIDO_BODEGA,
        E.DISPONIBLE_ASIGNACION,
        E.BLOQUEADO_BODEGA,
        E.CON_DIFERENCIA_RECEPCION,
    ],
)
@pytest.mark.parametrize("codigo_propio", [True, False])
def test_envio_de_tres_bultos(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    estado: EstadoOperativo,
    codigo_propio: bool,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, codigo_propio=codigo_propio, estado=estado, actores=actores)
    assert [b["estado"] for b in bultos_detalle(s, e.envio_id)] == [estado.value] * 3
    propios = s.execute(
        text("select codigo_propio from app.relacion_bultos where envio_id = :e"), {"e": e.envio_id}
    ).scalars()
    assert list(propios) == [codigo_propio] * 3
    municipio = s.execute(
        text("select municipio_codigo from app.envios where id = :e"), {"e": e.envio_id}
    ).scalar_one()
    assert municipio == APARTADO
    comparar_con_derivacion(s, e.envio_id)


def test_rotulo_repetido_y_legado(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    codigo, envios = crear_rotulo_repetido(s, cuenta_directo)
    duenos = s.execute(
        text("select envio_id from app.bultos where cuenta_id = :c and codigo = :k"),
        {"c": cuenta_directo, "k": codigo},
    ).scalars()
    assert sorted(duenos) == sorted(envios) and len(set(envios)) == 2
    legado = envio_imile_legado(s, cuenta_imile, ["LEG-1", "LEG-2"])
    assert [(b["estado"], b["custodia_id"]) for b in bultos_detalle(s, legado)] == [
        ("RECIBIDO_BODEGA", None)
    ] * 2
