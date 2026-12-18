"""Recaudo en efectivo en poder del repartidor, por hoja de ruta (fase 3.3; D-16, D-24; ADR-031).

Derivado de eventos, nunca escrito (regla 3): la suma de `payload.valor` de los RECAUDO_COBRADO sin conflicto
(`payload._servidor.conflicto`, ADR-030 §4) de los envíos que siguen en `estado_recaudo` COBRADO, agrupada por
`payload.hoja_ruta_id`. El repartidor es el de la hoja (cada RECAUDO_COBRADO lo registra el repartidor de su
hoja vigente). Un envío que pasa a LEGALIZADO (3.4) sale solo de la suma; no hay columna que corregir.

Fase 3.4 (D-13, D-14): `cobros_de_hoja` lista por envío los cobros de una hoja (para el resumen del cierre
y la legalización) y `recaudo_en_poder_por_repartidor` suma lo COBRADO de todas las hojas de cada
repartidor (lo que sigue en su poder de días anteriores). Mismo filtro que la suma por hoja.

RECAUDO_COBRADO es un evento del envío (no de un bulto): la suma no pasa por `app.bultos` y no se multiplica.
La lista de hojas la llama una vez con todas las hojas de la fecha. Este módulo no importa `hojas_ruta`.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.esquemas import CLAVE_SERVIDOR

_DESDE = " from app.eventos v join app.envios e on e.id = v.envio_id"
_SIN_CONFLICTO = (
    " where v.tipo = 'RECAUDO_COBRADO' and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
)
_COBRO = f"{_DESDE}{_SIN_CONFLICTO}"
_EN_PODER = text(
    "select cast(v.payload ->> 'hoja_ruta_id' as uuid) as hoja,"
    f" sum(cast(v.payload ->> 'valor' as numeric)) as valor{_COBRO}"
    " and e.estado_recaudo = 'COBRADO'"
    " and cast(v.payload ->> 'hoja_ruta_id' as uuid) = any(:hojas)"
    " group by 1"
)
# Por envío (un envío tiene un solo RECAUDO_COBRADO sin conflicto: la derivación exige PENDIENTE).
_COBROS_DE_HOJA = text(
    "select e.id as envio_id, e.guia_lucg as guia, e.estado_recaudo::text as estado_recaudo,"
    f" cast(v.payload ->> 'valor' as numeric) as valor{_COBRO}"
    " and v.payload ->> 'hoja_ruta_id' = :hoja"
    " order by e.guia_lucg, e.id"
)
_EN_PODER_REPARTIDOR = text(
    "select h.repartidor_id as repartidor, sum(cast(v.payload ->> 'valor' as numeric)) as valor"
    f"{_DESDE} join app.hojas_ruta h on h.id = cast(v.payload ->> 'hoja_ruta_id' as uuid){_SIN_CONFLICTO}"
    " and e.estado_recaudo = 'COBRADO'"
    " and h.repartidor_id = any(:repartidores)"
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


@dataclass(frozen=True)
class Cobro:
    """El cobro de un envío en una hoja: su valor y si sigue en poder (`estado_recaudo` COBRADO)."""

    envio_id: uuid.UUID
    guia: str
    valor: Decimal
    estado_recaudo: str

    @property
    def en_poder(self) -> bool:
        return self.estado_recaudo == "COBRADO"


def cobros_de_hoja(s: Session, hoja_id: uuid.UUID) -> list[Cobro]:
    """Envíos cobrados en la hoja (RECAUDO_COBRADO sin conflicto con esta hoja), sigan o no en poder."""
    filas = s.execute(_COBROS_DE_HOJA, {"clave": CLAVE_SERVIDOR, "hoja": str(hoja_id)}).mappings()
    return [
        Cobro(
            envio_id=uuid.UUID(str(f["envio_id"])),
            guia=f["guia"],
            valor=Decimal(f["valor"]),
            estado_recaudo=f["estado_recaudo"],
        )
        for f in filas
    ]


def cobrados_de_hoja(s: Session, hoja_id: uuid.UUID) -> list[Cobro]:
    """Los cobros de la hoja que siguen en poder del repartidor (por legalizar, D-13)."""
    return [c for c in cobros_de_hoja(s, hoja_id) if c.en_poder]


def recaudo_en_poder_por_repartidor(
    s: Session, repartidor_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    """Efectivo cobrado y no legalizado de todas las hojas de cada repartidor (ficha `repartidores.id`),
    también de días anteriores (D-13, D-14); 0 sin cobros. Contexto RLS de `s`."""
    en_poder = {r: Decimal(0) for r in repartidor_ids}
    if not en_poder:
        return en_poder
    filas = s.execute(_EN_PODER_REPARTIDOR, {"clave": CLAVE_SERVIDOR, "repartidores": list(en_poder)})
    for repartidor, valor in filas:
        en_poder[uuid.UUID(str(repartidor))] = Decimal(valor)
    return en_poder
