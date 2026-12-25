"""Qué cuentas reciben el reporte diario de un día y desde cuándo (D-07, D-09, D-19 de 4.2, ADR-036).

Una cuenta está activa para un día si el contrato vigente **ese día** tiene `formato_reporte.envio_diario` y
la cuenta está ACTIVA. El tramo activo es la cadena de contratos contiguos encendidos que termina en ese
contrato: un contrato nuevo que conserva el interruptor no lo reinicia.
"""

import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.envios.plazos import BOGOTA

_CONTRATOS = text(
    "select vigente_desde, vigente_hasta, formato_reporte from app.contratos"
    " where cuenta_id = :c and vigente_desde <= :d"
)
# Los contratos de una cuenta no se traslapan (0012): a lo sumo uno rige el día.
_ACTIVAS = text(
    "select c.id from app.cuentas c where c.estado = 'ACTIVA' and exists ("
    " select 1 from app.contratos k where k.cuenta_id = c.id and k.vigente_desde <= :d"
    " and (k.vigente_hasta is null or k.vigente_hasta >= :d)"
    " and k.formato_reporte @> cast('{\"envio_diario\": true}' as jsonb))"
    " order by c.id"
)
# Los contratos de las cuentas ACTIVAS que tienen alguno encendido terminado en el rango.
_CERRADOS = text(
    "select k.cuenta_id, k.vigente_desde, k.vigente_hasta, k.formato_reporte from app.contratos k"
    " join app.cuentas c on c.id = k.cuenta_id and c.estado = 'ACTIVA'"
    " where k.cuenta_id in (select f.cuenta_id from app.contratos f"
    "   where f.vigente_hasta between :desde and :hasta"
    "   and f.formato_reporte @> cast('{\"envio_diario\": true}' as jsonb))"
)


def _encendido(contrato: Mapping[Any, Any]) -> bool:
    formato = contrato["formato_reporte"]
    return isinstance(formato, Mapping) and formato.get("envio_diario") is True


def tramo_activo(contratos: Sequence[Mapping[Any, Any]], dia: date) -> date | None:
    """Primer día del tramo encendido que contiene `dia`; None si ese día no hay reporte.

    `contratos`: los de una cuenta (`vigente_desde`, `vigente_hasta`, `formato_reporte`), en cualquier orden.
    """
    primero = next(
        (
            c
            for c in contratos
            if c["vigente_desde"] <= dia and (c["vigente_hasta"] is None or c["vigente_hasta"] >= dia)
        ),
        None,
    )
    if primero is None or not _encendido(primero):
        return None
    por_fin = {c["vigente_hasta"]: c for c in contratos}
    while (anterior := por_fin.get(primero["vigente_desde"] - timedelta(days=1))) and _encendido(anterior):
        primero = anterior
    desde: date = primero["vigente_desde"]
    return desde


def inicio_del_tramo(s: Session, cuenta_id: uuid.UUID, dia: date) -> datetime | None:
    """Las 00:00 de Bogotá del primer día del tramo de `dia`, en UTC. No mira el estado de la cuenta."""
    contratos = s.execute(_CONTRATOS, {"c": cuenta_id, "d": dia}).mappings().all()
    desde = tramo_activo(contratos, dia)
    return None if desde is None else datetime.combine(desde, time.min, BOGOTA).astimezone(UTC)


def cuentas_activas(s: Session, dia: date) -> list[uuid.UUID]:
    """Cuentas ACTIVAS con el reporte encendido en el contrato que rige `dia`, ordenadas por id."""
    return list(s.execute(_ACTIVAS, {"d": dia}).scalars())


def ultimos_dias(s: Session, desde: date, hasta: date) -> list[tuple[uuid.UUID, date]]:
    """(cuenta ACTIVA, último día cubierto) de cada tramo cerrado cuyo último día cae entre `desde` y
    `hasta`, ambos incluidos, esté hoy el interruptor como esté (D-09, D-19)."""
    por_cuenta: defaultdict[uuid.UUID, list[RowMapping]] = defaultdict(list)
    for fila in s.execute(_CERRADOS, {"desde": desde, "hasta": hasta}).mappings():
        por_cuenta[fila["cuenta_id"]].append(fila)
    return [
        (cuenta, fin)
        for cuenta, contratos in por_cuenta.items()
        for c in contratos
        if (fin := c["vigente_hasta"]) is not None
        and desde <= fin <= hasta
        and _encendido(c)
        and tramo_activo(contratos, fin + timedelta(days=1)) is None
    ]
