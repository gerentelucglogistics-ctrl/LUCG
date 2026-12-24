"""Detalle, faltantes, bultos y lista de lotes de devolución (fase 4.1, D-03, D-07, D-15; ADR-035 §4).

Por HTTP con la sesión que se revierte. La base local tiene lotes de otras pruebas: las listas se filtran por
la cuenta de cada caso. Los lotes en estados posteriores, el recibo y los cambios de estado salen de
`tests/fabricas_devoluciones.py`; la entrega de IMILE, de un evento real del conector.
"""

import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import UBICACION, Actores, datos_envio, nuevo_evento
from tests.fabricas import crear_cuenta_imile
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_devoluciones import (
    cancelar_por_devolver,
    llevar_bulto,
    sembrar_lote,
    sembrar_por_devolver,
    sembrar_recibo,
)
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras
from tests.novedades.ayudas_consola import cuenta

E = EstadoOperativo
URL = "/api/v1/devoluciones/lotes"
ABIERTO = ["ESCANEAR", "CERRAR", "ANULAR", "EDITAR_REFERENCIA"]

Get = Callable[..., httpx.Response]


@pytest.fixture
def ver(api: TestClient, cabeceras: Cabeceras) -> Get:
    def _ver(ruta: str = "", *, rol: str = "bodega", **filtros: Any) -> httpx.Response:
        r: httpx.Response = api.get(f"{URL}{ruta}", params=filtros, headers=cabeceras(rol, None))
        return r

    return _ver


def _envio(s: Session, actores: Actores, cuenta_id: uuid.UUID, *, n: int = 1) -> EnvioBultos:
    contexto_coordinador(s)
    e = crear_envio_bultos(
        s,
        cuenta_id,
        n=n,
        actores=actores,
        datos={"destinatario": {"nombre": "Zuleima Destinataria", "telefono": "3009998877"}},
    )
    sembrar_por_devolver(s, e.envio_id, actores["coordinador"])
    return e


def _lote(
    s: Session,
    actores: Actores,
    cuenta_id: uuid.UUID,
    bultos: list[uuid.UUID],
    estado: str = "ABIERTO",
) -> uuid.UUID:
    contexto_coordinador(s)
    return sembrar_lote(s, cuenta_id, bultos, estado, actor=actores["coordinador"])


def _llevar(s: Session, actores: Actores, e: EnvioBultos, i: int, estado: E) -> None:
    contexto_coordinador(s)
    llevar_bulto(s, actores, e.envio_id, e.bultos[i], estado)


def _recibo(s: Session, actores: Actores, lote: uuid.UUID, bultos: list[uuid.UUID]) -> None:
    contexto_coordinador(s)
    sembrar_recibo(s, lote, bultos, actores["coordinador"])


def imile_por_devolver(s: Session, actores: Actores) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """(cuenta, envío, bulto) de un envío IMILE recibido en bodega y por devolver."""
    contexto_coordinador(s)
    c = crear_cuenta_imile(s)
    guia = f"IM{uuid.uuid4().hex[:10].upper()}"
    envio = registrar_evento(
        s,
        nuevo_evento(TipoEvento.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(c, guia),
    ).envio_id
    sembrar_por_devolver(s, envio, actores["coordinador"])
    bulto = s.execute(text("select id from app.bultos where envio_id = :e"), {"e": envio}).scalar_one()
    return c, envio, bulto


def entrega_imile(s: Session, envio: uuid.UUID) -> None:
    contexto_coordinador(s)
    registrar_evento(s, nuevo_evento(TipoEvento.IMILE_ENTREGA, ActorTipo.CONECTOR, envio_id=envio))


def _detalle(ver: Get, lote: uuid.UUID) -> dict[str, Any]:
    r = ver(f"/{lote}")
    assert r.status_code == 200, r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


# --- avance y razones de cierre ---------------------------------------------------------------------------


def test_avance_con_un_entregado_uno_leido_y_uno_en_bodega(
    sesion_lucg: Session, actores: Actores, ver: Get
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, n=3)
    _llevar(s, actores, e, 0, E.ENTREGADO)
    lote = _lote(s, actores, c, [e.bultos[1]])

    cuerpo = _detalle(ver, lote)
    assert cuerpo["avance"] == {"en_lote": 1, "por_escanear": 1, "envios_incompletos": 1}
    assert (cuerpo["puede_cerrar"], cuerpo["razones"]) == (
        False,
        [{"codigo": "INCOMPLETOS", "cantidad": 1}],
    )
    assert (cuerpo["cambiaron"], cuerpo["envios_para_otro_lote"]) == ([], 0)
    assert (cuerpo["estado"], cuerpo["acciones_permitidas"]) == ("ABIERTO", ABIERTO)

    faltantes = ver(f"/{lote}/faltantes").json()
    assert faltantes["total"] == 1
    [fila] = faltantes["items"]
    assert (fila["envio_id"], fila["en_lote"], fila["bultos"], fila["incompleto"]) == (
        str(e.envio_id),
        1,
        2,
        True,
    )
    assert fila["motivo"] == "Solicitado por la cuenta"


def test_lote_vacio_y_envios_para_otro_lote(sesion_lucg: Session, actores: Actores, ver: Get) -> None:
    s = sesion_lucg
    c = cuenta(s)
    _envio(s, actores, c, n=2)
    lote = _lote(s, actores, c, [])
    cuerpo = _detalle(ver, lote)
    assert cuerpo["avance"] == {"en_lote": 0, "por_escanear": 2, "envios_incompletos": 0}
    assert (cuerpo["puede_cerrar"], cuerpo["razones"]) == (False, [{"codigo": "VACIO", "cantidad": 0}])
    assert (cuerpo["envios"], cuerpo["envios_para_otro_lote"]) == (0, 1)


def test_se_puede_cerrar_aunque_queden_envios_fuera(sesion_lucg: Session, actores: Actores, ver: Get) -> None:
    s = sesion_lucg
    c = cuenta(s)
    dentro = _envio(s, actores, c, n=2)
    fuera = _envio(s, actores, c)
    lote = _lote(s, actores, c, dentro.bultos)
    cuerpo = _detalle(ver, lote)
    assert (cuerpo["avance"]["en_lote"], cuerpo["envios"]) == (2, 1)
    assert (cuerpo["puede_cerrar"], cuerpo["razones"], cuerpo["envios_para_otro_lote"]) == (True, [], 1)
    [fila] = ver(f"/{lote}/faltantes").json()["items"]
    assert (fila["envio_id"], fila["incompleto"]) == (str(fuera.envio_id), False)


def test_faltantes_pagina_con_los_incompletos_primero(
    sesion_lucg: Session, actores: Actores, ver: Get
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    sin_leer = _envio(s, actores, c)
    a_medias = _envio(s, actores, c, n=2)
    lote = _lote(s, actores, c, [a_medias.bultos[0]])
    primera = ver(f"/{lote}/faltantes", limite=1).json()
    segunda = ver(f"/{lote}/faltantes", limite=1, posicion=1).json()
    assert (primera["total"], segunda["total"]) == (2, 2)
    assert [p["items"][0]["envio_id"] for p in (primera, segunda)] == [
        str(a_medias.envio_id),
        str(sin_leer.envio_id),
    ]


def test_lo_que_imile_entrego_sale_en_cambiaron(sesion_lucg: Session, actores: Actores, ver: Get) -> None:
    """D-15: el bulto leído que IMILE reportó entregado impide cerrar hasta quitarlo."""
    s = sesion_lucg
    c, envio, bulto = imile_por_devolver(s, actores)
    lote = _lote(s, actores, c, [bulto])
    entrega_imile(s, envio)
    cuerpo = _detalle(ver, lote)
    assert (cuerpo["puede_cerrar"], cuerpo["razones"]) == (False, [{"codigo": "CAMBIARON", "cantidad": 1}])
    [cambio] = cuerpo["cambiaron"]
    assert (cambio["bulto_id"], cambio["estado_nombre"], cambio["marcas"]) == (
        str(bulto),
        "Entregado",
        ["ENTREGADO_POR_IMILE"],
    )
    assert cuerpo["avance"] == {"en_lote": 1, "por_escanear": 0, "envios_incompletos": 0}


def test_un_entregado_por_correccion_no_se_atribuye_a_imile(
    sesion_lucg: Session, actores: Actores, ver: Get
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    lote = _lote(s, actores, c, e.bultos)
    _llevar(s, actores, e, 0, E.ENTREGADO)
    [cambio] = _detalle(ver, lote)["cambiaron"]
    assert (cambio["estado_operativo"], cambio["marcas"]) == ("ENTREGADO", [])


def test_decision_cancelada_con_el_bulto_aun_en_el_lote_sale_en_cambiaron(
    sesion_lucg: Session, actores: Actores, ver: Get
) -> None:
    """La cancelación por la API quita el bulto; si una quedara, el cierre no la pasa."""
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    lote = _lote(s, actores, c, e.bultos)
    decision = s.execute(
        text("select id from app.devoluciones where envio_id = :e"), {"e": e.envio_id}
    ).scalar_one()
    cancelar_por_devolver(s, decision, actores["coordinador"])
    cuerpo = _detalle(ver, lote)
    assert cuerpo["razones"] == [{"codigo": "CAMBIARON", "cantidad": 1}]


def test_cancelar_quita_el_bulto_del_lote(
    sesion_lucg: Session, actores: Actores, api: TestClient, cabeceras: Cabeceras, ver: Get
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    lote = _lote(s, actores, c, e.bultos)
    r = api.post(
        f"/api/v1/devoluciones/envios/{e.envio_id}/cancelacion",
        json={"motivo": "El destinatario volvió a pedir la entrega"},
        headers=cabeceras("coordinador", ""),
    )
    assert r.status_code == 200, r.text
    cuerpo = _detalle(ver, lote)
    assert cuerpo["avance"] == {"en_lote": 0, "por_escanear": 0, "envios_incompletos": 0}
    assert cuerpo["cambiaron"] == []


# --- bultos -----------------------------------------------------------------------------------------------


def test_bultos_del_lote_sin_datos_del_destinatario(sesion_lucg: Session, actores: Actores, ver: Get) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, n=2)
    lote = _lote(s, actores, c, e.bultos)
    r = ver(f"/{lote}/bultos")
    cuerpo = r.json()
    assert cuerpo["total"] == 2
    assert sorted(i["codigo_mostrado"] for i in cuerpo["items"]) == sorted(e.codigos)
    fila = cuerpo["items"][0]
    nombre = s.execute(
        text("select nombre from app.usuarios where id = :u"), {"u": actores["coordinador"]}
    ).scalar_one()
    assert (fila["motivo"], fila["leido_por_nombre"], fila["marcas"]) == (
        "Solicitado por la cuenta",
        nombre,
        [],
    )
    assert (fila["estado_nombre"], fila["grupo_panel"]) == ("Recibido en bodega", "en-inventario")
    assert fila["guia"].startswith("LUCG") and fila["referencia"] and fila["leido_en"]
    for respuesta in (r, ver(f"/{lote}"), ver(f"/{lote}/faltantes"), ver(cuenta_id=c)):
        texto = json.dumps(respuesta.json())
        assert "Zuleima" not in texto and "3009998877" not in texto
    una = ver(f"/{lote}/bultos", limite=1, posicion=1).json()
    assert (una["total"], len(una["items"])) == (2, 1)


@pytest.mark.parametrize("ruta", ["", "/faltantes", "/bultos"])
def test_lote_inexistente(ver: Get, ruta: str) -> None:
    r = ver(f"/{uuid.uuid4()}{ruta}")
    assert (r.status_code, r.json()["title"]) == (404, "LOTE_NO_ENCONTRADO")


# --- estado derivado --------------------------------------------------------------------------------------

#: caso → (estado sembrado, bultos en el recibo, cambios de estado, estado que se muestra, diferencias)
_CASOS: dict[str, tuple[str, list[int], dict[int, E], str, int]] = {
    "abierto": ("ABIERTO", [], {}, "ABIERTO", 0),
    "anulado": ("ANULADO", [], {}, "ANULADO", 0),
    "cerrado": ("CERRADO", [], {}, "CERRADO", 0),
    "listo": ("LISTO_PARA_RECOGER", [], {}, "LISTO_PARA_RECOGER", 0),
    "con_salida": ("CON_SALIDA", [], {}, "CON_SALIDA", 0),
    "con_salida_uno_entregado": ("CON_SALIDA", [], {0: E.ENTREGADO}, "CON_SALIDA", 0),
    "sin_recibo_entregados": ("CON_SALIDA", [], {0: E.ENTREGADO, 1: E.ENTREGADO}, "SIN_RECIBO", 0),
    "sin_recibo_siniestrados": ("CON_SALIDA", [], {0: E.SINIESTRADO, 1: E.SINIESTRADO}, "SIN_RECIBO", 0),
    "sin_recibo_mezcla": ("CERRADO", [], {0: E.ENTREGADO, 1: E.SINIESTRADO}, "SIN_RECIBO", 0),
    "sin_recibo_desde_listo": (
        "LISTO_PARA_RECOGER",
        [],
        {0: E.ENTREGADO, 1: E.SINIESTRADO},
        "SIN_RECIBO",
        0,
    ),
    "diferencias": ("CON_SALIDA", [0], {0: E.DEVUELTO_REMITENTE}, "CON_DIFERENCIAS", 1),
    "recibido": (
        "CON_SALIDA",
        [0, 1],
        {0: E.DEVUELTO_REMITENTE, 1: E.DEVUELTO_REMITENTE},
        "RECIBIDO",
        0,
    ),
    "recibido_con_siniestro": (
        "CON_SALIDA",
        [0],
        {0: E.DEVUELTO_REMITENTE, 1: E.SINIESTRADO},
        "RECIBIDO",
        0,
    ),
}


@pytest.mark.parametrize("caso", _CASOS)
def test_estado_derivado_en_la_ficha_la_lista_y_el_filtro(
    sesion_lucg: Session, actores: Actores, ver: Get, caso: str
) -> None:
    sembrado, recibidos, cambios, esperado, diferencias = _CASOS[caso]
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, n=2)
    lote = _lote(s, actores, c, e.bultos, sembrado)
    if recibidos:
        _recibo(s, actores, lote, [e.bultos[i] for i in recibidos])
    for i, estado in cambios.items():
        _llevar(s, actores, e, i, estado)

    cuerpo = _detalle(ver, lote)
    assert cuerpo["estado"] == esperado
    esperadas = {"ABIERTO": ABIERTO, "ANULADO": [], "RECIBIDO": [], "SIN_RECIBO": []}
    sin_salida = ["REGISTRAR_SALIDA", "EDITAR_REFERENCIA"]
    esperadas |= {"CERRADO": sin_salida, "LISTO_PARA_RECOGER": sin_salida}
    assert cuerpo["acciones_permitidas"] == esperadas.get(esperado, ["CONFIRMAR_RECIBO", "EDITAR_REFERENCIA"])
    if esperado != "ABIERTO":
        assert (cuerpo["puede_cerrar"], cuerpo["razones"], cuerpo["cambiaron"]) == (False, [], [])
        assert cuerpo["avance"]["por_escanear"] == 0
        assert ver(f"/{lote}/faltantes").json() == {"total": 0, "posicion": 0, "limite": 50, "items": []}

    lista = ver(cuenta_id=c, estado=esperado).json()
    assert lista["total"] == 1
    [fila] = lista["items"]
    assert (fila["id"], fila["estado"], fila["diferencias"]) == (str(lote), esperado, diferencias)
    assert fila["bultos"] == (0 if esperado == "ANULADO" else 2)
    assert (fila["cerrado_en"] is None) == (sembrado in ("ABIERTO", "ANULADO"))
    assert (fila["salida_en"] is None) == (sembrado != "CON_SALIDA")
    otro = "ABIERTO" if esperado != "ABIERTO" else "CERRADO"
    assert ver(cuenta_id=c, estado=otro).json()["total"] == 0

    items = ver(f"/{lote}/bultos").json()["items"]
    assert [i["marcas"] for i in items].count(["DIFERENCIA"]) == diferencias
    # Con salida, el siniestro se ofrece en cada bulto pendiente; con diferencias, en ellas.
    con_accion = [i["estado_operativo"] for i in items if i["acciones"] == ["DECLARAR_SINIESTRO"]]
    pendientes = [i for i in items if i["estado_operativo"] == "EN_DEVOLUCION"]
    assert len(con_accion) == (len(pendientes) if esperado == "CON_SALIDA" else 0)
    assert [d["acciones"] for d in cuerpo["diferencias"]] == [["DECLARAR_SINIESTRO"]] * diferencias


def test_lista_mas_reciente_primero_paginada_y_filtro_global(
    sesion_lucg: Session, actores: Actores, ver: Get
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, n=2)
    _recibo_lote = _lote(s, actores, c, [e.bultos[0]], "CON_SALIDA")
    _recibo(s, actores, _recibo_lote, [])
    abierto = _lote(s, actores, c, [e.bultos[1]])

    lista = ver(cuenta_id=c, rol="coordinador").json()
    assert (lista["total"], [i["id"] for i in lista["items"]]) == (2, [str(abierto), str(_recibo_lote)])
    segunda = ver(cuenta_id=c, limite=1, posicion=1).json()
    assert (segunda["total"], [i["id"] for i in segunda["items"]]) == (2, [str(_recibo_lote)])

    todas = ver(estado="CON_DIFERENCIAS", limite=500).json()
    assert str(_recibo_lote) in [i["id"] for i in todas["items"]]
    assert {i["estado"] for i in todas["items"]} == {"CON_DIFERENCIAS"}
    assert todas["total"] >= len(todas["items"])
    assert ver(estado="NADA").status_code == 422
