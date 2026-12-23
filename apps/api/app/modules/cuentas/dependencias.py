"""Dependencia de la cuenta que usa el conector IMILE (fase 3.5.1; D-05, D-14).

`cuenta_con_conector_imile` (`CuentaImileDep`) toma el `cuenta_id` de la petición y responde 409
CUENTA_SIN_CONECTOR si la cuenta existe, es visible y no usa el conector. Una cuenta inexistente o fuera del
ámbito pasa y la ruta responde como siempre.

No autoriza: cada router declara su permiso (y conviene declararlo antes, para que el 403 llegue primero). La
lectura usa la sesión de la petición, con el contexto RLS que `SesionDep` ya fijó.
"""

import uuid
from typing import Annotated

from fastapi import Depends

from app.core.db import SesionDep
from app.modules.cuentas.servicio import exigir_conector


def cuenta_con_conector_imile(cuenta_id: uuid.UUID, s: SesionDep) -> uuid.UUID:
    """El `cuenta_id` de la petición, ya comprobado contra el conector IMILE."""
    exigir_conector(s, cuenta_id, "IMILE")
    return cuenta_id


CuentaImileDep = Annotated[uuid.UUID, Depends(cuenta_con_conector_imile)]
