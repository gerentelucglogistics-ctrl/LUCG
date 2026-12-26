"""Rutas /api/v1/hojas-ruta de la vida de la hoja (fase 3.1, R34, R40; D-05, D-08, D-17; T-3.1-32, T-3.1-33).

Permisos por rol (`hojas_ruta.ver` y `hojas_ruta.salida` = {S, C, B}; `hojas_ruta.crear` = {S, C}), la
idempotencia por HTTP y los problem+json con su `extra` (id de la hoja existente, motivos de aptitud).
"""

import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.liquidacion.repartidores import hoy_bogota
from tests.fabricas_rutas import ActoresRutas, crear_hoja, vehiculo_apto, vehiculo_soat_vencido
from tests.hojas_ruta.conftest import Cabeceras

URL = "/api/v1/hojas-ruta"


def _problema(r: Any, status: int, titulo: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    cuerpo: dict[str, Any] = r.json()
    assert cuerpo["title"] == titulo
    return cuerpo


def _sin_hora(hoja: dict[str, Any]) -> dict[str, Any]:
    """`calculado_en` es la hora de cada lectura y un reenvío relee la hoja: no se compara."""
    return {k: v for k, v in hoja.items() if k != "calculado_en"}


def _hojas_de(s: Session, repartidor_id: uuid.UUID) -> int:
    return int(
        s.execute(
            text("select count(*) from app.hojas_ruta where repartidor_id = :r"), {"r": repartidor_id}
        ).scalar_one()
    )


# --- permisos (T-3.1-32) ---------------------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["superadministrador", "coordinador", "bodega"])
def test_lista_y_detalle_para_internos(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas, rol: str
) -> None:
    hoja = crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a
    )
    h = cabeceras(rol, clave=None)
    lista = api.get(URL, headers=h)
    assert lista.status_code == 200, lista.text
    assert str(hoja) in [x["id"] for x in lista.json()]
    detalle = api.get(f"{URL}/{hoja}", headers=h)
    assert detalle.status_code == 200, detalle.text
    assert detalle.json()["estado"] == "ABIERTA"


def test_repartidor_y_cuenta_no_ven_ni_escriben(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_lectura: Callable[..., dict[str, str]],
    actores: ActoresRutas,
) -> None:
    hoja = uuid.uuid4()
    llamadas = [
        ("GET", URL, None),
        ("GET", f"{URL}/{hoja}", None),
        ("POST", URL, {"repartidor_id": str(actores.repartidor_a.repartidor_id)}),
        ("PATCH", f"{URL}/{hoja}/vehiculo", {"vehiculo_id": str(actores.vehiculo_a)}),
        ("POST", f"{URL}/{hoja}/salida", {}),
    ]
    externos = [
        cabeceras_lectura([rol], org_tipo="cuenta") for rol in ("administrador", "operador", "consulta")
    ]
    for metodo, url, cuerpo in llamadas:
        for h in [cabeceras("repartidor"), *externos]:
            h = {**h, "Idempotency-Key": str(uuid.uuid4())}
            assert api.request(metodo, url, json=cuerpo, headers=h).status_code == 403, (metodo, url)


def test_bodega_no_crea_ni_cambia_el_vehiculo(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    rep = actores.repartidor_a.repartidor_id
    r = api.post(URL, json={"repartidor_id": str(rep)}, headers=cabeceras("bodega"))
    assert r.status_code == 403
    hoja = crear_hoja(sesion_lucg, repartidor_id=rep, vehiculo_id=actores.vehiculo_a)
    r = api.patch(
        f"{URL}/{hoja}/vehiculo", json={"vehiculo_id": str(actores.vehiculo_a)}, headers=cabeceras("bodega")
    )
    assert r.status_code == 403
    assert _hojas_de(sesion_lucg, rep) == 1


def test_bodega_registra_la_salida(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    """Bodega tiene `hojas_ruta.salida`: pasa el permiso y el servicio responde por los bultos."""
    hoja = crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a
    )
    r = api.post(f"{URL}/{hoja}/salida", json={"km": 10}, headers=cabeceras("bodega"))
    _problema(r, 409, "SALIDA_SIN_BULTOS")


def test_salida_exige_idempotency_key(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    hoja = crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a
    )
    r = api.post(f"{URL}/{hoja}/salida", json={}, headers=cabeceras("bodega", clave=None))
    _problema(r, 400, "IDEMPOTENCY_KEY_REQUERIDA")


# --- crear por HTTP ---------------------------------------------------------------------------------------


def test_crear_responde_201(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    rep = actores.repartidor_a.repartidor_id
    r = api.post(URL, json={"repartidor_id": str(rep)}, headers=cabeceras("coordinador"))
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert (cuerpo["estado"], cuerpo["vehiculo_id"]) == ("ABIERTA", str(actores.vehiculo_a))
    assert cuerpo["fecha"] == hoy_bogota().isoformat()
    assert isinstance(cuerpo["numero"], int)


def test_crear_idempotente_por_http(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    rep = actores.repartidor_a.repartidor_id
    h = cabeceras("coordinador")
    primera = api.post(URL, json={"repartidor_id": str(rep)}, headers=h)
    segunda = api.post(URL, json={"repartidor_id": str(rep)}, headers=h)
    assert primera.status_code == segunda.status_code == 201
    assert _sin_hora(segunda.json()) == _sin_hora(primera.json())
    assert _hojas_de(sesion_lucg, rep) == 1
    otra = api.post(URL, json={"repartidor_id": str(actores.repartidor_b.repartidor_id)}, headers=h)
    _problema(otra, 422, "IDEMPOTENCY_KEY_REUTILIZADA")


def test_crear_dos_veces_responde_hoja_ya_existe(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas
) -> None:
    cuerpo = {"repartidor_id": str(actores.repartidor_a.repartidor_id)}
    primera = api.post(URL, json=cuerpo, headers=cabeceras("coordinador"))
    segunda = api.post(URL, json=cuerpo, headers=cabeceras("superadministrador"))
    problema = _problema(segunda, 409, "HOJA_YA_EXISTE")
    assert problema["extra"] == {"hoja_ruta_id": primera.json()["id"]}


def test_crear_con_vehiculo_no_apto_responde_motivos(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    rep = actores.repartidor_a.repartidor_id
    vehiculo = vehiculo_soat_vencido(sesion_lucg, conductores=[rep])
    r = api.post(URL, json={"repartidor_id": str(rep), "vehiculo_id": str(vehiculo)}, headers=cabeceras())
    problema = _problema(r, 409, "VEHICULO_NO_APTO")
    assert problema["extra"] == {"motivos": ["SOAT_VENCIDO"]}
    assert "Z" not in problema["detail"], "sin placas en el mensaje"


def test_crear_con_fecha_invalida_o_campos_de_mas(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas
) -> None:
    rep = str(actores.repartidor_a.repartidor_id)
    ayer = (hoy_bogota() - timedelta(days=1)).isoformat()
    _problema(
        api.post(URL, json={"repartidor_id": rep, "fecha": ayer}, headers=cabeceras()), 422, "FECHA_INVALIDA"
    )
    r = api.post(URL, json={"repartidor_id": rep, "destinatario": "x"}, headers=cabeceras())
    assert r.status_code == 422


# --- cambiar vehículo y lista por HTTP -------------------------------------------------------------------


def test_cambiar_vehiculo_por_http(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    rep = actores.repartidor_a.repartidor_id
    hoja = crear_hoja(sesion_lucg, repartidor_id=rep, vehiculo_id=actores.vehiculo_a)
    otro = vehiculo_apto(sesion_lucg, conductores=[rep])
    h = cabeceras("coordinador")
    r = api.patch(f"{URL}/{hoja}/vehiculo", json={"vehiculo_id": str(otro)}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["vehiculo_id"] == str(otro)
    reenvio = api.patch(f"{URL}/{hoja}/vehiculo", json={"vehiculo_id": str(otro)}, headers=h)
    assert _sin_hora(reenvio.json()) == _sin_hora(r.json())


def test_lista_por_fecha(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    manana = hoy_bogota() + timedelta(days=1)
    hoja = crear_hoja(
        sesion_lucg,
        repartidor_id=actores.repartidor_a.repartidor_id,
        vehiculo_id=actores.vehiculo_a,
        fecha=manana,
    )
    r = api.get(URL, params={"fecha": manana.isoformat()}, headers=cabeceras("bodega", clave=None))
    assert r.status_code == 200, r.text
    fila = next(x for x in r.json() if x["id"] == str(hoja))
    assert (fila["asignados"], fila["recibidos"], fila["fecha"]) == (0, 0, manana.isoformat())
    hoy = api.get(URL, headers=cabeceras("bodega", clave=None)).json()
    assert str(hoja) not in [x["id"] for x in hoy]


def test_lista_sin_cerrar(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    """Pitfall 5: `sin_cerrar=true` lista las EN_CURSO de días anteriores; sin él, las de hoy."""
    ayer = hoy_bogota() - timedelta(days=1)
    ra, rb = actores.repartidor_a.repartidor_id, actores.repartidor_b.repartidor_id
    pendiente = crear_hoja(
        sesion_lucg, repartidor_id=ra, vehiculo_id=actores.vehiculo_a, fecha=ayer, estado="EN_CURSO"
    )
    de_hoy = crear_hoja(sesion_lucg, repartidor_id=ra, vehiculo_id=actores.vehiculo_a, estado="EN_CURSO")
    abierta_ayer = crear_hoja(sesion_lucg, repartidor_id=rb, vehiculo_id=actores.vehiculo_b, fecha=ayer)
    h = cabeceras("coordinador", clave=None)
    r = api.get(URL, params={"sin_cerrar": "true"}, headers=h)
    assert r.status_code == 200, r.text
    ids = [x["id"] for x in r.json()]
    assert str(pendiente) in ids
    assert str(de_hoy) not in ids and str(abierta_ayer) not in ids
    hoy = [x["id"] for x in api.get(URL, headers=h).json()]
    assert str(de_hoy) in hoy and str(pendiente) not in hoy


def test_lista_sin_cerrar_con_fecha_422(api: TestClient, cabeceras: Cabeceras) -> None:
    params = {"sin_cerrar": "true", "fecha": hoy_bogota().isoformat()}
    r = api.get(URL, params=params, headers=cabeceras("coordinador", clave=None))
    _problema(r, 422, "FECHA_Y_SIN_CERRAR")


def test_lista_sin_cerrar_false_con_fecha(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    ayer = hoy_bogota() - timedelta(days=1)
    hoja = crear_hoja(
        sesion_lucg,
        repartidor_id=actores.repartidor_a.repartidor_id,
        vehiculo_id=actores.vehiculo_a,
        fecha=ayer,
        estado="EN_CURSO",
    )
    params = {"sin_cerrar": "false", "fecha": ayer.isoformat()}
    r = api.get(URL, params=params, headers=cabeceras("bodega", clave=None))
    assert r.status_code == 200, r.text
    assert str(hoja) in [x["id"] for x in r.json()]


def test_detalle_inexistente(api: TestClient, cabeceras: Cabeceras) -> None:
    r = api.get(f"{URL}/{uuid.uuid4()}", headers=cabeceras("coordinador", clave=None))
    _problema(r, 404, "HOJA_NO_ENCONTRADA")
