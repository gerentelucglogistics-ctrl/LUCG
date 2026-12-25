"""Lecturas del reporte diario para la consola (D-05, D-08, D-17 de 4.2, ADR-036).

El estado del reporte no se guarda: sale de sus notificaciones con una sola expresión SQL que comparten la
lista, su filtro y el detalle. Ninguna lectura devuelve direcciones de correo (T-4.2-43).
"""

import uuid

import sentry_sdk
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.modules.recepcion.contenido import huella
from app.modules.reportes.contenido import ContenidoDiario, CuentaReporte
from app.modules.reportes.errores import (
    ExcelEnProceso,
    IntegridadReporte,
    ReporteNoEncontrado,
    ReporteSinContenido,
)
from app.modules.reportes.esquemas_diarios import (
    CorreoReporteOut,
    EstadoReconteo,
    EstadoReporte,
    PaginaReportesDiarios,
    ReporteDetalleOut,
    ReporteFilaOut,
    UrlExcelReporteOut,
)
from app.modules.reportes.exportacion_diario import texto_aviso_datos

#: Vigencia de la URL firmada del Excel (T-4.2-42).
SEGUNDOS_URL_EXCEL = 300


def _hay_correo(estado: str) -> str:
    return (
        "exists (select 1 from app.notificaciones n"  # noqa: S608 (constantes)
        f" where n.reporte_diario_id = r.id and n.estado = '{estado}')"
    )


# Con un correo que salió, un reenvío que falle o siga en cola no cambia el estado.
_ESTADO = (
    "case when not r.con_contenido then 'SIN_CONTENIDO'"
    f" when {_hay_correo('ENVIADA')} then 'ENVIADO'"
    f" when {_hay_correo('PENDIENTE')} then 'PENDIENTE'"
    " else 'FALLIDO' end"
)
_REPORTES = (
    "with d as (select r.id, r.cuenta_id, c.nombre as cuenta, r.dia, "  # noqa: S608 (constantes)
    + _ESTADO
    + " as estado, coalesce(r.reconteo ->> 'estado', 'PENDIENTE') as reconteo"
    " from app.reportes_diarios r join app.cuentas c on c.id = r.cuenta_id) "
)
_FILTRO = (
    " where (cast(:cuenta as uuid) is null or d.cuenta_id = :cuenta)"
    " and (cast(:estado as text) is null or d.estado = :estado)"
    " and (cast(:reconteo as text) is null or d.reconteo = :reconteo)"
)
_TOTAL = text(_REPORTES + "select count(*) from d" + _FILTRO)  # noqa: S608 (constantes)
_PAGINA = text(
    _REPORTES  # noqa: S608 (constantes)
    + "select d.id, d.cuenta_id, d.cuenta, d.dia, d.estado, d.reconteo,"
    " coalesce(jsonb_array_length(r.reconteo -> 'diferencias'), 0) as diferencias,"
    " r.totales, r.datos_incompletos,"
    " (select min(n.enviada_en) from app.notificaciones n where n.reporte_diario_id = d.id) as enviado_en"
    " from d join app.reportes_diarios r on r.id = d.id"
    + _FILTRO
    + " order by d.dia desc, d.cuenta, d.id offset :pos limit :lim"
)
_DETALLE = text(
    _REPORTES  # noqa: S608 (constantes)
    + "select d.cuenta_id, d.cuenta, d.dia, d.estado, d.reconteo, r.contenido, r.huella, r.con_contenido,"
    " r.emitido_en, r.xlsx_ruta, r.reconteo -> 'diferencias' as diferencias"
    " from d join app.reportes_diarios r on r.id = d.id where d.id = :id"
)
# Del primero al último: todo el que sigue al primero es un reenvío.
_CORREOS = text(
    "select estado, creado_en, enviada_en, cardinality(destinatarios) as destinatarios,"
    " coalesce(codigo_error = 'SIN_DESTINATARIOS', false) as sin_destinatarios"
    " from app.notificaciones where reporte_diario_id = :id order by creado_en, id"
)
_CUENTAS = text(
    "select c.id, c.nombre from app.cuentas c"
    " where exists (select 1 from app.reportes_diarios r where r.cuenta_id = c.id)"
    " order by c.nombre, c.id"
)
_EXCEL = text("select contenido, huella, con_contenido, xlsx_ruta from app.reportes_diarios where id = :id")


def cuentas_con_reporte(s: Session) -> list[CuentaReporte]:
    return [CuentaReporte.model_validate(dict(f)) for f in s.execute(_CUENTAS).mappings()]


def _cuenta(f: RowMapping) -> CuentaReporte:
    return CuentaReporte(id=f["cuenta_id"], nombre=f["cuenta"])


def listar(
    s: Session,
    *,
    cuenta_id: uuid.UUID | None,
    estado: EstadoReporte | None,
    reconteo: EstadoReconteo | None,
    posicion: int,
    limite: int,
) -> PaginaReportesDiarios:
    """El día más reciente primero; los días sin contenido también salen (D-08)."""
    filtros = {"cuenta": cuenta_id, "estado": estado, "reconteo": reconteo}
    total = s.execute(_TOTAL, filtros).scalar_one()
    filas = s.execute(_PAGINA, {**filtros, "pos": posicion, "lim": limite}).mappings()
    items = [ReporteFilaOut.model_validate({**f, **f["totales"], "cuenta": _cuenta(f)}) for f in filas]
    return PaginaReportesDiarios(
        total=total,
        posicion=posicion,
        limite=limite,
        items=items,
        falta_telefono=get_settings().telefono_de_coordinacion is None,
    )


def _verificar(reporte_id: uuid.UUID, fila: RowMapping) -> None:
    """500 INTEGRIDAD_REPORTE si lo congelado no cuadra con su huella; a Sentry, solo el id."""
    if huella(fila["contenido"]) != fila["huella"]:
        sentry_sdk.capture_message(
            "reportes: huella de reporte diario no coincide",
            level="error",
            tags={"reporte_id": str(reporte_id)},
        )
        raise IntegridadReporte()


def detalle(s: Session, reporte_id: uuid.UUID) -> ReporteDetalleOut:
    """404 si no existe; 500 INTEGRIDAD_REPORTE."""
    fila = s.execute(_DETALLE, {"id": reporte_id}).mappings().one_or_none()
    if fila is None:
        raise ReporteNoEncontrado()
    _verificar(reporte_id, fila)
    contenido = ContenidoDiario.model_validate(fila["contenido"])
    correos = [
        CorreoReporteOut.model_validate({**f, "es_reenvio": i > 0})
        for i, f in enumerate(s.execute(_CORREOS, {"id": reporte_id}).mappings())
    ]
    en_cola = any(c.estado == "PENDIENTE" for c in correos)
    return ReporteDetalleOut.model_validate(
        {
            "id": reporte_id,
            "dia": fila["dia"],
            "cuenta": _cuenta(fila),
            "estado": fila["estado"],
            "con_contenido": fila["con_contenido"],
            "totales": contenido.totales,
            "registrados_despues": contenido.registrados_despues,
            "correcciones": contenido.correcciones,
            "aviso_datos": texto_aviso_datos(contenido),
            "reconteo": fila["reconteo"],
            "diferencias": fila["diferencias"] or [],
            "correos": correos[::-1],
            # Sin Excel solo hay reportes con contenido a medio procesar, o sin contenido.
            "puede_reenviar": fila["xlsx_ruta"] is not None and not en_cola,
            "reenvio_directo": all(c.estado != "ENVIADA" for c in correos),
            "huella": fila["huella"],
            "emitido_en": fila["emitido_en"],
        }
    )


def url_excel(s: Session, reporte_id: uuid.UUID) -> UrlExcelReporteOut:
    """URL firmada del Excel en el bucket privado (404; 409 REPORTE_SIN_CONTENIDO o EXCEL_EN_PROCESO;
    500 INTEGRIDAD_REPORTE)."""
    fila = s.execute(_EXCEL, {"id": reporte_id}).mappings().one_or_none()
    if fila is None:
        raise ReporteNoEncontrado()
    _verificar(reporte_id, fila)
    if not fila["con_contenido"]:
        raise ReporteSinContenido()
    if fila["xlsx_ruta"] is None:
        raise ExcelEnProceso()
    url = storage.firmar_lectura(
        get_settings().storage_bucket_reportes, fila["xlsx_ruta"], SEGUNDOS_URL_EXCEL
    )
    return UrlExcelReporteOut(url=url, expira_en_segundos=SEGUNDOS_URL_EXCEL)
