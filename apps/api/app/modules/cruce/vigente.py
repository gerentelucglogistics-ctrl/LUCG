"""Lo vigente del cruce y sus candados, en un solo sitio (ADR-038 §4 a §7).

Medir y escribir se excluyen solo si usan la misma llave, y la consola solo sabe que un día se está midiendo
si busca los mismos candados con los que se encola.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.plazos import BOGOTA
from app.modules.reportes import diario

_BLOQUEAR = text("select pg_advisory_xact_lock(hashtextextended(:llave, 0))")
_INICIO = text(
    "select dia from app.cruce_inicios where cuenta_id = :cuenta order by registrado_en desc, id desc limit 1"
)
_PRIMER_INICIO = text(
    "select dia from app.cruce_inicios where cuenta_id = :cuenta order by registrado_en, id limit 1"
)
_CORREGIDOS = text(
    "select dia, max(corregido_en) as corregido_en from app.cruce_errores_corregidos"
    " where cuenta_id = :cuenta group by dia"
)
_MEDICION = text(
    "select id from app.cruce_mediciones where cuenta_id = :cuenta and dia = :dia"
    " order by numero desc limit 1"
)


def hoy(s: Session) -> date:
    """El día de Bogotá según el reloj de la base."""
    return diario.hora_de_la_base(s).astimezone(BOGOTA).date()


def llave_cuenta(cuenta_id: uuid.UUID) -> str:
    """También el `lock` de `medir_cruce`: una sola medición de la cuenta a la vez."""
    return f"cruce:{cuenta_id}"


def llave_dia(cuenta_id: uuid.UUID, dia: date) -> str:
    """También el `queueing_lock` de `medir_cruce`: un día en cola no se duplica."""
    return f"{llave_cuenta(cuenta_id)}:{dia.isoformat()}"


def bloquear(s: Session, llave: str) -> None:
    """Candado hasta el final de la transacción."""
    s.execute(_BLOQUEAR, {"llave": llave})


def inicio(s: Session, cuenta_id: uuid.UUID) -> date | None:
    """El primer día de los diez: el último registrado."""
    dia: date | None = s.execute(_INICIO, {"cuenta": cuenta_id}).scalar_one_or_none()
    return dia


def primer_inicio(s: Session, cuenta_id: uuid.UUID) -> date | None:
    """El que se registró primero, vigente o no: puede no ser el de fecha más antigua."""
    dia: date | None = s.execute(_PRIMER_INICIO, {"cuenta": cuenta_id}).scalar_one_or_none()
    return dia


def errores_corregidos(s: Session, cuenta_id: uuid.UUID) -> dict[date, datetime]:
    """Cuándo se marcó corregido por última vez el error de cada día."""
    return {f.dia: f.corregido_en for f in s.execute(_CORREGIDOS, {"cuenta": cuenta_id})}


def medicion(s: Session, cuenta_id: uuid.UUID, dia: date) -> uuid.UUID | None:
    id_: uuid.UUID | None = s.execute(_MEDICION, {"cuenta": cuenta_id, "dia": dia}).scalar_one_or_none()
    return id_
