"""Salida del seguimiento de pendientes y vencimientos (R24; D-01..D-10 de 1.3; regla 7).

Horas en UTC con zona (`HoraUTC`); montos en `Decimal`, que Pydantic serializa como string en JSON
(nunca float).
Los nombres son únicos en el OpenAPI: no reutilizar nombres de otros módulos.
"""

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.modules.envios.esquemas import ConEstadoPresentado, HoraUTC

EstadoMulta = Literal["CALCULADA", "POR_CONFIRMAR"]
TipoVencimiento = Literal["VENCIDO", "TARDE"]
OrigenNovedad = Literal["DESTINATARIO", "REMITENTE"]


class AvisoDatosOut(BaseModel):
    """D-01: el cálculo depende de lo importado; toda respuesta dice hasta dónde llegan los datos."""

    calculado_en: HoraUTC
    ultima_entrega_importada: HoraUTC | None
    ultima_importacion_entregas: HoraUTC | None


class MultaOut(BaseModel):
    """Multa estimada total. POR_CONFIRMAR: sin valor cargado en el contrato, `total` null (D-06, D-09)."""

    estado: EstadoMulta
    tipo: str | None
    total: Decimal | None
    leyenda: str | None


class ResumenOut(AvisoDatosOut):
    pendientes: int
    # Siempre las 5 claves de `vencimientos.RANGOS`, también en 0.
    pendientes_por_rango: dict[str, int]
    pendientes_sin_llegada: int
    vencidos: int
    entregados_tarde: int
    sin_plazo: int
    multa: MultaOut
    # Pendientes con `riesgo_perdido_dias` o más de antigüedad; null si el contrato no lo fija.
    riesgo_perdido: int | None


class PendienteOut(ConEstadoPresentado):
    envio_id: uuid.UUID
    guia_lucg: str
    guia: str | None
    llegada: HoraUTC | None
    fecha_limite: HoraUTC | None
    dias_antiguedad: int | None
    rango: str | None
    vencido: bool
    municipio_codigo: str | None
    marcas: list[str]


class PaginaPendientesOut(AvisoDatosOut):
    total: int
    posicion: int
    limite: int
    items: list[PendienteOut]


class VencimientoOut(ConEstadoPresentado):
    """Un envío vencido (pendiente pasado el plazo) o entregado tarde."""

    envio_id: uuid.UUID
    guia_lucg: str
    guia: str | None
    tipo: TipoVencimiento
    llegada: HoraUTC | None
    fecha_limite: HoraUTC
    entregado_en: HoraUTC | None
    retraso_horas: float
    dias_retraso: int
    multa_estado: EstadoMulta
    multa_monto: Decimal | None
    # D-10: null en H1 (ningún evento trae todavía la causa de la novedad).
    origen_novedad: OrigenNovedad | None
    municipio_codigo: str | None
    marcas: list[str]


class PaginaVencimientosOut(AvisoDatosOut):
    total: int
    posicion: int
    limite: int
    multa: MultaOut
    items: list[VencimientoOut]
