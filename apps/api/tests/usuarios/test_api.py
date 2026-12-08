"""API de usuarios: ámbito de roles, listados, permisos y validación de entrada (fase 2.1, plan 09)."""

import uuid

import pytest
from sqlalchemy.orm import Session

from tests.conftest import GoTrueFalso
from tests.fabricas import crear_cuenta, crear_usuario
from tests.usuarios.conftest import Llamar, TokenDe, correo_nuevo

CUENTAS = "/api/v1/cuentas"


def test_ambito_interno_rechaza_roles_de_cuenta(llamar: Llamar, gotrue_falso: GoTrueFalso) -> None:
    for rol in ("consulta", "administrador", "operador", "no_existe"):
        r = llamar("POST", "", {"nombre": "X", "correo": correo_nuevo(), "roles": [rol]})
        assert r.status_code == 422, rol
        assert r.json()["title"] == "ROL_FUERA_DE_AMBITO"
    mezcla = {"nombre": "X", "correo": correo_nuevo(), "roles": ["bodega", "consulta"]}
    assert llamar("POST", "", mezcla).status_code == 422
    assert gotrue_falso.peticiones == []  # se valida antes de llamar a Auth


def test_ambito_de_cuenta_rechaza_roles_internos(llamar: Llamar, sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    for rol in ("bodega", "repartidor", "coordinador", "superadministrador"):
        r = llamar(
            "POST",
            f"/{cuenta}/usuarios",
            {"nombre": "X", "correo": correo_nuevo(), "roles": [rol]},
            base=CUENTAS,
        )
        assert r.status_code == 422, rol
        assert r.json()["title"] == "ROL_FUERA_DE_AMBITO"
    ok = llamar(
        "POST",
        f"/{cuenta}/usuarios",
        {"nombre": "X", "correo": correo_nuevo(), "roles": ["operador", "consulta"]},
        base=CUENTAS,
    )
    assert ok.status_code == 201 and ok.json()["roles"] == ["operador", "consulta"]


def test_listados_con_filtros(llamar: Llamar, sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    bodega = crear_usuario(sesion_lucg, ["bodega"])
    baja = crear_usuario(sesion_lucg, ["bodega"], estado="INACTIVO")
    externo = crear_usuario(sesion_lucg, ["consulta"], org_tipo="cuenta", cuenta_id=cuenta)

    todos = {u["id"]: u for u in llamar("GET", "").json()}
    assert {str(bodega), str(baja)} <= set(todos) and str(externo) not in todos
    assert all(u["org_tipo"] == "lucg" for u in todos.values())
    assert all(
        set(u) == {"id", "nombre", "org_tipo", "cuenta_id", "roles", "estado", "repartidor_id"}
        for u in todos.values()
    )

    inactivos = {u["id"] for u in llamar("GET", "", estado="INACTIVO").json()}
    assert str(baja) in inactivos and str(bodega) not in inactivos
    con_rol = {u["id"] for u in llamar("GET", "", rol="bodega", estado="ACTIVO").json()}
    assert str(bodega) in con_rol and str(baja) not in con_rol
    assert llamar("GET", "", estado="BORRADO").status_code == 422

    de_cuenta = llamar("GET", f"/{cuenta}/usuarios", base=CUENTAS)
    assert [u["id"] for u in de_cuenta.json()] == [str(externo)]
    assert llamar("GET", f"/{uuid.uuid4()}/usuarios", base=CUENTAS).status_code == 404


@pytest.mark.parametrize("rol", ["bodega", "repartidor", "administrador", "operador", "consulta"])
def test_sin_permiso_403(llamar: Llamar, sesion_lucg: Session, token_de: TokenDe, rol: str) -> None:
    externo = rol in {"administrador", "operador", "consulta"}
    cuenta = crear_cuenta(sesion_lucg)
    usuario = crear_usuario(
        sesion_lucg, [rol], org_tipo="cuenta" if externo else "lucg", cuenta_id=cuenta if externo else None
    )
    cabeceras = token_de(usuario)
    assert llamar("GET", "", cabeceras=cabeceras).status_code == 403
    cuerpo = {"nombre": "X", "correo": correo_nuevo(), "roles": ["bodega"]}
    assert llamar("POST", "", cuerpo, cabeceras=cabeceras).status_code == 403
    assert llamar("POST", f"/{usuario}/desactivar", {"motivo": "x"}, cabeceras=cabeceras).status_code == 403
    # el administrador sí gestiona SU cuenta desde el plan 10 (D-14, `test_admin_cuenta.py`)
    esperado = 200 if rol == "administrador" else 403
    assert llamar("GET", f"/{cuenta}/usuarios", cabeceras=cabeceras, base=CUENTAS).status_code == esperado
    assert llamar("GET", f"/{uuid.uuid4()}/usuarios", cabeceras=cabeceras, base=CUENTAS).status_code == 403


def test_sin_token_401(llamar: Llamar, api_lectura: object) -> None:
    r = api_lectura.get("/api/v1/usuarios")  # type: ignore[attr-defined]
    assert r.status_code == 401


def test_entrada_invalida_422(llamar: Llamar) -> None:
    base = {"nombre": "X", "correo": correo_nuevo(), "roles": ["bodega"]}
    assert llamar("POST", "", {**base, "correo": "sin-arroba"}).status_code == 422
    assert llamar("POST", "", {**base, "roles": []}).status_code == 422
    assert llamar("POST", "", {**base, "nombre": "   "}).status_code == 422
    assert llamar("POST", "", {**base, "extra": 1}).status_code == 422
    assert llamar("POST", f"/{uuid.uuid4()}/desactivar", {"motivo": ""}).status_code == 422


def test_el_correo_se_normaliza_a_minusculas(llamar: Llamar, gotrue_falso: GoTrueFalso) -> None:
    correo = correo_nuevo()
    r = llamar("POST", "", {"nombre": "X", "correo": f"  {correo.upper()} ", "roles": ["bodega"]})
    assert r.status_code == 201
    assert gotrue_falso.de("invite")[0]["cuerpo"]["email"] == correo
