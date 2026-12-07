"""Reporte IMILE del mes y cierre conjunto (fase 1.5; D-06..D-08, ADR-018).

`ReporteImile` es la forma del JSON congelado en `app.reportes_cierre_imile.reporte`: cambiarla deja los
periodos ya cerrados con la forma anterior, así que solo se agregan campos opcionales. Horas en UTC con zona
(`HoraUTC`, regla 7) y montos en `Decimal` (texto en JSON, nunca float). Sin hallazgos de calidad ni
conteos de «sin plazo» o «sin llegada» (D-07). Los nombres son únicos en el OpenAPI.
"""

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.modules.envios.esquemas import HoraUTC
from app.modules.envios.esquemas_seguimiento import AvisoDatosOut, EstadoMulta, MultaOut
from app.modules.liquidacion.esquemas import PeriodoOut

ClaseRepartidorImile = Literal["LIQUIDABLE", "NO_LIQUIDABLE", "PENDIENTE"]
EstadoReporteImile = Literal["BORRADOR", "CERRADO"]


class EntregasMunicipioImile(BaseModel):
    municipio_codigo: str | None
    entregas: int


class EntregasRepartidorImile(BaseModel):
    """LIQUIDABLE: un repartidor de LUCG con sus DA.

    NO_LIQUIDABLE y PENDIENTE agrupan sus DA, sin repartidor.
    """

    repartidor_id: uuid.UUID | None
    nombre: str | None
    clase: ClaseRepartidorImile
    das: list[str]
    entregas: int


class EntregasMesImile(BaseModel):
    """Una entrega por envío (la última sin conflicto) cuya fecha de Bogotá cae en el periodo."""

    total: int
    por_municipio: list[EntregasMunicipioImile]
    por_repartidor: list[EntregasRepartidorImile]


class FilaCorteImile(BaseModel):
    """Un vencido al corte (retraso hasta el corte) o un entregado tarde del mes (hasta la entrega)."""

    guia: str | None
    guia_lucg: str
    municipio_codigo: str | None
    llegada: HoraUTC | None
    fecha_limite: HoraUTC
    entregado_en: HoraUTC | None
    retraso_dias: int
    multa_estado: EstadoMulta
    multa_monto: Decimal | None


class AvisoCierreImile(AvisoDatosOut):
    """D-01 de 1.3 con `calculado_en` = corte; `congelado_en` solo en lo congelado (fuera de la huella)."""

    congelado_en: HoraUTC | None = None


class ReporteImile(BaseModel):
    periodo: str
    corte: HoraUTC
    entregas: EntregasMesImile
    pendientes_al_corte: int
    vencidos: list[FilaCorteImile]
    tarde: list[FilaCorteImile]
    multa: MultaOut
    aviso: AvisoCierreImile


class HuellaReporteImile(BaseModel):
    cuenta_id: uuid.UUID
    huella: str


class CierreMesOut(PeriodoOut):
    """El periodo de liquidación cerrado y la huella del reporte IMILE de cada cuenta del cierre."""

    reportes: list[HuellaReporteImile]


class ReporteCierreImileOut(BaseModel):
    """BORRADOR: calculado al corte (o a `ahora` si el mes no terminó, `mes_terminado` false), sin huella.
    CERRADO: el JSON congelado tal cual, con su huella verificada al leer."""

    periodo: str
    cuenta_id: uuid.UUID
    estado: EstadoReporteImile
    mes_terminado: bool
    corte: HoraUTC
    huella: str | None
    congelado_en: HoraUTC | None
    cerrado_por: uuid.UUID | None
    reporte: ReporteImile
