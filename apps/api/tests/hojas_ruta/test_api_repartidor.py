"""API del repartidor por HTTP (fase 3.1, R40; D-01..D-04; T-3.1-43, T-3.1-44, T-3.1-46, T-3.1-48).

Permisos (`hojas_ruta.mia`: superadministrador y repartidor), `Idempotency-Key` obligatoria en las escrituras,
orden de los routers (`/mia` no se lee como `{hoja_id}`) y superficie sin rechazo (D-04, PR-11).
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.main import app
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.comun import hoja_sin_candado
from tests.envios.conftest import Actores, crear_actores, de_usuario
from tests.fabricas import CONTEXTO_COORDINADOR
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.hojas_ruta.conftest import Cabeceras
from tests.recepcion.conftest import crear_cuenta_relacion

URL = "/api/v1/hojas-ruta/mia"
HORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC).isoformat()


def _hoja(s: Session, actores: ActoresRutas, rep: str) -> uuid.UUID:
    r = actores.repartidor_a if rep == "a" else actores.repartidor_b
    vehiculo = actores.vehiculo_a if rep == "a" else actores.vehiculo_b
    return crear_hoja(s, repartidor_id=r.repartidor_id, vehiculo_id=vehiculo)


def _asignado(s: Session, hoja_id: uuid.UUID) -> EnvioBultos:
    """Envío de un bulto DISPONIBLE_ASIGNACION asignado a la hoja por `registrar_evento` (preparación)."""
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    operacion: Actores = crear_actores(s)
    cuenta = crear_cuenta_relacion(s, "DIRECTO")
    e = crear_envio_bultos(s, cuenta, n=1, estado=EstadoOperativo.DISPONIBLE_ASIGNACION, actores=operacion)
    h = hoja_sin_candado(s, hoja_id)
    payload = {
        "hoja_ruta_id": str(h.id),
        "vehiculo_id": str(h.vehiculo_id),
        "repartidor_id": str(h.repartidor_id),
    }
    ev = de_usuario(
        operacion, TipoEvento.ASIGNADO, envio_id=e.envio_id, bulto_id=e.bultos[0], payload=payload
    )
    registrar_evento(s, ev)
    return e


def test_api_mi_hoja_del_repartidor_y_del_superadministrador(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    hoja = _hoja(sesion_lucg, actores, "a")
    e = _asignado(sesion_lucg, hoja)
    r = api.get(URL, headers=cabeceras("repartidor_a", clave=None))
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["hoja"]["id"] == str(hoja)
    assert [b["bulto_id"] for b in cuerpo["hoja"]["por_recibir"]] == [str(e.bultos[0])]
    r = api.get(URL, headers=cabeceras("repartidor_b", clave=None))  # B no ve la hoja de A
    assert r.status_code == 200 and r.json()["hoja"] is None
    r = api.get(URL, headers=cabeceras("superadministrador", clave=None))
    assert r.status_code == 200 and r.json()["hoja"] is None


def test_api_coordinador_bodega_y_cuenta_403(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_lectura: Callable[..., dict[str, str]],
) -> None:
    externos = [cabeceras_lectura([rol], org_tipo="cuenta") for rol in ("administrador", "operador")]
    lectura = {"codigo": "X", "hora_dispositivo": HORA}
    transferencia = {"bulto_id": str(uuid.uuid4()), "hora_dispositivo": HORA}
    for h in [cabeceras("coordinador", clave=None), cabeceras("bodega", clave=None), *externos]:
        # `mia` no se lee como {hoja_id}: 403 por permiso y no 422 por uuid inválido.
        assert api.get(URL, headers=h).status_code == 403
        h = {**h, "Idempotency-Key": str(uuid.uuid4())}
        assert api.post(f"{URL}/recepciones", json=lectura, headers=h).status_code == 403
        assert api.post(f"{URL}/transferencias", json=transferencia, headers=h).status_code == 403


def test_api_escrituras_exigen_clave_y_no_aceptan_hoja_del_cliente(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    _hoja(sesion_lucg, actores, "a")
    sin_clave = cabeceras("repartidor_a", clave=None)
    lectura = {"codigo": "X", "hora_dispositivo": HORA}
    transferencia = {"bulto_id": str(uuid.uuid4()), "hora_dispositivo": HORA}
    assert api.post(f"{URL}/recepciones", json=lectura, headers=sin_clave).status_code == 400
    assert api.post(f"{URL}/transferencias", json=transferencia, headers=sin_clave).status_code == 400
    # La hoja la decide el servidor (T-3.1-44): un campo de más se rechaza.
    ajena = {**lectura, "hoja_ruta_id": str(uuid.uuid4())}
    r = api.post(f"{URL}/recepciones", json=ajena, headers=cabeceras("repartidor_a"))
    assert r.status_code == 422


def test_api_recibir_y_transferir_por_http(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    hoja_a = _hoja(sesion_lucg, actores, "a")
    hoja_b = _hoja(sesion_lucg, actores, "b")
    e = _asignado(sesion_lucg, hoja_a)
    lectura = {"codigo": e.codigos[0], "hora_dispositivo": HORA}

    h = cabeceras("repartidor_a")
    primero = api.post(f"{URL}/recepciones", json=lectura, headers=h)
    assert primero.status_code == 200, primero.text
    assert primero.json()["resultado"] == "RECIBIDO"
    segundo = api.post(f"{URL}/recepciones", json=lectura, headers=h)  # reenvío con la misma clave
    assert segundo.status_code == 200 and segundo.json() == primero.json()

    r = api.post(f"{URL}/recepciones", json=lectura, headers=cabeceras("repartidor_b"))
    assert r.status_code == 200 and r.json()["resultado"] == "TRANSFERIBLE"
    assert r.json()["bulto_id"] == str(e.bultos[0])

    cuerpo = {"bulto_id": str(e.bultos[0]), "hora_dispositivo": HORA}
    hb = cabeceras("repartidor_b")
    t1 = api.post(f"{URL}/transferencias", json=cuerpo, headers=hb)
    assert t1.status_code == 200, t1.text
    assert t1.json()["hoja_ruta_id"] == str(hoja_b)
    assert t1.json()["estado_bulto"] == "EN_PODER_REPARTIDOR"
    t2 = api.post(f"{URL}/transferencias", json=cuerpo, headers=hb)
    assert t2.status_code == 200 and t2.json() == t1.json()

    # T-3.2-31: cada evento guarda el teléfono que lo originó; los reenvíos no agregaron eventos.
    eventos = sesion_lucg.execute(
        text(
            "select tipo::text, dispositivo_id from app.eventos where bulto_id = :b"
            " and tipo::text in ('CUSTODIA_REPARTIDOR', 'TRANSFERENCIA') order by tipo::text"
        ),
        {"b": e.bultos[0]},
    ).all()
    assert [tuple(f) for f in eventos] == [
        ("CUSTODIA_REPARTIDOR", h["X-Dispositivo-Id"]),
        ("TRANSFERENCIA", hb["X-Dispositivo-Id"]),
    ]


def test_api_transferir_no_transferible_409(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    hoja_a = _hoja(sesion_lucg, actores, "a")
    _hoja(sesion_lucg, actores, "b")
    e = _asignado(sesion_lucg, hoja_a)  # ASIGNADO: aún en bodega, no lo tiene nadie
    cuerpo = {"bulto_id": str(e.bultos[0]), "hora_dispositivo": HORA}
    r = api.post(f"{URL}/transferencias", json=cuerpo, headers=cabeceras("repartidor_b"))
    assert r.status_code == 409 and r.json()["title"] == "NO_TRANSFERIBLE"


def test_api_superficie_sin_rechazo() -> None:
    """D-04, PR-11: ninguna ruta de hojas de ruta registra ni consulta un rechazo."""
    rutas = [
        (ruta, op.get("operationId", ""))
        for ruta, metodos in app.openapi()["paths"].items()
        if ruta.startswith("/api/v1/hojas-ruta")
        for op in metodos.values()
    ]
    assert {"hojas_mi_hoja", "hojas_recibir", "hojas_transferir"} <= {op for _, op in rutas}
    for ruta, op in rutas:
        assert "rechaz" not in ruta.lower() and "rechaz" not in op.lower()
