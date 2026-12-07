"""Salida del reporte de importación IMILE (D-07 de 1.2; regla 7: horas en UTC con zona)."""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.modules.conectores.imile.columnas import TipoArchivo
from app.modules.envios.esquemas import HoraUTC

EstadoImportacion = Literal["PENDIENTE", "PROCESANDO", "COMPLETADA", "COMPLETADA_CON_ERRORES", "FALLIDA"]
ResultadoFila = Literal["creada", "aplicada", "repetida", "conflicto", "error"]
OrigenImportacion = Literal["API", "CLI"]


class ConteosOut(BaseModel):
    """Agregado de `importacion_filas`. Las marcas cuentan filas no repetidas ni error cuyo envío la tiene."""

    model_config = ConfigDict(from_attributes=True)

    creadas: int
    aplicadas: int
    repetidas: int
    conflictos: int
    errores: int
    sin_llegada_registrada: int
    fuera_cobertura: int


class ImportacionOut(BaseModel):
    id: uuid.UUID
    cuenta_id: uuid.UUID
    conector: str
    tipo: TipoArchivo
    sha256: str
    nombre_archivo: str | None
    origen: OrigenImportacion
    estado: EstadoImportacion
    filas_total: int | None
    conteos: ConteosOut
    error: str | None
    creado_en: HoraUTC
    iniciado_en: HoraUTC | None
    terminado_en: HoraUTC | None


class PaginaImportacionesOut(BaseModel):
    """Página de importaciones de una cuenta, la más reciente primero (misma forma que liquidación)."""

    total: int
    posicion: int
    limite: int
    items: list[ImportacionOut]


class FilaImportacionOut(BaseModel):
    """Resultado de una fila. `motivo` y `diferencias` nunca llevan valores de celdas."""

    model_config = ConfigDict(from_attributes=True)

    fila: int
    guia: str | None
    resultado: ResultadoFila
    motivo: str | None
    diferencias: list[str]
    marcas: list[str]
    evento_id: uuid.UUID | None
    envio_id: uuid.UUID | None


class ReporteImportacionOut(ImportacionOut):
    """Importación con una página de filas; `siguiente_fila` es el `desde_fila` de la página siguiente."""

    filas: list[FilaImportacionOut]
    siguiente_fila: int | None
