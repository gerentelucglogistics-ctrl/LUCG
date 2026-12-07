"""GET /api/v1/cuentas?conector=IMILE (fase 1.5, plan 01; hueco 2 de RESEARCH)."""

import uuid
from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.fabricas import crear_contrato, crear_cuenta, crear_cuenta_imile, fijar_contexto

URL = "/api/v1/cuentas"
Cabeceras = Callable[..., dict[str, str]]


def test_cuentas_imile_con_y_sin_contrato(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras
) -> None:
    con = crear_cuenta_imile(sesion_lucg, "IMILE con contrato")
    sin = crear_cuenta(sesion_lucg, f"IMILE sin contrato {uuid.uuid4().hex[:8]}")
    otra = crear_cuenta(sesion_lucg, f"Otro aliado {uuid.uuid4().hex[:8]}")
    directo = crear_cuenta(sesion_lucg, f"IMILE directo {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    r = api_lectura.get(URL, params={"conector": "IMILE"}, headers=cabeceras_lectura())
    assert r.status_code == 200, r.text
    por_id = {c["id"]: c for c in r.json()}
    assert por_id[str(con)]["contrato_vigente"] is True
    assert por_id[str(sin)]["contrato_vigente"] is False
    assert set(por_id[str(con)]) == {"id", "nombre", "tipo", "contrato_vigente"}
    assert str(otra) not in por_id
    assert str(directo) not in por_id
    orden = [c["contrato_vigente"] for c in r.json()]
    assert orden == sorted(orden, reverse=True)  # con contrato primero


def test_cuentas_imile_incluye_la_que_ya_importo(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras
) -> None:
    cuenta = crear_cuenta(sesion_lucg, f"Nombre distinto {uuid.uuid4().hex[:8]}")
    crear_contrato(sesion_lucg, cuenta)
    sesion_lucg.execute(
        text(
            "insert into app.importaciones (cuenta_id, tipo, sha256, ruta_storage, origen)"
            " values (:c, 'LLEGADA', repeat('a', 64), 'x/y.xlsx', 'CLI')"
        ),
        {"c": cuenta},
    )
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    r = api_lectura.get(URL, params={"conector": "IMILE"}, headers=cabeceras_lectura())
    assert str(cuenta) in {c["id"] for c in r.json()}


def test_cuentas_conector_desconocido_422(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    assert api_lectura.get(URL, params={"conector": "OTRO"}, headers=cabeceras_lectura()).status_code == 422
    assert api_lectura.get(URL, headers=cabeceras_lectura()).status_code == 422


def test_cuentas_matriz_de_permisos(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras
) -> None:
    cuenta = crear_cuenta_imile(sesion_lucg)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    params = {"conector": "IMILE"}
    assert api_lectura.get(URL, params=params).status_code == 401
    de_cuenta = cabeceras_lectura(roles=["usuario_cuenta"], org_tipo="cuenta", org_id=cuenta)
    assert api_lectura.get(URL, params=params, headers=de_cuenta).status_code == 403
    assert (
        api_lectura.get(URL, params=params, headers=cabeceras_lectura(roles=["repartidor"])).status_code
        == 403
    )
    assert api_lectura.get(URL, params=params, headers=cabeceras_lectura()).status_code == 200
    assert (
        api_lectura.get(
            URL, params=params, headers=cabeceras_lectura(roles=["superadministrador"])
        ).status_code
        == 200
    )
