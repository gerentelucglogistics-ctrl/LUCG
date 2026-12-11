"""Errores de dominio del módulo inventario (fase 2.5): códigos estables para la interfaz.

Subclases de `ErrorDominio` (problem+json en `app.core.errors`); ningún mensaje lleva valores recibidos.
"""

from app.core.errors import ErrorDominio


class ConteoNoEncontrado(ErrorDominio):
    """El conteo pedido no existe o no es visible en el contexto actual. 404."""

    def __init__(self) -> None:
        super().__init__("CONTEO_NO_ENCONTRADO", "No se encontró el conteo", status=404)


class ConteoCerrado(ErrorDominio):
    """El conteo ya está CERRADO o ANULADO: no admite lecturas ni anulación (Pitfall 9). 409."""

    def __init__(self) -> None:
        super().__init__("CONTEO_CERRADO", "El conteo ya no está abierto")


class ConteoNoCerrado(ErrorDominio):
    """El conteo está ABIERTO o ANULADO: no tiene reporte congelado ni PDF. 409."""

    def __init__(self) -> None:
        super().__init__("CONTEO_NO_CERRADO", "El conteo no está cerrado: no tiene reporte")


class ConteoYaAbierto(ErrorDominio):
    """Ya hay un conteo ABIERTO de la misma bodega con los mismos filtros (`conteos_uno_abierto`). 409."""

    def __init__(self) -> None:
        super().__init__(
            "CONTEO_YA_ABIERTO", "Ya hay un conteo abierto de esta bodega con los mismos filtros"
        )


class BodegaInvalida(ErrorDominio):
    """La bodega no existe o no está activa. 422."""

    def __init__(self) -> None:
        super().__init__("BODEGA_INVALIDA", "La bodega no existe o no está activa", status=422)


class FiltroInvalido(ErrorDominio):
    """La cuenta del filtro no existe o la zona no existe o no está activa. 422."""

    def __init__(self) -> None:
        super().__init__("FILTRO_INVALIDO", "La cuenta o la zona del filtro no es válida", status=422)


class IntegridadConteo(ErrorDominio):
    """La huella del contenido congelado no coincide con la guardada. 500."""

    def __init__(self) -> None:
        super().__init__("INTEGRIDAD_CONTEO", "El contenido del conteo no coincide con su huella", status=500)
