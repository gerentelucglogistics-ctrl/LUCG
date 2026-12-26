"""Errores de dominio del módulo `operacion`.

El tablero y la lista de pendientes no tienen propios: una cuenta que no existe responde con todo en cero.
Aquí van los del rango de los indicadores, todos 422 con `extra.campo` para que la consola marque el campo.
"""

from typing import Any

from app.core.errors import ErrorDominio


class _RangoNoAdmitido(ErrorDominio):
    def __init__(self, codigo: str, detalle: str, campo: str, **extra: Any) -> None:
        super().__init__(codigo, detalle, status=422, extra={"campo": campo, **extra})


class RangoInvalido(_RangoNoAdmitido):
    """La fecha inicial es posterior a la final o anterior a la mínima."""

    def __init__(self, detalle: str) -> None:
        super().__init__("RANGO_INVALIDO", detalle, "desde")


class RangoMuyLargo(_RangoNoAdmitido):
    def __init__(self, maximo: int) -> None:
        super().__init__(
            "RANGO_MUY_LARGO", f"Elige un rango de {maximo} días o menos.", "hasta", maximo=maximo
        )


class FechaFutura(_RangoNoAdmitido):
    def __init__(self) -> None:
        super().__init__("FECHA_FUTURA", "La fecha no puede ser posterior a hoy", "hasta")
