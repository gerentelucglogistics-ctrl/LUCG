"""Lista «Novedades» de la consola (fase 3.4, D-15; T-3.4-41).

Servicio directo (`listar_novedades`) sobre escenarios con eventos reales y, por HTTP, los permisos de ruta.
Cada prueba mira solo los envíos que crea (la base local es compartida).
"""

import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.modules.envios import intentos
from app.modules.novedades import consulta
from app.modules.novedades.consulta import listar_novedades
from app.modules.novedades.esquemas import NovedadOut
from tests.envios.conftest import entregar_bulto, llevar_a_ruta, registrar_novedad
from tests.fabricas_devoluciones import cancelar_por_devolver, sembrar_por_devolver
from tests.fabricas_rutas import ActoresRutas
from tests.hojas_ruta.ayudas_ruta import operacion_de
from tests.novedades.ayudas_consola import (
    con_novedad,
    cuenta,
    decision,
    devuelto,
    disponible_tras_novedad,
    envio,
    hace_dias,
    hoja_del_repartidor,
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


def test_con_novedad_trae_causa_intentos_y_repartidor(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    s = sesion_lucg
    e = con_novedad(s, operacion, cuenta(s))
    hoja = hoja_del_repartidor(s, operacion)
    n = lista()[e.envio_id]
    assert n.causa == "AUSENTE" and n.causa_nombre
    assert (n.intentos_usados, n.intentos_maximo, n.agotado) == (1, 3, False)
    assert n.ventana_vence == hoy() + timedelta(days=2)
    assert n.hoja_ruta_id == hoja.id and n.repartidor_nombre == hoja.repartidor_nombre
    assert n.estado_envio == "CON_NOVEDAD" and n.fecha_acordada is None
    assert [b.estado for b in n.bultos] == ["CON_NOVEDAD"] and n.bultos[0].posicion == "1 de 1"
    assert n.ultimo_intento_en is not None


def test_entregado_parcial_con_un_bulto_con_novedad_aparece(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    """Pitfall 4: la lista va por bultos; el envío ENTREGADO_PARCIAL aparece por su bulto CON_NOVEDAD."""
    s = sesion_lucg
    e = envio(s, cuenta(s), operacion, n=2)
    llevar_a_ruta(s, operacion, e.envio_id)
    entregar_bulto(s, operacion, e.envio_id, e.bultos[0])
    registrar_novedad(s, operacion, e.envio_id, e.bultos[1])
    n = lista()[e.envio_id]
    assert n.estado_envio == "ENTREGADO_PARCIAL"
    assert {b.bulto_id: b.estado for b in n.bultos} == {e.bultos[0]: "ENTREGADO", e.bultos[1]: "CON_NOVEDAD"}


def test_reprogramado_muestra_la_fecha_acordada(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    s = sesion_lucg
    e = con_novedad(s, operacion, cuenta(s))
    reprogramado_por_repartidor(s, operacion, e, hoy() + timedelta(days=2))
    n = lista()[e.envio_id]
    assert n.fecha_acordada == hoy() + timedelta(days=2)
    assert [b.estado for b in n.bultos] == ["REPROGRAMADO"]


def test_devuelto_agotado(sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s, intentos_max=1))
    n = lista()[e.envio_id]
    assert n.agotado is True and (n.intentos_usados, n.intentos_maximo) == (1, 1)
    assert [b.estado for b in n.bultos] == ["DEVUELTO_BODEGA"]
    assert n.hoja_ruta_id == hoja_del_repartidor(s, operacion).id  # la del intento, no la vigente (None)


def test_devuelto_no_agotado_aparece(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    """«Devuelto a bodega por novedad» = DEVUELTO_BODEGA con INTENTO_FALLIDO previo, agotado o no."""
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s))
    assert lista()[e.envio_id].agotado is False


def test_disponible_tras_reintentar_solo_con_fecha_o_agotado(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    s = sesion_lucg
    normal = disponible_tras_novedad(s, operacion, cuenta(s))
    agotado = disponible_tras_novedad(s, operacion, cuenta(s, intentos_max=1))
    con_fecha = devuelto(s, operacion, cuenta(s))
    decision(
        s,
        operacion,
        con_fecha,
        decision="REPROGRAMAR",
        fecha_acordada=(hoy() + timedelta(days=1)).isoformat(),
    )
    filas = lista()
    assert normal.envio_id not in filas
    assert filas[agotado.envio_id].agotado is True
    assert [b.estado for b in filas[agotado.envio_id].bultos] == ["DISPONIBLE_ASIGNACION"]
    assert filas[con_fecha.envio_id].fecha_acordada == hoy() + timedelta(days=1)


def test_entregado_tras_novedad_no_aparece(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    """D-03: reintento en la misma salida; el envío ENTREGADO sale de la lista."""
    s = sesion_lucg
    e = con_novedad(s, operacion, cuenta(s))
    entregar_bulto(s, operacion, e.envio_id)
    assert e.envio_id not in lista()


def test_sin_novedad_no_aparece(sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista) -> None:
    s = sesion_lucg
    e = envio(s, cuenta(s), operacion)
    llevar_a_ruta(s, operacion, e.envio_id)
    assert e.envio_id not in lista()


def test_filtros_agotados_y_estado(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    s = sesion_lucg
    calle = con_novedad(s, operacion, cuenta(s))
    reprogramado = con_novedad(s, operacion, cuenta(s))
    reprogramado_por_repartidor(s, operacion, reprogramado, None)
    agotado = devuelto(s, operacion, cuenta(s, intentos_max=1))
    mios = {calle.envio_id, reprogramado.envio_id, agotado.envio_id}

    def ids(**filtros: Any) -> set[uuid.UUID]:
        return set(lista(**filtros)) & mios

    assert ids() == mios
    assert ids(agotados=True) == {agotado.envio_id}
    assert ids(agotados=False) == {calle.envio_id, reprogramado.envio_id}
    assert ids(estado="CON_NOVEDAD") == {calle.envio_id}
    assert ids(estado="REPROGRAMADO") == {reprogramado.envio_id}
    assert ids(estado="DEVUELTO_BODEGA") == {agotado.envio_id}
    assert ids(estado="DEVUELTO_BODEGA", agotados=False) == set()


def test_sin_nota_fotos_ni_gps_y_una_sola_politica(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T-3.4-41: la forma no tiene nota, evidencias ni gps; la política se pide una vez para todo el lote."""
    s = sesion_lucg
    con_novedad(s, operacion, cuenta(s))
    con_novedad(s, operacion, cuenta(s))
    llamadas: list[int] = []

    simuladas: list[bool] = []

    def contar(*args: Any, **kw: Any) -> Any:
        llamadas.append(1)
        return intentos.politicas_de(*args, **kw)

    def contar_hasta(*args: Any, simular_fallido: bool) -> Any:
        simuladas.append(simular_fallido)
        return intentos.reprogramar_hasta_de(*args, simular_fallido=simular_fallido)

    monkeypatch.setattr(consulta, "politicas_de", contar)
    monkeypatch.setattr(consulta, "reprogramar_hasta_de", contar_hasta)
    filas = lista()
    assert len(llamadas) == 1 and len(filas) >= 2
    assert simuladas == [False]  # D-15: una lectura para el lote, sin simular un fallido
    claves = set(NovedadOut.model_fields) | {
        k for n in filas.values() for b in n.bultos for k in b.model_dump()
    }
    assert not claves & {"nota", "evidencias", "gps", "coordenadas"}


# --- fecha máxima de reprogramación (fase 3.5; D-15, ADR-034 §11) -----------------------------------------


def test_reprogramar_hasta_sin_simular_dentro_de_la_ventana(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    """Un intento usado y ventana de 3: hasta `primer_intento + 2` (la consola no registra un fallido)."""
    s = sesion_lucg
    hoy_mismo = con_novedad(s, operacion, cuenta(s))
    de_ayer = con_novedad(s, operacion, cuenta(s), hora=hace_dias(1))
    filas = lista()
    assert filas[hoy_mismo.envio_id].reprogramar_hasta == hoy() + timedelta(days=2)
    assert filas[de_ayer.envio_id].reprogramar_hasta == hoy() + timedelta(days=1)
    assert filas[de_ayer.envio_id].ventana_vence == filas[de_ayer.envio_id].reprogramar_hasta


def test_reprogramar_hasta_agotado_es_null(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s, intentos_max=1))
    n = lista()[e.envio_id]
    assert n.agotado is True and n.reprogramar_hasta is None


def test_http_reprogramar_hasta(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, operacion: dict[str, uuid.UUID]
) -> None:
    s = sesion_lucg
    e = con_novedad(s, operacion, cuenta(s))
    r = api.get(URL, headers=cabeceras("coordinador", None))
    assert r.status_code == 200, r.text
    fila = next(f for f in r.json() if f["envio_id"] == str(e.envio_id))
    assert fila["reprogramar_hasta"] == (hoy() + timedelta(days=2)).isoformat()


# --- devolución (fase 4.1; D-01, D-05) ----------------------------------------------------------------------


def test_devolucion_marca_acciones_y_sin_decisiones(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s))
    antes = lista()[e.envio_id]
    assert (antes.por_devolver, antes.acciones_devolucion) == (False, ["DEVOLVER"])
    assert antes.decisiones_permitidas

    decision_id = sembrar_por_devolver(s, e.envio_id, operacion["coordinador"])
    marcada = lista()[e.envio_id]
    assert (marcada.por_devolver, marcada.acciones_devolucion) == (True, ["CANCELAR"])
    assert marcada.decisiones_permitidas == []

    cancelar_por_devolver(s, decision_id, operacion["coordinador"])
    despues = lista()[e.envio_id]  # `calculado_en` es la hora de cada lectura
    assert despues.model_dump(exclude={"calculado_en"}) == antes.model_dump(exclude={"calculado_en"})


def test_devolucion_sin_acciones_con_todos_los_bultos_en_la_calle(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    s = sesion_lucg
    e = con_novedad(s, operacion, cuenta(s))
    n = lista()[e.envio_id]
    assert (n.por_devolver, n.acciones_devolucion) == (False, [])


def test_devolucion_se_lee_una_vez_por_lista(
    sesion_lucg: Session, operacion: dict[str, uuid.UUID], lista: Lista
) -> None:
    s = sesion_lucg

    def consultas() -> int:
        sentencias: list[str] = []

        def _anotar(_con: Any, _cur: Any, sql: str, *_: Any) -> None:
            sentencias.append(sql)

        con = s.connection()
        event.listen(con, "before_cursor_execute", _anotar)
        try:
            lista()
        finally:
            event.remove(con, "before_cursor_execute", _anotar)
        return sum("app.devoluciones" in sql for sql in sentencias)

    devuelto(s, operacion, cuenta(s))
    con_uno = consultas()
    devuelto(s, operacion, cuenta(s))
    devuelto(s, operacion, cuenta(s))
    assert (con_uno, consultas()) == (1, 1)


# --- HTTP ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["coordinador", "bodega", "superadministrador"])
def test_http_lectores(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, operacion: dict[str, uuid.UUID], rol: str
) -> None:
    s = sesion_lucg
    e = con_novedad(s, operacion, cuenta(s))
    r = api.get(URL, headers=cabeceras(rol, None))
    assert r.status_code == 200, r.text
    fila = next(f for f in r.json() if f["envio_id"] == str(e.envio_id))
    assert fila["causa"] == "AUSENTE" and fila["bultos"][0]["estado"] == "CON_NOVEDAD"
    assert not {"nota", "evidencias", "gps"} & set(fila)


def test_http_filtros(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, operacion: dict[str, uuid.UUID]
) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s, intentos_max=1))
    r = api.get(
        URL, params={"agotados": "true", "estado": "DEVUELTO_BODEGA"}, headers=cabeceras("coordinador", None)
    )
    assert r.status_code == 200 and str(e.envio_id) in {f["envio_id"] for f in r.json()}
    assert (
        api.get(URL, params={"estado": "ENTREGADO"}, headers=cabeceras("coordinador", None)).status_code
        == 422
    )


def test_http_repartidor_y_cuenta_403(
    api: TestClient, cabeceras: Cabeceras, cabeceras_lectura: Callable[..., dict[str, str]]
) -> None:
    assert api.get(URL, headers=cabeceras("repartidor", None)).status_code == 403
    for rol in ("administrador", "operador", "consulta"):
        assert api.get(URL, headers=cabeceras_lectura([rol], org_tipo="cuenta")).status_code == 403
