"""Reconteo independiente del reporte diario (D-17 de 4.2, ADR-036 §7).

Cuenta otra vez los cinco totales con una sentencia sobre `app.eventos` y `app.bultos`, por conjuntos. No
importa la derivación ni nada de la vía del reporte (una prueba lo impide) y no lee ninguna proyección: los
códigos van escritos aquí a propósito. Las dos vías solo comparten `app.hora_efectiva`, el tramo activo y la
definición de cada total.

Reglas, por bulto (un evento sin `bulto_id` vale para todos los del envío):

- Base: lo registrado hasta `datos_hasta`, sin conflicto, cuyo hecho no pasa del cierre.
- Un bulto terminado solo sale de ahí con una CORRECCION: lo que llegue después, sin ella, no le aplica.
- PENDIENTES: algún bulto sin terminar. ENTREGADOS: todos entregados y es nueva la primera entrega vigente
  de alguno.
- RECIBIDOS, CON_NOVEDAD y DEVUELTOS: algún evento nuevo de su clase que no se haya deshecho, es decir, lo
  siguiente que movió el bulto no fue una CORRECCION (con hecho hasta el cierre) a algo distinto de
  ENTREGADO. El daño de la recepción (DIFERENCIA_RECEPCION, o la CORRECCION que lo quita) no lo mueve.

«Nuevo»: registrado desde el inicio del tramo y no informado en el reporte de otro día.

`comparar` enfrenta esos envíos con las filas del contenido, no con sus cifras, y devuelve cada diferencia.
"""

import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Final, Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.recepcion.contenido import _Cerrado
from app.modules.reportes.contenido import (
    CodigoMovimiento,
    ContenidoDiario,
    EnvioNoDerivable,
    FilaMovimiento,
    FilaPendiente,
)


class Total(StrEnum):
    """Los totales del reporte que se cuentan por envíos."""

    RECIBIDOS = "RECIBIDOS"
    ENTREGADOS = "ENTREGADOS"
    CON_NOVEDAD = "CON_NOVEDAD"
    DEVUELTOS = "DEVUELTOS"
    PENDIENTES = "PENDIENTES"


class Situacion(StrEnum):
    SOLO_REPORTE = "SOLO_REPORTE"
    SOLO_RECONTEO = "SOLO_RECONTEO"
    #: El reporte no pudo leer su historia.
    NO_DERIVABLE = "NO_DERIVABLE"


class Diferencia(_Cerrado):
    """Sin datos personales: se guarda y la consola la muestra. `total` None solo en NO_DERIVABLE."""

    envio_id: uuid.UUID
    guia_lucg: str
    total: Total | None
    situacion: Situacion


class ResultadoReconteo(_Cerrado):
    estado: Literal["COINCIDE", "CON_DIFERENCIAS"]
    diferencias: list[Diferencia]


#: La fila de «Movimientos» que suma en cada total; los pendientes salen de su propia hoja.
_MOVIMIENTO: Final = MappingProxyType(
    {
        Total.RECIBIDOS: CodigoMovimiento.RECIBIDO,
        Total.ENTREGADOS: CodigoMovimiento.ENTREGADO,
        Total.CON_NOVEDAD: CodigoMovimiento.NOVEDAD,
        Total.DEVUELTOS: CodigoMovimiento.DEVUELTO,
    }
)


_CONTEO = text("""
with hechos as (
  select v.id, v.envio_id, v.bulto_id, v.tipo::text as tipo, v.hora_servidor,
    v.payload ->> 'estado_destino' as destino,
    case when v.tipo = 'DEVUELTO'
      -- Del recibo solo hay fecha: el final de ese día en Bogotá, con tope en la hora del servidor.
      then least((((v.payload ->> 'fecha_recibo')::date + 1)::timestamp at time zone 'America/Bogota')
        - interval '1 microsecond', v.hora_servidor)
      else coalesce(app.hora_efectiva(v), v.hora_servidor)
    end <= :cierre as ocurrido
  from app.eventos v
  where v.cuenta_id = :cuenta and v.hora_servidor <= :datos_hasta
    and (v.payload -> '_servidor' -> 'conflicto') is null
),
por_bulto as (
  select h.id, h.envio_id, b.id as bulto, h.tipo, h.hora_servidor, h.destino, h.ocurrido,
    h.tipo in ('INTENTO_EXITOSO', 'IMILE_ENTREGA')
      or (h.tipo = 'CORRECCION' and h.destino is not distinct from 'ENTREGADO') as entrega,
    case when h.tipo in ('RECEPCION_ESCANEO', 'IMILE_LLEGADA') then 'RECIBIDOS'
      when h.tipo = 'INTENTO_FALLIDO' then 'CON_NOVEDAD'
      when h.tipo = 'DEVUELTO' then 'DEVUELTOS' end as clase,
    h.hora_servidor >= :inicio_tramo and not exists (
      select 1 from app.reporte_diario_eventos i join app.reportes_diarios r on r.id = i.reporte_id
      where i.evento_id = h.id and r.dia <> :dia) as nuevo,
    coalesce(bool_or(h.tipo = 'IMILE_ENTREGA') over (
      partition by b.id order by h.hora_servidor, h.id
      rows between unbounded preceding and 1 preceding), false) as tras_entrega
  from hechos h
  join app.bultos b on b.envio_id = h.envio_id and (h.bulto_id is null or b.id = h.bulto_id)
),
marcados as (
  select *,
    ocurrido and tipo = 'CORRECCION' and destino is not null as correccion,
    ocurrido and (entrega or tipo in ('DEVUELTO', 'ENTREGA_TRANSPORTADOR_TERCERO', 'SINIESTRO', 'ANULADO')
      or coalesce(destino in
        ('DEVUELTO_REMITENTE', 'ENTREGADO_TRANSPORTADOR_TERCERO', 'SINIESTRADO', 'ANULADO'), false))
      as terminal,
    row_number() over (partition by bulto order by hora_servidor, id) as n
  from por_bulto
),
-- La época cambia con cada corrección.
en_epocas as (
  select *, count(*) filter (where correccion) over (partition by bulto order by n) as epoca
  from marcados
),
-- Vigente: la corrección, o lo primero que terminó el bulto en su época.
con_vigencia as (
  select *, correccion or (terminal and coalesce(count(*) filter (where terminal) over (
    partition by bulto, epoca order by n rows between unbounded preceding and 1 preceding), 0) = 0)
    as vigente
  from en_epocas
),
-- El tramo cambia con cada vigente que no es entrega: la primera entrega vigente es la primera del último.
en_tramos as (
  select *, count(*) filter (where vigente and not entrega) over (partition by bulto order by n) as tramo
  from con_vigencia
),
del_ultimo as (
  select *, max(tramo) over (partition by bulto) as ultimo from en_tramos
),
estado_bulto as (
  select envio_id, bulto, bool_or(ocurrido) as ocurrido,
    coalesce(bool_or(entrega) filter (where vigente and tramo = ultimo), false) as entregado,
    coalesce(bool_or(terminal) filter (where vigente and tramo = ultimo), false) as cerrado,
    (array_agg(nuevo order by n) filter (where vigente and tramo = ultimo and entrega))[1] as entrega_nueva
  from del_ultimo group by envio_id, bulto
),
envios as (
  select envio_id, bool_or(not cerrado) as pendiente,
    bool_and(entregado) and bool_or(entrega_nueva) as entrega_nueva
  from estado_bulto group by envio_id having bool_or(ocurrido)
),
-- Recibidos, novedades y devueltos: lo primero que movió el bulto después de cada evento. Cada movimiento
-- posterior vale 2·n, más 1 si es una corrección que deshace: el mínimo es el primero.
movidas as (
  select *,
    2 * n + coalesce(tipo = 'CORRECCION' and ocurrido and destino <> 'ENTREGADO', false)::int as marca,
    tipo not in ('RECAUDO_COBRADO', 'RECAUDO_LEGALIZADO', 'RECAUDO_GIRADO', 'CARGO_GENERADO',
      'RECEPCION_CERRADA', 'TRANSFERENCIA') as mueve
  from marcados
),
siguiente as (
  select clase, envio_id, ocurrido and nuevo as cuenta,
    -- La llegada de IMILE posterior a su entrega no movió el bulto: no hay nada que deshacer.
    not (tipo = 'IMILE_LLEGADA' and tras_entrega) as movio,
    case clase
      -- Marcar o quitar el daño no mueve el bulto: sigue recibido.
      when 'RECIBIDOS' then min(marca) filter (where mueve and clase is distinct from 'RECIBIDOS'
        and tipo <> 'DIFERENCIA_RECEPCION'
        and (tipo <> 'CORRECCION' or destino not in ('RECIBIDO_BODEGA', 'CON_DIFERENCIA_RECEPCION')))
        over despues
      when 'CON_NOVEDAD' then min(marca) filter (where mueve and clase is distinct from 'CON_NOVEDAD'
        and (tipo <> 'CORRECCION' or destino <> 'CON_NOVEDAD')) over despues
      when 'DEVUELTOS' then min(marca) filter (where mueve and clase is distinct from 'DEVUELTOS'
        and (tipo <> 'CORRECCION' or destino <> 'DEVUELTO_REMITENTE')) over despues
    end as primero
  from movidas
  window despues as (partition by bulto order by n rows between 1 following and unbounded following)
)
select clase as total, envio_id from siguiente
where clase is not null and cuenta and not (movio and coalesce(primero % 2 = 1, false))
union select 'ENTREGADOS', envio_id from envios where entrega_nueva
union select 'PENDIENTES', envio_id from envios where pendiente
""")

_GUIAS = text("select id, guia_lucg from app.envios where cuenta_id = :cuenta and id = any(:ids)")


@dataclass(frozen=True)
class Conteo(Mapping[Total, frozenset[uuid.UUID]]):
    """Los envíos de cada total y la guía LUCG de todos ellos, para nombrar las diferencias."""

    envios: Mapping[Total, frozenset[uuid.UUID]]
    guias: Mapping[uuid.UUID, str]

    def __getitem__(self, total: Total) -> frozenset[uuid.UUID]:
        return self.envios[total]

    def __iter__(self) -> Iterator[Total]:
        return iter(self.envios)

    def __len__(self) -> int:
        return len(self.envios)


def recontar(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    inicio_tramo: datetime,
    cierre: datetime,
    datos_hasta: datetime,
    dia: date,
) -> Conteo:
    """Los envíos de cada total del reporte de `dia`, contados desde los eventos. Lee con el contexto RLS de
    `s` y no escribe."""
    parametros = {
        "cuenta": cuenta_id,
        "inicio_tramo": inicio_tramo,
        "cierre": cierre,
        "datos_hasta": datos_hasta,
        "dia": dia,
    }
    envios: dict[Total, set[uuid.UUID]] = {t: set() for t in Total}
    for total, envio_id in s.execute(_CONTEO, parametros):
        envios[Total(total)].add(envio_id)
    ids = list(set().union(*envios.values()))
    guias = {i: guia for i, guia in s.execute(_GUIAS, {"cuenta": cuenta_id, "ids": ids})}
    return Conteo({t: frozenset(e) for t, e in envios.items()}, guias)


def comparar(contenido: ContenidoDiario, conteo: Conteo) -> ResultadoReconteo:
    """Las diferencias envío por envío, ordenadas por guía y total. Un envío que el reporte no pudo leer es
    una sola diferencia, cuente en los totales que cuente."""
    no_derivables = {f.envio_id for f in contenido.no_derivables}
    filas: list[FilaMovimiento | FilaPendiente | EnvioNoDerivable] = [
        *contenido.movimientos,
        *contenido.pendientes,
        *contenido.no_derivables,
    ]
    guias = dict(conteo.guias) | {f.envio_id: f.guia_lucg for f in filas}
    diferencias = [
        Diferencia(envio_id=i, guia_lucg=guias[i], total=None, situacion=Situacion.NO_DERIVABLE)
        for i in no_derivables
    ]
    for total in Total:
        if total is Total.PENDIENTES:
            reporte = {f.envio_id for f in contenido.pendientes}
        else:
            reporte = {f.envio_id for f in contenido.movimientos if f.movimiento is _MOVIMIENTO[total]}
        diferencias.extend(
            Diferencia(
                envio_id=i,
                guia_lucg=guias[i],
                total=total,
                situacion=Situacion.SOLO_REPORTE if i in reporte else Situacion.SOLO_RECONTEO,
            )
            for i in (reporte ^ conteo[total]) - no_derivables
        )
    orden = {t: n for n, t in enumerate(Total)}
    diferencias.sort(key=lambda d: (d.guia_lucg, -1 if d.total is None else orden[d.total], d.envio_id))
    return ResultadoReconteo(estado="CON_DIFERENCIAS" if diferencias else "COINCIDE", diferencias=diferencias)
