"""El administrador de una cuenta gestiona su equipo por la API (fase 2.1, plan 10; D-14, D-15, D-11).

Solo operador y consulta, solo en su cuenta. La RLS de 0011 es la segunda barrera (`test_rls_completa.py`).
"""

import uuid
from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.conftest import GoTrueFalso
from tests.fabricas import crear_cuenta, crear_usuario, poner_estado_cuenta
from tests.usuarios.conftest import Llamar, TokenDe, correo_nuevo

BASE = "/api/v1/cuentas"
MOTIVO = {"motivo": "Cambió de puesto"}
AuthUsuario = Callable[[], tuple[uuid.UUID, str]]


def _nuevo(roles: list[str]) -> dict[str, object]:
    return {"nombre": "Persona Nueva", "correo": correo_nuevo(), "roles": roles}


def _admin(s: Session, token_de: TokenDe, cuenta: uuid.UUID) -> dict[str, str]:
    return token_de(crear_usuario(s, ["administrador"], org_tipo="cuenta", cuenta_id=cuenta))


def _estado(s: Session, usuario: uuid.UUID | str) -> str:
    consulta = text("select estado from app.usuarios where id = :i")
    return str(s.execute(consulta, {"i": str(usuario)}).scalar_one())


def test_admin_invita_operador_y_consulta_en_su_cuenta(
    llamar: Llamar, sesion_lucg: Session, token_de: TokenDe, gotrue_falso: GoTrueFalso
) -> None:
    a = crear_cuenta(sesion_lucg)
    admin = _admin(sesion_lucg, token_de, a)
    for rol in ("operador", "consulta"):
        cuerpo = _nuevo([rol])
        r = llamar("POST", f"/{a}/usuarios", cuerpo, cabeceras=admin, base=BASE)
        assert r.status_code == 201, r.text
        assert r.json()["roles"] == [rol] and r.json()["cuenta_id"] == str(a)
        assert r.json()["org_tipo"] == "cuenta"
        assert cuerpo["correo"] not in r.text
        auditoria = sesion_lucg.execute(
            text("select cuenta_id, valor_nuevo::text from app.auditoria where objeto_id = :i"),
            {"i": r.json()["id"]},
        ).one()
        assert auditoria[0] == a and cuerpo["correo"] not in auditoria[1]
    assert len(gotrue_falso.de("invite")) == 2


def test_admin_no_da_administrador_ni_roles_internos(
    llamar: Llamar, sesion_lucg: Session, token_de: TokenDe, gotrue_falso: GoTrueFalso
) -> None:
    a = crear_cuenta(sesion_lucg)
    admin = _admin(sesion_lucg, token_de, a)
    for roles in (
        ["administrador"],
        ["bodega"],
        ["superadministrador"],
        ["coordinador"],
        ["repartidor"],
        ["operador", "administrador"],
        ["inexistente"],
    ):
        r = llamar("POST", f"/{a}/usuarios", _nuevo(roles), cabeceras=admin, base=BASE)
        assert r.status_code == 422, (roles, r.text)
        assert r.json()["title"] == "ROL_NO_PERMITIDO"
    assert gotrue_falso.peticiones == []


def test_admin_no_invita_en_otra_cuenta(
    llamar: Llamar, sesion_lucg: Session, token_de: TokenDe, gotrue_falso: GoTrueFalso
) -> None:
    a, b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    admin = _admin(sesion_lucg, token_de, a)
    r = llamar("POST", f"/{b}/usuarios", _nuevo(["operador"]), cabeceras=admin, base=BASE)
    assert r.status_code == 403
    assert llamar("GET", f"/{b}/usuarios", cabeceras=admin, base=BASE).status_code == 403
    assert gotrue_falso.peticiones == []


def test_operador_y_consulta_no_gestionan(llamar: Llamar, sesion_lucg: Session, token_de: TokenDe) -> None:
    a = crear_cuenta(sesion_lucg)
    objetivo = crear_usuario(sesion_lucg, ["operador"], org_tipo="cuenta", cuenta_id=a)
    for rol in ("operador", "consulta"):
        t = token_de(crear_usuario(sesion_lucg, [rol], org_tipo="cuenta", cuenta_id=a))
        assert llamar("GET", f"/{a}/usuarios", cabeceras=t, base=BASE).status_code == 403
        r = llamar("POST", f"/{a}/usuarios", _nuevo(["consulta"]), cabeceras=t, base=BASE)
        assert r.status_code == 403
        r = llamar("POST", f"/{a}/usuarios/{objetivo}/desactivar", MOTIVO, cabeceras=t, base=BASE)
        assert r.status_code == 403
        r = llamar("POST", f"/{a}/usuarios/{objetivo}/reactivar", MOTIVO, cabeceras=t, base=BASE)
        assert r.status_code == 403
    assert _estado(sesion_lucg, objetivo) == "ACTIVO"


def test_admin_lista_solo_su_cuenta(llamar: Llamar, sesion_lucg: Session, token_de: TokenDe) -> None:
    a, b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    admin = _admin(sesion_lucg, token_de, a)
    propio = crear_usuario(sesion_lucg, ["operador"], org_tipo="cuenta", cuenta_id=a)
    ajeno = crear_usuario(sesion_lucg, ["operador"], org_tipo="cuenta", cuenta_id=b)
    interno = crear_usuario(sesion_lucg, ["bodega"])
    r = llamar("GET", f"/{a}/usuarios", cabeceras=admin, base=BASE)
    assert r.status_code == 200
    ids = {u["id"] for u in r.json()}
    assert str(propio) in ids and str(ajeno) not in ids and str(interno) not in ids
    assert {u["cuenta_id"] for u in r.json()} == {str(a)}


def test_admin_desactiva_y_reactiva_a_su_operador(
    llamar: Llamar, sesion_lucg: Session, token_de: TokenDe, gotrue_falso: GoTrueFalso
) -> None:
    a = crear_cuenta(sesion_lucg)
    admin = _admin(sesion_lucg, token_de, a)
    operador = crear_usuario(sesion_lucg, ["operador"], org_tipo="cuenta", cuenta_id=a)
    token = token_de(operador)
    assert llamar("GET", "", cabeceras=token, base="/api/v1/yo").status_code == 200

    r = llamar("POST", f"/{a}/usuarios/{operador}/desactivar", MOTIVO, cabeceras=admin, base=BASE)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "INACTIVO"
    assert gotrue_falso.baneos() == [(str(operador), "876000h")]
    assert llamar("GET", "", cabeceras=token, base="/api/v1/yo").status_code == 403
    cuenta_auditoria = sesion_lucg.execute(
        text("select cuenta_id from app.auditoria where accion = 'USUARIO_DESACTIVADO' and objeto_id = :i"),
        {"i": operador},
    ).scalar_one()
    assert cuenta_auditoria == a

    r = llamar("POST", f"/{a}/usuarios/{operador}/reactivar", MOTIVO, cabeceras=admin, base=BASE)
    assert r.status_code == 200 and r.json()["estado"] == "ACTIVO"
    assert gotrue_falso.baneos()[-1] == (str(operador), "none")
    assert llamar("GET", "", cabeceras=token, base="/api/v1/yo").status_code == 200


def test_admin_no_toca_administradores_ni_otras_cuentas(
    llamar: Llamar, sesion_lucg: Session, token_de: TokenDe, gotrue_falso: GoTrueFalso
) -> None:
    a, b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    admin_id = crear_usuario(sesion_lucg, ["administrador"], org_tipo="cuenta", cuenta_id=a)
    admin = token_de(admin_id)
    otro_admin = crear_usuario(sesion_lucg, ["administrador"], org_tipo="cuenta", cuenta_id=a)
    mixto = crear_usuario(sesion_lucg, ["operador", "administrador"], org_tipo="cuenta", cuenta_id=a)
    ajeno = crear_usuario(sesion_lucg, ["operador"], org_tipo="cuenta", cuenta_id=b)
    interno = crear_usuario(sesion_lucg, ["bodega"])
    for objetivo in (otro_admin, mixto, admin_id):  # misma cuenta, con rol de administrador: 403
        r = llamar("POST", f"/{a}/usuarios/{objetivo}/desactivar", MOTIVO, cabeceras=admin, base=BASE)
        assert r.status_code == 403, objetivo
    for objetivo in (ajeno, interno, uuid.uuid4()):  # no se revela su existencia: 404
        r = llamar("POST", f"/{a}/usuarios/{objetivo}/desactivar", MOTIVO, cabeceras=admin, base=BASE)
        assert r.status_code == 404 and r.json()["title"] == "USUARIO_NO_ENCONTRADO", objetivo
        r = llamar("POST", f"/{a}/usuarios/{objetivo}/reactivar", MOTIVO, cabeceras=admin, base=BASE)
        assert r.status_code == 404
    # con la cuenta de la ruta equivocada, ni siquiera el equipo ajeno
    r = llamar("POST", f"/{b}/usuarios/{ajeno}/desactivar", MOTIVO, cabeceras=admin, base=BASE)
    assert r.status_code == 403
    for u in (otro_admin, mixto, admin_id, ajeno, interno):
        assert _estado(sesion_lucg, u) == "ACTIVO"
    assert gotrue_falso.baneos() == []


def test_admin_invitar_correo_de_otra_org_es_409_generico(
    llamar: Llamar, sesion_lucg: Session, token_de: TokenDe, usuario_auth: AuthUsuario
) -> None:
    a, b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    admin = _admin(sesion_lucg, token_de, a)
    en_b, correo_b = usuario_auth()
    crear_usuario(sesion_lucg, ["operador"], org_tipo="cuenta", cuenta_id=b, usuario_id=en_b)
    en_lucg, correo_lucg = usuario_auth()
    crear_usuario(sesion_lucg, ["bodega"], usuario_id=en_lucg)
    en_a, correo_admin_a = usuario_auth()
    crear_usuario(sesion_lucg, ["administrador"], org_tipo="cuenta", cuenta_id=a, usuario_id=en_a)
    respuestas = []
    for correo in (correo_b, correo_lucg, correo_admin_a):
        cuerpo = {"nombre": "Intruso", "correo": correo, "roles": ["operador"]}
        r = llamar("POST", f"/{a}/usuarios", cuerpo, cabeceras=admin, base=BASE)
        assert r.status_code == 409 and r.json()["title"] == "USUARIO_NO_INVITABLE", r.text
        assert correo not in r.text
        respuestas.append(r.json())
    assert respuestas[0] == respuestas[1] == respuestas[2]
    # ninguna fila ajena cambió
    fila_b = sesion_lucg.execute(
        text("select org_tipo, cuenta_id, roles from app.usuarios where id = :i"), {"i": en_b}
    ).one()
    assert (fila_b[0], fila_b[1], list(fila_b[2])) == ("cuenta", b, ["operador"])
    roles_a = sesion_lucg.execute(
        text("select roles from app.usuarios where id = :i"), {"i": en_a}
    ).scalar_one()
    assert list(roles_a) == ["administrador"]


def test_admin_reinvita_a_un_operador_de_su_cuenta(
    llamar: Llamar, sesion_lucg: Session, token_de: TokenDe, usuario_auth: AuthUsuario
) -> None:
    a = crear_cuenta(sesion_lucg)
    admin = _admin(sesion_lucg, token_de, a)
    existente, correo = usuario_auth()
    crear_usuario(
        sesion_lucg, ["operador"], org_tipo="cuenta", cuenta_id=a, usuario_id=existente, estado="INACTIVO"
    )
    cuerpo = {"nombre": "Vuelve", "correo": correo, "roles": ["consulta"]}
    r = llamar("POST", f"/{a}/usuarios", cuerpo, cabeceras=admin, base=BASE)
    assert r.status_code == 201, r.text
    assert r.json()["id"] == str(existente) and r.json()["roles"] == ["consulta"]
    assert r.json()["estado"] == "ACTIVO"


def test_idempotencia_de_cada_cuenta_es_propia(
    llamar: Llamar, sesion_lucg: Session, token_de: TokenDe, gotrue_falso: GoTrueFalso
) -> None:
    a, b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    admin_a, admin_b = _admin(sesion_lucg, token_de, a), _admin(sesion_lucg, token_de, b)
    cuerpo_a, cuerpo_b = _nuevo(["operador"]), _nuevo(["consulta"])
    ra = llamar("POST", f"/{a}/usuarios", cuerpo_a, cabeceras=admin_a, clave="misma-clave", base=BASE)
    rb = llamar("POST", f"/{b}/usuarios", cuerpo_b, cabeceras=admin_b, clave="misma-clave", base=BASE)
    assert ra.status_code == 201 and rb.status_code == 201
    assert ra.json()["id"] != rb.json()["id"]
    repetida = llamar("POST", f"/{a}/usuarios", cuerpo_a, cabeceras=admin_a, clave="misma-clave", base=BASE)
    assert repetida.status_code == 201 and repetida.json() == ra.json()
    assert len(gotrue_falso.de("invite")) == 2  # la repetición no invita otra vez
    guardadas = sesion_lucg.execute(
        text("select clave, cuenta_id from app.idempotencia where clave like '%misma-clave'")
    ).all()
    assert {(c, str(i)) for c, i in guardadas} == {
        (f"usuarios:{a}:misma-clave", str(a)),
        (f"usuarios:{b}:misma-clave", str(b)),
    }


def test_cuenta_inactiva_deja_sin_acceso_al_administrador(
    llamar: Llamar, sesion_lucg: Session, token_de: TokenDe
) -> None:
    a = crear_cuenta(sesion_lucg)
    admin = _admin(sesion_lucg, token_de, a)
    assert llamar("GET", f"/{a}/usuarios", cabeceras=admin, base=BASE).status_code == 200
    poner_estado_cuenta(sesion_lucg, a, "INACTIVA")
    assert llamar("GET", f"/{a}/usuarios", cabeceras=admin, base=BASE).status_code == 403
    r = llamar("POST", f"/{a}/usuarios", _nuevo(["operador"]), cabeceras=admin, base=BASE)
    assert r.status_code == 403


def test_lucg_sigue_dando_administrador_a_una_cuenta(llamar: Llamar, sesion_lucg: Session) -> None:
    a = crear_cuenta(sesion_lucg)
    r = llamar("POST", f"/{a}/usuarios", _nuevo(["administrador"]), base=BASE)
    assert r.status_code == 201 and r.json()["roles"] == ["administrador"]
