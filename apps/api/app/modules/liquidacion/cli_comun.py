"""Piezas comunes de los CLI de liquidación: avisos por stderr y errores sin traza ni parámetros."""

import sys
from collections.abc import Callable

from app.core.errors import ErrorDominio


def aviso(mensaje: str) -> None:
    sys.stderr.write(f"liquidacion: {mensaje}\n")


def ejecutar(orden: Callable[[], int], *, interrumpida: str = "operación interrumpida") -> int:
    """Código de salida de `orden`, o 1 con aviso: el código de un error de dominio o, para cualquier otro,
    solo el nombre de su tipo (el texto de un error de la base trae los parámetros)."""
    try:
        return orden()
    except ErrorDominio as e:
        aviso(e.codigo)
        return 1
    except Exception as e:
        aviso(f"{interrumpida} ({type(e).__name__})")
        return 1
