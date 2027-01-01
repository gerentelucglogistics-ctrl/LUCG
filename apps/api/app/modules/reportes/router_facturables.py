"""API de la lista de facturables (fases 4.2 y 5.1, R52 y R60; ADR-036, ADR-040 §11).

Todo el router exige `facturables.ver` (superadministrador y coordinador):
- `GET /facturables/cuentas`: las cuentas con contrato.
- `GET /facturables/{cuenta_id}/meses`: los meses con su estado y el que abre la pantalla.
- `GET /facturables/{cuenta_id}/{periodo}`: la lista confirmada o el borrador con su verificación previa.
- `GET /facturables/{cuenta_id}/{periodo}/por-revisar`: los envíos que no suman, paginado.
- `GET /facturables/{cuenta_id}/{periodo}/envios`: los envíos con lo que se cobra por cada uno, paginado.
- `GET /facturables/{cuenta_id}/{periodo}/excel`: la lista en .xlsx.

Confirmar exige, además, `facturables.confirmar`:
- `POST /facturables/{cuenta_id}/{periodo}/confirmacion` (`Idempotency-Key`): congela la lista que se vio.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, fijar_contexto
from app.core.idempotency import ClaveIdempotencia, idempotente_sin_datos
from app.core.paginacion import Limite, Posicion
from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.envios.estados import NOMBRE_ESTADO, EstadoOperativo
from app.modules.envios.exportacion import MIME_XLSX
from app.modules.reportes.confirmacion import ListaLeida, confirmar_lista, obtener_lista
from app.modules.reportes.contenido import CuentaReporte
from app.modules.reportes.contenido_facturables import (
    AvisoFacturable,
    ContenidoConValores,
    DevueltoConValor,
    FacturableConValor,
    FilaPorRevisar,
    TotalesFacturables,
)
from app.modules.reportes.errores import ListaSinValores
from app.modules.reportes.esquemas_facturables import (
    ConceptoFacturable,
    ConfirmacionFacturablesOut,
    ConfirmarFacturablesIn,
    EnvioFacturablesOut,
    HechoFacturadoOut,
    ListaFacturablesOut,
    MesesFacturablesOut,
    MunicipioFacturablesOut,
    PaginaEnviosFacturables,
    PaginaRevisionFacturables,
    RevisionFacturablesOut,
    TotalesFacturablesOut,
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
_puede_confirmar = requiere_permiso("facturables.confirmar")

router = APIRouter(prefix="/facturables", tags=["facturables"], dependencies=[Depends(_puede_ver)])

LectorDep = Annotated[Principal, Depends(_puede_ver)]
ConfirmadorDep = Annotated[Principal, Depends(_puede_confirmar)]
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


#: Lo que una lista de la versión 1 no tiene.
_SIN_VALORES: dict[str, None] = dict.fromkeys(
    TotalesFacturablesOut.model_fields.keys() - TotalesFacturables.model_fields.keys()
)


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


def _envio(fila: FacturableConValor | DevueltoConValor) -> EnvioFacturablesOut:
    concepto: ConceptoFacturable
    if isinstance(fila, FacturableConValor):
        concepto, bultos = "ENTREGA", fila.bultos_totales
    else:
        concepto, bultos = "DEVOLUCION", fila.bultos
    return EnvioFacturablesOut(
        envio_id=fila.envio_id,
        guia_lucg=fila.guia_lucg,
        referencia=fila.referencia,
        concepto=concepto,
        hecho_en=fila.hecho_en,
        municipio=fila.municipio,
        bultos=bultos,
        peso_kg=fila.peso_kg,
        valor=fila.valor,
        aviso=fila.aviso,
    )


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
        con_valores=isinstance(c, ContenidoConValores),
        totales=TotalesFacturablesOut.model_validate(_SIN_VALORES | c.totales.model_dump()),
        por_municipio=[
            MunicipioFacturablesOut.model_validate({"valor_entregas": None} | m.model_dump())
            for m in c.por_municipio
        ],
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
    "/{cuenta_id}/{periodo}/envios",
    response_model=PaginaEnviosFacturables,
    operation_id="facturables_envios",
)
def envios(
    cuenta_id: uuid.UUID,
    periodo: Periodo,
    p: LectorDep,
    s: SesionDep,
    ahora: AhoraDep,
    aviso: AvisoFacturable | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaEnviosFacturables:
    """Entregas y devoluciones del mes, por fecha; la suma de `valor` es el total de la lista. Una devolución
    solo sale si se cobra o si le falta tarifa (404 CUENTA_NO_ENCONTRADA; 409 LISTA_SIN_VALORES; 500
    INTEGRIDAD_REPORTE)."""
    c = _leer(s, p, cuenta_id, periodo, ahora).contenido
    if not isinstance(c, ContenidoConValores):
        raise ListaSinValores()
    filas: list[FacturableConValor | DevueltoConValor] = [
        *c.facturables,
        *(f for f in c.devueltos if f.valor is not None or f.sin_tarifa),
    ]
    if aviso:
        filas = [f for f in filas if f.aviso == aviso]
    filas.sort(key=lambda f: (f.hecho_en, f.guia_lucg, f.envio_id))
    return PaginaEnviosFacturables(
        total=len(filas),
        posicion=posicion,
        limite=limite,
        items=[_envio(f) for f in filas[posicion : posicion + limite]],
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


@dataclass(frozen=True)
class _Confirmada:
    """Lo único que se guarda de una confirmación para reconocer su reenvío: el id de la lista."""

    id: uuid.UUID


@router.post(
    "/{cuenta_id}/{periodo}/confirmacion",
    response_model=ListaFacturablesOut,
    operation_id="facturables_confirmar",
)
def confirmar(
    cuenta_id: uuid.UUID,
    periodo: Periodo,
    datos: ConfirmarFacturablesIn,
    p: ConfirmadorDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
    ahora: AhoraDep,
) -> ListaFacturablesOut:
    """Congela la lista del mes y la devuelve; si ya estaba confirmada, esa (404 CUENTA_NO_ENCONTRADA;
    409 LISTA_CAMBIO, LISTA_OCUPADA, LISTA_BLOQUEADA con `extra.bloqueos` o LISTA_SIN_FACTURABLES).

    Todo va en la transacción READ COMMITTED de `SesionDep`, que confirma antes de enviar la respuesta.
    """
    _exigir_cuenta(s, p, cuenta_id)
    idempotente_sin_datos(
        s,
        ambito="facturables.confirmacion",
        clave=clave,
        cuerpo={"cuenta_id": str(cuenta_id), "periodo": periodo, "huella": datos.huella},
        ejecutar=lambda: _Confirmada(
            confirmar_lista(
                s,
                cuenta_id,
                periodo,
                huella_vista=datos.huella,
                actor_id=uuid.UUID(p.user_id),
                ahora=ahora,
            )
        ),
        releer=_Confirmada,
    )
    # La respuesta sale de lo congelado, también en un reenvío.
    return _detalle(obtener_lista(s, cuenta_id, periodo, ahora=ahora))
