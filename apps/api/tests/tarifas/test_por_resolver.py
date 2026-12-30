"""«Precios por resolver»: envíos sin tarifa o sin peso, con su motivo y lo que se puede hacer (D-11, D-12,
D-16, D-22 de 5.1; UI-SPEC, superficie 5). Montos ficticios.
"""

import uuid
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.bodega.conftest import Cabeceras
from tests.envios.conftest import Actores, de_usuario
from tests.fabricas import crear_tarifa_cuenta
from tests.fabricas_bodega import APARTADO, crear_zona
from tests.tarifas.test_precios import anunciado, en_lista, recibir
from tests.tarifas.test_recorrido import _crear as crear_envio

RUTA = "/api/v1/tarifas/por-resolver"
TURBO = "05837"
CON_KILO = {"base": 8000, "kilos_incluidos": 5, "kilo_adicional": 500}
Listar = Callable[..., dict[str, Any]]


@pytest.fixture
def listar(api: TestClient, cabeceras: Cabeceras) -> Listar:
    """Siempre de una cuenta: la base local puede tener pendientes de otras."""

    def _listar(cuenta: uuid.UUID, **filtros: Any) -> dict[str, Any]:
        r = api.get(
            RUTA, params={"cuenta_id": str(cuenta)} | filtros, headers=cabeceras("coordinador", clave=None)
        )
        assert r.status_code == 200, r.text
        cuerpo: dict[str, Any] = r.json()
        return cuerpo

    return _listar


def _aceptado(s: Session, envio: uuid.UUID, dias: int) -> None:
    s.execute(
        text("update app.precios_envio set fecha_aceptacion = :d where envio_id = :e"),
        {"d": hoy_bogota() + timedelta(days=dias), "e": envio},
    )


def _envio(s: Session, actores: Actores, cuenta: uuid.UUID, **datos: Any) -> uuid.UUID:
    envio: uuid.UUID = crear_envio(s, actores, cuenta, **datos).envio_id
    return envio


def _ids(pagina: dict[str, Any]) -> list[str]:
    return [f["envio_id"] for f in pagina["items"]]


# --- los cinco motivos ----------------------------------------------------------------------------------


def test_aceptado_antes_de_la_primera_tarifa(
    listar: Listar, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    s = sesion_lucg
    envio = _envio(s, actores, cuenta_directo, peso_kg=Decimal("7.2"))
    _aceptado(s, envio, -1)
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), CON_KILO)
    guia, cuenta = s.execute(
        text(
            "select e.guia_lucg, c.nombre from app.envios e join app.cuentas c on c.id = e.cuenta_id"
            " where e.id = :e"
        ),
        {"e": envio},
    ).one()
    s.commit()

    pagina = listar(cuenta_directo)

    [fila] = pagina.pop("items")
    assert Decimal(fila.pop("peso_kg")) == Decimal("7.2")
    assert fila == {
        "envio_id": str(envio),
        "guia_lucg": guia,
        "cuenta_id": str(cuenta_directo),
        "cuenta": cuenta,
        "municipio": "APARTADÓ",
        "zona": None,
        "aceptado_el": (hoy_bogota() - timedelta(days=1)).isoformat(),
        "provisional": False,
        "bultos": 1,
        "total": None,
        "aviso": "SIN_TARIFA",
        "motivo": "ANTERIOR_A_LA_TARIFA",
        "acciones_permitidas": ["ASIGNAR"],
    }
    assert pagina == {"total": 1, "asignables": 1, "posicion": 0, "limite": 50}


def test_un_aliado_sin_tarifa_aunque_haya_general(
    listar: Listar, sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID
) -> None:
    """D-05: la general no le sirve, así que no hay nada que asignarle. Una programada tampoco."""
    s = sesion_lucg
    envio = anunciado(s, actores, cuenta_imile)
    recibir(s, actores, envio)
    crear_tarifa_cuenta(s, None, hoy_bogota(), CON_KILO)
    crear_tarifa_cuenta(s, cuenta_imile, hoy_bogota() + timedelta(days=1), CON_KILO)
    s.commit()

    pagina = listar(cuenta_imile)

    [fila] = pagina["items"]
    assert (fila["motivo"], fila["acciones_permitidas"]) == ("CUENTA_SIN_TARIFA", [])
    assert (pagina["total"], pagina["asignables"]) == (1, 0)


def test_sin_tarifa_general(
    listar: Listar, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    s = sesion_lucg
    _envio(s, actores, cuenta_directo)
    s.commit()

    [fila] = listar(cuenta_directo)["items"]
    assert (fila["motivo"], fila["acciones_permitidas"]) == ("SIN_TARIFA_GENERAL", [])

    crear_tarifa_cuenta(s, None, hoy_bogota(), CON_KILO)
    s.commit()
    [fila] = listar(cuenta_directo)["items"]
    assert (fila["motivo"], fila["acciones_permitidas"]) == ("ANTERIOR_A_LA_TARIFA", ["ASIGNAR"])


def test_sin_destino(
    listar: Listar, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(
        s, cuenta_directo, hoy_bogota(), CON_KILO, [CON_KILO | {"municipio_codigo": TURBO, "base": 9000}]
    )
    _envio(s, actores, cuenta_directo, municipio_codigo=None)
    s.commit()

    [fila] = listar(cuenta_directo)["items"]
    assert (fila["aviso"], fila["motivo"]) == ("SIN_TARIFA", "SIN_DESTINO")
    assert (fila["municipio"], fila["acciones_permitidas"]) == (None, ["ASIGNAR"])


def test_sin_peso_solo_si_la_tarifa_cobra_kilo_adicional(
    listar: Listar,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    cuenta_imile: uuid.UUID,
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), CON_KILO)
    crear_tarifa_cuenta(s, cuenta_imile, hoy_bogota(), {"base": 8000})
    _envio(s, actores, cuenta_directo, bultos=2)
    _envio(s, actores, cuenta_directo, peso_kg=Decimal(4))
    recibir(s, actores, anunciado(s, actores, cuenta_imile))
    s.commit()

    pagina = listar(cuenta_directo)

    [fila] = pagina["items"]
    assert (fila["aviso"], fila["motivo"], fila["total"]) == ("SIN_PESO", "SIN_PESO", 8000)
    assert (fila["peso_kg"], fila["bultos"]) == (None, 2)
    assert fila["acciones_permitidas"] == ["CORREGIR_PESO"]
    assert pagina["asignables"] == 0
    assert listar(cuenta_imile)["total"] == 0


# --- qué no sale -----------------------------------------------------------------------------------------


def test_no_salen_los_que_no_llegan_los_anulados_ni_los_congelados(
    listar: Listar,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    cuenta_imile: uuid.UUID,
) -> None:
    s = sesion_lucg
    anunciado(s, actores, cuenta_imile)
    anulado, cobrado, pendiente = (_envio(s, actores, cuenta_directo) for _ in range(3))
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), CON_KILO)
    sin_peso_cobrado = _envio(s, actores, cuenta_directo)
    registrar_evento(s, de_usuario(actores, TipoEvento.ANULADO, envio_id=anulado))
    lista = en_lista(s, cobrado, cuenta_directo, "FACTURABLE")
    en_lista(s, sin_peso_cobrado, cuenta_directo, "FACTURABLE", lista)
    s.commit()

    pagina = listar(cuenta_directo)

    assert _ids(pagina) == [str(pendiente)]
    assert (pagina["total"], pagina["asignables"]) == (1, 1)
    assert listar(cuenta_imile)["total"] == 0


# --- orden, filtros y página --------------------------------------------------------------------------


def test_orden_filtros_y_totales_del_filtro_completo(
    listar: Listar, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    s = sesion_lucg
    sin_tarifa = [_envio(s, actores, cuenta_directo) for _ in range(3)]
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), CON_KILO)
    sin_peso = _envio(s, actores, cuenta_directo)
    for envio, dias in zip(sin_tarifa, (-1, -5, -1), strict=True):
        _aceptado(s, envio, dias)
    s.commit()
    iguales = sorted(str(e) for e in (sin_tarifa[0], sin_tarifa[2]))
    esperado = [str(sin_tarifa[1]), *iguales, str(sin_peso)]

    todo = listar(cuenta_directo)
    pagina = listar(cuenta_directo, posicion=1, limite=2)

    assert _ids(todo) == esperado
    assert _ids(pagina) == esperado[1:3]
    assert (pagina["total"], pagina["asignables"], pagina["posicion"], pagina["limite"]) == (4, 3, 1, 2)
    assert _ids(listar(cuenta_directo, aviso="SIN_PESO")) == [str(sin_peso)]
    de_tarifa = listar(cuenta_directo, aviso="SIN_TARIFA")
    assert (_ids(de_tarifa), de_tarifa["total"], de_tarifa["asignables"]) == (esperado[:3], 3, 3)


def test_sin_filtro_de_cuenta_salen_las_de_todas(
    api: TestClient,
    cabeceras: Cabeceras,
    listar: Listar,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    cuenta_imile: uuid.UUID,
) -> None:
    s = sesion_lucg
    antes = api.get(RUTA, headers=cabeceras("coordinador")).json()["total"]
    _envio(s, actores, cuenta_directo)
    recibir(s, actores, anunciado(s, actores, cuenta_imile))
    s.commit()

    assert api.get(RUTA, headers=cabeceras("superadministrador")).json()["total"] == antes + 2
    assert (listar(cuenta_directo)["total"], listar(cuenta_imile)["total"]) == (1, 1)


def test_la_zona_solo_sale_si_la_tarifa_tiene_excepcion_por_ella(
    listar: Listar, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    s = sesion_lucg
    con_excepcion, sin_excepcion = crear_zona(s), crear_zona(s)
    crear_tarifa_cuenta(
        s,
        cuenta_directo,
        hoy_bogota(),
        CON_KILO,
        [CON_KILO | {"municipio_codigo": APARTADO, "zona_id": con_excepcion, "base": 9000}],
    )
    zonas = {}
    for zona in (con_excepcion, sin_excepcion):
        envio = _envio(s, actores, cuenta_directo)
        registrar_evento(
            s,
            de_usuario(
                actores,
                TipoEvento.CORRECCION,
                envio_id=envio,
                payload={"motivo": "Prueba de zona", "zona_id": str(zona)},
            ),
        )
        zonas[str(envio)] = zona
    nombre = s.execute(text("select nombre from app.zonas where id = :z"), {"z": con_excepcion}).scalar_one()
    s.commit()

    filas = listar(cuenta_directo)["items"]

    assert {zonas[f["envio_id"]]: f["zona"] for f in filas} == {con_excepcion: nombre, sin_excepcion: None}


def test_un_aviso_desconocido_422(api: TestClient, cabeceras: Cabeceras) -> None:
    assert api.get(RUTA, params={"aviso": "OTRO"}, headers=cabeceras("coordinador")).status_code == 422


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_bodega_y_repartidor_no_la_ven(api: TestClient, cabeceras: Cabeceras, rol: str) -> None:
    assert api.get(RUTA, headers=cabeceras(rol)).status_code == 403
