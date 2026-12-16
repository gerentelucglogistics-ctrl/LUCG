"""Rutas de los teléfonos del repartidor (fase 3.2, R43; D-01, D-02, D-05; ADR-030).

- `POST /dispositivos` (`Idempotency-Key`, `X-Dispositivo-Id`; `dispositivos.registrar`): registra este
  teléfono para la sesión actual; reemplaza al anterior.
- `GET /dispositivos/mio` (`X-Dispositivo-Id`; `dispositivos.registrar`): estado de este teléfono y de la
  autorización.
- `GET /dispositivos/telefonos` (`repartidores.telefono_ver`): teléfono activo de cada repartidor (consola).
- `POST /repartidores/{repartidor_id}/telefono/revocar` (`Idempotency-Key`; `repartidores.telefono_revocar`).

Sin permiso de router: el prefijo `/repartidores` también lo usa liquidación (con su propia dependencia de
router, que estas rutas no heredan); cada ruta declara el suyo. `operation_id` explícito: lo usa el cliente
generado.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, status

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia
from app.modules.dispositivos import servicio
from app.modules.dispositivos.esquemas import (
    DispositivoIn,
    DispositivoOut,
    MiDispositivoOut,
    RevocarTelefonoIn,
    TelefonoRepartidorOut,
    TelefonoRevocadoOut,
)

router = APIRouter(prefix="/dispositivos", tags=["dispositivos"])
router_repartidores = APIRouter(prefix="/repartidores", tags=["repartidores"])

RepartidorDep = Annotated[Principal, Depends(requiere_permiso("dispositivos.registrar"))]
VerTelefonosDep = Annotated[Principal, Depends(requiere_permiso("repartidores.telefono_ver"))]
RevocarTelefonoDep = Annotated[Principal, Depends(requiere_permiso("repartidores.telefono_revocar"))]
DispositivoCabecera = Annotated[str | None, Header(alias="X-Dispositivo-Id")]


@router.post(
    "",
    response_model=DispositivoOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="dispositivos_registrar",
)
def registrar(
    datos: DispositivoIn,
    p: RepartidorDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
    x_dispositivo_id: DispositivoCabecera = None,
) -> DispositivoOut:
    """Registra este teléfono para mi sesión; si tenía otro activo, queda revocado (REEMPLAZADO)."""
    return servicio.registrar(s, p, x_dispositivo_id, datos, clave)


@router.get("/mio", response_model=MiDispositivoOut, operation_id="dispositivos_mio")
def mio(p: RepartidorDep, s: SesionDep, x_dispositivo_id: DispositivoCabecera = None) -> MiDispositivoOut:
    """¿Este teléfono está activo con mi sesión? Y el estado de mi autorización."""
    return servicio.mio(s, p, x_dispositivo_id)


@router.get("/telefonos", response_model=list[TelefonoRepartidorOut], operation_id="dispositivos_telefonos")
def telefonos(p: VerTelefonosDep, s: SesionDep) -> list[TelefonoRepartidorOut]:
    """El teléfono activo de cada repartidor."""
    return servicio.telefonos(s, p)


@router_repartidores.post(
    "/{repartidor_id}/telefono/revocar",
    response_model=TelefonoRevocadoOut,
    operation_id="repartidores_telefono_revocar",
)
def revocar(
    repartidor_id: uuid.UUID,
    datos: RevocarTelefonoIn,
    p: RevocarTelefonoDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> TelefonoRevocadoOut:
    """Revoca el teléfono activo del repartidor con un motivo (queda en la auditoría)."""
    return servicio.revocar(s, p, repartidor_id, datos, clave)
