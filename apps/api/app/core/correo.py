"""Correo transaccional (D-13, ADR-025): Resend por su API HTTP con httpx, sin SDK.

`CORREO_PROVEEDOR` elige el transporte: `resend` (dev y prod, solo el worker), `memoria` (pytest y e2e) o
`desactivado` (por omisión: CI y local nunca envían correos reales, T-2.3-17).
La `clave` de cada envío es el id de la notificación y viaja como `Idempotency-Key`: si el worker cae después
de que Resend aceptó y antes del commit, el reintento devuelve la primera respuesta sin reenviar (T-2.3-14).
Ni la clave de la API, ni los destinatarios, ni el asunto, ni el cuerpo se registran ni salen en los errores:
mensajes fijos, sin causa encadenada, y de la respuesta del proveedor solo se lee el código (T-2.3-13).
"""

import base64
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.config import get_settings
from app.core.errors import ErrorDominio

URL_RESEND = "https://api.resend.com/emails"

# Un solo cliente por proceso: reutiliza conexiones (keep-alive). Las pruebas lo sustituyen.
_cliente = httpx.Client(timeout=30)


class CorreoNoConfigurado(ErrorDominio):
    """Falta la clave de la API o el remitente. 503."""

    reintentable = False

    def __init__(self) -> None:
        super().__init__("CORREO_NO_CONFIGURADO", "El envío de correos no está configurado", status=503)


class ProveedorCorreoNoDisponible(ErrorDominio):
    """Red, 429 o 5xx del proveedor: se reintenta con la misma clave. 503."""

    reintentable = True

    def __init__(self) -> None:
        super().__init__(
            "PROVEEDOR_CORREO_NO_DISPONIBLE", "El proveedor de correo no está disponible", status=503
        )


class CorreoRechazado(ErrorDominio):
    """El proveedor rechazó el correo (4xx de validación, permisos o dominio): reintentar no sirve. 502."""

    reintentable = False

    def __init__(self) -> None:
        super().__init__("CORREO_RECHAZADO", "El proveedor de correo rechazó el envío", status=502)


class CorreoSinConfirmar(ErrorDominio):
    """409 `invalid_idempotent_request`: la clave ya se usó en una petición que el proveedor procesó, con otro
    cuerpo. Reintentar no sirve, pero el correo pudo salir: no es un rechazo (HI-02). 502."""

    reintentable = False

    def __init__(self) -> None:
        super().__init__(
            "CORREO_SIN_CONFIRMAR", "El proveedor ya procesó un envío con esta clave", status=502
        )


@dataclass(frozen=True)
class Adjunto:
    nombre: str
    datos: bytes
    mime: str


@dataclass(frozen=True)
class Mensaje:
    para: tuple[str, ...]
    asunto: str
    texto: str
    html: str
    adjuntos: tuple[Adjunto, ...] = field(default=())


class TransporteCorreo(Protocol):
    def enviar(self, m: Mensaje, *, clave: str) -> str:
        """Envía el mensaje y devuelve el id del proveedor; la misma `clave` nunca envía dos veces."""
        ...


def _nombre_409(r: httpx.Response) -> str | None:
    """El `name` de un 409 de Resend (solo ese campo se lee de la respuesta), o None."""
    if r.status_code != 409:
        return None
    try:
        cuerpo = r.json()
    except ValueError:
        return None
    nombre = cuerpo.get("name") if isinstance(cuerpo, dict) else None
    return nombre if isinstance(nombre, str) else None


def _reintentable(r: httpx.Response) -> bool:
    """429 y 5xx; también el 409 de otra petición con la misma clave aún en curso (reintentar luego)."""
    if r.status_code == 429 or r.status_code >= 500:
        return True
    return _nombre_409(r) == "concurrent_idempotent_requests"


class TransporteResend:
    """POST a la API de Resend con `Idempotency-Key` y adjuntos en base64."""

    def enviar(self, m: Mensaje, *, clave: str) -> str:
        cfg = get_settings()
        api_key = cfg.resend_api_key.get_secret_value()
        if not api_key or not cfg.correo_remitente:
            raise CorreoNoConfigurado()
        cuerpo: dict[str, Any] = {
            "from": cfg.correo_remitente,
            "to": list(m.para),
            "subject": m.asunto,
            "text": m.texto,
            "html": m.html,
        }
        if cfg.correo_responder_a:
            cuerpo["reply_to"] = cfg.correo_responder_a
        if m.adjuntos:
            cuerpo["attachments"] = [
                {"filename": a.nombre, "content": base64.b64encode(a.datos).decode("ascii")}
                for a in m.adjuntos
            ]
        try:
            r = _cliente.post(
                URL_RESEND,
                headers={"Authorization": f"Bearer {api_key}", "Idempotency-Key": clave},
                json=cuerpo,
            )
        except httpx.HTTPError:
            raise ProveedorCorreoNoDisponible() from None
        if _reintentable(r):
            raise ProveedorCorreoNoDisponible()
        if _nombre_409(r) == "invalid_idempotent_request":
            # Docs de Resend: la clave ya se usó con otro cuerpo; reintentar es inútil, pero ya hubo un envío.
            raise CorreoSinConfirmar()
        if not r.is_success:
            raise CorreoRechazado()
        try:
            respuesta = r.json()
            return str(respuesta["id"])
        except (ValueError, KeyError, TypeError):
            # Aceptado pero sin id legible: el reintento con la misma clave recupera la respuesta original.
            raise ProveedorCorreoNoDisponible() from None


@dataclass
class TransporteMemoria:
    """Transporte en proceso (pruebas y e2e): guarda (clave, mensaje); como Resend, no duplica una clave."""

    enviados: list[tuple[str, Mensaje]] = field(default_factory=list)

    def enviar(self, m: Mensaje, *, clave: str) -> str:
        if all(c != clave for c, _ in self.enviados):
            self.enviados.append((clave, m))
        return f"memoria-{clave}"


# Una sola instancia por proceso: quien envía y quien revisa lo enviado ven la misma lista.
_memoria = TransporteMemoria()


def transporte_configurado() -> TransporteCorreo | None:
    """El transporte de `CORREO_PROVEEDOR`, o None si el correo está desactivado."""
    proveedor = get_settings().correo_proveedor
    if proveedor == "resend":
        return TransporteResend()
    if proveedor == "memoria":
        return _memoria
    return None
