"""Filtro de plazo de la PQR, común a la lista y al tablero (fase 4.3; D-08; ADR-037 §6, §9).

Los fragmentos van sobre `app.pqr p` con `parametros_de_plazo`. «Por vencer» es el de
`plazos.tope_por_vencer`.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.pqr.plazos import tope_por_vencer

FiltroPlazoPqr = Literal["por_vencer_o_vencidas", "vencidas"]

#: Las cerradas no cuentan en ningún filtro de plazo.
PLAZO: dict[FiltroPlazoPqr, str] = {
    "por_vencer_o_vencidas": "p.estado <> 'CERRADA' and p.vence_en <= :tope",
    "vencidas": "p.estado <> 'CERRADA' and p.vence_en < :hoy",
}


def parametros_de_plazo(hoy: date) -> dict[str, date]:
    return {"hoy": hoy, "tope": tope_por_vencer(hoy)}


_POR_CUENTA = text(
    "select p.cuenta_id, count(*) as por_vencer_o_vencidas,"  # noqa: S608 (constantes)
    f" count(*) filter (where {PLAZO['vencidas']}) as vencidas"
    f" from app.pqr p where {PLAZO['por_vencer_o_vencidas']}"
    " and (cast(:cuenta as uuid) is null or p.cuenta_id = :cuenta)"
    " group by p.cuenta_id"
)


@dataclass(frozen=True)
class PlazoPorCuenta:
    """`cuenta_id` None: las PQR que no son de ninguna cuenta."""

    cuenta_id: uuid.UUID | None
    por_vencer_o_vencidas: int
    vencidas: int


def contar_por_plazo(s: Session, *, cuenta_id: uuid.UUID | None, hoy: date) -> list[PlazoPorCuenta]:
    """PQR sin cerrar por vencer o vencidas, por cuenta; sin `cuenta_id`, todas, también las sin cuenta. El
    contexto RLS lo pone quien llama."""
    filas = s.execute(_POR_CUENTA, {"cuenta": cuenta_id, **parametros_de_plazo(hoy)})
    return [PlazoPorCuenta(f.cuenta_id, f.por_vencer_o_vencidas, f.vencidas) for f in filas]
