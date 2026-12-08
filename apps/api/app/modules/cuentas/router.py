"""API de cuentas y contratos para la consola (D-01 de 1.5; fase 2.1, D-05, D-07, D-08, D-10, D-11, D-21).

`GET /cuentas?conector=IMILE` se conserva (el selector de la consola) y admite filtros `tipo` y `estado`.
Las cuentas y sus contratos se leen con `cuentas.ver`; las cuentas se crean, editan, desactivan y reactivan
con `cuentas.editar` y los contratos con `contratos.editar` (superadministrador y coordinador); las
escrituras llevan `Idempotency-Key` con ámbito de la organización; `app.idempotencia` guarda solo el id
del recurso (ni NIT, ni contacto, ni operador responsable, igual que la auditoría) y el reenvío lo vuelve a
leer. No hay ruta DELETE: ni cuentas ni contratos se borran (una cuenta se desactiva con motivo; lo que ya
está en bodega o en ruta sigue, D-11).
El reloj se toma en un único punto (`hora_actual`; las pruebas lo fijan) y «hoy» es la fecha de Bogotá.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia, ejecutar_idempotente
from app.modules.cuentas import contratos, servicio
from app.modules.cuentas.esquemas import (
    ClausulaTransmisionIn,
    ContratoCambiosIn,
    ContratoIn,
    ContratoOut,
    CuentaCambiosIn,
    CuentaFichaOut,
    CuentaIn,
    CuentaOut,
    EstadoCuenta,
    MotivoCuentaIn,
    OpcionesContratoOut,
    TipoCuenta,
)
from app.modules.envios.plazos import BOGOTA

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("cuentas.ver")
_puede_editar_contratos = requiere_permiso("contratos.editar")
PrincipalContratosDep = Annotated[Principal, Depends(_puede_editar_contratos)]
PrincipalCuentasDep = Annotated[Principal, Depends(requiere_permiso("cuentas.editar"))]

router = APIRouter(prefix="/cuentas", tags=["cuentas"], dependencies=[Depends(_puede_ver)])


def hora_actual() -> datetime:
    """Único punto que lee el reloj; los servicios reciben la fecha inyectada (las pruebas la fijan)."""
    return datetime.now(UTC)


def _hoy() -> date:
    return hora_actual().astimezone(BOGOTA).date()


def _ambito(p: Principal) -> str:
    return f"contratos:{p.org_id or 'lucg'}"


def _ambito_cuentas(p: Principal) -> str:
    return f"cuentas:{p.org_id or 'lucg'}"


def _idempotente_sin_datos[Recurso: (CuentaFichaOut, ContratoOut)](
    s: Session,
    *,
    ambito: str,
    clave: str,
    cuerpo: dict[str, Any],
    ejecutar: Callable[[], Recurso],
    releer: Callable[[uuid.UUID], Recurso],
) -> Recurso:
    """`ejecutar_idempotente` que guarda solo `{"id"}` (WR-05: sin datos personales en `app.idempotencia`).

    La primera vez devuelve lo que se acaba de escribir; un reenvío (o la carrera que guardó primero) relee el
    recurso por su id: nunca se repite la escritura (regla 4).
    """
    hecho: list[Recurso] = []

    def _ejecutar() -> dict[str, Any]:
        hecho.append(ejecutar())
        return {"id": str(hecho[0].id)}

    guardada = ejecutar_idempotente(s, ambito=ambito, clave=clave, cuerpo=cuerpo, ejecutar=_ejecutar)
    if hecho and str(hecho[0].id) == guardada["id"]:
        return hecho[0]
    return releer(uuid.UUID(guardada["id"]))


def _releer_cuenta(s: Session) -> Callable[[uuid.UUID], CuentaFichaOut]:
    return lambda cuenta_id: servicio.obtener_cuenta(s, cuenta_id, hoy=_hoy())


def _releer_contrato(s: Session, cuenta_id: uuid.UUID) -> Callable[[uuid.UUID], ContratoOut]:
    return lambda contrato_id: contratos.obtener_contrato(s, cuenta_id, contrato_id, hoy=_hoy())


@router.get("", response_model=list[CuentaOut])
def listar(
    s: SesionDep,
    conector: Literal["IMILE"] | None = None,
    tipo: TipoCuenta | None = None,
    estado: EstadoCuenta | None = None,
) -> list[CuentaOut]:
    """Cuentas (con filtros opcionales), con contrato vigente primero; `conector` deja las que lo usan."""
    return servicio.listar_cuentas(s, tipo=tipo, estado=estado, conector=conector)


@router.post("", response_model=CuentaFichaOut, status_code=201)
def crear_cuenta(
    datos: CuentaIn, p: PrincipalCuentasDep, s: SesionDep, clave: ClaveIdempotencia
) -> CuentaFichaOut:
    """Alta de cuenta de cualquiera de los cuatro tipos, con contrato inicial en la misma transacción."""
    return _idempotente_sin_datos(
        s,
        ambito=_ambito_cuentas(p),
        clave=clave,
        cuerpo=datos.model_dump(mode="json"),
        ejecutar=lambda: servicio.crear_cuenta(s, datos, actor_id=uuid.UUID(p.user_id), hoy=_hoy()),
        releer=_releer_cuenta(s),
    )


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
    return _idempotente_sin_datos(
        s,
        ambito=_ambito(p),
        clave=clave,
        cuerpo={"cuenta_id": str(cuenta_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: contratos.crear_contrato(
            s, cuenta_id, datos, hoy=_hoy(), actor_id=uuid.UUID(p.user_id)
        ),
        releer=_releer_contrato(s, cuenta_id),
    )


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
    return _idempotente_sin_datos(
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
        ),
        releer=_releer_contrato(s, cuenta_id),
    )


@router.get("/{cuenta_id}", response_model=CuentaFichaOut)
def obtener_cuenta(cuenta_id: uuid.UUID, s: SesionDep) -> CuentaFichaOut:
    """Ficha de la cuenta con su contrato vigente."""
    return servicio.obtener_cuenta(s, cuenta_id, hoy=_hoy())


@router.patch("/{cuenta_id}", response_model=CuentaFichaOut)
def actualizar_cuenta(
    cuenta_id: uuid.UUID,
    cambios: CuentaCambiosIn,
    p: PrincipalCuentasDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> CuentaFichaOut:
    """Edita nombre, NIT y contacto; el tipo no se edita."""
    return _idempotente_sin_datos(
        s,
        ambito=_ambito_cuentas(p),
        clave=clave,
        cuerpo={"cuenta_id": str(cuenta_id), **cambios.model_dump(mode="json", exclude_unset=True)},
        ejecutar=lambda: servicio.actualizar_cuenta(
            s, cuenta_id, cambios, actor_id=uuid.UUID(p.user_id), hoy=_hoy()
        ),
        releer=_releer_cuenta(s),
    )


def _cambiar_estado(
    cuenta_id: uuid.UUID, datos: MotivoCuentaIn, nuevo: EstadoCuenta, p: Principal, s: Session, clave: str
) -> CuentaFichaOut:
    return _idempotente_sin_datos(
        s,
        ambito=_ambito_cuentas(p),
        clave=clave,
        cuerpo={"cuenta_id": str(cuenta_id), "estado": nuevo, **datos.model_dump(mode="json")},
        ejecutar=lambda: servicio.cambiar_estado_cuenta(
            s, cuenta_id, nuevo, datos.motivo, actor_id=uuid.UUID(p.user_id), hoy=_hoy()
        ),
        releer=_releer_cuenta(s),
    )


@router.post("/{cuenta_id}/desactivar", response_model=CuentaFichaOut)
def desactivar_cuenta(
    cuenta_id: uuid.UUID,
    datos: MotivoCuentaIn,
    p: PrincipalCuentasDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> CuentaFichaOut:
    """Desactiva la cuenta con motivo (nunca se borra).

    Lo que ya está en bodega o en ruta sigue (D-11); sus usuarios externos pierden el acceso en la petición
    siguiente (D-01) y no se importa ni se crean envíos (plan 08).
    """
    return _cambiar_estado(cuenta_id, datos, "INACTIVA", p, s, clave)


@router.post("/{cuenta_id}/reactivar", response_model=CuentaFichaOut)
def reactivar_cuenta(
    cuenta_id: uuid.UUID,
    datos: MotivoCuentaIn,
    p: PrincipalCuentasDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> CuentaFichaOut:
    """Reactiva la cuenta con motivo."""
    return _cambiar_estado(cuenta_id, datos, "ACTIVA", p, s, clave)


@router.put("/{cuenta_id}/clausula-transmision", response_model=CuentaFichaOut)
def fijar_clausula_transmision(
    cuenta_id: uuid.UUID,
    datos: ClausulaTransmisionIn,
    p: PrincipalCuentasDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> CuentaFichaOut:
    """Registra la cláusula de transmisión internacional del aliado (D-21, DP-09); otra cuenta es 422."""
    return _idempotente_sin_datos(
        s,
        ambito=_ambito_cuentas(p),
        clave=clave,
        cuerpo={"cuenta_id": str(cuenta_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: servicio.fijar_clausula_transmision(
            s, cuenta_id, datos, actor_id=uuid.UUID(p.user_id), hoy=_hoy()
        ),
        releer=_releer_cuenta(s),
    )
