"""Rutas de las tarifas de cuenta (fase 5.1, D-16): `tarifas.ver` para leer y `tarifas.editar` para
escribir."""

import uuid
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia, idempotente_sin_datos
from app.modules.envios.plazos import BOGOTA
from app.modules.tarifas import consulta, precios, vigencia
from app.modules.tarifas.esquemas import TarifaCuentaIn, TarifaCuentaOut

PrincipalEditaDep = Annotated[Principal, Depends(requiere_permiso("tarifas.editar"))]

router = APIRouter(tags=["tarifas"], dependencies=[Depends(requiere_permiso("tarifas.ver"))])


def hora_actual() -> datetime:
    """Único punto que lee el reloj; los servicios reciben la fecha inyectada (las pruebas la fijan)."""
    return datetime.now(UTC)


def _hoy() -> date:
    return hora_actual().astimezone(BOGOTA).date()


@router.get("/cuentas/{cuenta_id}/tarifas", response_model=list[TarifaCuentaOut])
def listar_tarifas(cuenta_id: uuid.UUID, s: SesionDep) -> list[TarifaCuentaOut]:
    """Tarifas de la cuenta con su estado (VIGENTE, PROGRAMADA o CERRADA), la más reciente primero."""
    return consulta.listar(s, cuenta_id, hoy=_hoy())


@router.post("/cuentas/{cuenta_id}/tarifas", response_model=TarifaCuentaOut, status_code=201)
def crear_tarifa_cuenta(
    cuenta_id: uuid.UUID, datos: TarifaCuentaIn, p: PrincipalEditaDep, s: SesionDep, clave: ClaveIdempotencia
) -> TarifaCuentaOut:
    """Tarifa nueva de la cuenta: la primera desde hoy y las siguientes desde mañana (D-08)."""
    # Antes de buscar la clave: un reenvío simultáneo espera aquí y ya encuentra la tarifa del primero.
    precios.excluir(s, cuenta_id)
    tarifa, _ = idempotente_sin_datos(
        s,
        ambito=f"tarifas:{p.org_id or 'lucg'}",
        clave=clave,
        cuerpo={"cuenta_id": str(cuenta_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: consulta.obtener(
            s,
            vigencia.crear(s, cuenta_id, datos, hoy=_hoy(), actor_id=uuid.UUID(p.user_id)),
            hoy=_hoy(),
        ),
        releer=lambda tarifa_id: consulta.obtener(s, tarifa_id, hoy=_hoy()),
    )
    return tarifa


@router.get("/tarifas/{tarifa_id}", response_model=TarifaCuentaOut)
def obtener_tarifa(tarifa_id: uuid.UUID, s: SesionDep) -> TarifaCuentaOut:
    return consulta.obtener(s, tarifa_id, hoy=_hoy())
