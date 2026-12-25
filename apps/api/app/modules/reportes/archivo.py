"""El Excel del reporte diario, guardado una sola vez (4.2, T-4.2-32, ADR-036 §6).

El xlsx no es determinista (openpyxl fecha el archivo): cada intento sube a una ruta con su propio sha256 y
la fila solo se fija si aún no tiene Excel. Así dos jobs a la vez no dejan la fila apuntando a otros bytes, y
todos los correos del reporte adjuntan el mismo archivo.
"""

import hashlib
import uuid
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.core.db import fijar_contexto
from app.modules.envios.exportacion import MIME_XLSX
from app.modules.recepcion.contenido import huella
from app.modules.reportes.errores import IntegridadReporte
from app.modules.reportes.exportacion_diario import exportar_diario

#: Margen antes de reprocesar un reporte sin Excel: su job (encolado al emitir) puede seguir en curso.
ESPERA_REPROCESO = timedelta(minutes=10)

_REPORTE = text(
    "select cuenta_id, contenido, huella, con_contenido, xlsx_sha256 from app.reportes_diarios where id = :r"
)
_FIJAR_XLSX = text(
    "update app.reportes_diarios set xlsx_ruta = :ruta, xlsx_sha256 = :sha"
    " where id = :r and xlsx_sha256 is null"
)
_PENDIENTES = text(
    "select id from app.notificaciones where reporte_diario_id = :r and estado = 'PENDIENTE'"
    " order by creado_en, id"
)
_SIN_EXCEL = text(
    "select id from app.reportes_diarios where con_contenido and xlsx_sha256 is null"
    " and emitido_en < :antes order by emitido_en, id"
)


def procesar_reporte(s: Session, reporte_id: uuid.UUID) -> list[uuid.UUID]:
    """Genera y sube el Excel del reporte si aún no lo tiene. Confirma; reanudable. Devuelve los ids de sus
    notificaciones PENDIENTE, para encolar su envío.

    Un reporte inexistente o sin contenido es no-op. El contenido se verifica contra su huella antes de
    exportar. Los errores de Storage se propagan y la fila queda sin ruta.
    """
    fijar_contexto(s, None)
    reporte = s.execute(_REPORTE, {"r": reporte_id}).one_or_none()
    s.commit()  # sin transacción abierta mientras se genera y se sube
    if reporte is None or not reporte.con_contenido:
        return []
    if huella(reporte.contenido) != reporte.huella:
        raise IntegridadReporte()

    if reporte.xlsx_sha256 is None:
        datos = exportar_diario(reporte.contenido)
        sha = hashlib.sha256(datos).hexdigest()
        ruta = f"diarios/{reporte.cuenta_id}/{reporte_id}/{sha}.xlsx"
        storage.subir(get_settings().storage_bucket_reportes, ruta, datos, MIME_XLSX)
        fijar_contexto(s, None)
        s.execute(_FIJAR_XLSX, {"r": reporte_id, "ruta": ruta, "sha": sha})
        s.commit()

    fijar_contexto(s, None)
    pendientes = list(s.execute(_PENDIENTES, {"r": reporte_id}).scalars())
    s.commit()
    return pendientes


def reportes_sin_excel(s: Session, *, ahora: datetime) -> list[uuid.UUID]:
    """Reportes con contenido emitidos hace más de ESPERA_REPROCESO que aún no tienen Excel: un encolado
    perdido o un job que agotó sus reintentos. No confirma."""
    fijar_contexto(s, None)
    return list(s.execute(_SIN_EXCEL, {"antes": ahora - ESPERA_REPROCESO}).scalars())
