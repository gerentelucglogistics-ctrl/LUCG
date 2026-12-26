"""Filtros del tablero y semáforo en la lista «Novedades» (fase 4.3, plan 09; D-08, D-14).

Cada prueba mira solo las cuentas que crea (la base local es compartida).
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.modules.novedades.consulta import listar_novedades
from app.modules.novedades.esquemas import NovedadOut
from tests.fabricas_devoluciones import sembrar_por_devolver
from tests.fabricas_rutas import ActoresRutas
from tests.hojas_ruta.ayudas_ruta import operacion_de
from tests.novedades.ayudas_consola import (
    con_novedad,
    cuenta,
    decision,
    devuelto,
    hoy,
    principal,
    reprogramado_por_repartidor,
)
from tests.novedades.conftest import Cabeceras

URL = "/api/v1/novedades"


@pytest.fixture
def operacion(actores: ActoresRutas) -> dict[str, uuid.UUID]:
    return operacion_de(actores)


@pytest.fixture
def lista(sesion_lucg: Session, actores: ActoresRutas) -> Callable[..., dict[uuid.UUID, NovedadOut]]:
    def _lista(**filtros: Any) -> dict[uuid.UUID, NovedadOut]:
        return {
            n.envio_id: n for n in listar_novedades(sesion_lucg, principal(actores, "coordinador"), **filtros)
        }

    return _lista


Lista = Callable[..., dict[uuid.UUID, NovedadOut]]


def _con_limite(s: Session, envio_id: uuid.UUID, limite: datetime | None) -> None:
    s.execute(text("update app.envios set fecha_limite = :f where id = :e"), {"f": limite, "e": envio_id})


def test_filtro_por_cuenta(sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista) -> None:
    s = sesion_lucg
    una, otra = cuenta(s), cuenta(s)
    e = con_novedad(s, operacion, una)
    ajeno = con_novedad(s, operacion, otra)
    filas = lista(cuenta_id=una)
    assert set(filas) == {e.envio_id}
    assert filas[e.envio_id].cuenta_id == una
    assert {e.envio_id, ajeno.envio_id} <= set(lista())  # sin el filtro, la lista de siempre
    assert lista(cuenta_id=uuid.uuid4()) == {}


def test_sin_decidir(sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista) -> None:
    s = sesion_lucg
    c = cuenta(s)
    pendiente = devuelto(s, operacion, c)
    con_fecha = devuelto(s, operacion, c)
    fecha = (hoy() + timedelta(days=1)).isoformat()
    decision(s, operacion, con_fecha, decision="REPROGRAMAR", fecha_acordada=fecha)
    en_calle_con_fecha = con_novedad(s, operacion, c)
    reprogramado_por_repartidor(s, operacion, en_calle_con_fecha, hoy() + timedelta(days=2))
    marcado = devuelto(s, operacion, c)
    sembrar_por_devolver(s, marcado.envio_id, operacion["coordinador"])

    todas = lista(cuenta_id=c)
    assert set(todas) == {e.envio_id for e in (pendiente, con_fecha, en_calle_con_fecha, marcado)}
    assert set(lista(cuenta_id=c, decision="pendiente")) == {pendiente.envio_id}


def test_agotado_en_poder_del_repartidor_no_esta_sin_decidir(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    s = sesion_lucg
    c = cuenta(s, intentos_max=1)
    en_calle = con_novedad(s, operacion, c)
    en_bodega = devuelto(s, operacion, c)
    assert set(lista(cuenta_id=c, agotados=True)) == {en_calle.envio_id, en_bodega.envio_id}
    # El de bodega admite el intento extra: está sin decidir, y la tarjeta lo excluye con `agotados=False`.
    assert set(lista(cuenta_id=c, decision="pendiente")) == {en_bodega.envio_id}
    assert lista(cuenta_id=c, decision="pendiente", agotados=False) == {}


def test_nivel_con_el_umbral_de_cada_cuenta(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    s = sesion_lucg
    de_24 = cuenta(s, semaforo_amarillo_horas=24)
    de_6 = cuenta(s, semaforo_amarillo_horas=6)
    a = con_novedad(s, operacion, de_24)
    b = con_novedad(s, operacion, de_6)
    sin_plazo = con_novedad(s, operacion, de_6)
    momento = datetime.now(UTC)
    limite = momento + timedelta(hours=10)
    _con_limite(s, a.envio_id, limite)
    _con_limite(s, b.envio_id, limite)
    _con_limite(s, sin_plazo.envio_id, None)

    filas = lista(ahora=momento)
    assert (filas[a.envio_id].fecha_limite, filas[a.envio_id].nivel) == (limite, "alerta")
    assert (filas[b.envio_id].fecha_limite, filas[b.envio_id].nivel) == (limite, "ok")
    assert (filas[sin_plazo.envio_id].fecha_limite, filas[sin_plazo.envio_id].nivel) == (None, None)
    assert {filas[e.envio_id].calculado_en for e in (a, b, sin_plazo)} == {momento}


def test_las_consultas_no_crecen_con_las_filas(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    s = sesion_lucg
    c = cuenta(s)

    def consultas() -> tuple[int, int]:
        sentencias: list[str] = []

        def _anotar(_con: Any, _cur: Any, sql: str, *_: Any) -> None:
            sentencias.append(sql)

        con = s.connection()
        event.listen(con, "before_cursor_execute", _anotar)
        try:
            filas = lista(cuenta_id=c, decision="pendiente")
        finally:
            event.remove(con, "before_cursor_execute", _anotar)
        return len(filas), len(sentencias)

    devuelto(s, operacion, c)
    filas_1, con_una = consultas()
    devuelto(s, operacion, c)
    devuelto(s, operacion, c)
    filas_3, con_tres = consultas()
    assert (filas_1, filas_3) == (1, 3)
    assert con_tres == con_una


def test_http_filtros_del_tablero(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, operacion: dict[str, uuid.UUID]
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = devuelto(s, operacion, c)
    coordinador = cabeceras("coordinador", None)

    r = api.get(URL, params={"cuenta_id": str(c), "decision": "pendiente"}, headers=coordinador)
    assert r.status_code == 200, r.text
    [fila] = r.json()
    assert (fila["envio_id"], fila["cuenta_id"]) == (str(e.envio_id), str(c))
    assert {"fecha_limite", "nivel", "calculado_en"} <= set(fila)
    assert api.get(URL, params={"cuenta_id": str(uuid.uuid4())}, headers=coordinador).json() == []
    for malos in ({"decision": "otra"}, {"cuenta_id": "x' or 1=1"}):
        assert api.get(URL, params=malos, headers=coordinador).status_code == 422
