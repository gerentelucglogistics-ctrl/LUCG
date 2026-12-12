"""Errores de dominio del catálogo de vehículos (fase 3.1, R34, D-14): códigos estables para la interfaz.

Subclases de `ErrorDominio` (problem+json en `app.core.errors`); ningún mensaje lleva valores recibidos (ni
placas, ni nombres, ni ids: T-3.1-30).
"""

from app.core.errors import ErrorDominio


class PlacaDuplicada(ErrorDominio):
    """Ya hay un vehículo con esa placa normalizada (índice `vehiculos_placa`). 409."""

    def __init__(self) -> None:
        super().__init__("PLACA_DUPLICADA", "Ya existe un vehículo con esa placa", status=409)


class CatalogoInvalido(ErrorDominio):
    """El tipo de vehículo o la categoría de licencia no existe o está inactivo. 422."""

    def __init__(self) -> None:
        super().__init__(
            "CATALOGO_INVALIDO", "El tipo de vehículo o la categoría de licencia no es válido", status=422
        )


class PropietarioInvalido(ErrorDominio):
    """El propietario no es coherente: REPARTIDOR sin ficha existente o PROVEEDOR sin nombre. 422."""

    def __init__(self) -> None:
        super().__init__("PROPIETARIO_INVALIDO", "El propietario del vehículo no es válido", status=422)


class ConductorInvalido(ErrorDominio):
    """Algún conductor autorizado no tiene ficha de repartidor. 422."""

    def __init__(self) -> None:
        super().__init__("CONDUCTOR_INVALIDO", "Algún conductor autorizado no es válido", status=422)


class PorDefectoDuplicado(ErrorDominio):
    """Otra transacción marcó a la vez otro vehículo por defecto del mismo repartidor
    (índice `vehiculo_por_defecto`). 409."""

    def __init__(self) -> None:
        super().__init__(
            "POR_DEFECTO_DUPLICADO", "El repartidor ya tiene otro vehículo por defecto", status=409
        )


class VehiculoNoEncontrado(ErrorDominio):
    """El vehículo pedido no existe o no es visible en el contexto actual. 404."""

    def __init__(self) -> None:
        super().__init__("VEHICULO_NO_ENCONTRADO", "No se encontró el vehículo", status=404)
