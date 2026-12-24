"""Lector único de «por devolver» (fase 4.1; D-01, D-02, D-06, D-08; ADR-035 §1 y §3).

La decisión vive en `app.devoluciones`, no es un evento ni un estado: aquí solo se lee. La usan la puerta de
asignación (`servicio._validar_rutas`), la hoja de ruta, novedades, retenidos y el módulo de devoluciones, que
es el único que la escribe. Está en `envios` porque `servicio` la necesita y no puede importar a quien lo
importa.

- La decisión **rige** mientras esté POR_DEVOLVER y el envío tenga al menos un bulto en `ADMITE_DEVOLVER`: si
  todos salieron por otra vía (IMILE los entregó, siguen en ruta), no hay nada que devolver.
- `ADMITE_DEVOLVER` sale de la matriz (orígenes de LOTE_DEVOLUCION), nunca de una lista escrita a mano.
- Las tablas son solo internas: con el contexto de una cuenta la RLS no deja ver filas.
- Para decidir una escritura, llamar con el envío ya bloqueado: quien decide o cancela también lo bloquea.
"""

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import TipoEvento, origenes

AccionDevolucion = Literal["DEVOLVER", "CANCELAR"]

#: Estados de bulto que se pueden devolver (D-02, D-14).
ADMITE_DEVOLVER: frozenset[str] = origenes(TipoEvento.LOTE_DEVOLUCION)

#: Condición SQL de una decisión que rige, sobre `app.devoluciones d`; va con `PARAMETROS_RIGE`. Para las
#: consultas que filtran o paginan sin conocer de antemano los envíos.
RIGE = (
    "d.estado = 'POR_DEVOLVER' and exists"
    " (select 1 from app.bultos b where b.envio_id = d.envio_id and b.estado::text = any(:admite))"
)
PARAMETROS_RIGE = {"admite": sorted(ADMITE_DEVOLVER)}
_POR_DEVOLVER = text(f"select d.envio_id from app.devoluciones d where d.envio_id = any(:envios) and {RIGE}")  # noqa: S608
#: Estados de un bulto que ya salió por devolución. FALTANTE o SINIESTRADO no dicen que el envío se devuelve.
_DEVUELTOS = ["EN_DEVOLUCION", "DEVUELTO_REMITENTE"]
_EN_PARTE = text(
    "select exists (select 1 from app.bultos where envio_id = :e and estado::text = any(:devueltos))"
)
# EN_LOTE solo se pone al cerrar el lote, y un lote cerrado no se anula (0029).
_LOTES = text(
    "select distinct on (d.envio_id) d.envio_id, l.id, l.numero"
    " from app.devoluciones d join app.lotes_devolucion l on l.id = d.lote_id"
    " where d.envio_id = any(:envios) and d.estado = 'EN_LOTE'"
    " order by d.envio_id, l.cerrado_en desc, l.numero desc"
)


@dataclass(frozen=True)
class LoteDelEnvio:
    id: uuid.UUID
    numero: int


def por_devolver_de(s: Session, envios: Sequence[uuid.UUID]) -> frozenset[uuid.UUID]:
    """Los envíos del lote de ids con una decisión que rige, en una consulta. Lista vacía → vacío."""
    if not envios:
        return frozenset()
    p = {"envios": list(envios), **PARAMETROS_RIGE}
    return frozenset(s.execute(_POR_DEVOLVER, p).scalars())


def por_devolver(s: Session, envio_id: uuid.UUID) -> bool:
    """Si el envío tiene una decisión de devolver que rige."""
    return envio_id in por_devolver_de(s, [envio_id])


def devuelto_en_parte(s: Session, envio_id: uuid.UUID) -> bool:
    """Si algún bulto del envío ya está en devolución o devuelto. Con el lote cerrado la decisión deja de
    regir, pero el bulto que vuelve después no sale a entrega solo (ADR-035 §3)."""
    return bool(s.execute(_EN_PARTE, {"e": envio_id, "devueltos": _DEVUELTOS}).scalar_one())


def lotes_de(s: Session, envios: Sequence[uuid.UUID]) -> dict[uuid.UUID, LoteDelEnvio]:
    """El lote cerrado más reciente de cada envío que tenga uno, en una consulta. Lista vacía → {}."""
    if not envios:
        return {}
    return {f.envio_id: LoteDelEnvio(f.id, f.numero) for f in s.execute(_LOTES, {"envios": list(envios)})}


def hay_devolvible(estados: Collection[str]) -> bool:
    """Si algún bulto del envío, en uno de `estados`, se puede devolver. Pura."""
    return any(e in ADMITE_DEVOLVER for e in estados)


def acciones_devolucion(estados: Collection[str], por_devolver: bool) -> list[AccionDevolucion]:
    """Lo que la consola puede ofrecer (regla 5) para un envío con bultos en `estados`. Pura."""
    if por_devolver:
        return ["CANCELAR"]
    return ["DEVOLVER"] if hay_devolvible(estados) else []
