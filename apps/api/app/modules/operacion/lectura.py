"""Lo que leen los indicadores: candidatos, historias e identidades (R53; D-10, D-12 de 4.3; ADR-037
§10, §11).

Se calcula en vivo sobre `envios.pasos`, sin derivado guardado. Solo lectura y siempre bajo la RLS de la
sesión. El rango son días de Bogotá, con los dos extremos.
"""

import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Final

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.derivacion import es_entrega_de_conflicto
from app.modules.envios.estados import TipoEvento
from app.modules.envios.pasos import HistoriaNoDerivable, Paso, facturable_por_fecha, leer_historias, pasos
from app.modules.envios.plazos import BOGOTA
from app.modules.liquidacion.cargos_servicio import repartidor_de

#: Máximo de días que admite una consulta, fijado con `tests/operacion/medir_indicadores.py` (ADR-037 §11).
MAX_DIAS_INDICADORES: Final = 31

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
# empiezan por `cuenta_id`. `DE_EVENTOS` también lo usa el tablero.
DE_EVENTOS = (
    "select v.envio_id from app.eventos v where v.cuenta_id = any(:cuentas)"
    " and v.tipo = any(cast(:tipos as app.tipo_evento[]))"
)
CANDIDATOS = text(
    "select e.id as envio_id, e.cuenta_id, e.municipio_codigo, e.fecha_limite from app.envios e"  # noqa: S608
    " where e.id in ("
    f" {DE_EVENTOS} and app.hora_efectiva(v) >= :inicio and app.hora_efectiva(v) < :fin"
    f" union {DE_EVENTOS} and v.hora_dispositivo is null"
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
    """Los envíos con sus pasos, leídos por lotes al recorrerla; `errores` (el tipo de error de cada
    historia ilegible) se completa al terminar."""

    def __init__(self, s: Session, filas: Sequence[FilaCandidata]) -> None:
        self._s = s
        self._filas = {f.envio_id: f for f in filas}
        self.errores: list[str] = []

    @property
    def no_derivables(self) -> int:
        return len(self.errores)

    def __iter__(self) -> Iterator[EnvioIndicadores]:
        self.errores = []
        facturables: dict[uuid.UUID, Callable[[date], str]] = {}
        for h in leer_historias(self._s, list(self._filas)):
            facturable = facturables.get(h.cuenta_id)
            if facturable is None:
                facturable = facturables[h.cuenta_id] = facturable_por_fecha(self._s, h.cuenta_id)
            try:
                de_envio = pasos(h, facturable)
            except HistoriaNoDerivable as err:
                self.errores.append(err.tipo)
                continue
            f = self._filas[h.envio_id]
            yield EnvioIndicadores(f.envio_id, f.cuenta_id, f.municipio_codigo, f.fecha_limite, de_envio)


def leer(s: Session, filas: Sequence[FilaCandidata]) -> Lectura:
    return Lectura(s, filas)


# --- identidades (D-12) -------------------------------------------------------------------------------

# El último gana: si un usuario tiene dos fichas, la activa y más reciente.
_REPARTIDORES = text("select id, usuario_id, nombre from app.repartidores order by activo, creado_en, id")
_EQUIVALENCIAS = text(
    "select cuenta_id, nombre_externo_normalizado, confirmado, repartidor_id"
    " from app.equivalencias_repartidor where cuenta_id = any(:cuentas)"
)
_HOJAS = text("select id, repartidor_id from app.hojas_ruta where id = any(:hojas)")
_REPORTADOS = text("select id, repartidor_usuario_id from app.conflictos_sync where id = any(:conflictos)")
_MUNICIPIOS = text("select codigo, nombre from app.municipios")
_NOMBRES_CUENTAS = text("select id, nombre from app.cuentas where id = any(:cuentas)")
# Sin filtrar `activo`: una causa retirada sigue en la historia.
_ORIGENES = text("select codigo, origen from app.causas_novedad")


@dataclass(frozen=True)
class _Equivalencia:
    """La forma que pide `repartidor_de`."""

    confirmado: bool
    repartidor_id: uuid.UUID | None


@dataclass(frozen=True)
class Identidades:
    """De quién es cada bulto, siempre como `repartidores.id`, y los nombres para mostrarlo.

    Lo que no está en un mapa, o está en null, es «Sin repartidor identificado».
    """

    repartidor_de_usuario: Mapping[uuid.UUID, uuid.UUID]
    repartidor_de_da: Mapping[tuple[uuid.UUID, str], uuid.UUID | None]
    repartidor_de_hoja: Mapping[uuid.UUID, uuid.UUID]
    repartidor_de_conflicto: Mapping[uuid.UUID, uuid.UUID]
    repartidores: Mapping[uuid.UUID, str]
    municipios: Mapping[str, str]
    cuentas: Mapping[uuid.UUID, str]
    origen_de_causa: Mapping[str, str]


def hojas_de(envios: Iterable[EnvioIndicadores]) -> set[uuid.UUID]:
    """Hojas de las entregas aplicadas desde un conflicto: las firma quien las aplica, no quien entregó."""
    return {
        uuid.UUID(hoja)
        for envio in envios
        for p in envio.pasos
        if es_entrega_de_conflicto(p.evento.tipo, p.evento.payload)
        and (hoja := p.evento.payload.get("hoja_ruta_id")) is not None
    }


def conflictos_sin_hoja_de(envios: Iterable[EnvioIndicadores]) -> set[uuid.UUID]:
    """Conflictos aplicados sin hoja (el bulto ya no estaba en una de quien reportó): de ellos sale la
    persona."""
    return {
        uuid.UUID(p.evento.payload["conflicto_id"])
        for envio in envios
        for p in envio.pasos
        if es_entrega_de_conflicto(p.evento.tipo, p.evento.payload)
        and p.evento.payload.get("hoja_ruta_id") is None
    }


def identidades(
    s: Session,
    cuenta_ids: Sequence[uuid.UUID],
    hojas: set[uuid.UUID],
    conflictos: set[uuid.UUID] | None = None,
) -> Identidades:
    """Los mapas de una consulta de indicadores, con una sentencia por tabla."""
    cuentas = {"cuentas": list(cuenta_ids)}
    fichas = s.execute(_REPARTIDORES).all()
    de_usuario = {f.usuario_id: f.id for f in fichas if f.usuario_id is not None}
    reportados = s.execute(_REPORTADOS, {"conflictos": list(conflictos or ())})

    def _da(confirmado: bool, repartidor: uuid.UUID | None) -> uuid.UUID | None:
        quien = repartidor_de(_Equivalencia(confirmado, repartidor))
        return quien if isinstance(quien, uuid.UUID) else None

    return Identidades(
        repartidor_de_usuario=de_usuario,
        repartidor_de_da={
            (cuenta, da): _da(confirmado, repartidor)
            for cuenta, da, confirmado, repartidor in s.execute(_EQUIVALENCIAS, cuentas)
        },
        repartidor_de_hoja=dict(s.execute(_HOJAS, {"hojas": list(hojas)}).all()),
        repartidor_de_conflicto={c: de_usuario[u] for c, u in reportados if u in de_usuario},
        repartidores={f.id: f.nombre for f in fichas},
        municipios=dict(s.execute(_MUNICIPIOS).all()),
        cuentas=dict(s.execute(_NOMBRES_CUENTAS, cuentas).all()),
        origen_de_causa=dict(s.execute(_ORIGENES).all()),
    )
