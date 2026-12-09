"""Nombre del estado y grupo del panel calculados en la API, iguales a estados.md (fase 1.5, plan 01).

Skill lucg-ui: el grupo llega calculado; el navegador no lo deriva (regla 5, P-01.5-01).
"""

import typing
import uuid
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.envios.esquemas import EnvioOut
from app.modules.envios.esquemas_seguimiento import PendienteOut, VencimientoOut
from app.modules.envios.estados import (
    GRUPO_PANEL,
    NOMBRE_ESTADO,
    NOMBRE_GRUPO,
    EstadoOperativo,
    GrupoPanel,
    TipoEvento,
)
from tests.envios.test_estados_vs_doc import tablas
from tests.fabricas import fijar_contexto

RAIZ = Path(__file__).resolve().parents[4]
CABECERA = "código"


def _doc() -> dict[str, tuple[str, str]]:
    """código -> (nombre, grupo del panel) de la tabla de 21 estados de estados.md."""
    texto = (RAIZ / "docs" / "dominio" / "estados.md").read_text(encoding="utf-8")
    for cab, filas in tablas(texto):
        if cab[0] == CABECERA and "grupo del panel" in cab:
            i_nombre, i_grupo = cab.index("nombre"), cab.index("grupo del panel")
            return {f[0]: (f[i_nombre], f[i_grupo]) for f in filas}
    raise AssertionError("estados.md no trae la tabla de estados")


def test_los_mapas_cubren_exactamente_los_21_estados() -> None:
    todos = set(EstadoOperativo)
    assert len(todos) == 21
    assert set(NOMBRE_ESTADO) == todos
    assert set(GRUPO_PANEL) == todos


@pytest.mark.parametrize("estado", list(EstadoOperativo), ids=lambda e: e.value)
def test_paridad_con_estados_md(estado: EstadoOperativo) -> None:
    nombre, grupo = _doc()[estado.value]
    assert NOMBRE_ESTADO[estado] == nombre
    assert NOMBRE_GRUPO[GRUPO_PANEL[estado]] == grupo


def test_nueve_grupos_y_todos_se_usan() -> None:
    codigos = set(typing.get_args(GrupoPanel))
    assert len(codigos) == 9
    assert set(NOMBRE_GRUPO) == codigos
    assert set(GRUPO_PANEL.values()) == codigos


def test_la_particion_del_panel_coincide_con_la_seccion_del_documento() -> None:
    """La lista «Panel del informe» de estados.md reparte los mismos estados que la tabla."""
    texto = (RAIZ / "docs" / "dominio" / "estados.md").read_text(encoding="utf-8")
    seccion = texto.split("## Panel del informe", 1)[1].split("\n\n«", 1)[0]
    por_nombre = {nombre: codigo for codigo, nombre in NOMBRE_GRUPO.items()}
    for linea in seccion.splitlines():
        if not linea.startswith("- "):
            continue
        titulo, estados = linea[2:].rstrip(".").split(": ")
        for estado in estados.split(", "):
            assert GRUPO_PANEL[EstadoOperativo(estado)] == por_nombre[titulo]


def test_campos_calculados_en_los_esquemas() -> None:
    p = PendienteOut(
        envio_id=uuid.uuid4(),
        guia_lucg="G",
        guia=None,
        estado_operativo=EstadoOperativo.EN_RUTA,
        llegada=None,
        fecha_limite=None,
        dias_antiguedad=None,
        rango=None,
        vencido=False,
        municipio_codigo=None,
        marcas=[],
    ).model_dump()
    assert p["estado_nombre"] == "En ruta de entrega"
    assert p["grupo_panel"] == "en-ruta"
    assert p["grupo_nombre"] == "En ruta"
    for esquema in (PendienteOut, VencimientoOut, EnvioOut):
        campos = esquema.model_json_schema(mode="serialization")["properties"]
        assert {"estado_nombre", "grupo_panel", "grupo_nombre"} <= set(campos), esquema.__name__


def test_endpoints_devuelven_nombre_y_grupo(
    api_lectura: TestClient,
    sesion_lucg: Session,
    cabeceras_lectura: Callable[..., dict[str, str]],
) -> None:
    from app.modules.envios.estados import ActorTipo
    from app.modules.envios.servicio import registrar_evento
    from tests.envios.conftest import UBICACION, datos_envio, nuevo_evento
    from tests.fabricas import crear_cuenta_imile

    cuenta = crear_cuenta_imile(sesion_lucg)
    guia = f"IMGP{uuid.uuid4().hex[:10].upper()}"
    r = registrar_evento(
        sesion_lucg,
        nuevo_evento(TipoEvento.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(cuenta, guia),
    )
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    h = cabeceras_lectura()

    envio = api_lectura.get(f"/api/v1/envios/{r.envio_id}", headers=h)
    assert envio.status_code == 200, envio.text
    assert envio.json()["estado_nombre"] == "Recibido en bodega"
    assert envio.json()["grupo_panel"] == "en-inventario"

    pend = api_lectura.get("/api/v1/seguimiento/pendientes", params={"cuenta_id": str(cuenta)}, headers=h)
    assert pend.status_code == 200, pend.text
    item = next(i for i in pend.json()["items"] if i["envio_id"] == str(r.envio_id))
    assert item["estado_nombre"] == "Recibido en bodega"
    assert item["grupo_panel"] == "en-inventario"
    assert item["grupo_nombre"] == "En inventario"
