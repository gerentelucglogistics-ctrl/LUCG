"""Contenido congelado del reporte diario de una cuenta (D-01..D-04, D-09 de 4.2, ADR-036).

Se guarda `ContenidoDiario.model_dump(mode="json")` y `huella(...)` de ese mismo dict
(`recepcion.contenido`). Lo lee un tercero: sin datos personales ni montos (ADR-024); `extra="forbid"`
rechaza cualquier campo no declarado. Las filas quedan en orden canónico, así la huella no depende del orden
de lectura. Los ids internos se congelan porque la consola enlaza al envío; el correo y el Excel no los usan.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Final, Literal

from pydantic import AwareDatetime, field_validator

from app.modules.envios.estados import EstadoOperativo
from app.modules.recepcion.contenido import _Cerrado

#: Para ordenar al final lo que no tiene fecha.
SIN_FECHA: Final = datetime.max.replace(tzinfo=UTC)


class CodigoMovimiento(StrEnum):
    """Lo que puede salir en la hoja «Movimientos»; los pasos internos no salen."""

    RECIBIDO = "RECIBIDO"
    ENTREGADO = "ENTREGADO"
    ENTREGADO_PARCIAL = "ENTREGADO_PARCIAL"
    NOVEDAD = "NOVEDAD"
    REPROGRAMADO = "REPROGRAMADO"
    FALTANTE = "FALTANTE"
    EN_DEVOLUCION = "EN_DEVOLUCION"
    DEVUELTO = "DEVUELTO"
    ENTREGADO_TERCERO = "ENTREGADO_TERCERO"
    SINIESTRADO = "SINIESTRADO"
    ANULADO = "ANULADO"
    CORRECCION = "CORRECCION"


NOMBRE_MOVIMIENTO: Mapping[CodigoMovimiento, str] = MappingProxyType(
    {
        CodigoMovimiento.RECIBIDO: "Recibido en bodega",
        CodigoMovimiento.ENTREGADO: "Entregado",
        CodigoMovimiento.ENTREGADO_PARCIAL: "Entregado parcialmente",
        CodigoMovimiento.NOVEDAD: "Novedad",
        CodigoMovimiento.REPROGRAMADO: "Reprogramado",
        CodigoMovimiento.FALTANTE: "Faltante",
        CodigoMovimiento.EN_DEVOLUCION: "En proceso de devolución al remitente",
        CodigoMovimiento.DEVUELTO: "Devuelto al remitente",
        CodigoMovimiento.ENTREGADO_TERCERO: "Entregado a otra transportadora",
        CodigoMovimiento.SINIESTRADO: "Siniestrado",
        CodigoMovimiento.ANULADO: "Anulado",
        CodigoMovimiento.CORRECCION: "Corrección",
    }
)


class CuentaReporte(_Cerrado):
    id: uuid.UUID
    nombre: str


class AvisoDatos(_Cerrado):
    """Faltan datos (D-08). `ultimo_archivo_en` None: nunca se ha cargado un archivo."""

    ultimo_archivo_en: AwareDatetime | None


class TotalesDiario(_Cerrado):
    recibidos: int
    entregados: int
    con_novedad: int
    devueltos: int
    pendientes: int
    vencidos: int


class FilaMovimiento(_Cerrado):
    envio_id: uuid.UUID
    guia_lucg: str
    referencia: str | None = None
    movimiento: CodigoMovimiento
    hecho_en: AwareDatetime
    registrado_en: AwareDatetime
    registrada_despues: bool
    bultos: int
    causa: str | None = None
    intento: int | None = None
    fecha_acordada: date | None = None
    municipio: str | None = None


class FilaPendiente(_Cerrado):
    envio_id: uuid.UUID
    guia_lucg: str
    referencia: str | None = None
    estado: EstadoOperativo
    recibido_en: AwareDatetime | None = None
    fecha_limite: AwareDatetime | None = None
    vencido: bool
    dias_retraso: int | None = None
    ultima_causa: str | None = None
    intentos: int
    fecha_acordada: date | None = None
    bultos: int
    municipio: str | None = None
    con_novedad: bool


class EnvioNoDerivable(_Cerrado):
    """Su historia no se pudo leer: se informa en la consola, nunca en el correo ni el Excel."""

    envio_id: uuid.UUID
    guia_lucg: str


class ContenidoDiario(_Cerrado):
    version: Literal[1] = 1
    cuenta: CuentaReporte
    dia: date
    emitido_en: AwareDatetime
    datos_hasta: AwareDatetime
    aviso_datos: AvisoDatos | None
    telefono: str | None
    totales: TotalesDiario
    registrados_despues: int
    correcciones: int
    movimientos: list[FilaMovimiento]
    pendientes: list[FilaPendiente]
    no_derivables: list[EnvioNoDerivable]

    @field_validator("movimientos")
    @classmethod
    def _ordenar_movimientos(cls, filas: list[FilaMovimiento]) -> list[FilaMovimiento]:
        """Hora del hecho y guía; lo demás desempata."""
        return sorted(
            filas,
            key=lambda f: (f.hecho_en, f.guia_lucg, f.movimiento, f.registrado_en, f.envio_id, f.causa or ""),
        )

    @field_validator("pendientes")
    @classmethod
    def _ordenar_pendientes(cls, filas: list[FilaPendiente]) -> list[FilaPendiente]:
        """Vencidos primero, luego la fecha límite más próxima y al final los que no tienen plazo."""
        return sorted(
            filas,
            key=lambda f: (not f.vencido, f.fecha_limite or SIN_FECHA, f.guia_lucg, f.envio_id),
        )

    @field_validator("no_derivables")
    @classmethod
    def _ordenar_no_derivables(cls, filas: list[EnvioNoDerivable]) -> list[EnvioNoDerivable]:
        return sorted(filas, key=lambda f: (f.guia_lucg, f.envio_id))
