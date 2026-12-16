"""Errores de dominio de los teléfonos del repartidor (fase 3.2; ADR-030): códigos estables, mensajes sin
valores.

Subclases de `ErrorDominio` (problem+json en `app.core.errors`). Ningún mensaje lleva el id del teléfono, el
modelo ni la sesión. Un repartidor inexistente al revocar es `REPARTIDOR_NO_ENCONTRADO` (404), que ya existe
en `app.modules.liquidacion.errores`.
"""

from app.core.errors import ErrorDominio

MAX_DISPOSITIVO_ID = 100  # check de app.dispositivos_repartidor.dispositivo_id (0022)


class DispositivoIdRequerido(ErrorDominio):
    """Falta la cabecera X-Dispositivo-Id o no cabe en la columna. 400."""

    def __init__(self) -> None:
        super().__init__(
            "DISPOSITIVO_ID_REQUERIDO",
            f"Falta la cabecera X-Dispositivo-Id (1 a {MAX_DISPOSITIVO_ID} caracteres)",
            status=400,
        )


class SesionSinId(ErrorDominio):
    """El JWT no trae un `session_id` válido: sin él no hay a qué ligar el teléfono (ADR-030 §1). 401."""

    def __init__(self) -> None:
        super().__init__("SESION_SIN_ID", "La sesión no se puede identificar: vuelve a ingresar", status=401)


class DispositivoNoRegistrado(ErrorDominio):
    """Este teléfono no está registrado con la sesión actual. 403."""

    def __init__(self) -> None:
        super().__init__("DISPOSITIVO_NO_REGISTRADO", "Este teléfono no está registrado", status=403)


class DispositivoRevocado(ErrorDominio):
    """El teléfono de esta sesión fue revocado (reemplazado o por el coordinador). 403."""

    def __init__(self) -> None:
        super().__init__("DISPOSITIVO_REVOCADO", "Este teléfono fue desactivado", status=403)


class SesionRevocada(ErrorDominio):
    """La sesión ya quedó ligada a un teléfono revocado (o a otro teléfono): registrarse otra vez exige
    ingresar de nuevo con la clave (T-3.2-23). 409."""

    def __init__(self) -> None:
        super().__init__(
            "SESION_REVOCADA", "Esta sesión ya no sirve en este teléfono: vuelve a ingresar", status=409
        )


class AutorizacionRequerida(ErrorDominio):
    """Hay una versión publicada de la autorización del repartidor que el usuario no aceptó (D-05). `extra`
    lleva `texto_codigo` y `version` para que la PWA muestre ese texto. 409."""

    def __init__(self, texto_codigo: str, version: str) -> None:
        super().__init__(
            "AUTORIZACION_REQUERIDA",
            "Antes de registrar el teléfono debes aceptar la autorización de tratamiento de datos",
            status=409,
            extra={"texto_codigo": texto_codigo, "version": version},
        )


class SinTelefonoActivo(ErrorDominio):
    """El repartidor no tiene teléfono activo que revocar. 409."""

    def __init__(self) -> None:
        super().__init__("SIN_TELEFONO_ACTIVO", "El repartidor no tiene un teléfono activo", status=409)


class RegistroSimultaneo(ErrorDominio):
    """Red de seguridad: otro registro del mismo usuario ganó la carrera (`dispositivos_un_activo` o
    `dispositivos_sesion`) pese al candado del usuario. La PWA reintenta. 409."""

    def __init__(self) -> None:
        super().__init__(
            "REGISTRO_SIMULTANEO", "Otro registro del teléfono está en curso: intenta de nuevo", status=409
        )
