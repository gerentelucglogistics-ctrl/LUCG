"""Cálculo puro de `fecha_limite` desde las reglas del contrato (nunca desde el nombre de la cuenta).

Decisión adoptada (A6 / Open Question 2 de la investigación de 1.1): `registrar_evento` fija `fecha_limite` al
aplicar la llegada del conector, con la hora del dispositivo (Scan Time) y las `reglas` del contrato vigente.
Con `plazo_corte = "fin_de_dia"` (por defecto) vence a las 23:59 America/Bogota del día `plazo_dias`
después de la fecha de llegada en Bogotá; con `"horas"`, a llegada + `plazo_dias` * 24 h.
Se devuelve en UTC (regla 7).
`plazo_habiles` cuenta días hábiles según `festivos.es_habil` (D-17 de 4.3); un plazo hábil nunca vence en
fin de semana ni en festivo (0 días con llegada en sábado vence el lunes). No aplica con `"horas"`.
Reglas mal tipadas (plazo no entero o negativo, `plazo_habiles` no booleano) y fechas que se salen del
calendario se rechazan con ValueError.
"""

from collections.abc import Mapping
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.modules.envios.festivos import sumar_habiles

BOGOTA = ZoneInfo("America/Bogota")
CORTE_FIN_DE_DIA = "fin_de_dia"
CORTE_HORAS = "horas"
_HORA_CORTE = time(23, 59)


def calcular_fecha_limite(llegada: datetime, reglas: Mapping[str, Any]) -> datetime | None:
    if llegada.tzinfo is None or llegada.utcoffset() is None:
        raise ValueError("la llegada debe traer zona horaria")
    plazo = reglas.get("plazo_dias")
    if plazo is None:
        return None
    if isinstance(plazo, bool) or not isinstance(plazo, int) or plazo < 0:
        raise ValueError(f"plazo_dias debe ser un entero >= 0: {plazo!r}")
    habiles = reglas.get("plazo_habiles", False)
    if not isinstance(habiles, bool):
        raise ValueError(f"plazo_habiles debe ser booleano: {habiles!r}")
    corte = reglas.get("plazo_corte") or CORTE_FIN_DE_DIA
    if corte == CORTE_HORAS and habiles:
        raise ValueError("plazo_habiles no aplica con plazo_corte 'horas'")
    if corte not in (CORTE_HORAS, CORTE_FIN_DE_DIA):
        raise ValueError(f"plazo_corte desconocido: {corte!r}")
    try:
        if corte == CORTE_HORAS:
            return (llegada + timedelta(hours=24 * plazo)).astimezone(UTC)
        dia = llegada.astimezone(BOGOTA).date()
        dia = sumar_habiles(dia, plazo) if habiles else dia + timedelta(days=plazo)
        return datetime.combine(dia, _HORA_CORTE, tzinfo=BOGOTA).astimezone(UTC)
    except OverflowError as e:
        raise ValueError(f"el plazo se sale del calendario: {e}") from None
