"""Lo que leen los indicadores: candidatos e historias (R53; D-10 de 4.3, ADR-037 §10, §11).

Se calcula en vivo sobre `envios.pasos`, sin derivado guardado. Solo lectura y siempre bajo la RLS de la
sesión. El rango son días de Bogotá, con los dos extremos.
"""

import uuid
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Final

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import TipoEvento
from app.modules.envios.pasos import HistoriaNoDerivable, Paso, facturable_por_fecha, leer_historias, pasos
from app.modules.envios.plazos import BOGOTA

#: Máximo de días que admite una consulta, fijado con `tests/operacion/medir_indicadores.py` (ADR-037 §11).
MAX_DIAS_INDICADORES: Final = 92

#: Recepción por un repartidor y entrega. CORRECCION: puede aplicar o deshacer una entrega.
_TIPOS = (
    TipoEvento.CUSTODIA_REPARTIDOR,
    TipoEvento.TRANSFERENCIA,
    TipoEvento.INTENTO_EXITOSO,
    TipoEvento.IMILE_ENTREGA,
    TipoEvento.CORRECCION,
)

_CUENTAS = text("select id from app.cuentas")

# Una búsqueda por índice en cada rama. La segunda son los eventos sin hora del teléfono (los de la consola),
# que valen por la del servidor como en `pasos.hecho_en`. Siempre con las cuentas: los índices de eventos
# empiezan por `cuenta_id`.
_DE_EVENTOS = (
    "select v.envio_id from app.eventos v where v.cuenta_id = any(:cuentas)"
    " and v.tipo = any(cast(:tipos as app.tipo_evento[]))"
)
CANDIDATOS = text(
    "select e.id as envio_id, e.cuenta_id, e.municipio_codigo, e.fecha_limite from app.envios e"  # noqa: S608
    " where e.id in ("
    f" {_DE_EVENTOS} and app.hora_efectiva(v) >= :inicio and app.hora_efectiva(v) < :fin"
    f" union {_DE_EVENTOS} and v.hora_dispositivo is null"
    "  and v.hora_servidor >= :inicio and v.hora_servidor < :fin"
    " union select f.id from app.envios f where f.cuenta_id = any(:cuentas)"
    "  and f.fecha_limite >= :inicio and f.fecha_limite < :fin"
    " ) order by e.id"
)


@dataclass(frozen=True)
class FilaCandidata:
    envio_id: uuid.UUID
    cuenta_id: uuid.UUID
    municipio_codigo: str | None
    fecha_limite: datetime | None


@dataclass(frozen=True)
class EnvioIndicadores:
    envio_id: uuid.UUID
    cuenta_id: uuid.UUID
    municipio_codigo: str | None
    fecha_limite: datetime | None
    pasos: tuple[Paso, ...]


def parametros_de_candidatos(
    s: Session, desde: date, hasta: date, cuenta_id: uuid.UUID | None
) -> dict[str, object]:
    cuentas = [cuenta_id] if cuenta_id is not None else list(s.execute(_CUENTAS).scalars())
    return {
        "cuentas": cuentas,
        "tipos": [t.value for t in _TIPOS],
        "inicio": datetime.combine(desde, time.min, BOGOTA),
        "fin": datetime.combine(hasta + timedelta(days=1), time.min, BOGOTA),
    }


def candidatos(s: Session, desde: date, hasta: date, cuenta_id: uuid.UUID | None) -> list[FilaCandidata]:
    """Envíos con una recepción, una entrega o la fecha límite entre `desde` y `hasta` (D-10), cada uno una
    vez; `cuenta_id` None = todas las cuentas."""
    filas = s.execute(CANDIDATOS, parametros_de_candidatos(s, desde, hasta, cuenta_id))
    return [FilaCandidata(*f) for f in filas]


class Lectura:
    """Los envíos con sus pasos, leídos por lotes al recorrerla; `no_derivables` se completa al terminar."""

    def __init__(self, s: Session, filas: Sequence[FilaCandidata]) -> None:
        self._s = s
        self._filas = {f.envio_id: f for f in filas}
        self.no_derivables = 0

    def __iter__(self) -> Iterator[EnvioIndicadores]:
        self.no_derivables = 0
        facturables: dict[uuid.UUID, Callable[[date], str]] = {}
        for h in leer_historias(self._s, list(self._filas)):
            facturable = facturables.get(h.cuenta_id)
            if facturable is None:
                facturable = facturables[h.cuenta_id] = facturable_por_fecha(self._s, h.cuenta_id)
            try:
                de_envio = pasos(h, facturable)
            except HistoriaNoDerivable:
                self.no_derivables += 1
                continue
            f = self._filas[h.envio_id]
            yield EnvioIndicadores(f.envio_id, f.cuenta_id, f.municipio_codigo, f.fecha_limite, de_envio)


def leer(s: Session, filas: Sequence[FilaCandidata]) -> Lectura:
    return Lectura(s, filas)
