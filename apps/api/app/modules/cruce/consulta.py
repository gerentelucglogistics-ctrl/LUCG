"""Lectura del cruce para la consola, con el contexto RLS que ya trae la sesión."""

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.cruce.esquemas import DiaCruceOut, PaginaDiasCruce

_TOTAL = text("select count(distinct dia) from app.cruce_mediciones where cuenta_id = :cuenta")
_DIAS = text(
    "select distinct on (dia) dia, resultado, diferencias, medido_en from app.cruce_mediciones"
    " where cuenta_id = :cuenta order by dia desc, numero desc offset :posicion limit :limite"
)


def listar_dias(s: Session, cuenta_id: uuid.UUID, *, posicion: int, limite: int) -> PaginaDiasCruce:
    """La medición vigente de cada día, el más reciente primero."""
    total = s.execute(_TOTAL, {"cuenta": cuenta_id}).scalar_one()
    filtros = {"cuenta": cuenta_id, "posicion": posicion, "limite": limite}
    items = [DiaCruceOut.model_validate(f) for f in s.execute(_DIAS, filtros).mappings()]
    return PaginaDiasCruce(total=total, posicion=posicion, limite=limite, items=items)
