"""Lecturas de devoluciones (fase 4.1, D-05, D-07; ADR-035 §1 y §4): la lista «Por devolver», los motivos, las
cuentas y los lotes.

Qué está por devolver lo dice `envios.devolucion.RIGE`, el mismo criterio de la puerta de asignación. Solo
lectura, solo tablas internas y sin destinatario, teléfono ni la observación libre (bodega las consulta).

El estado de un lote se guarda hasta CON_SALIDA y se deriva después (`ESTADO_DERIVADO`): una entrega de IMILE
o un siniestro cambian los bultos sin pasar por el lote.
"""

import uuid
from typing import Any

from sqlalchemy import RowMapping, text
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
from app.modules.etiquetas.codigo import codigo_mostrado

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


# Columnas y uniones para `codigo_de`, sobre `app.bultos b`: como en `decisiones`, lo capturado se muestra con
# su etiqueta LUCG.
COLUMNAS_CODIGO = (
    " b.codigo, coalesce(rl.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
    " coalesce(rb.posicion, (select count(*) from app.bultos y where y.envio_id = b.envio_id"
    "   and (y.codigo, y.id) <= (b.codigo, b.id))) as posicion"
)
UNIONES_CODIGO = (
    " left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " left join app.relaciones rl on rl.id = rb.relacion_id"
)


def codigo_de(fila: Any, guia: str) -> str:
    """El código que ve la operación, de una fila con `COLUMNAS_CODIGO`."""
    return codigo_mostrado(fila.codigo, de_captura=fila.de_captura, guia=guia, posicion=fila.posicion)


# Por envío por devolver de la cuenta, cuántos bultos admiten hoy la devolución y cuántos de ellos están en
# el lote; `empezado` si el envío tiene cualquier bulto en el lote. Base del avance y de los faltantes.
_ENVIOS_DEL_LOTE = (
    "with lote as (select envio_id, bulto_id from app.lote_devolucion_bultos where lote_id = :l),"
    " envios as (select d.id as devolucion_id, d.envio_id, d.decidido_en, count(x.bulto_id) as en_lote,"
    "   count(*) as bultos, exists (select 1 from lote t where t.envio_id = d.envio_id) as empezado"
    "  from app.devoluciones d"
    "  join app.bultos b on b.envio_id = d.envio_id and b.estado::text = any(:admite)"
    "  left join lote x on x.bulto_id = b.id"
    "  where d.cuenta_id = :c and d.estado = 'POR_DEVOLVER'"
    "  group by d.id)"
)
_CIFRAS = text(
    _ENVIOS_DEL_LOTE  # noqa: S608 (constantes)
    + " select (select count(*) from lote) as en_lote,"
    " coalesce(sum(e.bultos - e.en_lote), 0) as por_escanear,"
    " count(*) filter (where e.empezado and e.en_lote < e.bultos) as envios_incompletos,"
    " count(*) filter (where not e.empezado) as envios_para_otro_lote from envios e"
)


def cifras(s: Session, lote_id: uuid.UUID, cuenta_id: uuid.UUID) -> RowMapping:
    """Las cifras de un lote abierto: `en_lote`, `por_escanear`, `envios_incompletos` y
    `envios_para_otro_lote`."""
    p = {"l": lote_id, "c": cuenta_id, **PARAMETROS_RIGE}
    return s.execute(_CIFRAS, p).mappings().one()
