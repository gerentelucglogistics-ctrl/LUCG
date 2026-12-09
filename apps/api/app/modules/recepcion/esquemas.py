"""Salida de la API de relaciones de llegada (D-01, D-04; regla 7: horas en UTC con zona).

Los motivos del reporte por fila son códigos fijos: nunca llevan valores de celdas (datos personales).
"""

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.modules.envios.esquemas import HoraUTC

EstadoRelacion = Literal["IMPORTANDO", "ABIERTA", "EN_RECEPCION", "CERRADA", "FALLIDA"]
FormatoRelacion = Literal["XLSX", "CSV"]
ResultadoFilaRelacion = Literal["creada", "repetida", "error"]


class RelacionOut(BaseModel):
    """Una relación de llegada con los contadores de su importación."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cuenta_id: uuid.UUID
    cuenta_nombre: str
    nombre_archivo: str | None
    sha256: str
    formato: FormatoRelacion
    fecha_anunciada: date
    estado: EstadoRelacion
    filas_total: int | None
    envios_creados: int
    filas_repetidas: int
    filas_error: int
    codigo_error: str | None
    creado_por: uuid.UUID
    creado_en: HoraUTC
    actualizado_en: HoraUTC
    cerrada_en: HoraUTC | None


class PaginaRelacionesOut(BaseModel):
    """Página de relaciones, la más reciente primero (misma forma que importaciones)."""

    total: int
    posicion: int
    limite: int
    items: list[RelacionOut]


class FilaRelacionOut(BaseModel):
    """Resultado de una fila del archivo. `motivo` es un código fijo, sin valores."""

    model_config = ConfigDict(from_attributes=True)

    fila: int
    resultado: ResultadoFilaRelacion
    referencia: str | None
    envio_id: uuid.UUID | None
    motivo: str | None


class Avance(BaseModel):
    """Avance de la recepción, calculado en la API (regla 5: el navegador solo lo muestra).

    `esperados` es exactamente la lista de bultos de la relación (D-04).
    """

    esperados: int
    recibidos: int
    faltantes: int
    sobrantes: int
    danados: int


class DetalleRelacionOut(RelacionOut):
    """Relación con su avance y una página del reporte por fila; `siguiente_fila` abre la página siguiente."""

    avance: Avance
    filas: list[FilaRelacionOut]
    siguiente_fila: int | None


class CuentaRelacionOut(BaseModel):
    """Cuenta que puede subir relaciones: ACTIVA y sin conector IMILE (D-03)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nombre: str
    tipo: str
