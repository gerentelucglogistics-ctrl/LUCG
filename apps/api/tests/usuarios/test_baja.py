"""Baja, reactivación y cambio de roles (fase 2.1, plan 09; D-01, D-03, D-15, D-16)."""

import uuid
from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.conftest import GoTrueFalso
from tests.fabricas import crear_cuenta, crear_usuario
from tests.usuarios.conftest import Llamar, TokenDe, crear_ficha, ser_unico_superadministrador

MOTIVO = {"motivo": "Salió de la empresa"}


def _estado(s: Session, usuario: uuid.UUID | str) -> str:
    return str(
        s.execute(text("select estado from app.usuarios where id = :i"), {"i": str(usuario)}).scalar_one()
    )


def test_baja_corta_el_acceso_y_banea(
    llamar: Llamar,
    sesion_lucg: Session,
    gotrue_falso: GoTrueFalso,
    emitir_token: Callable[..., str],
) -> None:
    usuario = crear_usuario(sesion_lucg, ["bodega"])
    token = {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}
    assert llamar("GET", "", cabeceras=token, base="/api/v1/yo").status_code == 200

    r = llamar("POST", f"/{usuario}/desactivar", MOTIVO)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "INACTIVO"
    assert _estado(sesion_lucg, usuario) == "INACTIVO"  # la fila se conserva
    assert gotrue_falso.baneos() == [(str(usuario), "876000h")]
    auditoria = (
        sesion_lucg.execute(
            text("select motivo from app.auditoria where accion = 'USUARIO_DESACTIVADO' and objeto_id = :i"),
            {"i": usuario},
        )
        .scalars()
        .all()
    )
    assert auditoria == [MOTIVO["motivo"]]
    assert llamar("GET", "", cabeceras=token, base="/api/v1/yo").status_code == 403

    r = llamar("POST", f"/{usuario}/reactivar", {"motivo": "Regresó"})
    assert r.status_code == 200 and r.json()["estado"] == "ACTIVO"
    assert gotrue_falso.baneos()[-1] == (str(usuario), "none")
    assert llamar("GET", "", cabeceras=token, base="/api/v1/yo").status_code == 200
    assert llamar("POST", f"/{usuario}/reactivar", MOTIVO).status_code == 409


def test_baja_con_baneo_fallido_sigue_inactivo_y_avisa_a_sentry(
    llamar: Llamar,
    sesion_lucg: Session,
    gotrue_falso: GoTrueFalso,
    avisos_sentry: list[str],
) -> None:
    usuario = crear_usuario(sesion_lucg, ["bodega"])
    gotrue_falso.fallar_baneo = True
    r = llamar("POST", f"/{usuario}/desactivar", MOTIVO)
    assert r.status_code == 200 and r.json()["estado"] == "INACTIVO"
    assert _estado(sesion_lucg, usuario) == "INACTIVO"
    assert avisos_sentry == ["usuarios: no se pudo banear (AuthNoDisponible)"]
    assert llamar("POST", f"/{usuario}/desactivar", MOTIVO).status_code == 409  # ya inactivo


def test_baja_ultimo_superadministrador_no_se_puede(
    llamar: Llamar, sesion_lucg: Session, gotrue_falso: GoTrueFalso, token_de: TokenDe
) -> None:
    unico = crear_usuario(sesion_lucg, ["superadministrador"])
    ser_unico_superadministrador(sesion_lucg, unico)
    token = token_de(unico)  # el actor es el propio superadministrador
    r = llamar("POST", f"/{unico}/desactivar", MOTIVO, cabeceras=token)
    assert r.status_code == 409 and r.json()["title"] == "ULTIMO_SUPERADMINISTRADOR"
    r = llamar("PATCH", f"/{unico}", {"roles": ["coordinador"]}, cabeceras=token)
    assert r.status_code == 409 and r.json()["title"] == "ULTIMO_SUPERADMINISTRADOR"
    assert _estado(sesion_lucg, unico) == "ACTIVO"
    assert gotrue_falso.peticiones == []

    # con otro superadministrador activo, sí se puede dar de baja a uno
    otro = crear_usuario(sesion_lucg, ["superadministrador"])
    assert llamar("POST", f"/{unico}/desactivar", MOTIVO, cabeceras=token_de(otro)).status_code == 200
    assert _estado(sesion_lucg, unico) == "INACTIVO"


def test_coordinador_no_da_de_baja_a_un_superadministrador(llamar: Llamar, sesion_lucg: Session) -> None:
    jefe = crear_usuario(sesion_lucg, ["superadministrador"])
    assert llamar("POST", f"/{jefe}/desactivar", MOTIVO, roles=["coordinador"]).status_code == 403
    assert llamar("PATCH", f"/{jefe}", {"roles": ["bodega"]}, roles=["coordinador"]).status_code == 403
    assert _estado(sesion_lucg, jefe) == "ACTIVO"


def test_baja_de_usuario_de_cuenta_por_la_ruta_de_cuenta(llamar: Llamar, sesion_lucg: Session) -> None:
    cuenta, otra = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    usuario = crear_usuario(sesion_lucg, ["operador"], org_tipo="cuenta", cuenta_id=cuenta)
    base = "/api/v1/cuentas"
    # no se alcanza por la ruta interna ni por la cuenta equivocada
    assert llamar("POST", f"/{usuario}/desactivar", MOTIVO).status_code == 404
    assert llamar("POST", f"/{otra}/usuarios/{usuario}/desactivar", MOTIVO, base=base).status_code == 404
    r = llamar("POST", f"/{cuenta}/usuarios/{usuario}/desactivar", MOTIVO, base=base)
    assert r.status_code == 200 and r.json()["estado"] == "INACTIVO"
    r = llamar("POST", f"/{cuenta}/usuarios/{usuario}/reactivar", MOTIVO, base=base)
    assert r.status_code == 200 and r.json()["estado"] == "ACTIVO"


def test_baja_inexistente_404(llamar: Llamar) -> None:
    assert llamar("POST", f"/{uuid.uuid4()}/desactivar", MOTIVO).status_code == 404


def test_roles_varios_dan_la_union_de_permisos(
    llamar: Llamar, sesion_lucg: Session, emitir_token: Callable[..., str]
) -> None:
    usuario = crear_usuario(sesion_lucg, ["bodega"])
    ficha = crear_ficha(sesion_lucg)
    token = {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}
    antes = llamar("GET", "", cabeceras=token, base="/api/v1/yo").json()["permisos"]
    r = llamar("PATCH", f"/{usuario}", {"roles": ["bodega", "repartidor"], "repartidor_id": str(ficha)})
    assert r.status_code == 200, r.text
    assert r.json()["roles"] == ["bodega", "repartidor"] and r.json()["repartidor_id"] == str(ficha)
    despues = llamar("GET", "", cabeceras=token, base="/api/v1/yo").json()["permisos"]
    assert "prueba_campo.registrar" in despues and "prueba_campo.registrar" not in antes
    assert set(antes) <= set(despues)
    auditoria = sesion_lucg.execute(
        text(
            "select count(*) from app.auditoria where accion = 'USUARIO_ROLES_CAMBIADOS' and objeto_id = :i"
        ),
        {"i": usuario},
    ).scalar_one()
    assert auditoria == 1


def _ficha_de(s: Session, ficha: uuid.UUID) -> str | None:
    valor = s.execute(
        text("select usuario_id::text from app.repartidores where id = :i"), {"i": ficha}
    ).scalar_one()
    return None if valor is None else str(valor)


def test_quitar_el_rol_repartidor_libera_la_ficha_y_lo_audita(llamar: Llamar, sesion_lucg: Session) -> None:
    """WR-06: sin el rol repartidor la ficha queda libre y se puede ligar a otra persona (D-17)."""
    usuario = crear_usuario(sesion_lucg, ["bodega"])
    ficha = crear_ficha(sesion_lucg)
    r = llamar("PATCH", f"/{usuario}", {"roles": ["bodega", "repartidor"], "repartidor_id": str(ficha)})
    assert r.status_code == 200, r.text
    assert _ficha_de(sesion_lucg, ficha) == str(usuario)

    r = llamar("PATCH", f"/{usuario}", {"roles": ["bodega"]})
    assert r.status_code == 200, r.text
    assert r.json()["repartidor_id"] is None
    assert _ficha_de(sesion_lucg, ficha) is None
    marcas = sesion_lucg.execute(
        text(
            "select coalesce(valor_nuevo ->> 'ficha_desligada', '-') from app.auditoria"
            " where accion = 'USUARIO_ROLES_CAMBIADOS' and objeto_id = :i"
        ),
        {"i": usuario},
    ).scalars()
    assert sorted(marcas) == ["-", "true"]  # solo el cambio que quitó el rol desliga la ficha

    otro = crear_usuario(sesion_lucg, ["bodega"])
    r = llamar("PATCH", f"/{otro}", {"roles": ["repartidor"], "repartidor_id": str(ficha)})
    assert r.status_code == 200, r.text
    assert _ficha_de(sesion_lucg, ficha) == str(otro)


def test_roles_rechaza_ambito_ficha_y_superiores(llamar: Llamar, sesion_lucg: Session) -> None:
    usuario = crear_usuario(sesion_lucg, ["bodega"])
    assert llamar("PATCH", f"/{usuario}", {"roles": ["consulta"]}).status_code == 422
    assert llamar("PATCH", f"/{usuario}", {"roles": []}).status_code == 422
    r = llamar("PATCH", f"/{usuario}", {"roles": ["repartidor"]})
    assert r.status_code == 422 and r.json()["title"] == "FICHA_REPARTIDOR_REQUERIDA"
    assert (
        llamar("PATCH", f"/{usuario}", {"roles": ["coordinador"]}, roles=["coordinador"]).status_code == 403
    )
    assert (
        llamar("PATCH", f"/{usuario}", {"roles": ["coordinador"]}, roles=["superadministrador"]).status_code
        == 200
    )
    assert llamar("PATCH", f"/{uuid.uuid4()}", {"roles": ["bodega"]}).status_code == 404
