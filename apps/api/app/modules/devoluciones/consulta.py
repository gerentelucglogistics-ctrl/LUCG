"""Lecturas de devoluciones (fase 4.1, D-05, D-07; ADR-035 §1 y §4): la lista «Por devolver», los motivos, las
cuentas y los lotes.

Qué está por devolver lo dice `envios.devolucion.RIGE`, el mismo criterio de la puerta de asignación. Solo
lectura, solo tablas internas y sin destinatario, teléfono ni la observación libre (bodega las consulta).

El estado de un lote se guarda hasta CON_SALIDA y se deriva después (`ESTADO_DERIVADO`): una entrega de IMILE
o un siniestro cambian los bultos sin pasar por el lote.
"""

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.devoluciones.decisiones import motivos_del_catalogo
from app.modules.devoluciones.errores import LoteNoEncontrado
from app.modules.devoluciones.esquemas import (
    CuentaPorDevolverOut,
    LoteDevolucionAbiertoOut,
    LoteResumenOut,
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


# --- lotes ------------------------------------------------------------------------------------------------

_SIN_PENDIENTE_EN_LOTE = (
    "not exists (select 1 from app.lote_devolucion_bultos x join app.bultos b on b.id = x.bulto_id"
    " where x.lote_id = l.id and b.estado = 'EN_DEVOLUCION')"
)
_CON_RECIBO = "exists (select 1 from app.recibos_devolucion r where r.lote_id = l.id)"
#: Estado que se muestra de `app.lotes_devolucion l`: el único lugar donde se deriva.
ESTADO_DERIVADO = (
    "case"
    " when l.estado not in ('CERRADO', 'LISTO_PARA_RECOGER', 'CON_SALIDA') then l.estado"
    f" when {_SIN_PENDIENTE_EN_LOTE}"
    f" then case when {_CON_RECIBO} then 'RECIBIDO' else 'SIN_RECIBO' end"
    f" when {_CON_RECIBO} then 'CON_DIFERENCIAS'"
    " else l.estado end"
)
# La lista y la ficha leen de aquí: el filtro compara la misma columna que se muestra.
_LOTES = (
    f" from (select l.*, {ESTADO_DERIVADO} as estado_derivado from app.lotes_devolucion l) l"  # noqa: S608
    " join app.cuentas c on c.id = l.cuenta_id"
)
_COLUMNAS_LOTE = (
    "select l.id, l.numero, l.cuenta_id, c.nombre as cuenta, l.estado_derivado as estado,"
    " l.referencia_aliado, l.abierto_en"
)
_RESUMEN = text(_COLUMNAS_LOTE + _LOTES + " where l.id = :l")


def resumen(s: Session, lote_id: uuid.UUID) -> LoteResumenOut:
    """Cabecera del lote con su estado derivado (404 si no existe)."""
    fila = s.execute(_RESUMEN, {"l": lote_id}).mappings().one_or_none()
    if fila is None:
        raise LoteNoEncontrado()
    return LoteResumenOut.model_validate(dict(fila))
