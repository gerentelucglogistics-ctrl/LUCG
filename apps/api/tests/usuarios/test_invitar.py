"""Invitar usuarios (fase 2.1, plan 09; D-06, D-13, D-16, D-17): la API invita con la clave de servicio."""

import logging
import uuid
from collections.abc import Callable

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.conftest import URL_CLAVE_PRUEBA, GoTrueFalso
from tests.fabricas import crear_cuenta, crear_usuario
from tests.usuarios.conftest import Llamar, correo_nuevo, crear_ficha

AuthUsuario = Callable[[], tuple[uuid.UUID, str]]


def _fila(s: Session, usuario: str | uuid.UUID) -> tuple[str, str, list[str], str | None] | None:
    f = s.execute(
        text("select org_tipo, estado, roles, cuenta_id::text from app.usuarios where id = :i"),
        {"i": str(usuario)},
    ).one_or_none()
    return None if f is None else (f[0], f[1], list(f[2]), f[3])


def _auditoria_texto(s: Session, usuario: str) -> str:
    """Lo que la invitación dejó en la auditoría, como texto."""
    filas = s.execute(
        text(
            "select coalesce(valor_nuevo::text, '') || coalesce(valor_anterior::text, '')"
            " || coalesce(motivo, '') from app.auditoria where objeto_id = :i"
        ),
        {"i": usuario},
    ).scalars()
    return " ".join(filas)


def _idempotencia_texto(s: Session, usuario: str) -> str:
    """La respuesta guardada para repetir la invitación, como texto."""
    filas = s.execute(
        text("select respuesta::text from app.idempotencia where respuesta ->> 'id' = :i"), {"i": usuario}
    ).scalars()
    return " ".join(filas)


def test_invitar_bodega_por_coordinador(
    llamar: Llamar,
    gotrue_falso: GoTrueFalso,
    sesion_lucg: Session,
    caplog: pytest.LogCaptureFixture,
) -> None:
    correo = correo_nuevo()
    with caplog.at_level(logging.DEBUG):
        r = llamar("POST", "", {"nombre": "Bodeguero Uno", "correo": correo, "roles": ["bodega"]})
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert set(cuerpo) == {"id", "nombre", "org_tipo", "cuenta_id", "roles", "estado", "repartidor_id"}
    assert cuerpo["roles"] == ["bodega"] and cuerpo["estado"] == "ACTIVO" and cuerpo["org_tipo"] == "lucg"
    assert correo not in r.text

    (invitacion,) = gotrue_falso.de("invite")
    assert invitacion["params"] == {"redirect_to": URL_CLAVE_PRUEBA}
    assert invitacion["cuerpo"]["email"] == correo
    assert str(gotrue_falso.ids[correo]) == cuerpo["id"]
    assert _fila(sesion_lucg, cuerpo["id"]) == ("lucg", "ACTIVO", ["bodega"], None)

    auditoria = _auditoria_texto(sesion_lucg, cuerpo["id"])
    assert "roles" in auditoria and correo not in auditoria and "Bodeguero" not in auditoria
    acciones = sesion_lucg.execute(
        text("select accion from app.auditoria where objeto_id = :i"), {"i": cuerpo["id"]}
    ).scalars()
    assert list(acciones) == ["USUARIO_INVITADO"]
    guardada = _idempotencia_texto(sesion_lucg, cuerpo["id"])
    assert guardada and correo not in guardada
    assert correo not in caplog.text


def test_invitar_superior_solo_superadministrador(llamar: Llamar) -> None:
    for rol in ("coordinador", "superadministrador"):
        cuerpo = {"nombre": "Otro", "correo": correo_nuevo(), "roles": [rol]}
        assert llamar("POST", "", cuerpo, roles=["coordinador"]).status_code == 403
        assert llamar("POST", "", cuerpo, roles=["superadministrador"]).status_code == 201
    mezcla = {"nombre": "Mixto", "correo": correo_nuevo(), "roles": ["bodega", "coordinador"]}
    assert llamar("POST", "", mezcla, roles=["coordinador"]).status_code == 403


def test_invitar_admin_de_cuenta_por_coordinador(llamar: Llamar, sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    cuerpo = {"nombre": "Admin Cuenta", "correo": correo_nuevo(), "roles": ["administrador"]}
    r = llamar("POST", f"/{cuenta}/usuarios", cuerpo, base="/api/v1/cuentas")
    assert r.status_code == 201, r.text
    assert r.json()["org_tipo"] == "cuenta" and r.json()["cuenta_id"] == str(cuenta)
    assert _fila(sesion_lucg, r.json()["id"]) == ("cuenta", "ACTIVO", ["administrador"], str(cuenta))


def test_invitar_a_cuenta_inexistente_404(llamar: Llamar) -> None:
    cuerpo = {"nombre": "Admin", "correo": correo_nuevo(), "roles": ["administrador"]}
    r = llamar("POST", f"/{uuid.uuid4()}/usuarios", cuerpo, base="/api/v1/cuentas")
    assert r.status_code == 404 and r.json()["title"] == "CUENTA_NO_ENCONTRADA"


def test_invitar_correo_de_otra_org_es_409_generico(
    llamar: Llamar, sesion_lucg: Session, usuario_auth: AuthUsuario, gotrue_falso: GoTrueFalso
) -> None:
    usuario, correo = usuario_auth()
    cuenta = crear_cuenta(sesion_lucg)
    crear_usuario(sesion_lucg, ["operador"], org_tipo="cuenta", cuenta_id=cuenta, usuario_id=usuario)
    r = llamar("POST", "", {"nombre": "Intruso", "correo": correo, "roles": ["bodega"]})
    assert r.status_code == 409
    assert r.json()["title"] == "USUARIO_NO_INVITABLE"
    assert correo not in r.text and str(cuenta) not in r.text and "cuenta" not in r.json()["detail"].lower()
    assert gotrue_falso.peticiones == []
    assert _fila(sesion_lucg, usuario) == ("cuenta", "ACTIVO", ["operador"], str(cuenta))
    # y al revés: un usuario interno no se invita como usuario de una cuenta
    interno, correo_interno = usuario_auth()
    crear_usuario(sesion_lucg, ["bodega"], usuario_id=interno)
    cuerpo = {"nombre": "Otro", "correo": correo_interno, "roles": ["operador"]}
    assert llamar("POST", f"/{cuenta}/usuarios", cuerpo, base="/api/v1/cuentas").status_code == 409


def test_invitar_misma_org_actualiza_roles_y_manda_recuperacion(
    llamar: Llamar, sesion_lucg: Session, usuario_auth: AuthUsuario, gotrue_falso: GoTrueFalso
) -> None:
    usuario, correo = usuario_auth()
    crear_usuario(sesion_lucg, ["bodega"], usuario_id=usuario)
    r = llamar(
        "POST",
        "",
        {"nombre": "Ya Existia", "correo": correo, "roles": ["bodega", "repartidor"]},
    )
    assert r.status_code == 422  # el rol repartidor exige ficha (D-17)
    ficha = crear_ficha(sesion_lucg)
    r = llamar(
        "POST",
        "",
        {
            "nombre": "Ya Existia",
            "correo": correo,
            "roles": ["bodega", "repartidor"],
            "repartidor_id": str(ficha),
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["id"] == str(usuario)
    assert _fila(sesion_lucg, usuario) == ("lucg", "ACTIVO", ["bodega", "repartidor"], None)
    assert gotrue_falso.de("invite") == []
    assert [p["cuerpo"] for p in gotrue_falso.de("recover")] == [{"email": correo}]
    assert gotrue_falso.baneos() == [(str(usuario), "none")]


def test_reinvitar_inactivo_misma_org_desbanea(
    llamar: Llamar,
    sesion_lucg: Session,
    usuario_auth: AuthUsuario,
    gotrue_falso: GoTrueFalso,
    emitir_token: Callable[..., str],
) -> None:
    usuario, correo = usuario_auth()
    crear_usuario(sesion_lucg, ["bodega"], estado="INACTIVO", usuario_id=usuario)
    token = {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}
    assert llamar("GET", "", cabeceras=token, base="/api/v1/yo").status_code == 403  # baja: D-01

    r = llamar("POST", "", {"nombre": "Vuelve", "correo": correo, "roles": ["bodega"]})
    assert r.status_code == 201, r.text
    assert r.json()["estado"] == "ACTIVO"
    assert _fila(sesion_lucg, usuario) == ("lucg", "ACTIVO", ["bodega"], None)
    assert gotrue_falso.baneos() == [(str(usuario), "none")]
    assert len(gotrue_falso.de("recover")) == 1
    assert llamar("GET", "", cabeceras=token, base="/api/v1/yo").status_code == 200


def test_reinvitar_con_desbaneo_fallido_avisa_a_sentry_y_sigue(
    llamar: Llamar,
    sesion_lucg: Session,
    usuario_auth: AuthUsuario,
    gotrue_falso: GoTrueFalso,
    avisos_sentry: list[str],
) -> None:
    usuario, correo = usuario_auth()
    crear_usuario(sesion_lucg, ["bodega"], estado="INACTIVO", usuario_id=usuario)
    gotrue_falso.fallar_baneo = True
    r = llamar("POST", "", {"nombre": "Vuelve", "correo": correo, "roles": ["bodega"]})
    assert r.status_code == 201, r.text
    assert _fila(sesion_lucg, usuario) == ("lucg", "ACTIVO", ["bodega"], None)
    assert avisos_sentry == ["usuarios: no se pudo desbanear (AuthNoDisponible)"]
    assert correo not in avisos_sentry[0]


def test_reinvitar_no_degrada_a_un_superadministrador_sin_permiso(
    llamar: Llamar, sesion_lucg: Session, usuario_auth: AuthUsuario
) -> None:
    usuario, correo = usuario_auth()
    crear_usuario(sesion_lucg, ["superadministrador"], usuario_id=usuario)
    r = llamar("POST", "", {"nombre": "Jefe", "correo": correo, "roles": ["bodega"]}, roles=["coordinador"])
    assert r.status_code == 403
    assert _fila(sesion_lucg, usuario) == ("lucg", "ACTIVO", ["superadministrador"], None)


def test_invitar_usuario_de_auth_sin_fila_crea_la_fila(
    llamar: Llamar, sesion_lucg: Session, usuario_auth: AuthUsuario, gotrue_falso: GoTrueFalso
) -> None:
    usuario, correo = usuario_auth()
    r = llamar("POST", "", {"nombre": "Sin Fila", "correo": correo, "roles": ["bodega"]})
    assert r.status_code == 201, r.text
    assert _fila(sesion_lucg, usuario) == ("lucg", "ACTIVO", ["bodega"], None)
    assert len(gotrue_falso.de("recover")) == 1


def test_invitar_correo_no_enviado_502_y_no_queda_fila(
    llamar: Llamar,
    gotrue_falso: GoTrueFalso,
    sesion_lucg: Session,
    cabeceras_lectura: Callable[..., dict[str, str]],
) -> None:
    gotrue_falso.forzar = "email_address_not_authorized"
    correo = correo_nuevo()
    actor = cabeceras_lectura()
    antes = sesion_lucg.execute(text("select count(*) from app.usuarios")).scalar_one()
    r = llamar("POST", "", {"nombre": "Sin Correo", "correo": correo, "roles": ["bodega"]}, cabeceras=actor)
    assert r.status_code == 502
    assert r.json()["title"] == "CORREO_NO_ENVIADO"
    assert correo not in r.text
    assert sesion_lucg.execute(text("select count(*) from app.usuarios")).scalar_one() == antes


def test_reintento_tras_correo_no_enviado_con_clave_nueva_reenvia(
    llamar: Llamar, sesion_lucg: Session, usuario_auth: AuthUsuario, gotrue_falso: GoTrueFalso
) -> None:
    """Reinvitar: `/recover` falla DESPUÉS del commit (502). La consola rota la clave (DialogoInvitar):
    el reintento con clave nueva vuelve a mandar el correo, sin 409 ni fila duplicada. Con la misma clave
    se repetiría la respuesta guardada sin reenviar; por eso la consola la rota."""
    usuario, correo = usuario_auth()
    crear_usuario(sesion_lucg, ["bodega"], usuario_id=usuario)
    cuerpo = {"nombre": "Reintento", "correo": correo, "roles": ["bodega"]}

    gotrue_falso.forzar = "servidor"
    r = llamar("POST", "", cuerpo, clave="clave-reintento-1")
    assert r.status_code == 502
    assert r.json()["title"] == "CORREO_NO_ENVIADO"

    gotrue_falso.forzar = None
    misma = llamar("POST", "", cuerpo, clave="clave-reintento-1")
    assert misma.status_code == 201
    assert len(gotrue_falso.de("recover")) == 1  # solo el intento fallido: la misma clave no reenvía

    nueva = llamar("POST", "", cuerpo, clave="clave-reintento-2")
    assert nueva.status_code == 201, nueva.text
    assert nueva.json()["id"] == str(usuario)
    assert len(gotrue_falso.de("recover")) == 2
    assert gotrue_falso.de("invite") == []
    n = sesion_lucg.execute(text("select count(*) from app.usuarios where id = :i"), {"i": str(usuario)})
    assert n.scalar_one() == 1


def test_reintento_tras_invitacion_fallida_con_clave_nueva_invita(
    llamar: Llamar, sesion_lucg: Session, gotrue_falso: GoTrueFalso
) -> None:
    """Primera invitación: `/invite` falla antes del commit, nada queda (ni fila ni clave guardada) y el
    reintento con clave nueva invita de verdad."""
    cuenta = crear_cuenta(sesion_lucg)
    cuerpo = {"nombre": "Primer Admin", "correo": correo_nuevo(), "roles": ["administrador"]}
    gotrue_falso.forzar = "servidor"
    assert (
        llamar(
            "POST", "", cuerpo, clave="clave-primera-1", base=f"/api/v1/cuentas/{cuenta}/usuarios"
        ).status_code
        == 502
    )

    gotrue_falso.forzar = None
    r = llamar("POST", "", cuerpo, clave="clave-primera-2", base=f"/api/v1/cuentas/{cuenta}/usuarios")
    assert r.status_code == 201, r.text
    assert len(gotrue_falso.de("invite")) == 2
    assert _fila(sesion_lucg, r.json()["id"]) == ("cuenta", "ACTIVO", ["administrador"], str(cuenta))


def test_invitar_sin_url_clave_503(llamar: Llamar, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("URL_CLAVE", "")
    get_settings.cache_clear()
    try:
        r = llamar("POST", "", {"nombre": "X", "correo": correo_nuevo(), "roles": ["bodega"]})
    finally:
        get_settings.cache_clear()
    assert r.status_code == 503 and r.json()["title"] == "INVITACION_NO_CONFIGURADA"


def test_invitar_email_exists_de_auth_es_409_generico(llamar: Llamar, gotrue_falso: GoTrueFalso) -> None:
    gotrue_falso.forzar = "email_exists"
    r = llamar("POST", "", {"nombre": "X", "correo": correo_nuevo(), "roles": ["bodega"]})
    assert r.status_code == 409 and r.json()["title"] == "USUARIO_NO_INVITABLE"


def test_invitar_repartidor_exige_y_liga_la_ficha(llamar: Llamar, sesion_lucg: Session) -> None:
    sin_ficha = {"nombre": "Repa", "correo": correo_nuevo(), "roles": ["repartidor"]}
    r = llamar("POST", "", sin_ficha)
    assert r.status_code == 422 and r.json()["title"] == "FICHA_REPARTIDOR_REQUERIDA"

    ficha = crear_ficha(sesion_lucg)
    r = llamar("POST", "", {**sin_ficha, "repartidor_id": str(ficha)})
    assert r.status_code == 201, r.text
    assert r.json()["repartidor_id"] == str(ficha)
    ligado = sesion_lucg.execute(
        text("select usuario_id::text from app.repartidores where id = :i"), {"i": ficha}
    )
    assert ligado.scalar_one() == r.json()["id"]

    ocupada = llamar("POST", "", {**sin_ficha, "correo": correo_nuevo(), "repartidor_id": str(ficha)})
    assert ocupada.status_code == 409 and ocupada.json()["title"] == "FICHA_REPARTIDOR_OCUPADA"

    inexistente = llamar(
        "POST", "", {**sin_ficha, "correo": correo_nuevo(), "repartidor_id": str(uuid.uuid4())}
    )
    assert inexistente.status_code == 404

    sin_rol = {"nombre": "Bodega", "correo": correo_nuevo(), "roles": ["bodega"], "repartidor_id": str(ficha)}
    assert llamar("POST", "", sin_rol).status_code == 422


def test_reinvitar_sin_el_rol_repartidor_libera_la_ficha(
    llamar: Llamar, sesion_lucg: Session, usuario_auth: AuthUsuario
) -> None:
    """WR-06: la reinvitación que quita el rol repartidor también desliga la ficha."""
    usuario_id, correo = usuario_auth()
    crear_usuario(sesion_lucg, ["bodega"], usuario_id=usuario_id)
    ficha = crear_ficha(sesion_lucg)
    cuerpo = {"nombre": "Repa", "correo": correo, "roles": ["repartidor"], "repartidor_id": str(ficha)}
    r = llamar("POST", "", cuerpo)
    assert r.status_code == 201, r.text
    usuario = r.json()["id"]
    assert usuario == str(usuario_id) and r.json()["repartidor_id"] == str(ficha)
    r = llamar("POST", "", {"nombre": "Repa", "correo": correo, "roles": ["bodega"]})
    assert r.status_code == 201, r.text
    assert r.json()["id"] == usuario and r.json()["repartidor_id"] is None
    libre = sesion_lucg.execute(text("select usuario_id from app.repartidores where id = :i"), {"i": ficha})
    assert libre.scalar_one() is None
    assert '"ficha_desligada": true' in _auditoria_texto(sesion_lucg, usuario)


def test_invitar_con_la_misma_clave_invita_una_sola_vez(llamar: Llamar, gotrue_falso: GoTrueFalso) -> None:
    cuerpo = {"nombre": "Una Vez", "correo": correo_nuevo(), "roles": ["bodega"]}
    primera = llamar("POST", "", cuerpo, clave="clave-fija-1")
    segunda = llamar("POST", "", cuerpo, clave="clave-fija-1")
    assert primera.status_code == segunda.status_code == 201
    assert primera.json() == segunda.json()
    assert len(gotrue_falso.de("invite")) == 1
    distinto = llamar(
        "POST", "", {**cuerpo, "roles": ["coordinador"]}, clave="clave-fija-1", roles=["superadministrador"]
    )
    assert distinto.status_code == 422  # IDEMPOTENCY_KEY_REUTILIZADA


def test_invitar_sin_clave_de_idempotencia_400(
    llamar: Llamar, cabeceras_lectura: Callable[..., dict[str, str]], api_lectura: object
) -> None:
    r = api_lectura.post(  # type: ignore[attr-defined]
        "/api/v1/usuarios",
        json={"nombre": "X", "correo": correo_nuevo(), "roles": ["bodega"]},
        headers=cabeceras_lectura(),
    )
    assert r.status_code == 400


# --- Auth fuera de la transacción y compensación (WR-08) ------------------------------------------------


def _sesion_de_la_ruta() -> Session:
    """La sesión sin transacción que reciben las rutas de escritura (la de la fixture `sin_transaccion`)."""
    from app.main import app
    from app.modules.usuarios import router

    sesion: Session = next(app.dependency_overrides[router.sesion_sin_transaccion]())
    return sesion


def test_invitar_llama_a_auth_sin_transaccion_abierta(llamar: Llamar, gotrue_falso: GoTrueFalso) -> None:
    """WR-08: la invitación a Auth no corre dentro de la transacción (ni sus bloqueos ni su conexión)."""
    sesion = _sesion_de_la_ruta()
    en_transaccion: list[bool] = []
    gotrue_falso.al_invitar = lambda: en_transaccion.append(sesion.in_transaction())
    r = llamar("POST", "", {"nombre": "Fuera", "correo": correo_nuevo(), "roles": ["bodega"]})
    assert r.status_code == 201, r.text
    assert en_transaccion == [False]


def test_si_la_escritura_falla_tras_auth_se_borra_el_usuario_de_auth(
    llamar: Llamar,
    gotrue_falso: GoTrueFalso,
    sesion_lucg: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """WR-08: si la fila no se escribe, el usuario recién creado en Auth no queda huérfano."""
    from app.modules.cuentas.errores import CuentaNoEncontrada
    from app.modules.usuarios import servicio

    def _falla(*_: object, **__: object) -> None:
        raise CuentaNoEncontrada()

    monkeypatch.setattr(servicio, "auditar", _falla)
    correo = correo_nuevo()
    with caplog.at_level(logging.DEBUG):
        r = llamar("POST", "", {"nombre": "Huerfano", "correo": correo, "roles": ["bodega"]})
    assert r.status_code == 404
    creado = str(gotrue_falso.ids[correo])
    assert gotrue_falso.eliminados() == [creado]
    assert _fila(sesion_lucg, creado) is None
    assert correo not in caplog.text and correo not in r.text


def test_la_compensacion_no_borra_a_quien_quedo_con_fila(
    sesion_lucg: Session, gotrue_falso: GoTrueFalso
) -> None:
    """Una invitación simultánea del mismo correo que sí escribió la fila conserva su usuario de Auth."""
    from app.modules.usuarios import servicio

    con_fila = crear_usuario(sesion_lucg, ["bodega"])
    servicio.deshacer_alta_huerfana(sesion_lucg, con_fila, correo_nuevo())
    assert gotrue_falso.eliminados() == []
    sin_fila = uuid.uuid4()
    servicio.deshacer_alta_huerfana(sesion_lucg, sin_fila, correo_nuevo())
    assert gotrue_falso.eliminados() == [str(sin_fila)]
