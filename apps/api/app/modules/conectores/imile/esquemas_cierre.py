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
from app.modules.liquidacion.esquemas import EstadoPeriodo, PeriodoOut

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
    """Una entrega por envío: la última sin conflicto entre el inicio del periodo y el corte (Bogotá)."""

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


class ReporteImile(BaseModel):
    periodo: str
    corte: HoraUTC
    entregas: EntregasMesImile
    pendientes_al_corte: int
    vencidos: list[FilaCorteImile]
    tarde: list[FilaCorteImile]
    multa: MultaOut
    # D-01 de 1.3 medido dentro del periodo hasta el corte (`calculado_en` = corte); entra en la huella.
    # La hora del congelado vive en la fila (`cerrado_en`), no aquí.
    aviso: AvisoDatosOut
    # Vencidos al corte en devolución, aparte de `vencidos`; la multa suma los tres grupos.
    # None: mes congelado antes de 4.1 (ADR-035 §10).
    vencidos_en_devolucion: list[FilaCorteImile] | None = None


class HuellaReporteImile(BaseModel):
    cuenta_id: uuid.UUID
    huella: str


class CierreMesOut(PeriodoOut):
    """El periodo de liquidación cerrado y la huella del reporte IMILE de cada cuenta del cierre."""

    reportes: list[HuellaReporteImile]


CodigoVerificacion = Literal[
    "IMPORTACIONES_EN_CURSO",
    "DAS_PENDIENTES",
    "MES_NO_TERMINADO",
    "PERIODO_ANTERIOR_ABIERTO",
    "ENTREGAS_SIN_TARIFA",
    "REPARTIDORES_SIN_DOCUMENTO",
    "MULTA_POR_CONFIRMAR",
    "ENTREGAS_SIN_DA",
]


class ImportacionEnCursoOut(BaseModel):
    """Importación PENDIENTE o PROCESANDO; si está atascada, se sube otra vez el mismo archivo (Pitfall 5)."""

    id: uuid.UUID
    tipo: str
    estado: str
    creado_en: HoraUTC


class ItemVerificacionOut(BaseModel):
    """Un ítem de la verificación previa (D-09). Con `cuenta_id` es de esa cuenta; sin él, del periodo.

    `bloquea`: si no se cumple, el cierre responde 409 CIERRE_BLOQUEADO (o el error propio de 1.4 para
    MES_NO_TERMINADO y PERIODO_ANTERIOR_ABIERTO); los demás solo avisan.
    """

    codigo: CodigoVerificacion
    cumplido: bool
    bloquea: bool
    conteo: int
    cuenta_id: uuid.UUID | None = None
    detalle: list[ImportacionEnCursoOut] | None = None


class VerificacionCierreOut(BaseModel):
    """Verificación previa del cierre del periodo, para todas las cuentas del cierre (Pitfall 3).

    Un periodo CERRADO no tiene ítems y no se puede cerrar de nuevo.
    """

    periodo: str
    estado: EstadoPeriodo
    puede_cerrar: bool
    items: list[ItemVerificacionOut]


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
