"""Salidas de la API del cruce diario (ADR-038). El resultado lo calcula la API; la consola solo lo pinta."""

from datetime import date

from pydantic import BaseModel

from app.modules.cruce.tipos import Resultado
from app.modules.envios.esquemas import HoraUTC


class DiaCruceOut(BaseModel):
    """La medición vigente (la última) de un día."""

    dia: date
    resultado: Resultado
    diferencias: int
    medido_en: HoraUTC


class PaginaDiasCruce(BaseModel):
    total: int
    posicion: int
    limite: int
    items: list[DiaCruceOut]
