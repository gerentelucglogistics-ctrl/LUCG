"""API de la lista «Novedades» de la consola (fase 3.4, R44; D-15; ADR-033 §7).

- `GET /novedades?agotados=&estado=` (`novedades.ver`: superadministrador, coordinador y bodega): envíos con
  novedad con su causa, intentos, ventana, fecha acordada y el repartidor del último intento; sin nota, fotos
  ni punto GPS (T-3.4-41).

Sin permiso de router: cada ruta declara el suyo (`test_toda_ruta_declara_permiso`). La cola del repartidor
(ítems NOVEDAD y REPROGRAMADO) va por `/sync/eventos`, no por aquí.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.modules.novedades import consulta
from app.modules.novedades.esquemas import EstadoNovedad, NovedadOut

router = APIRouter(prefix="/novedades", tags=["novedades"])

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("novedades.ver")
LectorDep = Annotated[Principal, Depends(_puede_ver)]


@router.get("", response_model=list[NovedadOut], operation_id="novedades_listar")
def listar(
    p: LectorDep, s: SesionDep, agotados: bool | None = None, estado: EstadoNovedad | None = None
) -> list[NovedadOut]:
    """Envíos con novedad (por bultos); `agotados` y `estado` filtran."""
    return consulta.listar_novedades(s, p, agotados=agotados, estado=estado)
