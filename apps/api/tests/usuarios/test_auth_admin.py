"""Cliente de la Admin API de Auth (fase 2.1, D-13, D-15): redirección fija y errores sin datos personales."""

import logging
import uuid

import httpx
import pytest

from app.core import auth_admin
from app.core.auth_admin import (
    AuthNoDisponible,
    CorreoNoEnviado,
    InvitacionNoConfigurada,
    UsuarioYaConfirmado,
)
from app.core.config import get_settings
from tests.conftest import URL_CLAVE_PRUEBA, GoTrueFalso

CORREO = "persona.secreta@example.test"


def test_invitar_usa_la_url_de_clave_y_devuelve_el_id(gotrue_falso: GoTrueFalso) -> None:
    usuario = auth_admin.invitar(CORREO, "Persona Prueba")
    (peticion,) = gotrue_falso.de("invite")
    assert peticion["metodo"] == "POST"
    assert peticion["params"] == {"redirect_to": URL_CLAVE_PRUEBA}
    assert peticion["cuerpo"] == {"email": CORREO, "data": {"nombre": "Persona Prueba"}}
    assert peticion["cabeceras"]["authorization"] == "Bearer clave-falsa-de-prueba"
    assert usuario == gotrue_falso.ids[CORREO]


def test_correo_no_autorizado_es_502_sin_el_correo(gotrue_falso: GoTrueFalso) -> None:
    gotrue_falso.forzar = "email_address_not_authorized"
    with pytest.raises(CorreoNoEnviado) as e:
        auth_admin.invitar(CORREO, "Persona")
    assert e.value.status == 502
    assert e.value.codigo == "CORREO_NO_ENVIADO"
    assert CORREO not in str(e.value) and CORREO not in e.value.detalle


@pytest.mark.parametrize("fallo", ["red", "servidor"])
def test_error_de_red_o_servidor_es_correo_no_enviado(gotrue_falso: GoTrueFalso, fallo: str) -> None:
    gotrue_falso.forzar = fallo
    with pytest.raises(CorreoNoEnviado) as e:
        auth_admin.invitar(CORREO, "Persona")
    assert e.value.__cause__ is None
    with pytest.raises(CorreoNoEnviado):
        auth_admin.recuperar(CORREO)


def test_email_exists_es_usuario_ya_confirmado(gotrue_falso: GoTrueFalso) -> None:
    gotrue_falso.forzar = "email_exists"
    with pytest.raises(UsuarioYaConfirmado):
        auth_admin.invitar(CORREO, "Persona")


def test_respuesta_de_invitacion_sin_id_es_correo_no_enviado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "clave-falsa-de-prueba")
    monkeypatch.setenv("URL_CLAVE", URL_CLAVE_PRUEBA)
    get_settings.cache_clear()
    sin_id = httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={})))
    monkeypatch.setattr(auth_admin, "_cliente", sin_id)
    try:
        with pytest.raises(CorreoNoEnviado):
            auth_admin.invitar(CORREO, "Persona")
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize("variable", ["SUPABASE_SERVICE_KEY", "URL_CLAVE"])
def test_sin_configuracion_es_503(
    gotrue_falso: GoTrueFalso, monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    monkeypatch.setenv(variable, "")
    get_settings.cache_clear()
    try:
        with pytest.raises(InvitacionNoConfigurada) as e:
            auth_admin.invitar(CORREO, "Persona")
        assert e.value.status == 503
        with pytest.raises(InvitacionNoConfigurada):
            auth_admin.recuperar(CORREO)
    finally:
        get_settings.cache_clear()
    assert gotrue_falso.peticiones == []


def test_banear_y_desbanear(gotrue_falso: GoTrueFalso) -> None:
    usuario = uuid.uuid4()
    auth_admin.banear(usuario)
    auth_admin.desbanear(usuario)
    assert gotrue_falso.baneos() == [(str(usuario), "876000h"), (str(usuario), "none")]


def test_baneo_fallido_es_auth_no_disponible(gotrue_falso: GoTrueFalso) -> None:
    gotrue_falso.fallar_baneo = True
    with pytest.raises(AuthNoDisponible) as e:
        auth_admin.banear(uuid.uuid4())
    assert e.value.__suppress_context__


def test_baneo_sin_clave_de_servicio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(AuthNoDisponible):
            auth_admin.desbanear(uuid.uuid4())
    finally:
        get_settings.cache_clear()


def test_eliminar_borra_el_usuario_de_auth(gotrue_falso: GoTrueFalso) -> None:
    usuario = uuid.uuid4()
    auth_admin.eliminar(usuario)
    assert gotrue_falso.eliminados() == [str(usuario)]


def test_eliminar_sin_clave_de_servicio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(AuthNoDisponible):
            auth_admin.eliminar(uuid.uuid4())
    finally:
        get_settings.cache_clear()


def test_recuperar_manda_la_url_de_clave(gotrue_falso: GoTrueFalso) -> None:
    auth_admin.recuperar(CORREO)
    (peticion,) = gotrue_falso.de("recover")
    assert peticion["params"] == {"redirect_to": URL_CLAVE_PRUEBA}
    assert peticion["cuerpo"] == {"email": CORREO}


def test_nada_registra_el_correo(gotrue_falso: GoTrueFalso, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        auth_admin.invitar(CORREO, "Persona")
        auth_admin.recuperar(CORREO)
        gotrue_falso.forzar = "servidor"
        with pytest.raises(CorreoNoEnviado):
            auth_admin.invitar(CORREO, "Persona")
    assert CORREO not in caplog.text
    assert "clave-falsa-de-prueba" not in caplog.text
