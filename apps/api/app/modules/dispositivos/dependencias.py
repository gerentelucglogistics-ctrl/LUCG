"""Dependencias de teléfono activo (fase 3.2, D-01, D-02; ADR-030 §1).

El teléfono se reconoce por (usuario de la sesión, `session_id` firmado del JWT, cabecera `X-Dispositivo-Id`):
una cabecera falsificada con otra sesión no encuentra fila (T-3.2-22).

- `telefono_activo` (`TelefonoActivoDep`): para `/hojas-ruta/mia*` (plan 07). Sin fila → 403
  DISPOSITIVO_NO_REGISTRADO; REVOCADO → 403 DISPOSITIVO_REVOCADO.
- `telefono_para_sync` (`TelefonoParaSyncDep`): para `/sync/eventos` (plan 08). Deja pasar al REVOCADO e
  informa `revocado_en`: la cola previa a la revocación se acepta anotada (D-02).

Toman el principal de `principal_actual`, que FastAPI resuelve una sola vez por petición: es la misma
instancia que devuelve el `requiere_permiso` de la ruta. Estas dependencias no autorizan: cada ruta declara su
permiso (y conviene declararlo antes, para que el 403 por permiso llegue primero). `SesionDep` ya fijó el
contexto.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy import text

from app.core.auth import Principal, principal_actual
from app.core.db import SesionDep
from app.modules.dispositivos.errores import DispositivoNoRegistrado, DispositivoRevocado
from app.modules.dispositivos.servicio import REVOCADO, sesion_de

_BUSCAR = text(
    "select id, usuario_id, dispositivo_id, estado, revocado_en from app.dispositivos_repartidor"
    " where usuario_id = :u and sesion_id = :s and dispositivo_id = :d"
)


@dataclass(frozen=True)
class Telefono:
    """El teléfono registrado de esta petición."""

    id: uuid.UUID
    usuario_id: uuid.UUID
    dispositivo_id: str
    estado: str
    revocado_en: datetime | None


def telefono_para_sync(
    p: Annotated[Principal, Depends(principal_actual)],
    s: SesionDep,
    x_dispositivo_id: Annotated[str | None, Header(alias="X-Dispositivo-Id")] = None,
) -> Telefono:
    """El teléfono de esta sesión, ACTIVO o REVOCADO; sin fila → 403 DISPOSITIVO_NO_REGISTRADO."""
    sesion = sesion_de(p)
    if sesion is None or not x_dispositivo_id:
        raise DispositivoNoRegistrado()
    fila = (
        s.execute(_BUSCAR, {"u": uuid.UUID(p.user_id), "s": sesion, "d": x_dispositivo_id}).mappings().first()
    )
    if fila is None:
        raise DispositivoNoRegistrado()
    return Telefono(**fila)


def telefono_activo(t: Annotated[Telefono, Depends(telefono_para_sync)]) -> Telefono:
    """El teléfono de esta sesión, solo si está ACTIVO; REVOCADO → 403 DISPOSITIVO_REVOCADO."""
    if t.estado == REVOCADO:
        raise DispositivoRevocado()
    return t


TelefonoActivoDep = Annotated[Telefono, Depends(telefono_activo)]
TelefonoParaSyncDep = Annotated[Telefono, Depends(telefono_para_sync)]
