"""Contrato de tipos del cruce (ADR-038). Los códigos son los de las restricciones de la migración 0032."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Final

from app.modules.envios.plazos import BOGOTA


class TipoArchivoCruce(StrEnum):
    LLEGADA = "LLEGADA"
    ENTREGAS = "ENTREGAS"


class Concepto(StrEnum):
    LLEGADAS = "LLEGADAS"
    ENTREGAS = "ENTREGAS"
    PENDIENTES = "PENDIENTES"
    RECONTEO = "RECONTEO"
    ARCHIVO = "ARCHIVO"


class SituacionCruce(StrEnum):
    ARCHIVO_SIN_PLATAFORMA = "ARCHIVO_SIN_PLATAFORMA"
    PLATAFORMA_SIN_ARCHIVO = "PLATAFORMA_SIN_ARCHIVO"
    IMILE_ENTREGADA_PLATAFORMA_NO = "IMILE_ENTREGADA_PLATAFORMA_NO"
    APP_SIN_ARCHIVO = "APP_SIN_ARCHIVO"
    VISTO_SIN_ARCHIVO = "VISTO_SIN_ARCHIVO"
    FECHA_DISTINTA = "FECHA_DISTINTA"
    PENDIENTE_DISTINTO = "PENDIENTE_DISTINTO"
    RECONTEO_NO_COINCIDE = "RECONTEO_NO_COINCIDE"
    FILA_ILEGIBLE = "FILA_ILEGIBLE"
    HISTORIA_ILEGIBLE = "HISTORIA_ILEGIBLE"


class Resultado(StrEnum):
    SIN_DIFERENCIAS = "SIN_DIFERENCIAS"
    EXPLICADO = "EXPLICADO"
    POR_EXPLICAR = "POR_EXPLICAR"
    ERROR_PLATAFORMA = "ERROR_PLATAFORMA"
    EN_ESPERA = "EN_ESPERA"
    SIN_MOVIMIENTO = "SIN_MOVIMIENTO"


@dataclass(frozen=True)
class Hecho:
    """Lo que un archivo dice de una guía: `hora` (con zona) y su día de Bogotá."""

    tipo: TipoArchivoCruce
    guia: str
    hora: datetime
    dia: date


#: Lo más largo que se lee y se anota como guía; una celda más larga es una fila ilegible.
MAX_GUIA: Final = 200


@dataclass(frozen=True)
class FilaIlegible:
    """Fila de datos que no se pudo leer. `fila` es la de Excel (cabecera = 1)."""

    fila: int
    guia: str | None
    motivo: str


@dataclass(frozen=True)
class ArchivoLeido:
    """`primer_dia` y `ultimo_dia` son None si ninguna hora se pudo leer."""

    tipo: TipoArchivoCruce
    filas: int
    hechos: tuple[Hecho, ...]
    ilegibles: tuple[FilaIlegible, ...]
    primer_dia: date | None
    ultimo_dia: date | None


#: Los valores de una fuente en una diferencia: None o una lista (con uno en el caso normal; 0032).
Valores = list[dict[str, Any]] | None


@dataclass(frozen=True)
class Diferencia:
    guia: str
    concepto: Concepto
    situacion: SituacionCruce
    envio_id: uuid.UUID | None
    valor_archivo: Valores
    valor_plataforma: Valores
    valor_propio: Valores


@dataclass(frozen=True)
class Medicion:
    resultado: Resultado
    diferencias: tuple[Diferencia, ...]
    contenido: dict[str, Any]


def dia_de_ilegibles(ultimo_dia: date | None, cargado_en: datetime) -> date:
    """El día en que salen las filas ilegibles de un archivo (ADR-038 §2): el menor entre su último día y el
    día de Bogotá en que se cargó; el de la carga si no hay último día."""
    carga = cargado_en.astimezone(BOGOTA).date()
    return carga if ultimo_dia is None else min(ultimo_dia, carga)
