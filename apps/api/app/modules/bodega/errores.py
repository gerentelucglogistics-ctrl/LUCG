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
    """Ningún bulto del envío está en un estado que la matriz deje bloquear (D-15) o, al desbloquear, ninguno
    está retenido (D-17). 409."""

    def __init__(self, mensaje: str = "El envío no tiene bultos que se puedan retener") -> None:
        super().__init__("NADA_QUE_RETENER", mensaje)


class NoUbicadoInvalido(ErrorDominio):
    """El motivo NO_UBICADO solo bloquea un bulto no encontrado en un conteo cerrado (D-10). 409."""

    def __init__(
        self, mensaje: str = "El motivo no ubicado solo aplica a un bulto no encontrado en un conteo cerrado"
    ) -> None:
        super().__init__("NO_UBICADO_INVALIDO", mensaje)


class PesoNoCorregible(ErrorDominio):
    """El envío está anulado: su peso ya no se corrige (D-10 de 5.1). 409."""

    def __init__(self) -> None:
        super().__init__("PESO_NO_CORREGIBLE", "El peso de un envío anulado no se puede corregir")


class ZonaNoCorregible(ErrorDominio):
    """El envío no admite corregir la zona (D-06, P4 de ADR-028): es terminal, ningún bulto está
    DISPONIBLE_ASIGNACION, BLOQUEADO_BODEGA o ASIGNADO, o la zona pedida es la que ya tiene. 409."""

    def __init__(self) -> None:
        super().__init__("ZONA_NO_CORREGIBLE", "La zona del envío no se puede corregir")
