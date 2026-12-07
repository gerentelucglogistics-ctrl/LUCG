"""API del cierre de mes IMILE (fase 1.5; D-06..D-10, ADR-018).

Un solo rol (D-10): coordinador o superadministrador interno; usuarios de cuenta y repartidores reciben 403.
Ninguna regla aquí: `cierre_mes` verifica, calcula, congela y audita. El router fija el actor
(`principal.user_id`, R14; `cerrar_mes` lo valida contra `app.usuarios`) y toma el reloj en un único punto
(`_ahora`). Los bloqueos de D-09 los decide la API bajo el candado del cierre, nunca la pantalla (P-01.5-07).
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from app.core.db import SesionDep
from app.modules.conectores.imile import cierre_mes
from app.modules.conectores.imile.esquemas_cierre import CierreMesOut
from app.modules.liquidacion.router import Periodo, PrincipalDep, _coordinador

router = APIRouter(prefix="/cierres/imile", tags=["cierres"], dependencies=[Depends(_coordinador)])


def _ahora() -> datetime:
    """Único punto que lee el reloj; los servicios reciben la hora inyectada (las pruebas la fijan)."""
    return datetime.now(UTC)


@router.post("/{periodo}/cerrar", response_model=CierreMesOut)
def cerrar(periodo: Periodo, p: PrincipalDep, s: SesionDep) -> CierreMesOut:
    """Cierra el mes para todas las cuentas: congela la liquidación y el reporte IMILE de cada cuenta.

    409 CIERRE_BLOQUEADO (con `extra.bloqueos`) si la verificación previa tiene un bloqueo; cerrar de nuevo
    devuelve lo congelado.
    """
    return cierre_mes.cerrar_mes(s, periodo, actor_id=uuid.UUID(p.user_id), ahora=_ahora())
