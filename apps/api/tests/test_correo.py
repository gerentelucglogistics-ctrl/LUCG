"""Adaptador de correo (D-13, ADR-025): Resend por httpx y transporte en memoria, sin red real."""

import base64
import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest

from app.core import correo
from app.core.config import get_settings
from app.core.errors import ErrorDominio

CLAVE_API = "re_clave_secreta_de_prueba"
REMITENTE = "LUCG <actas@notificaciones.lucg.test>"
RESPONDER_A = "operaciones@lucg.test"
DESTINO = "aliado@ejemplo.test"
ASUNTO = "Acta de recepción 0001 de la cuenta secreta"

MENSAJE = correo.Mensaje(
    para=(DESTINO, "otro@ejemplo.test"),
    asunto=ASUNTO,
    texto="Adjuntamos el acta.",
    html="<p>Adjuntamos el acta.</p>",
    adjuntos=(correo.Adjunto(nombre="acta-0001.pdf", datos=b"%PDF-1.4\x00binario", mime="application/pdf"),),
)


@pytest.fixture(autouse=True)
def _limpiar_settings() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _configurar(monkeypatch: pytest.MonkeyPatch, **valores: str) -> None:
    entorno = {
        "CORREO_PROVEEDOR": "resend",
        "RESEND_API_KEY": CLAVE_API,
        "CORREO_REMITENTE": REMITENTE,
        "CORREO_RESPONDER_A": RESPONDER_A,
    }
    entorno.update(valores)
    for nombre, valor in entorno.items():
        monkeypatch.setenv(nombre, valor)
    get_settings.cache_clear()


def _con_transporte(
    monkeypatch: pytest.MonkeyPatch, manejador: Callable[[httpx.Request], httpx.Response], **valores: str
) -> None:
    _configurar(monkeypatch, **valores)
    monkeypatch.setattr(correo, "_cliente", httpx.Client(transport=httpx.MockTransport(manejador)))


def _sin_datos(e: ErrorDominio) -> None:
    """Ni la clave, ni los destinatarios, ni el asunto, ni el cuerpo salen en el error (T-2.3-13)."""
    for texto in (str(e), e.detalle, repr(e)):
        for secreto in (CLAVE_API, DESTINO, ASUNTO, "Adjuntamos"):
            assert secreto not in texto
    assert e.__cause__ is None


def test_resend_envia_y_devuelve_el_id(monkeypatch: pytest.MonkeyPatch) -> None:
    vistas: list[httpx.Request] = []

    def manejador(r: httpx.Request) -> httpx.Response:
        vistas.append(r)
        return httpx.Response(200, json={"id": "abc"})

    _con_transporte(monkeypatch, manejador)
    assert correo.TransporteResend().enviar(MENSAJE, clave="notif-1") == "abc"
    (r,) = vistas
    assert r.method == "POST"
    assert str(r.url) == "https://api.resend.com/emails"
    assert r.headers["authorization"] == f"Bearer {CLAVE_API}"
    assert r.headers["idempotency-key"] == "notif-1"
    cuerpo: dict[str, Any] = json.loads(r.read())
    assert cuerpo["from"] == REMITENTE
    assert cuerpo["to"] == [DESTINO, "otro@ejemplo.test"]
    assert cuerpo["reply_to"] == RESPONDER_A
    assert cuerpo["subject"] == ASUNTO
    assert cuerpo["text"] == "Adjuntamos el acta."
    assert cuerpo["html"] == "<p>Adjuntamos el acta.</p>"
    (adjunto,) = cuerpo["attachments"]
    assert adjunto["filename"] == "acta-0001.pdf"
    assert base64.b64decode(adjunto["content"]) == b"%PDF-1.4\x00binario"


def test_resend_sin_responder_a_ni_adjuntos(monkeypatch: pytest.MonkeyPatch) -> None:
    vistas: list[dict[str, Any]] = []

    def manejador(r: httpx.Request) -> httpx.Response:
        vistas.append(json.loads(r.read()))
        return httpx.Response(201, json={"id": "xyz"})

    _con_transporte(monkeypatch, manejador, CORREO_RESPONDER_A="")
    simple = correo.Mensaje(para=(DESTINO,), asunto="a", texto="b", html="<p>b</p>")
    assert correo.TransporteResend().enviar(simple, clave="k") == "xyz"
    (cuerpo,) = vistas
    assert "reply_to" not in cuerpo
    assert "attachments" not in cuerpo


def _red_caida(_r: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("sin red")


def _tiempo_agotado(_r: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("lento")


@pytest.mark.parametrize(
    "manejador",
    [
        lambda _r: httpx.Response(429, json={"message": "rate limit " + DESTINO}),
        lambda _r: httpx.Response(500, json={"message": "fallo"}),
        lambda _r: httpx.Response(503, content=b"no es json"),
        _red_caida,
        _tiempo_agotado,
    ],
)
def test_fallos_transitorios_son_reintentables(
    monkeypatch: pytest.MonkeyPatch, manejador: Callable[[httpx.Request], httpx.Response]
) -> None:
    _con_transporte(monkeypatch, manejador)
    with pytest.raises(correo.ProveedorCorreoNoDisponible) as e:
        correo.TransporteResend().enviar(MENSAJE, clave="notif-1")
    assert e.value.reintentable is True
    assert e.value.codigo == "PROVEEDOR_CORREO_NO_DISPONIBLE"
    assert e.value.status == 503
    _sin_datos(e.value)


@pytest.mark.parametrize("status", [400, 401, 403, 409, 422])
def test_otros_4xx_son_rechazo_no_reintentable(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    _con_transporte(
        monkeypatch, lambda _r: httpx.Response(status, json={"message": f"invalid to {DESTINO} {ASUNTO}"})
    )
    with pytest.raises(correo.CorreoRechazado) as e:
        correo.TransporteResend().enviar(MENSAJE, clave="notif-1")
    assert e.value.reintentable is False
    assert e.value.codigo == "CORREO_RECHAZADO"
    assert e.value.status == 502
    _sin_datos(e.value)


def test_409_concurrente_es_reintentable(monkeypatch: pytest.MonkeyPatch) -> None:
    # Otra petición con la misma clave sigue en curso: Resend indica reintentar más tarde.
    _con_transporte(
        monkeypatch,
        lambda _r: httpx.Response(409, json={"statusCode": 409, "name": "concurrent_idempotent_requests"}),
    )
    with pytest.raises(correo.ProveedorCorreoNoDisponible):
        correo.TransporteResend().enviar(MENSAJE, clave="notif-1")


def test_409_clave_usada_con_otro_cuerpo_es_enviado_sin_confirmar(monkeypatch: pytest.MonkeyPatch) -> None:
    # HI-02: la clave ya se usó en una petición procesada; reintentar no sirve, pero el correo pudo salir.
    _con_transporte(
        monkeypatch,
        lambda _r: httpx.Response(
            409, json={"statusCode": 409, "name": "invalid_idempotent_request", "message": DESTINO}
        ),
    )
    with pytest.raises(correo.CorreoSinConfirmar) as e:
        correo.TransporteResend().enviar(MENSAJE, clave="notif-1")
    assert e.value.reintentable is False
    assert e.value.codigo == "CORREO_SIN_CONFIRMAR"
    _sin_datos(e.value)


@pytest.mark.parametrize(
    "manejador",
    [
        lambda _r: httpx.Response(200, json={"sin": "id"}),
        lambda _r: httpx.Response(200, content=b"no es json"),
        lambda _r: httpx.Response(200, json=["lista"]),
    ],
)
def test_respuesta_2xx_sin_id_es_reintentable(
    monkeypatch: pytest.MonkeyPatch, manejador: Callable[[httpx.Request], httpx.Response]
) -> None:
    # Con la misma Idempotency-Key, el reintento devuelve la respuesta original sin reenviar.
    _con_transporte(monkeypatch, manejador)
    with pytest.raises(correo.ProveedorCorreoNoDisponible):
        correo.TransporteResend().enviar(MENSAJE, clave="notif-1")


@pytest.mark.parametrize("falta", ["RESEND_API_KEY", "CORREO_REMITENTE"])
def test_sin_clave_o_remitente_no_configurado(monkeypatch: pytest.MonkeyPatch, falta: str) -> None:
    llamadas: list[httpx.Request] = []

    def manejador(r: httpx.Request) -> httpx.Response:
        llamadas.append(r)
        return httpx.Response(200, json={"id": "x"})

    _con_transporte(monkeypatch, manejador, **{falta: ""})
    with pytest.raises(correo.CorreoNoConfigurado) as e:
        correo.TransporteResend().enviar(MENSAJE, clave="notif-1")
    assert e.value.codigo == "CORREO_NO_CONFIGURADO"
    assert e.value.status == 503
    assert llamadas == []
    _sin_datos(e.value)


def test_la_clave_api_no_se_ve_en_la_configuracion(monkeypatch: pytest.MonkeyPatch) -> None:
    _configurar(monkeypatch)
    cfg = get_settings()
    assert CLAVE_API not in repr(cfg)
    assert CLAVE_API not in str(cfg.model_dump())


def test_memoria_guarda_y_no_duplica_con_la_misma_clave() -> None:
    t = correo.TransporteMemoria()
    assert t.enviar(MENSAJE, clave="n1") == "memoria-n1"
    assert t.enviar(MENSAJE, clave="n1") == "memoria-n1"  # reenviar con la misma clave no duplica
    assert t.enviar(MENSAJE, clave="n2") == "memoria-n2"
    assert [c for c, _ in t.enviados] == ["n1", "n2"]
    assert t.enviados[0][1] is MENSAJE


@pytest.mark.parametrize(
    ("proveedor", "tipo"),
    [("memoria", correo.TransporteMemoria), ("resend", correo.TransporteResend), ("desactivado", type(None))],
)
def test_transporte_configurado(monkeypatch: pytest.MonkeyPatch, proveedor: str, tipo: type) -> None:
    _configurar(monkeypatch, CORREO_PROVEEDOR=proveedor)
    assert isinstance(correo.transporte_configurado(), tipo)


def test_proveedor_por_omision_es_desactivado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORREO_PROVEEDOR", raising=False)
    get_settings.cache_clear()
    assert get_settings().correo_proveedor == "desactivado"
    assert correo.transporte_configurado() is None


def test_proveedor_desconocido_falla_al_leer_la_configuracion(monkeypatch: pytest.MonkeyPatch) -> None:
    from pydantic import ValidationError

    monkeypatch.setenv("CORREO_PROVEEDOR", "smtp")
    get_settings.cache_clear()
    with pytest.raises(ValidationError):
        get_settings()


def test_memoria_es_unica_por_proceso(monkeypatch: pytest.MonkeyPatch) -> None:
    _configurar(monkeypatch, CORREO_PROVEEDOR="memoria")
    assert correo.transporte_configurado() is correo.transporte_configurado()


def test_fixture_correo_memoria(correo_memoria: correo.TransporteMemoria) -> None:
    assert get_settings().correo_proveedor == "memoria"
    transporte = correo.transporte_configurado()
    assert transporte is correo_memoria
    assert correo_memoria.enviados == []
    transporte.enviar(MENSAJE, clave="n1")
    assert correo_memoria.enviados == [("n1", MENSAJE)]


def test_errores_de_correo_son_de_dominio() -> None:
    for e in (correo.CorreoNoConfigurado(), correo.ProveedorCorreoNoDisponible(), correo.CorreoRechazado()):
        assert isinstance(e, ErrorDominio)
