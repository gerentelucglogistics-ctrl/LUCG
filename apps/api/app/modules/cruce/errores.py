"""Errores de las escrituras del cruce (ADR-038 §6 y §7): códigos estables para la consola.

Ningún mensaje repite lo escrito. Los 422 llevan en `extra.campo` el campo que la consola marca.
"""

from app.core.errors import ErrorDominio


class _CampoInvalido(ErrorDominio):
    """422 sobre un campo."""

    def __init__(self, codigo: str, detalle: str, campo: str) -> None:
        super().__init__(codigo, detalle, status=422, extra={"campo": campo})


class DiaMedidoDeNuevo(ErrorDominio):
    """La medición que se estaba viendo ya no es la última. 409."""

    def __init__(self) -> None:
        super().__init__("DIA_MEDIDO_DE_NUEVO", "El día se midió de nuevo: revisa las diferencias")


class CausaYaAnotada(ErrorDominio):
    """409."""

    def __init__(self) -> None:
        super().__init__("CAUSA_YA_ANOTADA", "Otra persona ya anotó la causa")


class CausaYaCorregida(ErrorDominio):
    """Solo se corrige la causa vigente. 409."""

    def __init__(self) -> None:
        super().__init__("CAUSA_YA_CORREGIDA", "Otra persona ya corrigió esta causa")


class CausaNoEncontrada(ErrorDominio):
    """404."""

    def __init__(self) -> None:
        super().__init__("CAUSA_NO_ENCONTRADA", "La causa anotada no existe", status=404)


class DiferenciaNoEncontrada(ErrorDominio):
    """404."""

    def __init__(self) -> None:
        super().__init__("DIFERENCIA_NO_ENCONTRADA", "La diferencia no existe", status=404)


class CuentaNoEncontrada(ErrorDominio):
    """404."""

    def __init__(self) -> None:
        super().__init__("CUENTA_NO_ENCONTRADA", "La cuenta no existe", status=404)


class SinPermisoCorregirError(ErrorDominio):
    """Sacar una causa de «Error de la plataforma» es solo del superadministrador. 403."""

    def __init__(self) -> None:
        super().__init__(
            "SIN_PERMISO_CORREGIR_ERROR",
            "Solo el superadministrador puede quitar un error de la plataforma",
            status=403,
        )


class SinErrorPorCorregir(ErrorDominio):
    """409."""

    def __init__(self) -> None:
        super().__init__("SIN_ERROR_POR_CORREGIR", "El día no tiene un error de la plataforma sin corregir")


class InicioSaltaError(ErrorDominio):
    """Cambiar el inicio no puede dejar atrás un error de la plataforma (D-08). 409."""

    def __init__(self) -> None:
        super().__init__(
            "INICIO_SALTA_ERROR",
            "Hay un error de la plataforma antes de esa fecha: los diez días empiezan después de corregirlo",
            extra={"campo": "dia"},
        )


class CausaInvalida(_CampoInvalido):
    def __init__(self) -> None:
        super().__init__("CAUSA_INVALIDA", "Elige una de las causas", "causa")


class MotivoRequerido(_CampoInvalido):
    def __init__(self) -> None:
        super().__init__("MOTIVO_REQUERIDO", "Escribe el motivo del cambio", "motivo")


class FechaFutura(_CampoInvalido):
    def __init__(self) -> None:
        super().__init__("FECHA_FUTURA", "La fecha no puede ser posterior a hoy", "dia")


class FechaAnterior(_CampoInvalido):
    def __init__(self) -> None:
        super().__init__("FECHA_ANTERIOR", "La fecha es anterior a la permitida", "dia")
