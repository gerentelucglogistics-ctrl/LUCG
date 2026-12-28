"""Lo que dicen los archivos, la plataforma y los registros propios sobre un día (ADR-038 §1 y §3).

Solo lectura, por lotes y bajo la RLS de la sesión. No decide qué es una diferencia: eso es de
`comparacion`.
"""

import uuid
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import Any, Final

from sqlalchemy import Row, text
from sqlalchemy.orm import Session

from app.modules.cruce.comparacion import (
    ArchivoCargado,
    ArchivosDelDia,
    EnvioPlataforma,
    EstadoPlataforma,
    RegistrosPropios,
    Visto,
)
from app.modules.cruce.tipos import FilaIlegible, TipoArchivoCruce
from app.modules.envios.consulta import ES_ENTREGA_DE_CONFLICTO_SQL
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.estados import TERMINALES, ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.pasos import (
    Historia,
    HistoriaNoDerivable,
    Paso,
    estado_al_cierre,
    facturable_por_fecha,
    leer_historias,
    pasos,
)
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.seguimiento import _HORA, _HORA_RECIBO
from app.modules.operacion.lectura import (
    EnvioIndicadores,
    Identidades,
    conflictos_sin_hoja_de,
    hojas_de,
    identidades,
)
from app.modules.operacion.tramos import tramos_y_entregas

#: La única lista de lo que no es operación (D-08, ADR-038 §3). Con cada tipo de la lista queda fuera también
#: la CORRECCION cuyo `corrige_evento_id` apunta a uno de ellos.
NO_ES_OPERACION: Final = {
    TipoEvento.CARGO_GENERADO: (
        "Es contable: lo escribe solo el sistema, con la hora en que corre. Su reverso es un ajuste"
        " de dinero, no trabajo sobre el envío."
    ),
}

#: La hora del hecho de un evento `v`, la de `pasos`: en DEVUELTO, la del recibo.
HORA_DEL_HECHO: Final = f"case when v.tipo = 'DEVUELTO' then {_HORA_RECIBO} else {_HORA} end"
#: Un evento `v` que no es de los tipos de `NO_ES_OPERACION` (parámetro `:fuera`).
DE_OTRO_TIPO: Final = "v.tipo <> all(cast(:fuera as app.tipo_evento[]))"
#: Un evento `v` de operación: tampoco la CORRECCION de uno que no lo es.
ES_OPERACION: Final = (
    f"{DE_OTRO_TIPO} and not (v.tipo = 'CORRECCION' and exists (select 1 from app.eventos c"  # noqa: S608
    " where c.id = v.corrige_evento_id and c.tipo = any(cast(:fuera as app.tipo_evento[]))))"
)

# Nombrar los tipos deja que las búsquedas por guía o por día usen los índices de `cruce_hechos`.
_DE_CUALQUIER_TIPO = "h.tipo in ('LLEGADA', 'ENTREGAS')"

#: Tipo de la referencia externa con la que un envío de aliado guarda su guía.
_REFERENCIA_GUIA = "guia_aliado"
#: IMILE no informa estos: no son diferencia de pendientes.
_EXCLUIDOS = frozenset(
    {EstadoOperativo.DEVUELTO_REMITENTE, EstadoOperativo.SINIESTRADO, EstadoOperativo.ANULADO}
)
_ENTREGAS = frozenset({TipoEvento.IMILE_ENTREGA, TipoEvento.INTENTO_EXITOSO})

# --- archivos -------------------------------------------------------------------------------------------

_PRIMERAS = text(
    "select tipo, guia, min(hora) as hora from app.cruce_hechos where cuenta_id = :cuenta group by tipo, guia"
)
_HECHOS_DEL_DIA = text(
    "select count(*) from app.cruce_hechos h where h.cuenta_id = :cuenta and h.dia = :dia"  # noqa: S608
    f" and {_DE_CUALQUIER_TIPO}"
)
_ARCHIVOS = text(
    "select tipo, sha256, cargado_en, primer_dia, ultimo_dia, ilegibles from app.cruce_archivos"
    " where cuenta_id = :cuenta and error is null order by cargado_en, id"
)


def archivos_del_dia(s: Session, cuenta_id: uuid.UUID, dia: date) -> ArchivosDelDia:
    """La primera llegada y la primera entrega de cada guía, los originales que se pudieron leer (rangos y
    filas ilegibles) y cuántos hechos son de `dia`."""
    cuenta = {"cuenta": cuenta_id}
    primeras: dict[str, dict[str, datetime]] = {t: {} for t in TipoArchivoCruce}
    for f in s.execute(_PRIMERAS, cuenta):
        primeras[f.tipo][f.guia] = f.hora
    archivos = tuple(
        ArchivoCargado(
            TipoArchivoCruce(f.tipo),
            f.sha256,
            f.cargado_en,
            f.primer_dia,
            f.ultimo_dia,
            tuple(FilaIlegible(**i) for i in f.ilegibles),
        )
        for f in s.execute(_ARCHIVOS, cuenta)
    )
    hechos = s.execute(_HECHOS_DEL_DIA, {**cuenta, "dia": dia}).scalar_one()
    return ArchivosDelDia(
        primeras[TipoArchivoCruce.LLEGADA], primeras[TipoArchivoCruce.ENTREGAS], archivos, hechos
    )


# --- eventos del día ------------------------------------------------------------------------------------

# La hora del hecho, como en `pasos`: no la de carga. `hora_servidor` solo recorta: nada se registra antes de
# ocurrir (con un día de margen).
_EVENTOS_DEL_DIA = text(
    "select envio_id, actor_tipo, hora, en_la_app from ("  # noqa: S608
    " select v.envio_id, v.actor_tipo::text as actor_tipo,"
    f" {HORA_DEL_HECHO} as hora,"
    f" (v.tipo = 'INTENTO_EXITOSO' or {ES_ENTREGA_DE_CONFLICTO_SQL})"
    "   and v.actor_tipo = 'USUARIO' and (v.payload -> :clave -> 'conflicto') is null as en_la_app"
    " from app.eventos v where v.cuenta_id = :cuenta and v.hora_servidor >= :desde"
    f" and {ES_OPERACION}"
    " ) e where hora >= :inicio and hora < :fin order by hora"
)
# La guía con la que el envío sale en los archivos manda sobre sus otras referencias.
_GUIAS = text(
    "select e.id, coalesce((select r.valor from app.referencias_externas r"  # noqa: S608
    "   where r.envio_id = e.id and r.tipo = :tipo"
    "   order by exists (select 1 from app.cruce_hechos h where h.cuenta_id = e.cuenta_id"
    f"     and h.guia = r.valor and {_DE_CUALQUIER_TIPO}) desc, r.valor limit 1), e.guia_lucg) as guia"
    " from app.envios e where e.cuenta_id = :cuenta and e.id = any(:envios)"
)


def _limites(dia: date) -> tuple[datetime, datetime]:
    inicio = datetime.combine(dia, time.min, BOGOTA)
    return inicio, inicio + timedelta(days=1)


def eventos_del_dia(s: Session, cuenta_id: uuid.UUID, dia: date) -> Sequence[Row[Any]]:
    """Los de operación, por hora del hecho. Los usan `plataforma` y `propios`: quien pide las dos los lee una
    vez y se los pasa."""
    inicio, fin = _limites(dia)
    parametros = {
        "cuenta": cuenta_id,
        "desde": inicio - timedelta(days=1),
        "inicio": inicio,
        "fin": fin,
        "fuera": [t.value for t in NO_ES_OPERACION],
        "clave": CLAVE_SERVIDOR,
    }
    return s.execute(_EVENTOS_DEL_DIA, parametros).all()


def guias_de(s: Session, cuenta_id: uuid.UUID, envios: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """La guía con la que cada envío aparece en el cruce: la del aliado o, si no tiene, la de LUCG."""
    parametros = {"cuenta": cuenta_id, "tipo": _REFERENCIA_GUIA, "envios": envios}
    return {f.id: f.guia for f in s.execute(_GUIAS, parametros)}


# --- la plataforma --------------------------------------------------------------------------------------

# Para no leer todos los envíos: los que un archivo nombra ese día y, de los que ya existían al cierre, los no
# terminales y los que tuvieron algo desde dos días antes. Se mira la hora del hecho y no solo la de carga:
# al cargar meses de archivos todo se registra el mismo día, y cada día leería la cuenta entera. Un terminado
# cuyo último hecho es anterior a la ventana no pesa en el día. `hora_servidor` solo recorta, como en los
# eventos.
_CANDIDATOS = text(
    "select e.id from app.envios e where e.cuenta_id = :cuenta and ("  # noqa: S608 (constantes)
    " ((e.estado_operativo <> all(cast(:terminales as app.estado_operativo[]))"
    "   or exists (select 1 from app.eventos v where v.envio_id = e.id and v.hora_servidor >= :desde"
    f"     and {HORA_DEL_HECHO} >= :desde))"
    f"  and exists (select 1 from app.eventos v where v.envio_id = e.id and {HORA_DEL_HECHO} < :fin))"
    " or exists (select 1 from app.referencias_externas r join app.cruce_hechos h"
    "   on h.cuenta_id = r.cuenta_id and h.guia = r.valor"
    f"   where r.envio_id = e.id and r.tipo = :tipo and h.dia = :dia and {_DE_CUALQUIER_TIPO})"
    " or exists (select 1 from app.cruce_hechos h where h.cuenta_id = e.cuenta_id and h.guia = e.guia_lucg"
    f"   and h.dia = :dia and {_DE_CUALQUIER_TIPO}))"
    " order by e.id"
)
_GUIAS_DEL_DIA = text(
    "select distinct h.guia from app.cruce_hechos h where h.cuenta_id = :cuenta and h.dia = :dia"  # noqa: S608
    f" and {_DE_CUALQUIER_TIPO}"
)


def plataforma(
    s: Session, cuenta_id: uuid.UUID, dia: date, del_dia: Sequence[Row[Any]] | None = None
) -> EstadoPlataforma:
    """Cada envío de la cuenta que puede pesar en `dia`, por guía, y los eventos de operación del día.

    Una historia que no se puede derivar sale con su `error`: nunca se salta.
    """
    inicio, fin = _limites(dia)
    parametros = {
        "cuenta": cuenta_id,
        "terminales": [e.value for e in TERMINALES],
        # El cierre del día anterior también se compara; un día más de margen, como en los eventos.
        "desde": inicio - timedelta(days=2),
        "fin": fin,
        "tipo": _REFERENCIA_GUIA,
        "dia": dia,
    }
    candidatos = list(s.execute(_CANDIDATOS, parametros).scalars())
    guia_de = guias_de(s, cuenta_id, candidatos)
    en_archivos = set(s.execute(_GUIAS_DEL_DIA, {"cuenta": cuenta_id, "dia": dia}).scalars())
    facturable = facturable_por_fecha(s, cuenta_id)
    historias: list[tuple[Historia, tuple[Paso, ...] | str]] = []
    for h in leer_historias(s, candidatos):
        # Lo que aún no existía al cierre no pesa, salvo que un archivo ya lo nombre ese día (la consulta trae
        # también el que un archivo nombra por una referencia que no es su guía).
        if guia_de[h.envio_id] not in en_archivos and all(e.hecho_en >= fin for e in h.eventos):
            continue
        try:
            historias.append((h, pasos(h, facturable)))
        except HistoriaNoDerivable as err:
            historias.append((h, err.tipo))

    legibles = [
        EnvioIndicadores(h.envio_id, cuenta_id, None, None, p) for h, p in historias if not isinstance(p, str)
    ]
    quienes = identidades(s, [cuenta_id], hojas_de(legibles), conflictos_sin_hoja_de(legibles))
    cierre = fin - timedelta(microseconds=1)
    envios = {
        guia_de[h.envio_id]: (_ilegible(h, p, dia) if isinstance(p, str) else _envio(h, p, quienes, cierre))
        for h, p in historias
    }
    if del_dia is None:
        del_dia = eventos_del_dia(s, cuenta_id, dia)
    return EstadoPlataforma(envios, len(del_dia))


def _llegada(h: Historia) -> datetime | None:
    return min((e.hecho_en for e in h.eventos if e.evento.tipo is TipoEvento.IMILE_LLEGADA), default=None)


def _ilegible(h: Historia, error: str, dia: date) -> EnvioPlataforma:
    entrega = next(
        (
            e.hecho_en
            for e in h.eventos
            if e.evento.tipo in _ENTREGAS and e.hecho_en.astimezone(BOGOTA).date() == dia
        ),
        None,
    )
    return EnvioPlataforma(h.envio_id, None, _llegada(h), entrega, True, False, False, False, error)


def _envio(h: Historia, ps: tuple[Paso, ...], quienes: Identidades, cierre: datetime) -> EnvioPlataforma:
    estado = ps[-1].despues.estado if ps else None
    entrega, propia, con_hoja = None, None, True
    if estado is EstadoOperativo.ENTREGADO:
        # La vigente: una CORRECCION la deshace aunque se registre después. El envío quedó entregado con el
        # último de sus bultos.
        de_envio = EnvioIndicadores(h.envio_id, h.cuenta_id, None, None, ps)
        _, entregas = tramos_y_entregas(de_envio, quienes)
        entrega = max((e.hecho_en for e in entregas), default=None)
        propia = max((e.propia_en for e in entregas if e.propia_en is not None), default=None)
        con_hoja = any(e.con_hoja for e in entregas)

    def al_cierre(hasta: datetime) -> tuple[bool, bool]:
        """(pendiente, excluido). ENTREGADO sin una entrega vigente a esa hora es una entrega deshecha."""
        en = estado_al_cierre(ps, hasta)
        if en is None:
            return False, False
        abierto = en.estado not in TERMINALES or en.estado is EstadoOperativo.ENTREGADO
        return abierto and (entrega is None or entrega > hasta), en.estado in _EXCLUIDOS

    pendiente, excluido = al_cierre(cierre)
    anterior, _ = al_cierre(cierre - timedelta(days=1))
    return EnvioPlataforma(
        h.envio_id,
        estado,
        _llegada(h),
        entrega,
        con_hoja,
        pendiente,
        anterior,
        excluido,
        error=None,
        entrega_propia=propia,
    )


# --- bodega y repartidores ------------------------------------------------------------------------------

# Un NO_IDENTIFICADO no tiene cuenta: cuenta solo si su código es una guía de los archivos de esta.
_LECTURAS = text(
    "select l.envio_id, upper(btrim(l.codigo_leido)) as codigo, l.leido_en from app.conteo_lecturas l"  # noqa: S608
    " where l.leido_en >= :inicio and l.leido_en < :fin and ("
    "  (l.resultado = 'IDENTIFICADO' and l.cuenta_id = :cuenta)"
    "  or (l.resultado = 'NO_IDENTIFICADO' and exists (select 1 from app.cruce_hechos h"
    "    where h.cuenta_id = :cuenta and h.guia = upper(btrim(l.codigo_leido))"
    f"    and {_DE_CUALQUIER_TIPO}))) order by l.leido_en"
)


def propios(
    s: Session, cuenta_id: uuid.UUID, dia: date, del_dia: Sequence[Row[Any]] | None = None
) -> RegistrosPropios:
    """Lo que registraron personas (no el conector) y lo leído en conteos ese día, por guía."""
    inicio, fin = _limites(dia)
    if del_dia is None:
        del_dia = eventos_del_dia(s, cuenta_id, dia)
    eventos = [e for e in del_dia if e.actor_tipo != ActorTipo.CONECTOR]
    lecturas = s.execute(_LECTURAS, {"cuenta": cuenta_id, "inicio": inicio, "fin": fin}).all()
    envios = {f.envio_id for f in [*eventos, *lecturas] if f.envio_id is not None}
    guia_de = guias_de(s, cuenta_id, list(envios))

    vistos: dict[str, Visto] = {}
    entregas: dict[str, Visto] = {}
    for e in eventos:
        guia = guia_de[e.envio_id]
        vistos.setdefault(guia, Visto(e.envio_id, e.hora))
        if e.en_la_app:
            entregas.setdefault(guia, Visto(e.envio_id, e.hora))
    for lectura in lecturas:
        guia = lectura.codigo if lectura.envio_id is None else guia_de[lectura.envio_id]
        vistos.setdefault(guia, Visto(lectura.envio_id, lectura.leido_en))
    return RegistrosPropios(vistos, entregas, len(eventos) + len(lecturas))
