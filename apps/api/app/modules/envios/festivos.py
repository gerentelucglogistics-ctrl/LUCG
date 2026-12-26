"""Calendario de festivos de Colombia y días hábiles (D-17 de 4.3), para plazos de entrega y de PQR.

Puro: sin base ni reloj. Los festivos salen de la Ley 51 de 1983 (fijos, los que pasan al lunes y los que
dependen de la Pascua) y de la Ley 2578 de 2026 (Virgen de Chiquinquirá).
"""

from datetime import date, timedelta
from functools import cache

_FIJOS = ((1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25))
_AL_LUNES = ((1, 6), (3, 19), (6, 29), (8, 15), (10, 12), (11, 1), (11, 11))
_DESDE_PASCUA_FIJOS = (-3, -2)  # Jueves y Viernes Santo
_DESDE_PASCUA_AL_LUNES = (39, 60, 68)  # Ascensión, Corpus Christi y Sagrado Corazón
CHIQUINQUIRA_DESDE = 2026  # 9 de julio; la ley está demandada ante la Corte Constitucional: revisar

_DIA = timedelta(days=1)


def _pascua(anio: int) -> date:
    """Domingo de Pascua gregoriano (algoritmo anónimo de Meeus, Jones y Butcher)."""
    a = anio % 19
    b, c = divmod(anio, 100)
    d, e = divmod(b, 4)
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ele = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ele) // 451
    mes, dia = divmod(h + ele - 7 * m + 114, 31)
    return date(anio, mes, dia + 1)


def _al_lunes(dia: date) -> date:
    """El mismo día si es lunes; si no, el lunes siguiente."""
    return dia + timedelta(days=-dia.weekday() % 7)


@cache
def festivos(anio: int) -> frozenset[date]:
    pascua = _pascua(anio)
    dias = {date(anio, mes, dia) for mes, dia in _FIJOS}
    dias |= {_al_lunes(date(anio, mes, dia)) for mes, dia in _AL_LUNES}
    dias |= {pascua + timedelta(days=n) for n in _DESDE_PASCUA_FIJOS}
    dias |= {_al_lunes(pascua + timedelta(days=n)) for n in _DESDE_PASCUA_AL_LUNES}
    if anio >= CHIQUINQUIRA_DESDE:
        dias.add(_al_lunes(date(anio, 7, 9)))
    return frozenset(dias)


def es_habil(dia: date) -> bool:
    """Única definición de día hábil: lunes a viernes no festivo. El sábado no es hábil (ADR-037)."""
    return dia.weekday() < 5 and dia not in festivos(dia.year)


def _siguiente(dia: date) -> date:
    if dia == date.max:
        raise ValueError("la fecha se sale del calendario")
    return dia + _DIA


def sumar_habiles(desde: date, n: int) -> date:
    """El `n`-ésimo día hábil después de `desde`; con `n` = 0, `desde` o el hábil siguiente."""
    if n < 0:
        raise ValueError(f"los días hábiles no pueden ser negativos: {n!r}")
    dia = desde
    while n > 0:
        dia = _siguiente(dia)
        if es_habil(dia):
            n -= 1
    while not es_habil(dia):
        dia = _siguiente(dia)
    return dia


def habiles_entre(a: date, b: date) -> int:
    """Días hábiles después de `a` y hasta `b` inclusive; negativo si `b` es anterior a `a`."""
    if b < a:
        return -habiles_entre(b, a)
    return sum(es_habil(a + timedelta(days=n)) for n in range(1, (b - a).days + 1))
