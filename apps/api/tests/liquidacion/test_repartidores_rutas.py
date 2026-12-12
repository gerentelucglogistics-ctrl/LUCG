"""Ficha del repartidor con categoría de la licencia y municipios (fase 3.1; D-10, D-16, PR-13, Pitfall 4).

Por la API de la consola. Todo corre en el SAVEPOINT de `sesion_lucg` (las fichas son globales): ningún POST
hace commit real. Números de documento y nombres sintéticos con sufijo uuid.
"""

import uuid
from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.liquidacion.repartidores import AVISO_DIAS_DEFECTO, aviso_dias
from tests.fabricas import fijar_contexto
from tests.liquidacion.conftest import sufijo

Cabeceras = Callable[..., dict[str, str]]

REP = "/api/v1/repartidores"
APARTADO, TURBO, CAREPA = "05045", "05837", "05147"


def _licencia(categoria: str | None = "A2", **extra: object) -> dict[str, object]:
    doc: dict[str, object] = {"tipo": "LICENCIA", "numero": f"LIC-{sufijo()}", "vence": "2030-01-01"}
    if categoria is not None:
        doc["categoria"] = categoria
    return {**doc, **extra}


def _crear(api: TestClient, h: dict[str, str], **datos: object) -> dict[str, object]:
    r = api.post(REP, json={"nombre": f"Ficha rutas {sufijo()}", **datos}, headers=h)
    assert r.status_code == 201, r.text
    ficha: dict[str, object] = r.json()
    return ficha


def _auditoria(s: Session, objeto_id: object) -> list[dict[str, object]]:
    filas = s.execute(
        text(
            "select accion, valor_nuevo from app.auditoria where objeto = 'repartidores'"
            " and objeto_id = cast(:i as uuid) order by id"
        ),
        {"i": objeto_id},
    ).mappings()
    return [dict(f) for f in filas]


# --- categoría de la licencia --------------------------------------------------------------------------


def test_licencia_con_categoria_se_guarda_y_se_devuelve(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras
) -> None:
    h = cabeceras_lectura()
    ficha = _crear(api_lectura, h, documentos=[_licencia("a2")])
    docs = ficha["documentos"]
    assert isinstance(docs, list)
    assert docs[0]["categoria"] == "A2"
    listado = {x["id"]: x for x in api_lectura.get(REP, headers=h).json()}
    assert listado[ficha["id"]]["documentos"][0]["categoria"] == "A2"


def test_licencia_categoria_al_editar(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    h = cabeceras_lectura()
    ficha = _crear(api_lectura, h)
    r = api_lectura.patch(f"{REP}/{ficha['id']}", json={"documentos": [_licencia("C1")]}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["documentos"][0]["categoria"] == "C1"


def test_categoria_fuera_del_catalogo_es_422(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    h = cabeceras_lectura()
    r = api_lectura.post(REP, json={"nombre": f"X {sufijo()}", "documentos": [_licencia("ZZ")]}, headers=h)
    assert r.status_code == 422 and r.json()["title"] == "CATEGORIA_INVALIDA"
    ficha = _crear(api_lectura, h)
    r = api_lectura.patch(f"{REP}/{ficha['id']}", json={"documentos": [_licencia("ZZ")]}, headers=h)
    assert r.status_code == 422 and r.json()["title"] == "CATEGORIA_INVALIDA"


def test_categoria_demasiado_larga_es_422(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    h = cabeceras_lectura()
    r = api_lectura.post(REP, json={"nombre": f"X {sufijo()}", "documentos": [_licencia("ABCDE")]}, headers=h)
    assert r.status_code == 422


def test_categoria_en_documento_que_no_es_licencia_es_422(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras
) -> None:
    h = cabeceras_lectura()
    doc = {"tipo": "ARL", "numero": f"ARL-{sufijo()}", "vence": "2030-01-01", "categoria": "A2"}
    r = api_lectura.post(REP, json={"nombre": f"X {sufijo()}", "documentos": [doc]}, headers=h)
    assert r.status_code == 422 and r.json()["title"] == "CATEGORIA_INVALIDA"


def test_licencia_sin_categoria_se_guarda(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    h = cabeceras_lectura()
    ficha = _crear(api_lectura, h, documentos=[_licencia(None)])
    docs = ficha["documentos"]
    assert isinstance(docs, list)
    assert docs[0]["categoria"] is None


def test_documento_sin_categoria_no_guarda_la_clave(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session
) -> None:
    """La ficha guardada de los documentos sin categoría queda igual que en 2.1."""
    h = cabeceras_lectura()
    arl = {"tipo": "ARL", "numero": f"ARL-{sufijo()}", "vence": "2030-01-01"}
    ficha = _crear(api_lectura, h, documentos=[arl, _licencia("A1")])
    guardados = sesion_lucg.execute(
        text("select documentos from app.repartidores where id = :i"), {"i": ficha["id"]}
    ).scalar_one()
    por_tipo = {d["tipo"]: d for d in guardados}
    assert "categoria" not in por_tipo["ARL"]
    assert por_tipo["LICENCIA"]["categoria"] == "A1"


# --- municipios ----------------------------------------------------------------------------------------


def test_municipios_al_crear_y_editar(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session
) -> None:
    h = cabeceras_lectura()
    ficha = _crear(api_lectura, h, municipios=[APARTADO, TURBO])
    assert ficha["municipios"] == [APARTADO, TURBO]
    sin_cambio = api_lectura.patch(f"{REP}/{ficha['id']}", json={"activo": True}, headers=h)
    assert sin_cambio.status_code == 200 and sin_cambio.json()["municipios"] == [APARTADO, TURBO]
    r = api_lectura.patch(f"{REP}/{ficha['id']}", json={"municipios": [CAREPA, CAREPA]}, headers=h)
    assert r.status_code == 200 and r.json()["municipios"] == [CAREPA]
    guardados = sesion_lucg.execute(
        text("select municipios from app.repartidores where id = :i"), {"i": ficha["id"]}
    ).scalar_one()
    assert list(guardados) == [CAREPA]


def test_municipios_por_defecto_vacios(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    h = cabeceras_lectura()
    assert _crear(api_lectura, h)["municipios"] == []


def test_municipio_inexistente_es_422(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    h = cabeceras_lectura()
    r = api_lectura.post(REP, json={"nombre": f"X {sufijo()}", "municipios": ["99999"]}, headers=h)
    assert r.status_code == 422 and r.json()["title"] == "MUNICIPIO_INVALIDO"
    ficha = _crear(api_lectura, h)
    r = api_lectura.patch(f"{REP}/{ficha['id']}", json={"municipios": [APARTADO, "99999"]}, headers=h)
    assert r.status_code == 422 and r.json()["title"] == "MUNICIPIO_INVALIDO"


def test_auditoria_marca_municipios_sin_la_lista(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session
) -> None:
    h = cabeceras_lectura()
    ficha = _crear(api_lectura, h, municipios=[APARTADO])
    api_lectura.patch(f"{REP}/{ficha['id']}", json={"municipios": [TURBO]}, headers=h)
    api_lectura.patch(f"{REP}/{ficha['id']}", json={"municipios": [TURBO]}, headers=h)
    filas = _auditoria(sesion_lucg, ficha["id"])
    assert [f["accion"] for f in filas] == [
        "REPARTIDOR_CREADO",
        "REPARTIDOR_ACTUALIZADO",
        "REPARTIDOR_ACTUALIZADO",
    ]
    assert filas[0]["valor_nuevo"] == {"documento": False, "activo": True, "municipios_cambiados": True}
    assert filas[1]["valor_nuevo"] == {"municipios_cambiados": True}
    assert filas[2]["valor_nuevo"] == {}
    assert APARTADO not in str(filas) and TURBO not in str(filas)


# --- aviso_dias público --------------------------------------------------------------------------------


def test_aviso_dias_es_publico(sesion_lucg: Session) -> None:
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    sesion_lucg.execute(text("update app.parametros set valor = '12' where clave = 'documentos_aviso_dias'"))
    assert aviso_dias(sesion_lucg) == 12
    sesion_lucg.execute(
        text("update app.parametros set valor = :v where clave = 'documentos_aviso_dias'"), {"v": '"x"'}
    )
    assert aviso_dias(sesion_lucg) == AVISO_DIAS_DEFECTO


def test_ficha_desconocida_sigue_en_404(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    h = cabeceras_lectura()
    r = api_lectura.patch(f"{REP}/{uuid.uuid4()}", json={"municipios": [APARTADO]}, headers=h)
    assert r.status_code == 404
