"""Mes de Bogotá de un hecho y mes en que entra a la lista de facturables (D-10, D-15; ADR-036). Puro."""

import re
from calendar import monthrange
from collections.abc import Collection
from datetime import date, datetime

from app.modules.liquidacion.calculo import fecha_bogota, periodo_de, periodo_siguiente
from app.modules.sync.comun import MARGEN_HORA

# AAAA-MM entre 2020 y 2099, así el mes siguiente y su último día siempre existen.
MES_VALIDO = re.compile(r"^20[2-9][0-9]-(0[1-9]|1[0-2])$")


def mes_de(hora: datetime) -> str:
    return periodo_de(fecha_bogota(hora))


def mes_del_hecho(hecho_en: datetime, registrado_en: datetime) -> str | None:
    """El mes del hecho; None si no es creíble: fuera de `MES_VALIDO` o posterior al mes del registro,
    con el margen que se le acepta al reloj del teléfono."""
    mes = mes_de(hecho_en)
    a_tiempo = mes <= mes_de(registrado_en) or hecho_en <= registrado_en + MARGEN_HORA
    return mes if MES_VALIDO.match(mes) and a_tiempo else None


def ultimo_dia(periodo: str) -> date:
    anio, mes = (int(x) for x in periodo.split("-"))
    return date(anio, mes, monthrange(anio, mes)[1])


def mes_destino(periodo_hecho: str, confirmados: Collection[str]) -> str:
    """El mes del hecho o, si es posterior, el siguiente al último confirmado: así nunca cae en uno confirmado
    ni queda una lista vieja por confirmar después de una nueva (D-15)."""
    if not confirmados:
        return periodo_hecho
    return max(periodo_hecho, periodo_siguiente(max(confirmados)))
