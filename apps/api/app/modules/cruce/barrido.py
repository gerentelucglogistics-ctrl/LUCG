"""Qué le falta medir al cruce (ADR-038 §4; D-06, D-07).

Repara lo que el encadenado no alcanza: una importación sin leer, un original que Storage no encontró, un
día sin medición y los registros que suben tarde del teléfono. No encola: eso es del worker, que después
de encolar llama a `marcar`. La marca de cada día vive en `cruce_revisiones`; sin valor, el día quedó por
encolar.
"""

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Final, NamedTuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import fijar_contexto
from app.modules.cruce.archivos import MAX_INTENTOS
from app.modules.cruce.fuentes import HORA_DEL_HECHO, NO_ES_OPERACION
from app.modules.cruce.medicion import por_recontar
from app.modules.cruce.tipos import dia_de_ilegibles
from app.modules.envios.plazos import BOGOTA

#: Cuánto antes de la última revisión se vuelven a mirar los eventos.
MARGEN: Final = timedelta(hours=6)
#: Cada cuánto se repite, como mucho, un reconteo pendiente o una medición que falló.
REINTENTO: Final = timedelta(hours=1)
_DESDE_SIEMPRE: Final = datetime(2000, 1, 1, tzinfo=UTC)
_MOTIVO: Final = "EVENTO_TARDIO"

_CUENTAS = text("select distinct cuenta_id from app.importaciones order by cuenta_id")
# Sin leer, o con el original sin encontrar desde un día anterior de Bogotá y con intentos disponibles.
_POR_LEER = text(
    "select i.id from app.importaciones i left join lateral ("
    "   select a.intento, a.error, a.leido_en from app.cruce_archivos a"
    "   where a.importacion_id = i.id order by a.intento desc limit 1) u on true"
    " where i.cuenta_id = any(:cuentas)"
    " and i.estado in ('COMPLETADA', 'COMPLETADA_CON_ERRORES', 'FALLIDA')"
    " and (u.intento is null or (u.error = 'ORIGINAL_NO_ENCONTRADO' and u.intento < :maximo"
    "   and (u.leido_en at time zone 'America/Bogota')::date < :hoy))"
    " order by i.creado_en, i.id"
)
# Los trabajos cuyo último intento falló: el encolado siguiente con el mismo candado los saca de la lista.
_FALLIDOS = text(
    "select u.args from (select queueing_lock, max(id) as id from public.procrastinate_jobs"
    " where task_name = :tarea and status = 'failed' group by queueing_lock) f"
    " join public.procrastinate_jobs u on u.id = f.id"
    " where not exists (select 1 from public.procrastinate_jobs n where n.task_name = :tarea"
    " and n.queueing_lock = f.queueing_lock and n.id > f.id) order by u.id"
)
_PRIMER_HECHO = text(
    "select min(dia) from app.cruce_hechos where cuenta_id = :cuenta and tipo in ('LLEGADA', 'ENTREGAS')"
)
_LEIDAS = text(
    "select distinct a.importacion_id from app.cruce_archivos a where a.importacion_id = any(:ids)"
    " and a.cuenta_id = any(:cuentas) and a.error is null"
)
_CON_ILEGIBLES = text(
    "select ultimo_dia, cargado_en from app.cruce_archivos where cuenta_id = :cuenta and error is null"
    " and jsonb_array_length(ilegibles) > 0"
)
_MEDIDOS = text("select distinct dia from app.cruce_mediciones where cuenta_id = :cuenta")
_REVISIONES = text("select dia, marca, revisado_en from app.cruce_revisiones where cuenta_id = :cuenta")
_ES_DE_OPERACION = "v.tipo <> all(cast(:fuera as app.tipo_evento[]))"
# Los eventos registrados desde `:desde`, contados en el día de su hecho. Una CORRECCION pesa además en el
# día del evento que corrige (ADR-038 §2).
_EVENTOS_POR_DIA = text(
    "select (e.hora at time zone 'America/Bogota')::date as dia, count(*) as n,"  # noqa: S608 (constantes)
    " max(e.registrado) as registrado from ("
    f"  select {HORA_DEL_HECHO} as hora, v.hora_servidor as registrado from app.eventos v"
    f"  where v.cuenta_id = :cuenta and v.hora_servidor >= :desde and {_ES_DE_OPERACION}"
    "   and not (v.tipo = 'CORRECCION' and exists (select 1 from app.eventos c"
    "     where c.id = v.corrige_evento_id and c.tipo = any(cast(:fuera as app.tipo_evento[]))))"
    "  union all"
    f"  select {HORA_DEL_HECHO}, x.hora_servidor from app.eventos x"
    "   join app.eventos v on v.id = x.corrige_evento_id"
    f"  where x.cuenta_id = :cuenta and x.hora_servidor >= :desde and x.tipo = 'CORRECCION'"
    f"   and {_ES_DE_OPERACION}"
    " ) e group by 1"
)
_MARCAR = text(
    "insert into app.cruce_revisiones (cuenta_id, dia, marca, revisado_en)"
    " values (:cuenta, :dia, :marca, :ahora)"
    " on conflict (cuenta_id, dia) do update set marca = excluded.marca, revisado_en = excluded.revisado_en"
)


class PorMedir(NamedTuple):
    """Un día que hay que encolar. `marca` es lo que se guarda al encolarlo; None, nada."""

    cuenta_id: uuid.UUID
    dia: date
    motivo: str
    marca: str | None


def cuentas_con_conector(s: Session) -> list[uuid.UUID]:
    fijar_contexto(s, None)
    return list(s.execute(_CUENTAS).scalars())


def importaciones_por_leer(s: Session, ahora: datetime) -> list[uuid.UUID]:
    """Las importaciones terminadas cuyo original falta por leer. Uno que no se encontró se busca de nuevo
    una vez al día, hasta `MAX_INTENTOS`. También las que se leyeron y cuyo trabajo falló después: repetirlo
    encola los días que faltaron."""
    cuentas = cuentas_con_conector(s)
    parametros = {"cuentas": cuentas, "maximo": MAX_INTENTOS, "hoy": ahora.astimezone(BOGOTA).date()}
    por_leer = list(s.execute(_POR_LEER, parametros).scalars())
    fallidas = [uuid.UUID(a["importacion_id"]) for a in _fallidos(s, "leer_archivo_cruce")]
    leidas = s.execute(_LEIDAS, {"cuentas": cuentas, "ids": fallidas}).scalars() if fallidas else ()
    return [*por_leer, *leidas]


def dias_por_medir(s: Session, ahora: datetime) -> list[PorMedir]:
    """Los días hasta ayer (de Bogotá) que faltan por medir: primero ayer y luego del más antiguo al
    más nuevo, para que lo atrasado no demore el dato del día.

    Son los que no tienen medición desde el primer hecho o la primera fila ilegible de los archivos, los que
    quedaron por encolar y, si desde la última revisión se registró algo de un día pasado, ese día y los
    siguientes: un registro tardío cambia también los pendientes de después. Además, a lo sumo una vez por
    `REINTENTO`, los que esperan su reconteo y los que fallaron al medirse.
    """
    ayer = ahora.astimezone(BOGOTA).date() - timedelta(days=1)
    fallidos: defaultdict[uuid.UUID, set[date]] = defaultdict(set)
    for a in _fallidos(s, "medir_cruce"):
        fallidos[uuid.UUID(a["cuenta_id"])].add(date.fromisoformat(a["dia"]))
    dias = [
        p
        for cuenta in cuentas_con_conector(s)
        for p in _de_la_cuenta(s, cuenta, ayer, ahora, fallidos[cuenta])
    ]
    return sorted(dias, key=lambda p: (p.dia != ayer, p.dia, p.cuenta_id))


def marcar(s: Session, ahora: datetime, encolados: list[PorMedir], pendientes: list[PorMedir]) -> None:
    """Guarda hasta dónde se revisó. Los `pendientes` quedan sin marca y vuelven a salir. No confirma."""
    fijar_contexto(s, None)
    con_marca: list[tuple[PorMedir, str | None]] = [(p, p.marca) for p in encolados if p.marca is not None]
    con_marca += [(p, None) for p in pendientes if p.marca is not None]
    filas = [{"cuenta": p.cuenta_id, "dia": p.dia, "marca": m, "ahora": ahora} for p, m in con_marca]
    if filas:
        s.execute(_MARCAR, filas)


def _fallidos(s: Session, tarea: str) -> list[dict[str, str]]:
    return list(s.execute(_FALLIDOS, {"tarea": tarea}).scalars())


def _de_la_cuenta(
    s: Session, cuenta_id: uuid.UUID, ayer: date, ahora: datetime, fallidos: set[date]
) -> list[PorMedir]:
    cuenta = {"cuenta": cuenta_id}
    marcas: dict[date, str | None] = {}
    revisado: dict[date, datetime] = {}
    for f in s.execute(_REVISIONES, cuenta):
        marcas[f.dia] = f.marca
        revisado[f.dia] = f.revisado_en

    desde = max(revisado.values()) - MARGEN if revisado else _DESDE_SIEMPRE
    tocados = [d for d in _eventos_por_dia(s, cuenta_id, desde) if d <= ayer]
    # La marca de un día tocado cuenta todos sus eventos, no solo los de la ventana: así no cambia sola.
    actuales: dict[date, str] = {}
    if tocados:
        primero = datetime.combine(min(tocados), time.min, BOGOTA) - timedelta(days=1)
        todos = _eventos_por_dia(s, cuenta_id, primero)
        actuales = {d: todos[d] for d in tocados}

    por_marcar = {d for d, marca in marcas.items() if marca is None and d <= ayer}
    if cambiados := [d for d, marca in actuales.items() if marcas.get(d) != marca]:
        por_marcar |= set(_rango(min(cambiados), ayer))
    a_medias = fallidos | {d for d, _ in por_recontar(s, cuenta_id)}
    por_marcar |= {d for d in a_medias if d <= ayer and revisado.get(d, _DESDE_SIEMPRE) <= ahora - REINTENTO}
    dias = {d: PorMedir(cuenta_id, d, _MOTIVO, actuales.get(d, marcas.get(d) or "")) for d in por_marcar}

    for d in _sin_medicion(s, cuenta_id, ayer):
        dias.setdefault(d, PorMedir(cuenta_id, d, _MOTIVO, None))
    return list(dias.values())


def _eventos_por_dia(s: Session, cuenta_id: uuid.UUID, desde: datetime) -> dict[date, str]:
    parametros = {"cuenta": cuenta_id, "desde": desde, "fuera": [t.value for t in NO_ES_OPERACION]}
    return {
        f.dia: f"{f.n}:{f.registrado.astimezone(UTC).isoformat()}"
        for f in s.execute(_EVENTOS_POR_DIA, parametros)
    }


def _sin_medicion(s: Session, cuenta_id: uuid.UUID, ayer: date) -> list[date]:
    """Los huecos desde el primer hecho de los archivos, o desde la primera fila ilegible si es anterior."""
    cuenta = {"cuenta": cuenta_id}
    inicios = [s.execute(_PRIMER_HECHO, cuenta).scalar_one()]
    inicios += [dia_de_ilegibles(f.ultimo_dia, f.cargado_en) for f in s.execute(_CON_ILEGIBLES, cuenta)]
    primero = min((d for d in inicios if d is not None), default=None)
    if primero is None:
        return []
    medidos = set(s.execute(_MEDIDOS, cuenta).scalars())
    return [d for d in _rango(primero, ayer) if d not in medidos]


def _rango(desde: date, hasta: date) -> list[date]:
    return [desde + timedelta(days=k) for k in range((hasta - desde).days + 1)]
