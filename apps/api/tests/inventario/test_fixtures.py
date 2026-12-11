"""Prueba humo de las fixtures de inventario (ola 0 de la fase 2.5)."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo
from tests.envios.conftest import Actores, bultos_detalle
from tests.fabricas_bodega import crear_envio_bultos, zona_de_municipio
from tests.inventario.conftest import Cabeceras


def test_fixtures_de_inventario(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    cuenta_imile: uuid.UUID,
    zona_activa: uuid.UUID,
) -> None:
    r = api.get("/api/v1/yo", headers=cabeceras("bodega", clave=None))
    assert r.status_code == 200 and r.json()["usuario"] == str(actores["bodega"])
    assert zona_de_municipio(sesion_lucg) == zona_activa
    for cuenta in (cuenta_directo, cuenta_imile):
        e = crear_envio_bultos(sesion_lucg, cuenta, n=2, actores=actores)
        estados = [b["estado"] for b in bultos_detalle(sesion_lucg, e.envio_id)]
        assert estados == [EstadoOperativo.RECIBIDO_BODEGA.value] * 2
