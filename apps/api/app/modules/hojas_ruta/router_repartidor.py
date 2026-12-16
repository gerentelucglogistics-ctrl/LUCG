"""API del repartidor sobre su hoja de ruta (fase 3.1, R40, R34; D-01..D-04; ADR-029).

- `GET /hojas-ruta/mia`: la hoja de hoy (Bogotá) del repartidor de la sesión, o `hoja = null`.
- `GET /hojas-ruta/mia/descarga`: la ruta de hoy para trabajar sin señal (fase 3.2, D-07; ADR-030 §5).
  `GET /hojas-ruta/mia` se conserva este ciclo (se retira en 3.5).
- `POST /hojas-ruta/mia/recepciones` (`Idempotency-Key`): lee un bulto y, si está asignado en su hoja, lo
  recibe en la misma llamada (CUSTODIA_REPARTIDOR, D-02).
- `POST /hojas-ruta/mia/transferencias` (`Idempotency-Key`): quien recibe registra la transferencia de un
  bulto que tiene otro repartidor (TRANSFERENCIA, D-03); quien entrega no hace nada.

Todas con `hojas_ruta.mia` (superadministrador y repartidor): coordinador, bodega y usuarios de cuenta → 403.
Y todas con el teléfono activo de la sesión (fase 3.2, D-01, D-02; ADR-030 §1): sin teléfono registrado (o
con la cabecera de otra sesión) → 403 DISPOSITIVO_NO_REGISTRADO; revocado → 403 DISPOSITIVO_REVOCADO. El
permiso se declara antes que el teléfono para que el 403 por permiso llegue primero. Las escrituras guardan el
`dispositivo_id` del teléfono en el evento (T-3.2-31).
Ninguna ruta recibe el id de una hoja: el servidor la resuelve por el usuario de la sesión (T-3.1-44). Lo
que el repartidor no recibe sigue ASIGNADO y no se registra nada (D-04, PR-11). Este router se incluye
**antes** del de hojas (ruta con uuid) para que `mia` no se lea como un uuid.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia
from app.modules.dispositivos.dependencias import TelefonoActivoDep
from app.modules.hojas_ruta import descarga, repartidor
from app.modules.hojas_ruta.esquemas import (
    MiHojaOut,
    RecepcionIn,
    RecepcionOut,
    RutaDescargadaOut,
    TransferenciaIn,
    TransferenciaOut,
)

router = APIRouter(prefix="/hojas-ruta/mia", tags=["hojas_ruta"])

_es_repartidor = requiere_permiso("hojas_ruta.mia")
RepartidorDep = Annotated[Principal, Depends(_es_repartidor)]


@router.get("", response_model=MiHojaOut, operation_id="hojas_mi_hoja")
def mi_hoja(p: RepartidorDep, _telefono: TelefonoActivoDep, s: SesionDep) -> MiHojaOut:
    """Mi hoja de hoy con los bultos por recibir y recibidos, sin datos del destinatario."""
    return repartidor.mi_hoja(s, p)


@router.get("/descarga", response_model=RutaDescargadaOut, operation_id="hojas_mi_ruta_descarga")
def mi_ruta_descarga(p: RepartidorDep, _telefono: TelefonoActivoDep, s: SesionDep) -> RutaDescargadaOut:
    """Ruta de hoy para trabajar sin señal: datos mínimos del destinatario, versión y mapa de lecturas (D-06,
    D-07, D-12, ADR-030 §5). Solo con teléfono activo."""
    return descarga.instantanea(s, p)


@router.post("/recepciones", response_model=RecepcionOut, operation_id="hojas_recibir")
def recibir(
    datos: RecepcionIn,
    p: RepartidorDep,
    telefono: TelefonoActivoDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> RecepcionOut:
    """Lee un bulto: si está asignado en mi hoja, queda recibido (EN_PODER_REPARTIDOR) en esta llamada."""
    return repartidor.recibir(s, p, datos, clave, dispositivo_id=telefono.dispositivo_id)


@router.post("/transferencias", response_model=TransferenciaOut, operation_id="hojas_transferir")
def transferir(
    datos: TransferenciaIn,
    p: RepartidorDep,
    telefono: TelefonoActivoDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> TransferenciaOut:
    """Recibo un bulto que tiene otro repartidor: queda en mi poder y en mi hoja de hoy."""
    return repartidor.transferir(s, p, datos, clave, dispositivo_id=telefono.dispositivo_id)
