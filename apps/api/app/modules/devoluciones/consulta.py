"""Lecturas de la pestaña «Por devolver» (fase 4.1, D-05; ADR-035 §1): la lista, los motivos y las cuentas.

Qué está por devolver lo dice `envios.devolucion.RIGE`, el mismo criterio de la puerta de asignación. Solo
lectura, solo tablas internas y sin destinatario, teléfono ni la observación libre (bodega las consulta).
"""

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.devoluciones.decisiones import motivos_del_catalogo
from app.modules.devoluciones.esquemas import (
    CuentaPorDevolverOut,
    LoteDevolucionAbiertoOut,
    MotivoFiltroOut,
    PaginaPorDevolver,
    PorDevolverOut,
)
from app.modules.envios.devolucion import PARAMETROS_RIGE, RIGE, acciones_devolucion

_MOTIVO = (
    " left join app.causas_novedad cn on cn.codigo = d.causa_codigo"
    " left join app.motivos_devolucion m on m.codigo = d.motivo_codigo"
)
_FILTROS = (
    f" where {RIGE}"
    " and (cast(:cuenta as uuid) is null or d.cuenta_id = :cuenta)"
    " and (cast(:origen as text) is null"
    "   or (d.motivo_origen = :origen and coalesce(d.causa_codigo, d.motivo_codigo) = :codigo))"
)
_TOTAL = text("select count(*) from app.devoluciones d" + _FILTROS)  # noqa: S608 (constantes)
# Un envío tiene a lo sumo un lote abierto con sus bultos (uno por cuenta). La referencia de captura es un id
# interno: no se muestra.
_PAGINA = text(
    "select d.envio_id, e.guia_lucg as guia, d.cuenta_id, c.nombre as cuenta,"  # noqa: S608 (constantes)
    " e.estado_operativo::text as estado_operativo, coalesce(cn.nombre, m.nombre) as motivo,"
    " u.nombre as decidido_por_nombre, d.decidido_en,"
    " (select min(r.valor) from app.referencias_externas r"
    "   where r.envio_id = d.envio_id and r.tipo <> 'captura') as referencia,"
    " (select count(*) from app.bultos x"
    "   where x.envio_id = d.envio_id and x.estado::text = any(:admite)) as bultos,"
    " l.id as lote_id, l.numero as lote_numero"
    " from app.devoluciones d"
    " join app.envios e on e.id = d.envio_id"
    " join app.cuentas c on c.id = d.cuenta_id"
    + _MOTIVO
    + " left join app.usuarios u on u.id = d.decidido_por"
    " left join lateral (select a.id, a.numero from app.lote_devolucion_bultos y"
    "   join app.lotes_devolucion a on a.id = y.lote_id and a.estado = 'ABIERTO'"
    "   where y.devolucion_id = d.id limit 1) l on true"
    + _FILTROS
    + " order by d.decidido_en, e.guia_lucg offset :pos limit :lim"
)
# `distinct` sobre origen y código: OTRO existe como causa y como motivo del catálogo.
_EN_USO = text(
    "select distinct coalesce(cn.codigo, m.codigo) as codigo, coalesce(cn.nombre, m.nombre) as nombre,"  # noqa: S608 (constantes)
    " coalesce(m.exige_observacion, false) as exige_observacion,"
    " d.motivo_origen || ':' || coalesce(cn.codigo, m.codigo) as valor"
    " from app.devoluciones d" + _MOTIVO + f" where {RIGE} order by nombre, valor"
)
_CUENTAS = text(
    "select c.id, c.nombre, count(d.id) as envios_por_devolver from app.cuentas c"  # noqa: S608 (constantes)
    f" left join app.devoluciones d on d.cuenta_id = c.id and {RIGE}"
    " where d.id is not null or (:con_lotes"
    "   and exists (select 1 from app.lotes_devolucion l where l.cuenta_id = c.id))"
    " group by c.id, c.nombre order by c.nombre, c.id"
)


def listar_por_devolver(
    s: Session, *, cuenta_id: uuid.UUID | None, motivo: str | None, posicion: int, limite: int
) -> PaginaPorDevolver:
    """Envíos por devolver, el decidido antes primero; cada filtro aplica solo si viene. `motivo` es
    «ORIGEN:CODIGO», ya validado."""
    origen, _, codigo = (motivo or "").partition(":")
    p = {**PARAMETROS_RIGE, "cuenta": cuenta_id, "origen": origen or None, "codigo": codigo or None}
    total = s.execute(_TOTAL, p).scalar_one()
    filas = s.execute(_PAGINA, {**p, "pos": posicion, "lim": limite}).mappings()
    items = []
    for f in filas:
        datos = dict(f)
        lote_id, numero = datos.pop("lote_id"), datos.pop("lote_numero")
        items.append(
            PorDevolverOut(
                **datos,
                lote=None if lote_id is None else LoteDevolucionAbiertoOut(id=lote_id, numero=numero),
                acciones_devolucion=acciones_devolucion((), True),
            )
        )
    return PaginaPorDevolver(total=total, posicion=posicion, limite=limite, items=items)


def listar_motivos(s: Session, *, en_uso: bool) -> list[MotivoFiltroOut]:
    """El catálogo activo o, con `en_uso`, los motivos de los envíos por devolver, causas incluidas."""
    if en_uso:
        filas = s.execute(_EN_USO, PARAMETROS_RIGE).mappings()
        return [MotivoFiltroOut.model_validate(dict(f)) for f in filas]
    return [MotivoFiltroOut(**m.model_dump(), valor=f"CATALOGO:{m.codigo}") for m in motivos_del_catalogo(s)]


def listar_cuentas(s: Session, *, con_lotes: bool) -> list[CuentaPorDevolverOut]:
    """Cuentas con envíos por devolver y su conteo; con `con_lotes`, también las que tienen lotes."""
    filas = s.execute(_CUENTAS, {**PARAMETROS_RIGE, "con_lotes": con_lotes}).mappings()
    return [CuentaPorDevolverOut.model_validate(dict(f)) for f in filas]
