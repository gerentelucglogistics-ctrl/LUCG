"""API de cuentas y contratos para la consola (D-01 de 1.5; fase 2.1, D-05, D-07, D-08, D-10, D-21).

`GET /cuentas?conector=IMILE` se conserva (el selector de la consola). Los contratos se listan con
`cuentas.ver` y se crean o editan con `contratos.editar` (superadministrador y coordinador); las escrituras
llevan `Idempotency-Key` con ámbito de la organización. No hay ruta DELETE: los contratos no se borran. El
reloj se toma en un único punto (`hora_actual`; las pruebas lo fijan) y «hoy» es la fecha de Bogotá.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia, ejecutar_idempotente
from app.modules.cuentas import contratos
from app.modules.cuentas.esquemas import (
    ContratoCambiosIn,
    ContratoIn,
    ContratoOut,
    CuentaOut,
    OpcionesContratoOut,
)
from app.modules.cuentas.servicio import cuentas_con_conector
from app.modules.envios.plazos import BOGOTA

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("cuentas.ver")
_puede_editar_contratos = requiere_permiso("contratos.editar")
PrincipalContratosDep = Annotated[Principal, Depends(_puede_editar_contratos)]

router = APIRouter(prefix="/cuentas", tags=["cuentas"], dependencies=[Depends(_puede_ver)])


def hora_actual() -> datetime:
    """Único punto que lee el reloj; los servicios reciben la fecha inyectada (las pruebas la fijan)."""
    return datetime.now(UTC)


def _hoy() -> date:
    return hora_actual().astimezone(BOGOTA).date()


def _ambito(p: Principal) -> str:
    return f"contratos:{p.org_id or 'lucg'}"


@router.get("", response_model=list[CuentaOut])
def listar(conector: Literal["IMILE"], s: SesionDep) -> list[CuentaOut]:
    """Cuentas que usan el conector, con contrato vigente primero."""
    return cuentas_con_conector(s, conector)


# Declarada antes de cualquier ruta con `{cuenta_id}`.
@router.get("/contratos/opciones", response_model=OpcionesContratoOut)
def opciones(s: SesionDep) -> OpcionesContratoOut:
    """Defecto, esquema y catálogos del formulario de contrato: la consola no lleva reglas propias."""
    return contratos.opciones_contrato(s)


@router.get("/{cuenta_id}/contratos", response_model=list[ContratoOut])
def listar_contratos(cuenta_id: uuid.UUID, s: SesionDep) -> list[ContratoOut]:
    """Contratos de la cuenta con su estado (VIGENTE, PROGRAMADO o CERRADO), el más reciente primero."""
    return contratos.listar_contratos(s, cuenta_id, hoy=_hoy())


@router.post("/{cuenta_id}/contratos", response_model=ContratoOut, status_code=201)
def crear_contrato(
    cuenta_id: uuid.UUID, datos: ContratoIn, p: PrincipalContratosDep, s: SesionDep, clave: ClaveIdempotencia
) -> ContratoOut:
    """Crea el contrato y cierra el abierto el día antes."""
    respuesta = ejecutar_idempotente(
        s,
        ambito=_ambito(p),
        clave=clave,
        cuerpo={"cuenta_id": str(cuenta_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: contratos.crear_contrato(
            s, cuenta_id, datos, hoy=_hoy(), actor_id=uuid.UUID(p.user_id)
        ).model_dump(mode="json"),
    )
    return ContratoOut.model_validate(respuesta)


@router.patch("/{cuenta_id}/contratos/{contrato_id}", response_model=ContratoOut)
def editar_contrato(
    cuenta_id: uuid.UUID,
    contrato_id: uuid.UUID,
    cambios: ContratoCambiosIn,
    p: PrincipalContratosDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> ContratoOut:
    """Edita un contrato futuro; uno vigente o cerrado es 409."""
    respuesta = ejecutar_idempotente(
        s,
        ambito=_ambito(p),
        clave=clave,
        cuerpo={
            "cuenta_id": str(cuenta_id),
            "contrato_id": str(contrato_id),
            **cambios.model_dump(mode="json", exclude_unset=True),
        },
        ejecutar=lambda: contratos.editar_contrato_futuro(
            s, cuenta_id, contrato_id, cambios, hoy=_hoy(), actor_id=uuid.UUID(p.user_id)
        ).model_dump(mode="json"),
    )
    return ContratoOut.model_validate(respuesta)
