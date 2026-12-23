"""API de equivalencias, repartidores/tarifas y liquidación por periodo (fase 1.4; D-13, D-15, D-16, D-18).

Un solo rol (D-15): coordinador o superadministrador interno; usuarios de cuenta reciben 403. Ninguna regla
de negocio aquí: los servicios de `liquidacion` calculan y auditan; el router valida parámetros, fija el actor
(`principal.user_id`, R14) y toma el reloj en un único punto (`hora_actual`, también del router de cierres).

Los POST que cambian lo que se liquida encolan `generar_cargos` DESPUÉS del commit (Pitfall 5 de 1.2); por eso
usan una sesión sin transacción. Esas rutas son asíncronas como `importar_imile`: el trabajo con la base va al
hilo de trabajo (`run_in_threadpool`) y el encolado, en el bucle donde el lifespan abrió el pool de
procrastinate. Un fallo al encolar no vuelve 500 lo ya guardado: va a Sentry solo con su tipo y el periódico
`reconciliar_cargos` (15 min) lo repara. Las demás rutas son síncronas, como `envios/router_seguimiento.py`.
"""

import uuid
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, date, datetime
from typing import Annotated, Literal

import sentry_sdk
from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, SessionLocal, fijar_contexto
from app.core.paginacion import Limite, Posicion
from app.jobs import worker
from app.modules.conectores.imile import cierre_mes
from app.modules.cuentas.dependencias import CuentaImileDep
from app.modules.envios.plazos import BOGOTA
from app.modules.liquidacion import equivalencias, exportacion, periodos, repartidores
from app.modules.liquidacion.calculo import FORMATO_PERIODO
from app.modules.liquidacion.cargos_servicio import cuentas_por_reconciliar
from app.modules.liquidacion.esquemas import (
    ConfirmarEquivalenciaIn,
    EquivalenciaOut,
    EstadoEquivalencia,
    NoLiquidableIn,
    PaginaCargosOut,
    PaginaEquivalenciasOut,
    PeriodoOut,
    ReasignarEquivalenciaIn,
    RepartidorCambiosIn,
    RepartidorIn,
    RepartidorOut,
    ResumenLiquidacionOut,
    TarifaCambiosIn,
    TarifaIn,
    TarifaOut,
)

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición aunque la usen router y rutas.
puede_ver = requiere_permiso("liquidacion.ver")
puede_editar = requiere_permiso("liquidacion.editar")
puede_cerrar = requiere_permiso("liquidacion.cerrar")
PrincipalDep = Annotated[Principal, Depends(puede_editar)]
PrincipalCierreDep = Annotated[Principal, Depends(puede_cerrar)]

Periodo = Annotated[str, Path(pattern=FORMATO_PERIODO.pattern)]


def hora_actual() -> datetime:
    """Único punto que lee el reloj; los servicios reciben la hora inyectada (las pruebas la fijan)."""
    return datetime.now(UTC)


def _hoy_bogota() -> date:
    return hora_actual().astimezone(BOGOTA).date()


def sesion_sin_transaccion() -> Iterator[Session]:
    """Sesión SIN transacción abierta: la ruta hace su propio commit y encola después de él."""
    with SessionLocal() as s:
        yield s


SesionSinTransaccion = Annotated[Session, Depends(sesion_sin_transaccion)]


def _en_transaccion[T](s: Session, p: Principal, accion: Callable[[Session], T]) -> T:
    """Una transacción con el contexto del coordinador; sale con commit hecho (o sin nada si falló)."""
    with s.begin():
        fijar_contexto(s, p)
        return accion(s)


def _cuentas_con_entregas(s: Session) -> list[uuid.UUID]:
    with s.begin():
        return cuentas_por_reconciliar(s)


async def _encolar_cargos(cuentas: Iterable[uuid.UUID]) -> None:
    """Encola la generación de cada cuenta, ya hecho el commit; nunca falla (Pitfall 6 de 1.2)."""
    for cuenta in cuentas:
        try:
            await worker.encolar_cargos_async(cuenta)
        except Exception as e:
            sentry_sdk.capture_message(
                f"liquidacion: no se pudo encolar la generación de cargos ({type(e).__name__})",
                level="warning",
            )


router_equivalencias = APIRouter(
    prefix="/equivalencias", tags=["equivalencias"], dependencies=[Depends(puede_ver)]
)
router_repartidores = APIRouter(
    prefix="/repartidores", tags=["repartidores"], dependencies=[Depends(puede_ver)]
)
router_liquidacion = APIRouter(prefix="/liquidacion", tags=["liquidación"], dependencies=[Depends(puede_ver)])


# --- equivalencias -------------------------------------------------------------------------------------


@router_equivalencias.get("", response_model=PaginaEquivalenciasOut)
def listar_equivalencias(
    cuenta_id: CuentaImileDep,
    s: SesionDep,
    estado: EstadoEquivalencia | None = None,
    posicion: Posicion = 0,
    limite: Limite = 100,
) -> PaginaEquivalenciasOut:
    """DA de la cuenta con estado, sugerencia y entregas; los de más entregas primero."""
    return equivalencias.listar_equivalencias(s, cuenta_id, estado=estado, posicion=posicion, limite=limite)


@router_equivalencias.post("/{equivalencia_id}/confirmar", response_model=EquivalenciaOut)
async def confirmar_equivalencia(
    equivalencia_id: uuid.UUID, datos: ConfirmarEquivalenciaIn, p: PrincipalDep, s: SesionSinTransaccion
) -> EquivalenciaOut:
    """Confirma el repartidor del DA y encola la generación de cargos de la cuenta tras el commit."""
    salida = await run_in_threadpool(
        _en_transaccion,
        s,
        p,
        lambda t: equivalencias.confirmar(t, equivalencia_id, datos, actor_id=uuid.UUID(p.user_id)),
    )
    await _encolar_cargos([salida.cuenta_id])
    return salida


@router_equivalencias.post("/{equivalencia_id}/no-liquidable", response_model=EquivalenciaOut)
def equivalencia_no_liquidable(
    equivalencia_id: uuid.UUID, datos: NoLiquidableIn, p: PrincipalDep, s: SesionDep
) -> EquivalenciaOut:
    """Marca el DA como no liquidable (con motivo); reversa los cargos que hubiera."""
    return equivalencias.marcar_no_liquidable(s, equivalencia_id, datos, actor_id=uuid.UUID(p.user_id))


@router_equivalencias.post("/{equivalencia_id}/reasignar", response_model=EquivalenciaOut)
async def reasignar_equivalencia(
    equivalencia_id: uuid.UUID, datos: ReasignarEquivalenciaIn, p: PrincipalDep, s: SesionSinTransaccion
) -> EquivalenciaOut:
    """Cambia el destino de una equivalencia confirmada, con reversos y cargos nuevos; tras el commit encola
    la cuenta (las entregas del DA sin cargo pueden quedar por generar con el repartidor nuevo)."""
    salida = await run_in_threadpool(
        _en_transaccion,
        s,
        p,
        lambda t: equivalencias.reasignar(t, equivalencia_id, datos, actor_id=uuid.UUID(p.user_id)),
    )
    await _encolar_cargos([salida.cuenta_id])
    return salida


# --- repartidores y tarifas ----------------------------------------------------------------------------


@router_repartidores.get("", response_model=list[RepartidorOut])
def listar_repartidores(s: SesionDep, sin_usuario: bool = False) -> list[RepartidorOut]:
    return repartidores.listar_repartidores(s, _hoy_bogota(), sin_usuario=sin_usuario)


@router_repartidores.post("", response_model=RepartidorOut, status_code=201)
def crear_repartidor(datos: RepartidorIn, p: PrincipalDep, s: SesionDep) -> RepartidorOut:
    return repartidores.crear_repartidor(s, datos, actor_id=uuid.UUID(p.user_id), hoy=_hoy_bogota())


@router_repartidores.patch("/{repartidor_id}", response_model=RepartidorOut)
def actualizar_repartidor(
    repartidor_id: uuid.UUID, cambios: RepartidorCambiosIn, p: PrincipalDep, s: SesionDep
) -> RepartidorOut:
    return repartidores.actualizar_repartidor(
        s, repartidor_id, cambios, actor_id=uuid.UUID(p.user_id), hoy=_hoy_bogota()
    )


@router_repartidores.get("/{repartidor_id}/tarifas", response_model=list[TarifaOut])
def listar_tarifas(repartidor_id: uuid.UUID, s: SesionDep) -> list[TarifaOut]:
    return repartidores.listar_tarifas(s, repartidor_id)


@router_repartidores.post("/{repartidor_id}/tarifas", response_model=TarifaOut, status_code=201)
async def crear_tarifa(
    repartidor_id: uuid.UUID, datos: TarifaIn, p: PrincipalDep, s: SesionSinTransaccion
) -> TarifaOut:
    """Crea la tarifa y, tras el commit, encola la generación de cargos de cada cuenta con entregas."""
    salida = await run_in_threadpool(
        _en_transaccion,
        s,
        p,
        lambda t: repartidores.crear_tarifa(t, repartidor_id, datos, actor_id=uuid.UUID(p.user_id)),
    )
    await _encolar_cargos(await run_in_threadpool(_cuentas_con_entregas, s))
    return salida


@router_repartidores.patch("/{repartidor_id}/tarifas/{tarifa_id}", response_model=TarifaOut)
async def corregir_tarifa(
    repartidor_id: uuid.UUID,
    tarifa_id: uuid.UUID,
    cambios: TarifaCambiosIn,
    p: PrincipalDep,
    s: SesionSinTransaccion,
) -> TarifaOut:
    """Corrige la tarifa y, tras el commit, encola cada cuenta con entregas (como `crear_tarifa`)."""
    salida = await run_in_threadpool(
        _en_transaccion,
        s,
        p,
        lambda t: repartidores.corregir_tarifa(
            t, repartidor_id, tarifa_id, cambios, actor_id=uuid.UUID(p.user_id)
        ),
    )
    await _encolar_cargos(await run_in_threadpool(_cuentas_con_entregas, s))
    return salida


# --- liquidación por periodo ---------------------------------------------------------------------------


@router_liquidacion.get("/periodos", response_model=list[PeriodoOut])
def listar_periodos(s: SesionDep) -> list[PeriodoOut]:
    return periodos.listar_periodos(s)


@router_liquidacion.get("/periodos/{periodo}/resumen", response_model=ResumenLiquidacionOut)
def resumen_periodo(
    periodo: Periodo, s: SesionDep, cuenta_id: uuid.UUID | None = None
) -> ResumenLiquidacionOut:
    """Borrador al momento si el periodo está abierto; lo congelado si está cerrado."""
    return periodos.resumen(s, periodo, cuenta_id=cuenta_id, ahora=hora_actual())


@router_liquidacion.get("/periodos/{periodo}/cargos", response_model=PaginaCargosOut)
def cargos_periodo(
    periodo: Periodo,
    s: SesionDep,
    repartidor_id: uuid.UUID | None = None,
    cuenta_id: uuid.UUID | None = None,
    posicion: Posicion = 0,
    limite: Limite = 100,
) -> PaginaCargosOut:
    return periodos.detalle(
        s, periodo, repartidor_id=repartidor_id, cuenta_id=cuenta_id, posicion=posicion, limite=limite
    )


def _estado_exportable(
    s: Session, periodo: str, ahora: datetime
) -> tuple[Literal["BORRADOR", "CERRADO"], str | None, str]:
    """(estado del archivo, huella, sufijo del nombre): BORRADOR si el periodo sigue abierto."""
    r = periodos.resumen(s, periodo, ahora=ahora)
    if r.estado == "CERRADO":
        return "CERRADO", r.huella, ""
    return "BORRADOR", None, "-borrador"


def descarga(datos: bytes, mime: str, nombre: str) -> Response:
    # El nombre solo lleva el periodo y el estado: nunca datos del usuario en la cabecera (T-01.4-39).
    return Response(
        content=datos, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{nombre}"'}
    )


@router_liquidacion.get(
    "/periodos/{periodo}/exportable.xlsx",
    response_class=Response,
    responses={200: {"content": {exportacion.MIME_XLSX: {}}}},
)
def exportable_xlsx(periodo: Periodo, s: SesionDep) -> Response:
    """Exportable para el contador en .xlsx; «-borrador» en el nombre si el periodo sigue abierto."""
    ahora = hora_actual()
    estado, huella, sufijo = _estado_exportable(s, periodo, ahora)
    filas = periodos.filas_exportable(s, periodo)
    datos = exportacion.exportable_xlsx(
        filas,
        periodo=periodo,
        estado=estado,
        huella=huella,
        generado_en=ahora,
    )
    return descarga(datos, exportacion.MIME_XLSX, f"liquidacion-{periodo}{sufijo}.xlsx")


@router_liquidacion.get(
    "/periodos/{periodo}/exportable.csv",
    response_class=Response,
    responses={200: {"content": {exportacion.MIME_CSV: {}}}},
)
def exportable_csv(periodo: Periodo, s: SesionDep) -> Response:
    """Exportable para el contador en .csv (UTF-8 con BOM)."""
    _, _, sufijo = _estado_exportable(s, periodo, hora_actual())
    datos = exportacion.exportable_csv(periodos.filas_exportable(s, periodo))
    return descarga(datos, exportacion.MIME_CSV, f"liquidacion-{periodo}{sufijo}.csv")


@router_liquidacion.post("/periodos/{periodo}/cerrar", response_model=PeriodoOut)
def cerrar_periodo(periodo: Periodo, p: PrincipalCierreDep, s: SesionDep) -> PeriodoOut:
    """Congela el periodo con totales y huella; cerrar de nuevo devuelve lo congelado.

    Delega en el cierre conjunto `cierre_mes.cerrar_mes` (ADR-018): ninguna vía cierra sin la verificación
    previa (409 CIERRE_BLOQUEADO), sin el actor validado ni sin congelar el reporte IMILE de cada cuenta. La
    respuesta conserva el contrato de 1.4 (`PeriodoOut`).
    """
    cerrado = cierre_mes.cerrar_mes(s, periodo, actor_id=uuid.UUID(p.user_id), ahora=hora_actual())
    return PeriodoOut.model_validate(cerrado.model_dump(include=set(PeriodoOut.model_fields)))
