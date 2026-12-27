"""Rutas /api/v1/bodega de clasificación y catálogos (fase 2.5, D-01, D-14, D-17; Pitfall 5)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo
from tests.bodega.conftest import Cabeceras
from tests.envios.conftest import Actores
from tests.fabricas import crear_usuario
from tests.fabricas_bodega import crear_envio_bultos, crear_zona

URL = "/api/v1/bodega"
HORA = "2026-12-11T10:00:00-05:00"


def _token_de_cuenta(
    s: Session, emitir_token: Any, cuenta_id: uuid.UUID, clave: str | None = None
) -> dict[str, str]:
    usuario = crear_usuario(s, ["administrador"], org_tipo="cuenta", cuenta_id=cuenta_id)
    h = {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}
    if clave is not None:
        h["Idempotency-Key"] = clave
    return h


def _clasificar(api: TestClient, h: dict[str, str], bulto: uuid.UUID, zona: uuid.UUID, **extra: Any) -> Any:
    cuerpo = {"bulto_id": str(bulto), "zona_id": str(zona), "hora_dispositivo": HORA, **extra}
    return api.post(f"{URL}/clasificaciones", json=cuerpo, headers=h)


def _clasificados(s: Session, envio_id: uuid.UUID) -> int:
    n: int = s.execute(
        text("select count(*) from app.eventos where envio_id = :e and tipo::text = 'CLASIFICADO'"),
        {"e": envio_id},
    ).scalar_one()
    return n


# --- catálogos ------------------------------------------------------------------------------------


def test_zonas_con_bodega(api: TestClient, cabeceras: Cabeceras, zona_activa: uuid.UUID) -> None:
    r = api.get(f"{URL}/zonas", headers=cabeceras("bodega", clave=None))
    assert r.status_code == 200, r.text
    zonas = {z["id"]: z for z in r.json()}
    assert str(zona_activa) in zonas and zonas[str(zona_activa)]["municipio_codigo"] == "05045"


def test_zonas_con_usuario_de_cuenta_403(
    api: TestClient, sesion_lucg: Session, emitir_token: Any, cuenta_directo: uuid.UUID
) -> None:
    r = api.get(f"{URL}/zonas", headers=_token_de_cuenta(sesion_lucg, emitir_token, cuenta_directo))
    assert r.status_code == 403


def test_cuentas_con_bodega_sin_cuentas_ver(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    cuenta_imile: uuid.UUID,
) -> None:
    """ME-03: bodega filtra Retenidos por cuenta sin `cuentas.ver` (GET /cuentas da 403): id y nombre."""
    h = cabeceras("bodega", clave=None)
    assert api.get("/api/v1/cuentas", headers=h).status_code == 403
    r = api.get(f"{URL}/cuentas", headers=h)
    assert r.status_code == 200, r.text
    cuentas = {c["id"]: c for c in r.json()}
    assert {str(cuenta_directo), str(cuenta_imile)} <= set(cuentas)
    assert set(cuentas[str(cuenta_directo)]) == {"id", "nombre"}
    # Con el orden de la base: Python no ordena igual las tildes ni los espacios.
    por_nombre = text("select nombre from app.cuentas where id = any(:ids) order by nombre")
    esperados = sesion_lucg.execute(por_nombre, {"ids": [uuid.UUID(i) for i in cuentas]}).scalars().all()
    assert [c["nombre"] for c in r.json()] == esperados


def test_cuentas_sin_envios_bloquear_403(
    api: TestClient, sesion_lucg: Session, emitir_token: Any, cuenta_directo: uuid.UUID
) -> None:
    r = api.get(f"{URL}/cuentas", headers=_token_de_cuenta(sesion_lucg, emitir_token, cuenta_directo))
    assert r.status_code == 403


def test_motivos_bloqueo(api: TestClient, cabeceras: Cabeceras) -> None:
    r = api.get(f"{URL}/motivos-bloqueo", headers=cabeceras("bodega", clave=None))
    assert r.status_code == 200, r.text
    motivos = {m["codigo"]: m["seleccionable"] for m in r.json()}
    assert motivos["NO_UBICADO"] is False and motivos["OTRO"] is True


# --- zona del envío (D-17) ---------------------------------------------------------------------------


def test_zona_del_envio_sin_zona_y_con_zona(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, actores=actores)
    r = api.get(f"{URL}/envios/{e.envio_id}/zona", headers=cabeceras("bodega", clave=None))
    assert r.status_code == 200, r.text
    assert r.json()["zona_actual"] is None and r.json()["requiere_zona"] is True
    assert r.json()["zona_propuesta"]["id"] == str(zona_activa)

    assert _clasificar(api, cabeceras("bodega"), e.bultos[0], zona_activa).status_code == 200
    r = api.get(f"{URL}/envios/{e.envio_id}/zona", headers=cabeceras("bodega", clave=None))
    assert r.json()["zona_actual"]["id"] == str(zona_activa) and r.json()["requiere_zona"] is False


def test_zona_del_envio_sin_propuesta_con_dos_zonas(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, actores=actores)
    crear_zona(sesion_lucg)
    r = api.get(f"{URL}/envios/{e.envio_id}/zona", headers=cabeceras("coordinador", clave=None))
    assert r.json() == {"zona_actual": None, "zona_propuesta": None, "requiere_zona": True}


# --- lectura -------------------------------------------------------------------------------------------


def test_lectura_con_bodega(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, actores=actores)
    cuerpo = {"codigo": e.codigos[0], "hora_dispositivo": HORA}
    r = api.post(f"{URL}/clasificacion/lecturas", json=cuerpo, headers=cabeceras("bodega", clave=None))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["resultado"] == "IDENTIFICADO" and d["bulto_id"] == str(e.bultos[0])
    assert d["zona_propuesta"]["id"] == str(zona_activa) and d["posicion"] == "1 de 3"
    # Sin datos del destinatario (T-2.5-27).
    assert not {"destinatario", "telefono", "direccion"} & set(d)
    assert _clasificados(sesion_lucg, e.envio_id) == 0


def test_lectura_sin_permiso_de_clasificar_403(api: TestClient, cabeceras: Cabeceras) -> None:
    cuerpo = {"codigo": "X", "hora_dispositivo": HORA}
    r = api.post(f"{URL}/clasificacion/lecturas", json=cuerpo, headers=cabeceras("repartidor", clave=None))
    assert r.status_code == 403


def test_lectura_campos_de_mas_o_codigo_enorme_422(api: TestClient, cabeceras: Cabeceras) -> None:
    h = cabeceras("bodega", clave=None)
    r = api.post(
        f"{URL}/clasificacion/lecturas", json={"codigo": "X", "hora_dispositivo": HORA, "x": 1}, headers=h
    )
    assert r.status_code == 422
    r = api.post(
        f"{URL}/clasificacion/lecturas", json={"codigo": "X" * 201, "hora_dispositivo": HORA}, headers=h
    )
    assert r.status_code == 422


# --- clasificar (D-14) --------------------------------------------------------------------------------


def test_clasificar_sin_idempotency_key(
    api: TestClient, cabeceras: Cabeceras, zona_activa: uuid.UUID
) -> None:
    r = _clasificar(api, cabeceras("bodega", clave=None), uuid.uuid4(), zona_activa)
    assert r.status_code == 400 and r.json()["title"] == "IDEMPOTENCY_KEY_REQUERIDA"


def test_clasificar_y_reenviar_misma_respuesta(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, actores=actores)
    h = cabeceras("bodega")
    r1 = _clasificar(api, h, e.bultos[0], zona_activa)
    assert r1.status_code == 200, r1.text
    d = r1.json()
    assert d["estado_bulto"] == "DISPONIBLE_ASIGNACION" and d["estado_envio"] == "RECIBIDO_BODEGA"
    assert (d["clasificados"], d["total_bultos"]) == (1, 3) and d["zona"]["id"] == str(zona_activa)
    r2 = _clasificar(api, h, e.bultos[0], zona_activa)
    assert r2.status_code == 200 and r2.json() == d
    assert _clasificados(sesion_lucg, e.envio_id) == 1


def test_clasificar_diferencia_sin_confirmar_409(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
) -> None:
    e = crear_envio_bultos(
        sesion_lucg, cuenta_directo, estado=EstadoOperativo.CON_DIFERENCIA_RECEPCION, actores=actores
    )
    r = _clasificar(api, cabeceras("bodega"), e.bultos[0], zona_activa)
    assert r.status_code == 409 and r.json()["title"] == "DIFERENCIA_SIN_CONFIRMAR"
    # "true" como texto no es confirmación (StrictBool).
    r = _clasificar(api, cabeceras("bodega"), e.bultos[0], zona_activa, confirma_diferencia="true")
    assert r.status_code == 422
    r = _clasificar(api, cabeceras("bodega"), e.bultos[0], zona_activa, confirma_diferencia=True)
    assert r.status_code == 200, r.text


def test_clasificar_sin_permiso_403(api: TestClient, cabeceras: Cabeceras, zona_activa: uuid.UUID) -> None:
    assert _clasificar(api, cabeceras("repartidor"), uuid.uuid4(), zona_activa).status_code == 403


def test_clasificar_bulto_inexistente_404(
    api: TestClient, cabeceras: Cabeceras, zona_activa: uuid.UUID
) -> None:
    r = _clasificar(api, cabeceras("coordinador"), uuid.uuid4(), zona_activa)
    assert r.status_code == 404 and r.json()["title"] == "BULTO_NO_ENCONTRADO"


@pytest.mark.parametrize(
    "operacion",
    [
        "bodega_listar_zonas",
        "bodega_listar_cuentas",
        "bodega_listar_motivos",
        "bodega_zona_envio",
        "bodega_leer_para_clasificar",
        "bodega_clasificar",
    ],
)
def test_operation_id_estables(operacion: str) -> None:
    from app.main import app

    ids = {
        op.get("operationId")
        for ruta, metodos in app.openapi()["paths"].items()
        if ruta.startswith(URL)
        for op in metodos.values()
    }
    assert operacion in ids
