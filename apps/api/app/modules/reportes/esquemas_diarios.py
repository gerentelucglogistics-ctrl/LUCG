"""Entradas y salidas de la API del reporte diario (D-05, D-08, D-17 de 4.2, ADR-036).

Sin direcciones de correo (T-4.2-43): de cada envío solo va cuántos destinatarios tuvo. Los estados son del
documento y los calcula la API; la consola solo los pinta (regla 5).
"""

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.modules.envios.esquemas import HoraUTC
from app.modules.reportes.contenido import CuentaReporte, TotalesDiario
from app.modules.reportes.reconteo import Diferencia

EstadoReporte = Literal["PENDIENTE", "ENVIADO", "FALLIDO", "SIN_CONTENIDO"]
#: PENDIENTE: el reconteo aún no ha terminado.
EstadoReconteo = Literal["PENDIENTE", "COINCIDE", "CON_DIFERENCIAS"]


class ReporteFilaOut(BaseModel):
    id: uuid.UUID
    dia: date
    cuenta: CuentaReporte
    estado: EstadoReporte
    reconteo: EstadoReconteo
    diferencias: int
    entregados: int
    con_novedad: int
    pendientes: int
    #: El primer correo que salió; nulo si no ha salido ninguno.
    enviado_en: HoraUTC | None
    datos_incompletos: bool


class PaginaReportesDiarios(BaseModel):
    total: int
    posicion: int
    limite: int
    items: list[ReporteFilaOut]
    #: Sin teléfono de coordinación, los reportes salen sin él (D-03).
    falta_telefono: bool


class CorreoReporteOut(BaseModel):
    estado: Literal["PENDIENTE", "ENVIADA", "FALLIDA"]
    creado_en: HoraUTC
    enviada_en: HoraUTC | None
    destinatarios: int
    es_reenvio: bool
    sin_destinatarios: bool


class ReporteDetalleOut(BaseModel):
    id: uuid.UUID
    dia: date
    cuenta: CuentaReporte
    estado: EstadoReporte
    #: Falso: no hubo movimientos ni pendientes; no hay Excel ni correo (D-08).
    con_contenido: bool
    totales: TotalesDiario
    registrados_despues: int
    correcciones: int
    #: El mismo texto del correo; nulo si no faltaban datos.
    aviso_datos: str | None
    reconteo: EstadoReconteo
    diferencias: list[Diferencia]
    #: El más reciente primero.
    correos: list[CorreoReporteOut]
    puede_reenviar: bool
    #: No ha salido ningún correo: se reenvía sin confirmación.
    reenvio_directo: bool
    huella: str
    emitido_en: HoraUTC


class UrlExcelReporteOut(BaseModel):
    url: str
    expira_en_segundos: int


class ReenvioReporteOut(BaseModel):
    """La notificación que va a salir: la nueva o la que ya estaba pendiente."""

    id: uuid.UUID
    reporte_id: uuid.UUID
