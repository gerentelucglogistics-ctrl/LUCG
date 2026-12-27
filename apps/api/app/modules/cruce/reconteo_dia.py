"""El reconteo de 4.2 (ADR-036 §7) para un día del cruce, sin reportes ni correos (ADR-038 §9).

Si el día ya tiene reporte emitido, vale su reconteo guardado. Si no, el reporte se calcula en memoria con
las 00:00 de Bogotá del día como inicio del tramo y se recuenta. **Nunca escribe** reportes, sus eventos ni
notificaciones, y no enciende el reporte de la cuenta.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from enum import StrEnum

import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.plazos import BOGOTA
from app.modules.reportes import diario
from app.modules.reportes.calculo_diario import calcular_diario
from app.modules.reportes.reconteo import Diferencia, ResultadoReconteo, comparar, recontar

_EMITIDO = text("select reconteo from app.reportes_diarios where cuenta_id = :cuenta and dia = :dia")


class EstadoReconteo(StrEnum):
    COINCIDE = "COINCIDE"
    CON_DIFERENCIAS = "CON_DIFERENCIAS"
    PENDIENTE = "PENDIENTE"


@dataclass(frozen=True)
class ReconteoDia:
    estado: EstadoReconteo
    diferencias: tuple[Diferencia, ...] = ()


def recontar_dia(s: Session, cuenta_id: uuid.UUID, dia: date) -> ReconteoDia:
    """El reconteo de `dia` sobre la foto de `s`. Un fallo da PENDIENTE y avisa solo con el tipo del error;
    va en un savepoint, así la transacción de quien llama sigue sirviendo."""
    try:
        with s.begin_nested():
            resultado = _resultado(s, cuenta_id, dia)
    except Exception as e:
        sentry_sdk.capture_message(f"cruce: reconteo fallido ({type(e).__name__})", level="warning")
        return ReconteoDia(EstadoReconteo.PENDIENTE)
    if resultado is None:
        return ReconteoDia(EstadoReconteo.PENDIENTE)
    return ReconteoDia(EstadoReconteo(resultado.estado), tuple(resultado.diferencias))


def _resultado(s: Session, cuenta_id: uuid.UUID, dia: date) -> ResultadoReconteo | None:
    """None: el reporte del día se emitió y su reconteo todavía no está."""
    emitido = s.execute(_EMITIDO, {"cuenta": cuenta_id, "dia": dia}).one_or_none()
    if emitido is not None:
        if emitido.reconteo is None:
            return None
        return ResultadoReconteo.model_validate_json(json.dumps(emitido.reconteo))
    inicio = datetime.combine(dia, time.min, BOGOTA).astimezone(UTC)
    calculo = calcular_diario(
        s, cuenta_id, dia, ahora=diario.hora_de_la_base(s), telefono=None, inicio_tramo=inicio
    )
    conteo = recontar(
        s,
        cuenta_id,
        inicio_tramo=inicio,
        cierre=diario.cierre_del_dia(dia),
        datos_hasta=calculo.contenido.datos_hasta,
        dia=dia,
    )
    return comparar(calculo.contenido, conteo)
