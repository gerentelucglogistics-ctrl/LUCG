"""Entrada y salida de los teléfonos del repartidor (fase 3.2; D-01, D-02, D-05; ADR-030).

El id del teléfono no va en el cuerpo: llega en la cabecera `X-Dispositivo-Id` y la sesión sale del JWT
firmado. Nada de esto lleva IMEI ni datos personales. Los nombres son únicos en el OpenAPI: no reutilizar
nombres de otros módulos.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

MIN_MOTIVO = 10
MAX_MOTIVO = 500

EstadoDispositivo = Literal["ACTIVO", "REVOCADO"]
MotivoRevocacion = Literal["REEMPLAZADO", "COORDINADOR"]
Descriptivo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class DispositivoIn(BaseModel):
    """Lo que el teléfono informa de sí al registrarse (solo para que la consola lo reconozca)."""

    model_config = ConfigDict(extra="forbid")

    modelo: Descriptivo | None = None
    sistema: Descriptivo | None = None
    navegador: Descriptivo | None = None
    instalada: bool
    almacenamiento_persistente: bool | None = None


class DispositivoOut(BaseModel):
    """El teléfono registrado con la sesión actual."""

    id: uuid.UUID
    estado: EstadoDispositivo
    registrado_en: datetime


class AutorizacionEstadoOut(BaseModel):
    """Estado de la autorización del repartidor (D-05): BORRADOR si aún no hay versión publicada."""

    estado: Literal["BORRADOR", "PENDIENTE", "ACEPTADA"]
    texto_codigo: str
    version: str | None


class MiDispositivoOut(BaseModel):
    """Este teléfono con esta sesión: si está registrado, si lo revocaron y por qué, y la autorización.

    `motivo_revocacion` distingue «ingresaste en otro teléfono» (REEMPLAZADO) de «desactivado por el
    coordinador» (COORDINADOR); es null salvo REVOCADO.
    """

    estado: Literal["ACTIVO", "REVOCADO", "NO_REGISTRADO"]
    motivo_revocacion: MotivoRevocacion | None
    autorizacion: AutorizacionEstadoOut


class RevocarTelefonoIn(BaseModel):
    """Motivo obligatorio de la revocación por el coordinador (D-02); va a `app.auditoria`."""

    model_config = ConfigDict(extra="forbid")

    motivo: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=MIN_MOTIVO, max_length=MAX_MOTIVO)
    ]


class TelefonoRevocadoOut(BaseModel):
    """Resultado de la revocación (se guarda en `app.idempotencia`: sin modelo ni datos personales)."""

    id: uuid.UUID
    repartidor_id: uuid.UUID
    estado: EstadoDispositivo
    motivo_revocacion: MotivoRevocacion | None
    revocado_en: datetime | None


class TelefonoRepartidorOut(BaseModel):
    """Teléfono ACTIVO de un repartidor, para la consola."""

    id: uuid.UUID
    repartidor_id: uuid.UUID
    modelo: str | None
    sistema: str | None
    navegador: str | None
    instalada: bool
    almacenamiento_persistente: bool | None
    registrado_en: datetime
    ultima_sincronizacion_en: datetime | None
