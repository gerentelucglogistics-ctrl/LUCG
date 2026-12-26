"""API de la lista «Novedades» de la consola (fase 3.4, R44; D-15; ADR-033 §7).

- `GET /novedades?agotados=&estado=&cuenta_id=&decision=` (`novedades.ver`: superadministrador, coordinador y
  bodega): envíos con novedad con su causa, intentos, ventana, fecha acordada, plazo con su nivel y el
  repartidor del último intento; sin nota, fotos ni punto GPS (T-3.4-41).
- `POST /novedades/decisiones` (`novedades.decidir`: superadministrador y coordinador, `Idempotency-Key`):
  reintentar, autorizar un intento extra con motivo o reprogramar con fecha acordada (D-06, D-08, D-16).
  Bodega ve la lista pero no decide (T-3.4-40); su única decisión es el reintentar automático del retorno.

Sin permiso de router: cada ruta declara el suyo (`test_toda_ruta_declara_permiso`). La cola del repartidor
(ítems NOVEDAD y REPROGRAMADO) va por `/sync/eventos`, no por aquí.
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia
from app.modules.novedades import consulta, decisiones
from app.modules.novedades.esquemas import DecisionNovedadIn, DecisionNovedadOut, EstadoNovedad, NovedadOut

router = APIRouter(prefix="/novedades", tags=["novedades"])

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("novedades.ver")
_puede_decidir = requiere_permiso("novedades.decidir")
LectorDep = Annotated[Principal, Depends(_puede_ver)]
DecisorDep = Annotated[Principal, Depends(_puede_decidir)]


@router.get("", response_model=list[NovedadOut], operation_id="novedades_listar")
def listar(
    p: LectorDep,
    s: SesionDep,
    agotados: bool | None = None,
    estado: EstadoNovedad | None = None,
    cuenta_id: uuid.UUID | None = None,
    decision: Literal["pendiente"] | None = None,
) -> list[NovedadOut]:
    """Envíos con novedad (por bultos); `agotados`, `estado`, `cuenta_id` y `decision` filtran."""
    return consulta.listar_novedades(
        s, p, agotados=agotados, estado=estado, cuenta_id=cuenta_id, decision=decision
    )


@router.post("/decisiones", response_model=DecisionNovedadOut, operation_id="novedades_decidir")
def decidir(
    datos: DecisionNovedadIn, p: DecisorDep, s: SesionDep, clave: ClaveIdempotencia
) -> DecisionNovedadOut:
    """Reintentar, intento extra o reprogramar; reenviar con la misma clave y cuerpo no duplica (regla 4)."""
    return decisiones.decidir(s, p, datos, clave)
