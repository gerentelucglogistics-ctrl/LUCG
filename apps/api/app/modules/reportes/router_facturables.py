"""API de la lista de facturables (fase 4.2, R52; ADR-036).

Todo el router exige `facturables.ver` (superadministrador y coordinador):
- `GET /facturables/cuentas`: las cuentas con contrato.
- `GET /facturables/{cuenta_id}/meses`: los meses con su estado y el que abre la pantalla.
- `GET /facturables/{cuenta_id}/{periodo}`: la lista confirmada o el borrador con su verificación previa.
- `GET /facturables/{cuenta_id}/{periodo}/por-revisar`: los envíos que no suman, paginado.
- `GET /facturables/{cuenta_id}/{periodo}/excel`: la lista en .xlsx.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, fijar_contexto
from app.core.paginacion import Limite, Posicion
from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.envios.estados import NOMBRE_ESTADO, EstadoOperativo
from app.modules.envios.exportacion import MIME_XLSX
from app.modules.reportes.confirmacion import ListaLeida, obtener_lista
from app.modules.reportes.contenido import CuentaReporte
from app.modules.reportes.contenido_facturables import FilaPorRevisar
from app.modules.reportes.esquemas_facturables import (
    ConfirmacionFacturablesOut,
    HechoFacturadoOut,
    ListaFacturablesOut,
    MesesFacturablesOut,
    PaginaRevisionFacturables,
    RevisionFacturablesOut,
    VerificacionFacturablesOut,
)
from app.modules.reportes.exportacion_facturables import (
    exportar_facturables,
    nombre_facturables,
    texto_motivo,
)
from app.modules.reportes.facturables import meses
from app.modules.reportes.meses import MES_VALIDO

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("facturables.ver")

router = APIRouter(prefix="/facturables", tags=["facturables"], dependencies=[Depends(_puede_ver)])

LectorDep = Annotated[Principal, Depends(_puede_ver)]
Periodo = Annotated[str, Path(pattern=MES_VALIDO.pattern)]


def hora_actual() -> datetime:
    """El reloj de estas rutas; las pruebas lo reemplazan."""
    return datetime.now(UTC)


AhoraDep = Annotated[datetime, Depends(hora_actual)]

_CUENTAS = text(
    "select c.id, c.nombre from app.cuentas c"
    " where exists (select 1 from app.contratos k where k.cuenta_id = c.id) order by c.nombre, c.id"
)
_CUENTA_EXISTE = text("select exists (select 1 from app.cuentas where id = :cuenta)")


def _exigir_cuenta(s: Session, p: Principal, cuenta_id: uuid.UUID) -> None:
    """404 antes de leer: la lectura de facturables supone que la cuenta existe."""
    fijar_contexto(s, p)
    if not s.execute(_CUENTA_EXISTE, {"cuenta": cuenta_id}).scalar_one():
        raise CuentaNoEncontrada()


def _leer(s: Session, p: Principal, cuenta_id: uuid.UUID, periodo: str, ahora: datetime) -> ListaLeida:
    _exigir_cuenta(s, p, cuenta_id)
    return obtener_lista(s, cuenta_id, periodo, ahora=ahora)


def _revision(fila: FilaPorRevisar) -> RevisionFacturablesOut:
    return RevisionFacturablesOut.model_validate({**fila.model_dump(), "motivo_texto": texto_motivo(fila)})


def _detalle(lista: ListaLeida) -> ListaFacturablesOut:
    c = lista.contenido
    hecho = c.evento_facturable
    return ListaFacturablesOut(
        cuenta=c.cuenta,
        periodo=c.periodo,
        estado=lista.estado,
        huella=lista.huella,
        hecho_facturado=HechoFacturadoOut(
            codigo=hecho, nombre=NOMBRE_ESTADO[hecho], es_entrega=hecho is EstadoOperativo.ENTREGADO
        ),
        totales=c.totales,
        por_municipio=c.por_municipio,
        verificacion=[VerificacionFacturablesOut.model_validate(i) for i in lista.items],
        puede_confirmar=lista.puede_confirmar,
        confirmacion=None
        if lista.confirmada_en is None
        else ConfirmacionFacturablesOut(
            confirmada_en=lista.confirmada_en, confirmada_por_nombre=lista.confirmada_por_nombre
        ),
        corregidos_despues=[_revision(f) for f in lista.corregidos_despues],
    )


@router.get("/cuentas", response_model=list[CuentaReporte], operation_id="facturables_cuentas")
def cuentas(p: LectorDep, s: SesionDep) -> list[CuentaReporte]:
    """Cuentas con contrato, por nombre."""
    fijar_contexto(s, p)
    return [CuentaReporte.model_validate(dict(f)) for f in s.execute(_CUENTAS).mappings()]


@router.get("/{cuenta_id}/meses", response_model=MesesFacturablesOut, operation_id="facturables_meses")
def meses_de_la_cuenta(
    cuenta_id: uuid.UUID, p: LectorDep, s: SesionDep, ahora: AhoraDep
) -> MesesFacturablesOut:
    """Meses confirmados, con algo por confirmar y el actual (404 CUENTA_NO_ENCONTRADA)."""
    _exigir_cuenta(s, p, cuenta_id)
    return MesesFacturablesOut.model_validate(meses(s, cuenta_id, ahora=ahora))


@router.get("/{cuenta_id}/{periodo}", response_model=ListaFacturablesOut, operation_id="facturables_lista")
def ver_lista(
    cuenta_id: uuid.UUID, periodo: Periodo, p: LectorDep, s: SesionDep, ahora: AhoraDep
) -> ListaFacturablesOut:
    """La lista del mes (404 CUENTA_NO_ENCONTRADA; 500 INTEGRIDAD_REPORTE)."""
    return _detalle(_leer(s, p, cuenta_id, periodo, ahora))


@router.get(
    "/{cuenta_id}/{periodo}/por-revisar",
    response_model=PaginaRevisionFacturables,
    operation_id="facturables_por_revisar",
)
def por_revisar(
    cuenta_id: uuid.UUID,
    periodo: Periodo,
    p: LectorDep,
    s: SesionDep,
    ahora: AhoraDep,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaRevisionFacturables:
    """Envíos del mes que no suman (404 CUENTA_NO_ENCONTRADA; 500 INTEGRIDAD_REPORTE)."""
    filas = _leer(s, p, cuenta_id, periodo, ahora).contenido.por_revisar
    return PaginaRevisionFacturables(
        total=len(filas),
        posicion=posicion,
        limite=limite,
        items=[_revision(f) for f in filas[posicion : posicion + limite]],
    )


@router.get(
    "/{cuenta_id}/{periodo}/excel",
    response_class=Response,
    responses={200: {"content": {MIME_XLSX: {}}}},
    operation_id="facturables_excel",
)
def excel(cuenta_id: uuid.UUID, periodo: Periodo, p: LectorDep, s: SesionDep, ahora: AhoraDep) -> Response:
    """La lista en .xlsx (404 CUENTA_NO_ENCONTRADA; 422 EXPORTACION_DEMASIADO_GRANDE;
    500 INTEGRIDAD_REPORTE)."""
    lista = _leer(s, p, cuenta_id, periodo, ahora)
    nombre = nombre_facturables(periodo, lista.estado == "CONFIRMADA")
    return Response(
        content=exportar_facturables(lista, generado_en=ahora),
        media_type=MIME_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )
