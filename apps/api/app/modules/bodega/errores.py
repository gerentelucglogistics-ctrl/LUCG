"""Errores de dominio del módulo bodega (fase 2.5): códigos estables para la interfaz.

Subclases de `ErrorDominio` (problem+json en `app.core.errors`); ningún mensaje lleva valores recibidos. Los
errores de zona, motivo y diferencia los lanza `registrar_evento` y viven en `app.modules.envios.errores`
(ZONA_INVALIDA, ZONA_DISTINTA, ZONA_REQUERIDA, DIFERENCIA_SIN_CONFIRMAR, MOTIVO_INVALIDO).
"""

from app.core.errors import ErrorDominio


class BultoNoEncontrado(ErrorDominio):
    """El bulto pedido no existe o no es visible en el contexto actual. 404."""

    def __init__(self) -> None:
        super().__init__("BULTO_NO_ENCONTRADO", "No se encontró el bulto", status=404)


class NadaQueRetener(ErrorDominio):
    """Ningún bulto del envío está en un estado que la matriz deje bloquear (D-15). 409."""

    def __init__(self) -> None:
        super().__init__("NADA_QUE_RETENER", "El envío no tiene bultos que se puedan retener")


class NoUbicadoInvalido(ErrorDominio):
    """El motivo NO_UBICADO solo bloquea un bulto no encontrado en un conteo cerrado (D-10). 409."""

    def __init__(self) -> None:
        super().__init__(
            "NO_UBICADO_INVALIDO",
            "El motivo no ubicado solo aplica a un bulto no encontrado en un conteo cerrado",
        )


class ZonaNoCorregible(ErrorDominio):
    """El envío no admite corregir la zona (sin zona todavía, o la misma zona). 409."""

    def __init__(self) -> None:
        super().__init__("ZONA_NO_CORREGIBLE", "La zona del envío no se puede corregir")
