"""API del cruce diario (fase 4.4, ADR-038). Todo el router exige `cruce.ver` (superadministrador y
coordinador).

- `GET /cruce/avance`: los diez días seguidos de una cuenta con conector IMILE.
- `GET /cruce/dias`: cada día medido, con su resultado vigente y lo que hace con los días seguidos.
- `GET /cruce/dias/{dia}`: el detalle de un día, con su historial.
- `GET /cruce/dias/{dia}/diferencias`: las de su medición vigente, sin causa primero.
- `GET /cruce/causas`: el catálogo de causas activas.

Las escrituras llevan `Idempotency-Key` y exigen además `cruce.anotar`, salvo marcar un error corregido, que
exige `cruce.corregir_error` (solo superadministrador):
- `POST /cruce/dias/{dia}/causas`: la causa de una diferencia o de todas las sin causa de un filtro.
- `POST /cruce/causas/{causa_id}/correccion`: otra causa, con motivo.
- `POST /cruce/dias/{dia}/error-corregido`.
- `POST /cruce/inicio`: registra o cambia el primer día de los diez y vuelve a medir los días pendientes.
"""

import uuid
from datetime import date
from typing import Annotated, Any

import sentry_sdk
from fastapi import APIRouter, BackgroundTasks, Depends
from procrastinate.exceptions import AlreadyEnqueued

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia
from app.core.paginacion import Limite, Posicion
from app.core.permisos import permisos_de
from app.jobs import worker
from app.modules.cruce import consulta, servicio
from app.modules.cruce.esquemas import (
    AvanceOut,
    CausaCorregidaOut,
    CausaCruceOut,
    CausasAnotadasOut,
    CausasIn,
    CorreccionCausaIn,
    DetalleDiaOut,
    ErrorCorregidoIn,
    ErrorCorregidoOut,
    FiltroCausa,
    InicioIn,
    InicioOut,
    PaginaDiasCruce,
    PaginaDiferencias,
)
from app.modules.cruce.tipos import Resultado, SituacionCruce
from app.modules.cuentas.dependencias import CuentaImileDep

# Una sola instancia: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("cruce.ver")
LectorDep = Annotated[Principal, Depends(_puede_ver)]
AnotadorDep = Annotated[Principal, Depends(requiere_permiso("cruce.anotar"))]
CorrectorDep = Annotated[Principal, Depends(requiere_permiso("cruce.corregir_error"))]

# El permiso va en el router: el 403 llega antes que el 409 de la cuenta.
router = APIRouter(prefix="/cruce", tags=["cruce"], dependencies=[Depends(_puede_ver)])

_SIN_CONECTOR: dict[int | str, dict[str, Any]] = {409: {"description": "CUENTA_SIN_CONECTOR"}}
_SIN_DIA: dict[int | str, dict[str, Any]] = {
    **_SIN_CONECTOR,
    404: {"description": "CRUCE_DIA_NO_ENCONTRADO"},
}


@router.get("/avance", response_model=AvanceOut, operation_id="cruce_avance", responses=_SIN_CONECTOR)
def avance(cuenta_id: CuentaImileDep, p: LectorDep, s: SesionDep) -> AvanceOut:
    return consulta.leer_avance(s, cuenta_id, permisos=permisos_de(p.roles))


@router.get("/dias", response_model=PaginaDiasCruce, operation_id="cruce_dias", responses=_SIN_CONECTOR)
def dias(
    cuenta_id: CuentaImileDep,
    s: SesionDep,
    resultado: Resultado | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaDiasCruce:
    """El día más reciente primero. El filtro no cambia el número de ningún día."""
    return consulta.listar_dias(s, cuenta_id, resultado=resultado, posicion=posicion, limite=limite)


@router.get("/dias/{dia}", response_model=DetalleDiaOut, operation_id="cruce_dia", responses=_SIN_DIA)
def detalle(dia: date, cuenta_id: CuentaImileDep, p: LectorDep, s: SesionDep) -> DetalleDiaOut:
    return consulta.leer_dia(s, cuenta_id, dia, permisos=permisos_de(p.roles))


@router.get(
    "/dias/{dia}/diferencias",
    response_model=PaginaDiferencias,
    operation_id="cruce_diferencias",
    responses=_SIN_DIA,
)
def diferencias(
    dia: date,
    cuenta_id: CuentaImileDep,
    p: LectorDep,
    s: SesionDep,
    situacion: SituacionCruce | None = None,
    causa: FiltroCausa | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaDiferencias:
    return consulta.listar_diferencias(
        s,
        cuenta_id,
        dia,
        situacion=situacion,
        causa=causa,
        posicion=posicion,
        limite=limite,
        permisos=permisos_de(p.roles),
    )


@router.get("/causas", response_model=list[CausaCruceOut], operation_id="cruce_causas")
def causas(s: SesionDep) -> list[CausaCruceOut]:
    return consulta.listar_causas(s)


def _errores(**por_status: str) -> dict[int | str, dict[str, Any]]:
    """Los errores de una escritura, para el OpenAPI (schemathesis)."""
    comunes = {400: "IDEMPOTENCY_KEY_REQUERIDA", 422: "Entrada inválida o Idempotency-Key reutilizada"}
    propios = {int(k.removeprefix("e")): v for k, v in por_status.items()}
    return {status: {"description": d} for status, d in {**comunes, **propios}.items()}


@router.post(
    "/dias/{dia}/causas",
    response_model=CausasAnotadasOut,
    operation_id="cruce_anotar_causas",
    responses=_errores(
        e404="CRUCE_DIA_NO_ENCONTRADO o DIFERENCIA_NO_ENCONTRADA",
        e409="DIA_MEDIDO_DE_NUEVO, CAUSA_YA_ANOTADA o CUENTA_SIN_CONECTOR",
    ),
)
def anotar_causas(
    dia: date,
    datos: CausasIn,
    p: AnotadorDep,
    cuenta_id: CuentaImileDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> CausasAnotadasOut:
    """Con filtro anota todas las que sigan sin causa, también las de otras páginas; nunca cambia una."""
    return servicio.anotar_causas(s, p, cuenta_id, dia, datos, clave)


@router.post(
    "/causas/{causa_id}/correccion",
    response_model=CausaCorregidaOut,
    operation_id="cruce_corregir_causa",
    responses=_errores(
        e403="SIN_PERMISO_CORREGIR_ERROR",
        e404="CAUSA_NO_ENCONTRADA",
        e409="CAUSA_YA_CORREGIDA o CUENTA_SIN_CONECTOR",
    ),
)
def corregir_causa(
    causa_id: uuid.UUID,
    datos: CorreccionCausaIn,
    p: AnotadorDep,
    cuenta_id: CuentaImileDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> CausaCorregidaOut:
    """La causa anterior queda en el historial."""
    return servicio.corregir_causa(s, p, cuenta_id, causa_id, datos, clave, permisos=permisos_de(p.roles))


@router.post(
    "/dias/{dia}/error-corregido",
    response_model=ErrorCorregidoOut,
    operation_id="cruce_marcar_error_corregido",
    responses=_errores(e404="CRUCE_DIA_NO_ENCONTRADO", e409="SIN_ERROR_POR_CORREGIR o CUENTA_SIN_CONECTOR"),
)
def marcar_error_corregido(
    dia: date,
    datos: ErrorCorregidoIn,
    p: CorrectorDep,
    cuenta_id: CuentaImileDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> ErrorCorregidoOut:
    """Los días seguidos vuelven a empezar el día siguiente a la corrección."""
    return servicio.marcar_error_corregido(s, p, cuenta_id, dia, datos, clave)


@router.post(
    "/inicio",
    response_model=InicioOut,
    operation_id="cruce_registrar_inicio",
    responses=_errores(e404="CUENTA_NO_ENCONTRADA", e409="CUENTA_SIN_CONECTOR"),
)
def registrar_inicio(
    datos: InicioIn,
    p: AnotadorDep,
    cuenta_id: CuentaImileDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
    despues: BackgroundTasks,
) -> InicioOut:
    """Registra o cambia (con motivo) el primer día de los diez."""
    salida, por_medir = servicio.registrar_inicio(s, p, cuenta_id, datos, clave)
    # Corre tras la respuesta, con la transacción ya confirmada: el worker ve el inicio.
    despues.add_task(_volver_a_medir, cuenta_id, por_medir)
    return salida


async def _volver_a_medir(cuenta_id: uuid.UUID, dias: list[date]) -> None:
    """Encola `medir_cruce` con los candados de `worker.encolar_medicion`, del día más antiguo al más nuevo.

    Nunca falla (Pitfall 6): reenviar la misma `Idempotency-Key` vuelve a encolar.
    """
    cuenta = f"cruce:{cuenta_id}"
    for dia in dias:
        try:
            await worker.medir_cruce.configure(
                lock=cuenta, queueing_lock=f"{cuenta}:{dia.isoformat()}"
            ).defer_async(cuenta_id=str(cuenta_id), dia=dia.isoformat(), motivo="MANUAL")
        except AlreadyEnqueued:
            continue
        except Exception as e:
            sentry_sdk.capture_message(
                f"cruce: no se pudo encolar la medición ({type(e).__name__})", level="warning"
            )
