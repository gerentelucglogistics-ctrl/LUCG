"""Capa pura de antigüedad, vencimiento y retraso de envíos (R24; D-01, D-04, D-05, D-07 de 1.3).

No toca la base de datos ni lee la hora del sistema: `ahora` siempre llega como parámetro (D-01), así las
consultas (plan 04), el .xlsx (plan 06) y el semáforo (4.3) comparten la misma decisión con un instante fijo.
La antigüedad se cuenta en días calendario de America/Bogota, no de UTC (D-05, regla 7). Los rangos son una
constante de este módulo y no una clave del contrato (D-05). 1.3 no recalcula el plazo: lee
`envios.fecha_limite`, que fijó `plazos.calcular_fecha_limite` al registrar la llegada (D-04).
"""

from datetime import datetime, timedelta
from typing import Literal

from app.modules.envios.plazos import BOGOTA

Rango = Literal["0", "1", "2", "3-5", "6+"]

# (etiqueta, desde, hasta) en días calendario de Bogotá; `hasta` None = sin tope.
# Cubren cada entero >= 0 exactamente una vez.
RANGOS: tuple[tuple[Rango, int, int | None], ...] = (
    ("0", 0, 0),
    ("1", 1, 1),
    ("2", 2, 2),
    ("3-5", 3, 5),
    ("6+", 6, None),
)

_DIA = timedelta(days=1)


def _exigir_zona(valor: datetime, nombre: str) -> None:
    if valor.tzinfo is None or valor.utcoffset() is None:
        raise ValueError(f"{nombre} debe traer zona horaria")


def dias_antiguedad(llegada: datetime, ahora: datetime) -> int:
    """Fecha de Bogotá de `ahora` menos la de la llegada.

    Negativa si la llegada es posterior a `ahora`; se devuelve tal cual y `rango_de` la rechaza.
    """
    _exigir_zona(llegada, "la llegada")
    _exigir_zona(ahora, "ahora")
    return (ahora.astimezone(BOGOTA).date() - llegada.astimezone(BOGOTA).date()).days


def rango_de(dias: int) -> Rango:
    for etiqueta, desde, hasta in RANGOS:
        if dias >= desde and (hasta is None or dias <= hasta):
            return etiqueta
    raise ValueError(f"los días de antigüedad no pueden ser negativos: {dias!r}")


def es_vencido(fecha_limite: datetime | None, ahora: datetime) -> bool:
    """Estricto (D-01): vence después de la fecha límite, no en ella. Sin fecha límite no vence (D-04)."""
    return fecha_limite is not None and fecha_limite < ahora


def retraso(fecha_limite: datetime, referencia: datetime) -> timedelta:
    """`referencia` es `ahora` para los vencidos y `entregado_en` para los entregados tarde."""
    return referencia - fecha_limite


def dias_iniciados(r: timedelta) -> int:
    """ceil(retraso / 24 h) (D-07): 1 minuto = 1 día, 24 h = 1 día, 24 h + 1 s = 2 días; 0 sin retraso.

    Con aritmética entera de timedelta: los microsegundos cuentan como un segundo iniciado.
    """
    if r <= timedelta(0):
        return 0
    return -(-r // _DIA)
