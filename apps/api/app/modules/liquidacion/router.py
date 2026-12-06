"""API de equivalencias, repartidores/tarifas y liquidación por periodo (fase 1.4; D-13, D-15, D-16, D-18).

Un solo rol (D-15): coordinador o superadministrador interno; usuarios de cuenta reciben 403. Ninguna regla
de negocio aquí: los servicios de `liquidacion` calculan y auditan; el router valida parámetros, fija el actor
(`principal.user_id`, R14) y toma el reloj en un único punto (`_ahora`).

Los POST que cambian lo que se liquida encolan `generar_cargos` DESPUÉS del commit (Pitfall 5 de 1.2); por eso
usan una sesión sin transacción. El job periódico repara un encolado perdido.
Las rutas son síncronas: FastAPI las corre en su hilo de trabajo, igual que `envios/router_seguimiento.py`.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy.orm import Session

from app.core.auth import Principal, requiere_rol
from app.core.db import SesionDep, SessionLocal, fijar_contexto
from app.core.paginacion import Limite, Posicion
from app.jobs import worker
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

# Una sola instancia: FastAPI la resuelve una vez por petición aunque la usen el router y las rutas.
_coordinador = requiere_rol("coordinador")
PrincipalDep = Annotated[Principal, Depends(_coordinador)]

Periodo = Annotated[str, Path(pattern=FORMATO_PERIODO.pattern)]


def _ahora() -> datetime:
    """Único punto que lee el reloj; los servicios reciben la hora inyectada (las pruebas la fijan)."""
    return datetime.now(UTC)


def sesion_sin_transaccion() -> Iterator[Session]:
    """Sesión SIN transacción abierta: la ruta hace su propio commit y encola después de él."""
    with SessionLocal() as s:
        yield s


SesionSinTransaccion = Annotated[Session, Depends(sesion_sin_transaccion)]

router_equivalencias = APIRouter(
    prefix="/equivalencias", tags=["equivalencias"], dependencies=[Depends(_coordinador)]
)
router_repartidores = APIRouter(
    prefix="/repartidores", tags=["repartidores"], dependencies=[Depends(_coordinador)]
)
router_liquidacion = APIRouter(
    prefix="/liquidacion", tags=["liquidación"], dependencies=[Depends(_coordinador)]
)


# --- equivalencias -------------------------------------------------------------------------------------


@router_equivalencias.get("", response_model=PaginaEquivalenciasOut)
def listar_equivalencias(
    cuenta_id: uuid.UUID,
    s: SesionDep,
    estado: EstadoEquivalencia | None = None,
    posicion: Posicion = 0,
    limite: Limite = 100,
) -> PaginaEquivalenciasOut:
    """DA de la cuenta con estado, sugerencia y entregas; los de más entregas primero."""
    return equivalencias.listar_equivalencias(s, cuenta_id, estado=estado, posicion=posicion, limite=limite)


@router_equivalencias.post("/{equivalencia_id}/confirmar", response_model=EquivalenciaOut)
def confirmar_equivalencia(
    equivalencia_id: uuid.UUID, datos: ConfirmarEquivalenciaIn, p: PrincipalDep, s: SesionSinTransaccion
) -> EquivalenciaOut:
    """Confirma el repartidor del DA y encola la generación de cargos de la cuenta tras el commit."""
    with s.begin():
        fijar_contexto(s, p)
        salida = equivalencias.confirmar(s, equivalencia_id, datos, actor_id=uuid.UUID(p.user_id))
    worker.encolar_cargos(salida.cuenta_id)
    return salida


@router_equivalencias.post("/{equivalencia_id}/no-liquidable", response_model=EquivalenciaOut)
def equivalencia_no_liquidable(
    equivalencia_id: uuid.UUID, datos: NoLiquidableIn, p: PrincipalDep, s: SesionDep
) -> EquivalenciaOut:
    """Marca el DA como no liquidable (con motivo); reversa los cargos que hubiera."""
    return equivalencias.marcar_no_liquidable(s, equivalencia_id, datos, actor_id=uuid.UUID(p.user_id))


@router_equivalencias.post("/{equivalencia_id}/reasignar", response_model=EquivalenciaOut)
def reasignar_equivalencia(
    equivalencia_id: uuid.UUID, datos: ReasignarEquivalenciaIn, p: PrincipalDep, s: SesionDep
) -> EquivalenciaOut:
    """Cambia el destino de una equivalencia confirmada, con reversos y cargos nuevos."""
    return equivalencias.reasignar(s, equivalencia_id, datos, actor_id=uuid.UUID(p.user_id))


# --- repartidores y tarifas ----------------------------------------------------------------------------


@router_repartidores.get("", response_model=list[RepartidorOut])
def listar_repartidores(s: SesionDep) -> list[RepartidorOut]:
    return repartidores.listar_repartidores(s)


@router_repartidores.post("", response_model=RepartidorOut, status_code=201)
def crear_repartidor(datos: RepartidorIn, p: PrincipalDep, s: SesionDep) -> RepartidorOut:
    return repartidores.crear_repartidor(s, datos, actor_id=uuid.UUID(p.user_id))


@router_repartidores.patch("/{repartidor_id}", response_model=RepartidorOut)
def actualizar_repartidor(
    repartidor_id: uuid.UUID, cambios: RepartidorCambiosIn, p: PrincipalDep, s: SesionDep
) -> RepartidorOut:
    return repartidores.actualizar_repartidor(s, repartidor_id, cambios, actor_id=uuid.UUID(p.user_id))


@router_repartidores.get("/{repartidor_id}/tarifas", response_model=list[TarifaOut])
def listar_tarifas(repartidor_id: uuid.UUID, s: SesionDep) -> list[TarifaOut]:
    return repartidores.listar_tarifas(s, repartidor_id)


@router_repartidores.post("/{repartidor_id}/tarifas", response_model=TarifaOut, status_code=201)
def crear_tarifa(
    repartidor_id: uuid.UUID, datos: TarifaIn, p: PrincipalDep, s: SesionSinTransaccion
) -> TarifaOut:
    """Crea la tarifa y, tras el commit, encola la generación de cargos de cada cuenta con entregas."""
    with s.begin():
        fijar_contexto(s, p)
        salida = repartidores.crear_tarifa(s, repartidor_id, datos, actor_id=uuid.UUID(p.user_id))
    with s.begin():
        cuentas = cuentas_por_reconciliar(s)
    for cuenta in cuentas:
        worker.encolar_cargos(cuenta)
    return salida


@router_repartidores.patch("/{repartidor_id}/tarifas/{tarifa_id}", response_model=TarifaOut)
def corregir_tarifa(
    repartidor_id: uuid.UUID, tarifa_id: uuid.UUID, cambios: TarifaCambiosIn, p: PrincipalDep, s: SesionDep
) -> TarifaOut:
    return repartidores.corregir_tarifa(s, repartidor_id, tarifa_id, cambios, actor_id=uuid.UUID(p.user_id))


# --- liquidación por periodo ---------------------------------------------------------------------------


@router_liquidacion.get("/periodos", response_model=list[PeriodoOut])
def listar_periodos(s: SesionDep) -> list[PeriodoOut]:
    return periodos.listar_periodos(s)


@router_liquidacion.get("/periodos/{periodo}/resumen", response_model=ResumenLiquidacionOut)
def resumen_periodo(
    periodo: Periodo, s: SesionDep, cuenta_id: uuid.UUID | None = None
) -> ResumenLiquidacionOut:
    """Borrador al momento si el periodo está abierto; lo congelado si está cerrado."""
    return periodos.resumen(s, periodo, cuenta_id=cuenta_id, ahora=_ahora())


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


def _descarga(datos: bytes, mime: str, nombre: str) -> Response:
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
    ahora = _ahora()
    estado, huella, sufijo = _estado_exportable(s, periodo, ahora)
    filas = periodos.filas_exportable(s, periodo)
    datos = exportacion.exportable_xlsx(
        filas,
        periodo=periodo,
        estado=estado,
        huella=huella,
        generado_en=ahora,
    )
    return _descarga(datos, exportacion.MIME_XLSX, f"liquidacion-{periodo}{sufijo}.xlsx")


@router_liquidacion.get(
    "/periodos/{periodo}/exportable.csv",
    response_class=Response,
    responses={200: {"content": {exportacion.MIME_CSV: {}}}},
)
def exportable_csv(periodo: Periodo, s: SesionDep) -> Response:
    """Exportable para el contador en .csv (UTF-8 con BOM)."""
    _, _, sufijo = _estado_exportable(s, periodo, _ahora())
    datos = exportacion.exportable_csv(periodos.filas_exportable(s, periodo))
    return _descarga(datos, exportacion.MIME_CSV, f"liquidacion-{periodo}{sufijo}.csv")


@router_liquidacion.post("/periodos/{periodo}/cerrar", response_model=PeriodoOut)
def cerrar_periodo(periodo: Periodo, p: PrincipalDep, s: SesionDep) -> PeriodoOut:
    """Congela el periodo con totales y huella; cerrar de nuevo devuelve lo congelado."""
    return periodos.cerrar_periodo(s, periodo, actor_id=uuid.UUID(p.user_id), ahora=_ahora())
