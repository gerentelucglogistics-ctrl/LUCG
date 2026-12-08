"""Cliente de la Admin API de Supabase Auth: invitar, recuperar, banear, desbanear y eliminar (fase 2.1).

Solo la API, con la clave de servicio, habla con Auth; la consola nunca (regla de seguridad de D-13). La clave
de servicio, el correo y los enlaces nunca se registran ni se devuelven (T-2.1-46..49): los errores llevan
mensajes fijos y de la respuesta de Auth solo se lee el código de error para decidir la rama. El enlace
viaja por el correo que envía Auth y no pasa por la API.
`redirect_to` sale siempre de `Settings.url_clave`, jamás de una petición (T-2.1-47).
"""

import uuid

import httpx

from app.core.config import get_settings
from app.core.errors import ErrorDominio

# Un solo cliente por proceso: reutiliza conexiones (keep-alive).
_cliente = httpx.Client(timeout=30)

BANEO_PERMANENTE = "876000h"  # unos 100 años; GoTrue no tiene baneo sin plazo
SIN_BANEO = "none"


class InvitacionNoConfigurada(ErrorDominio):
    """Falta la clave de servicio o la URL de la página de clave: no se puede invitar. 503."""

    def __init__(self) -> None:
        super().__init__(
            "INVITACION_NO_CONFIGURADA", "La invitación de usuarios no está configurada", status=503
        )


class CorreoNoEnviado(ErrorDominio):
    """Auth no pudo enviar el correo (SMTP, dirección no autorizada o red). 502."""

    def __init__(self) -> None:
        super().__init__(
            "CORREO_NO_ENVIADO",
            "No se pudo enviar el correo de invitación: revise la configuración del correo y reintente",
            status=502,
        )


class AuthNoDisponible(ErrorDominio):
    """Auth no respondió a una operación de cuenta (baneo o desbaneo). 502."""

    def __init__(self) -> None:
        super().__init__("AUTH_NO_DISPONIBLE", "El servicio de autenticación no respondió", status=502)


class UsuarioYaConfirmado(ErrorDominio):
    """El correo ya tiene un usuario confirmado en Auth. Lo maneja el servicio; no sale tal cual. 409."""

    def __init__(self) -> None:
        super().__init__("USUARIO_NO_INVITABLE", "Ese correo no se puede invitar", status=409)


def _configuracion() -> tuple[str, str, dict[str, str]]:
    """(base de /auth/v1, URL de la página de clave, cabeceras con la clave de servicio)."""
    cfg = get_settings()
    clave = cfg.supabase_service_key
    if not clave or not cfg.url_clave:
        raise InvitacionNoConfigurada()
    base = f"{str(cfg.supabase_url).rstrip('/')}/auth/v1"
    return base, cfg.url_clave, {"apikey": clave, "Authorization": f"Bearer {clave}"}


def _codigo_error(r: httpx.Response) -> str | None:
    """`error_code` del cuerpo de error de Auth, solo para decidir la rama (nunca se reenvía)."""
    try:
        cuerpo = r.json()
    except ValueError:
        return None
    codigo = cuerpo.get("error_code") if isinstance(cuerpo, dict) else None
    return codigo if isinstance(codigo, str) else None


def invitar(correo: str, nombre: str) -> uuid.UUID:
    """Crea el usuario de Auth y le manda el enlace para fijar su clave; devuelve su id.

    Un usuario ya confirmado es `UsuarioYaConfirmado`; cualquier otro fallo, `CorreoNoEnviado` (Auth no crea
    nada si no puede enviar el correo).
    """
    base, url_clave, cabeceras = _configuracion()
    try:
        r = _cliente.post(
            f"{base}/invite",
            params={"redirect_to": url_clave},
            headers=cabeceras,
            json={"email": correo, "data": {"nombre": nombre}},
        )
    except httpx.HTTPError:
        raise CorreoNoEnviado() from None
    if r.status_code == 422 and _codigo_error(r) == "email_exists":
        raise UsuarioYaConfirmado()
    if r.status_code not in (200, 201):
        raise CorreoNoEnviado()
    try:
        return uuid.UUID(str(r.json()["id"]))
    except (ValueError, KeyError, TypeError):
        raise CorreoNoEnviado() from None


def recuperar(correo: str) -> None:
    """Manda a un usuario existente el enlace para fijar o cambiar su clave."""
    base, url_clave, cabeceras = _configuracion()
    try:
        r = _cliente.post(
            f"{base}/recover", params={"redirect_to": url_clave}, headers=cabeceras, json={"email": correo}
        )
    except httpx.HTTPError:
        raise CorreoNoEnviado() from None
    if r.status_code not in (200, 201, 204):
        raise CorreoNoEnviado()


def _admin_usuario(metodo: str, usuario_id: uuid.UUID, cuerpo: dict[str, str] | None = None) -> None:
    """`admin/users/{id}` con la clave de servicio; cualquier fallo es `AuthNoDisponible`."""
    cfg = get_settings()
    clave = cfg.supabase_service_key
    if not clave:
        raise AuthNoDisponible()
    base = f"{str(cfg.supabase_url).rstrip('/')}/auth/v1"
    try:
        r = _cliente.request(
            metodo,
            f"{base}/admin/users/{usuario_id}",
            headers={"apikey": clave, "Authorization": f"Bearer {clave}"},
            json=cuerpo,
        )
        r.raise_for_status()
    except httpx.HTTPError:
        raise AuthNoDisponible() from None


def _poner_baneo(usuario_id: uuid.UUID, duracion: str) -> None:
    _admin_usuario("PUT", usuario_id, {"ban_duration": duracion})


def eliminar(usuario_id: uuid.UUID) -> None:
    """Borra un usuario de Auth. Solo lo usa la compensación de una invitación que no quedó en `app.usuarios`
    (WR-08): nunca un usuario con fila, que se da de baja con estado INACTIVO y baneo (D-15)."""
    _admin_usuario("DELETE", usuario_id)


def banear(usuario_id: uuid.UUID) -> None:
    """El usuario no puede iniciar sesión ni renovar el token (D-15)."""
    _poner_baneo(usuario_id, BANEO_PERMANENTE)


def desbanear(usuario_id: uuid.UUID) -> None:
    """Quita el baneo: reactivar o reinvitar a un usuario dado de baja."""
    _poner_baneo(usuario_id, SIN_BANEO)
