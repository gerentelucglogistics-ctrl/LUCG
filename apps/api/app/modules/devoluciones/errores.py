"""Errores de dominio del módulo devoluciones (fase 4.1): códigos estables para la interfaz.

Subclases de `ErrorDominio` (problem+json en `app.core.errors`); ningún mensaje lleva valores recibidos. Los
422 llevan en `extra.campo` el campo que la consola marca. Ninguno llega a la cola del teléfono.
"""

from app.core.errors import ErrorDominio


class YaPorDevolver(ErrorDominio):
    """El envío ya tiene una decisión de devolver vigente (`devoluciones_una_vigente`). 409."""

    def __init__(self) -> None:
        super().__init__("YA_POR_DEVOLVER", "El envío ya está por devolver")


class NoDevolvible(ErrorDominio):
    """Ningún bulto del envío está en un estado que la matriz permita devolver (D-02). 409."""

    def __init__(self) -> None:
        super().__init__("NO_DEVOLVIBLE", "El envío no tiene bultos que se puedan devolver")


class NoPorDevolver(ErrorDominio):
    """El envío no tiene una decisión por cancelar: no se decidió, ya se canceló o su lote se cerró. 409."""

    def __init__(self) -> None:
        super().__init__("NO_POR_DEVOLVER", "El envío no está por devolver")


class MotivoRequerido(ErrorDominio):
    """Sin intento fallido el motivo se elige del catálogo (D-04). 422."""

    def __init__(self) -> None:
        super().__init__(
            "MOTIVO_REQUERIDO",
            "Elige el motivo de la devolución",
            status=422,
            extra={"campo": "motivo_codigo"},
        )


class MotivoInvalido(ErrorDominio):
    """El motivo no está activo en el catálogo, o el envío tiene un intento fallido y el motivo sale de él
    (D-04). 422."""

    def __init__(self) -> None:
        super().__init__(
            "MOTIVO_INVALIDO",
            "El motivo no es válido para este envío",
            status=422,
            extra={"campo": "motivo_codigo"},
        )


class ObservacionRequerida(ErrorDominio):
    """El motivo elegido exige observación (D-04). 422."""

    def __init__(self) -> None:
        super().__init__(
            "OBSERVACION_REQUERIDA",
            "Este motivo exige una observación",
            status=422,
            extra={"campo": "observacion"},
        )
