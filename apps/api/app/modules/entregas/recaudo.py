"""Recaudo en efectivo en poder del repartidor, por hoja de ruta (fase 3.3; D-16, D-24; ADR-031).

Derivado de eventos, nunca escrito (regla 3): la suma de `payload.valor` de los RECAUDO_COBRADO sin conflicto
(`payload._servidor.conflicto`, ADR-030 §4) de los envíos que siguen en `estado_recaudo` COBRADO, agrupada por
`payload.hoja_ruta_id`. El repartidor es el de la hoja (cada RECAUDO_COBRADO lo registra el repartidor de su
hoja vigente). Un envío que pasa a LEGALIZADO (3.4) sale solo de la suma; no hay columna que corregir.

RECAUDO_COBRADO es un evento del envío (no de un bulto): la suma no pasa por `app.bultos` y no se multiplica.
La lista de hojas la llama una vez con todas las hojas de la fecha. Este módulo no importa `hojas_ruta`.
"""

import uuid
from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.esquemas import CLAVE_SERVIDOR

_EN_PODER = text(
    "select cast(v.payload ->> 'hoja_ruta_id' as uuid) as hoja,"
    " sum(cast(v.payload ->> 'valor' as numeric)) as valor"
    " from app.eventos v join app.envios e on e.id = v.envio_id"
    " where v.tipo = 'RECAUDO_COBRADO'"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
    " and e.estado_recaudo = 'COBRADO'"
    " and cast(v.payload ->> 'hoja_ruta_id' as uuid) = any(:hojas)"
    " group by 1"
)


def recaudo_en_poder_por_hoja(s: Session, hoja_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """Efectivo cobrado y aún no legalizado por hoja; las hojas sin cobros valen 0. Contexto RLS de `s`."""
    en_poder = {h: Decimal(0) for h in hoja_ids}
    if not en_poder:
        return en_poder
    filas = s.execute(_EN_PODER, {"clave": CLAVE_SERVIDOR, "hojas": list(en_poder)})
    for hoja, valor in filas:
        en_poder[uuid.UUID(str(hoja))] = Decimal(valor)
    return en_poder
