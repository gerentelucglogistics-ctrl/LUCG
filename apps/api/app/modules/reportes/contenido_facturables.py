"""Contenido de la lista de facturables de una cuenta y un mes (D-10..D-16 de 4.2, ADR-036).

Mismo criterio que `contenido.py`: cerrado, sin datos personales y sin montos (D-16), con las filas en orden
canónico. Sin hora de generación, para que la huella del borrador no dependa de ella.
"""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, field_validator

from app.modules.envios.estados import EstadoOperativo
from app.modules.recepcion.contenido import _Cerrado
from app.modules.reportes.contenido import SIN_FECHA, CuentaReporte


class CodigoRevision(StrEnum):
    """Por qué un envío está en «Por revisar» (D-11). La frase la arma quien muestra la fila."""

    HECHO_CORREGIDO = "HECHO_CORREGIDO"  # con `estado_corregido`
    CORREGIDO_TRAS_CONFIRMAR = "CORREGIDO_TRAS_CONFIRMAR"  # con `periodo_listado`
    HISTORIA_NO_LEGIBLE = "HISTORIA_NO_LEGIBLE"
    FECHA_NO_CREIBLE = "FECHA_NO_CREIBLE"  # `hecho_en` es la fecha errada


class TotalesFacturables(_Cerrado):
    envios: int
    bultos_totales: int
    bultos_entregados: int
    de_periodo_anterior: int
    por_revisar: int
    devueltos: int


class FilaMunicipio(_Cerrado):
    municipio: str  # vacío: sin municipio
    envios: int
    bultos_entregados: int


class FilaFacturable(_Cerrado):
    envio_id: uuid.UUID
    guia_lucg: str
    referencia: str | None = None
    hecho_en: AwareDatetime
    de_periodo_anterior: bool
    municipio: str
    bultos_totales: int
    bultos_entregados: int
    intentos: int


class FilaPorRevisar(_Cerrado):
    envio_id: uuid.UUID
    guia_lucg: str
    referencia: str | None = None
    hecho_en: AwareDatetime | None = None  # None: la historia no se pudo leer
    corregido_en: AwareDatetime | None = None
    motivo: CodigoRevision
    estado_corregido: EstadoOperativo | None = None
    periodo_listado: str | None = None
    # La corrección que lo deshizo, el hecho con la fecha errada o, si la historia no deriva, su último
    # evento: así no se repite.
    evento_id: uuid.UUID


class FilaDevuelto(_Cerrado):
    envio_id: uuid.UUID
    guia_lucg: str
    referencia: str | None = None
    hecho_en: AwareDatetime  # la devolución
    de_periodo_anterior: bool
    motivo: str | None = None
    intentos: int
    bultos: int
    municipio: str


class ContenidoFacturables(_Cerrado):
    version: Literal[1] = 1
    cuenta: CuentaReporte
    periodo: str
    evento_facturable: EstadoOperativo
    totales: TotalesFacturables
    por_municipio: list[FilaMunicipio]
    facturables: list[FilaFacturable]
    por_revisar: list[FilaPorRevisar]
    devueltos: list[FilaDevuelto]

    @field_validator("por_municipio")
    @classmethod
    def _ordenar_municipios(cls, filas: list[FilaMunicipio]) -> list[FilaMunicipio]:
        """Por nombre; sin municipio, al final."""
        return sorted(filas, key=lambda f: (not f.municipio, f.municipio))

    @field_validator("facturables")
    @classmethod
    def _ordenar_facturables(cls, filas: list[FilaFacturable]) -> list[FilaFacturable]:
        return sorted(filas, key=lambda f: (f.hecho_en, f.guia_lucg, f.envio_id))

    @field_validator("por_revisar")
    @classmethod
    def _ordenar_por_revisar(cls, filas: list[FilaPorRevisar]) -> list[FilaPorRevisar]:
        return sorted(
            filas, key=lambda f: (f.hecho_en or SIN_FECHA, f.guia_lucg, f.envio_id, f.motivo, f.evento_id)
        )

    @field_validator("devueltos")
    @classmethod
    def _ordenar_devueltos(cls, filas: list[FilaDevuelto]) -> list[FilaDevuelto]:
        return sorted(filas, key=lambda f: (f.hecho_en, f.guia_lucg, f.envio_id))
