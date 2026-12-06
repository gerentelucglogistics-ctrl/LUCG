"""Salida de la lista de hallazgos de calidad (D-14, D-15 de 1.3; regla 7: horas en UTC con zona)."""

import uuid
from datetime import date
from typing import Any

from pydantic import BaseModel

from app.modules.envios.esquemas import HoraUTC


class HallazgoOut(BaseModel):
    """Un hallazgo: el control que disparó una entrega IMILE, con los valores medidos y el umbral."""

    id: int
    envio_id: uuid.UUID
    evento_id: uuid.UUID
    guia: str | None
    dia: date
    control: str
    da_normalizado: str | None
    detalle: dict[str, Any]
    calculado_en: HoraUTC


class PaginaHallazgosOut(BaseModel):
    """Página de hallazgos con el total filtrado, conteos por control y el estado de los cálculos.

    `conteos_por_control` trae los 8 códigos (0 si no hay) con los mismos filtros salvo el de control.
    `calculado_hasta` es la hora del último cálculo de la cuenta (null si nunca se calculó).
    """

    total: int
    posicion: int
    limite: int
    items: list[HallazgoOut]
    conteos_por_control: dict[str, int]
    calculado_hasta: HoraUTC | None
    dias_calculados: int
