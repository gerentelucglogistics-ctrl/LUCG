"""Lecturas de devoluciones (fase 4.1, D-03, D-05, D-07, D-15; ADR-035 §1 y §4): la lista «Por devolver», los
motivos, las cuentas y los lotes con su avance, sus faltantes y sus bultos.

Qué está por devolver lo dice `envios.devolucion.RIGE`, el mismo criterio de la puerta de asignación. Solo
lectura, solo tablas internas y sin destinatario, teléfono ni la observación libre (bodega las consulta).

El estado de un lote se guarda hasta CON_SALIDA y se deriva después (`ESTADO_DERIVADO`): una entrega de IMILE
o un siniestro cambian los bultos sin pasar por el lote.
"""

import uuid
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import sentry_sdk
from sqlalchemy import Row, RowMapping, text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.modules.devoluciones.contenido import ContenidoActaDevolucion
from app.modules.devoluciones.decisiones import motivos_del_catalogo
from app.modules.devoluciones.errores import (
    IntegridadLote,
    LoteNoEncontrado,
    LoteSinActa,
    PdfEnProceso,
)
from app.modules.devoluciones.esquemas import (
    AccionLote,
    ActaLoteOut,
    AvanceLoteOut,
    BultoImpedimentoOut,
    BultoLoteOut,
    CorreoLoteOut,
    CuentaPorDevolverOut,
    DiferenciaLoteOut,
    EstadoLote,
    FaltanteLoteOut,
    LoteDetalleOut,
    LoteDevolucionAbiertoOut,
    LoteFilaOut,
    LoteResumenOut,
    MarcaBulto,
    MotivoFiltroOut,
    PaginaBultosLote,
    PaginaFaltantesLote,
    PaginaLotes,
    PaginaPorDevolver,
    PorDevolverOut,
    RazonCierreOut,
    ReciboLoteOut,
    SalidaLoteOut,
)
from app.modules.envios.devolucion import PARAMETROS_RIGE, RIGE, acciones_devolucion
from app.modules.envios.estados import EstadoOperativo
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.recepcion.contenido import huella
from app.modules.recepcion.notificaciones import destinatarios

_MOTIVO = (
    " left join app.causas_novedad cn on cn.codigo = d.causa_codigo"
    " left join app.motivos_devolucion m on m.codigo = d.motivo_codigo"
)
# La menor referencia externa del envío de `d`; la de captura es un id interno y no se muestra.
_REFERENCIA = (
    " (select min(r.valor) from app.referencias_externas r"
    "   where r.envio_id = d.envio_id and r.tipo <> 'captura') as referencia,"
)
_FILTROS = (
    f" where {RIGE}"
    " and (cast(:cuenta as uuid) is null or d.cuenta_id = :cuenta)"
    " and (cast(:origen as text) is null"
    "   or (d.motivo_origen = :origen and coalesce(d.causa_codigo, d.motivo_codigo) = :codigo))"
)
_TOTAL = text("select count(*) from app.devoluciones d" + _FILTROS)  # noqa: S608 (constantes)
# Un envío tiene a lo sumo un lote abierto con sus bultos (uno por cuenta).
_PAGINA = text(
    "select d.envio_id, e.guia_lucg as guia, d.cuenta_id, c.nombre as cuenta,"  # noqa: S608 (constantes)
    " e.estado_operativo::text as estado_operativo, coalesce(cn.nombre, m.nombre) as motivo,"
    " u.nombre as decidido_por_nombre, d.decidido_en," + _REFERENCIA + " (select count(*) from app.bultos x"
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
#: Estados en los que el lote ya no admite cambios.
ESTADOS_TERMINADOS: frozenset[EstadoLote] = frozenset({"RECIBIDO", "SIN_RECIBO", "ANULADO"})
#: Estados en los que el lote salió y le quedan bultos sin recibir.
ESTADOS_POR_RECIBIR: frozenset[EstadoLote] = frozenset({"CON_SALIDA", "CON_DIFERENCIAS"})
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
    " (select count(distinct envio_id) from lote) as envios,"
    " coalesce(sum(e.bultos - e.en_lote), 0) as por_escanear,"
    " count(*) filter (where e.empezado and e.en_lote < e.bultos) as envios_incompletos,"
    " count(*) filter (where not e.empezado) as envios_para_otro_lote from envios e"
)


def cifras(s: Session, lote_id: uuid.UUID, cuenta_id: uuid.UUID) -> RowMapping:
    """Las cifras de un lote abierto: `en_lote`, sus `envios`, `por_escanear`, `envios_incompletos` y
    `envios_para_otro_lote`."""
    p = {"l": lote_id, "c": cuenta_id, **PARAMETROS_RIGE}
    return s.execute(_CIFRAS, p).mappings().one()


# Faltantes: los envíos a medias (con algún bulto dentro) primero.
_TOTAL_FALTANTES = text(_ENVIOS_DEL_LOTE + " select count(*) from envios f where f.en_lote < f.bultos")  # noqa: S608
_FALTANTES = text(
    _ENVIOS_DEL_LOTE  # noqa: S608 (constantes)
    + " select d.envio_id, e.guia_lucg as guia,"
    + _REFERENCIA
    + " coalesce(cn.nombre, m.nombre) as motivo, f.en_lote, f.bultos, f.empezado as incompleto"
    " from envios f join app.devoluciones d on d.id = f.devolucion_id"
    " join app.envios e on e.id = f.envio_id" + _MOTIVO + " where f.en_lote < f.bultos"
    " order by f.empezado desc, f.decidido_en, e.guia_lucg offset :pos limit :lim"
)
# Los que faltan de los envíos a medias: con ellos el lote no se cierra (D-03).
_SIN_ESCANEAR = text(
    _ENVIOS_DEL_LOTE  # noqa: S608 (constantes)
    + " select b.id as bulto_id, e.guia_lucg as guia,"
    + COLUMNAS_CODIGO
    + " from envios f join app.envios e on e.id = f.envio_id"
    " join app.bultos b on b.envio_id = f.envio_id and b.estado::text = any(:admite)"
    + UNIONES_CODIGO
    + " where f.empezado and not exists (select 1 from lote t where t.bulto_id = b.id)"
    " order by e.guia_lucg, b.codigo, b.id"
)
# Ya no puede ir: el bulto dejó de admitir la devolución, su decisión no está vigente o algo no es de la
# cuenta del lote (lo impide la lectura; la base no lo comprueba, T-4.1-24).
_CAMBIO = (
    "(b.estado::text <> all(:admite) or d.estado <> 'POR_DEVOLVER'"
    " or b.envio_id <> x.envio_id or d.envio_id <> x.envio_id"
    " or exists (select 1 from app.lotes_devolucion l where l.id = x.lote_id"
    "   and (e.cuenta_id <> l.cuenta_id or b.cuenta_id <> l.cuenta_id or d.cuenta_id <> l.cuenta_id)))"
)
_BULTOS_LOTE = text(
    "select x.bulto_id, x.envio_id, e.guia_lucg as guia,"  # noqa: S608 (constantes)
    + _REFERENCIA
    + " b.estado::text as estado_operativo, coalesce(cn.nombre, m.nombre) as motivo,"
    " u.nombre as leido_por_nombre, x.leido_en,"
    " b.estado = 'ENTREGADO' and exists (select 1 from app.eventos v where v.envio_id = x.envio_id"
    "   and v.tipo = 'IMILE_ENTREGA' and (v.bulto_id is null or v.bulto_id = x.bulto_id)) as por_imile,"
    + COLUMNAS_CODIGO
    + " from app.lote_devolucion_bultos x"
    " join app.bultos b on b.id = x.bulto_id"
    " join app.envios e on e.id = x.envio_id"
    " join app.devoluciones d on d.id = x.devolucion_id"
    + _MOTIVO
    + " left join app.usuarios u on u.id = x.leido_por"
    + UNIONES_CODIGO
    + " where x.lote_id = :l and (not :solo_cambiados or "
    + _CAMBIO
    + ") order by e.guia_lucg, b.codigo, b.id offset :pos limit :lim"
)
# Lo que el acta y los eventos llevan de cada bulto; el motivo, sin describir.
_BULTOS_ACTA = text(
    "select x.bulto_id, x.envio_id, e.guia_lucg as guia,"  # noqa: S608 (constantes)
    + _REFERENCIA
    + " d.motivo_origen, coalesce(cn.codigo, m.codigo) as motivo_codigo,"
    " coalesce(cn.nombre, m.nombre) as motivo_nombre, coalesce(cn.alias, '{}') as motivo_alias,"
    + COLUMNAS_CODIGO
    + " from app.lote_devolucion_bultos x"
    " join app.bultos b on b.id = x.bulto_id"
    " join app.envios e on e.id = x.envio_id"
    " join app.devoluciones d on d.id = x.devolucion_id"
    + _MOTIVO
    + UNIONES_CODIGO
    + " where x.lote_id = :l order by x.envio_id, b.codigo, b.id"
)
_TOTAL_BULTOS = text("select count(*) from app.lote_devolucion_bultos where lote_id = :l")
_FILTRO_LOTES = (
    " where (cast(:cuenta as uuid) is null or l.cuenta_id = :cuenta)"
    " and (cast(:estado as text) is null or l.estado_derivado = :estado)"
)
_TOTAL_LOTES = text("select count(*)" + _LOTES + _FILTRO_LOTES)
_PAGINA_LOTES = text(
    _COLUMNAS_LOTE  # noqa: S608 (constantes)
    + ", l.cerrado_en, l.salida_en,"
    " (select count(*) from app.lote_devolucion_bultos x where x.lote_id = l.id) as bultos,"
    " case when l.estado_derivado = 'CON_DIFERENCIAS' then"
    "   (select count(*) from app.lote_devolucion_bultos x join app.bultos b on b.id = x.bulto_id"
    "     where x.lote_id = l.id and b.estado = 'EN_DEVOLUCION')"
    " else 0 end as diferencias"
    + _LOTES
    + _FILTRO_LOTES
    + " order by l.creado_en desc, l.numero desc offset :pos limit :lim"
)
_FICHA = text(
    _COLUMNAS_LOTE + ", u.nombre as abierto_por_nombre, l.cerrado_en, l.anulado_en, l.motivo_anulacion,"
    " l.contenido, l.huella, uc.nombre as cerrada_por_nombre, l.pdf_sha256 is not null as pdf_listo,"
    " l.modalidad, l.transportador, l.placa, l.guia_transportador, l.listo_en, l.salida_en,"
    " us.nombre as registrada_por_nombre" + _LOTES + " left join app.usuarios u on u.id = l.abierto_por"
    " left join app.usuarios uc on uc.id = l.cerrado_por"
    " left join app.usuarios us on us.id = l.salida_registrada_por where l.id = :l"
)
# La enviada o la pendiente, si la hay: solo se crea otra cuando todas fallaron.
_CORREO = text(
    "select estado, enviada_en, codigo_error, cardinality(destinatarios) as destinatarios"
    " from app.notificaciones where lote_devolucion_id = :l"
    " order by estado = 'FALLIDA', creado_en desc, id desc limit 1"
)
_RECIBOS = text(
    "select r.id, r.registrado_en, r.recibio_nombre, r.fecha_recibo,"
    " (select count(*) from app.recibo_devolucion_bultos b where b.recibo_id = r.id) as bultos"
    " from app.recibos_devolucion r where r.lote_id = :l order by r.registrado_en, r.id"
)
_CONGELADA = text("select contenido, huella, referencia_aliado from app.lotes_devolucion where id = :l")
_PDF = text("select contenido is not null as cerrado, pdf_ruta from app.lotes_devolucion where id = :l")
#: Vigencia de la URL firmada del PDF del acta (T-4.1-28).
SEGUNDOS_URL_PDF = 300


def listar_lotes(
    s: Session, *, cuenta_id: uuid.UUID | None, estado: EstadoLote | None, posicion: int, limite: int
) -> PaginaLotes:
    """Lotes, el más reciente primero; `estado` es el que se muestra, derivado incluido."""
    p = {"cuenta": cuenta_id, "estado": estado}
    total = s.execute(_TOTAL_LOTES, p).scalar_one()
    filas = s.execute(_PAGINA_LOTES, {**p, "pos": posicion, "lim": limite}).mappings()
    items = [LoteFilaOut.model_validate(dict(f)) for f in filas]
    return PaginaLotes(total=total, posicion=posicion, limite=limite, items=items)


def bultos_del_lote(
    s: Session,
    lote_id: uuid.UUID,
    estado: EstadoLote,
    *,
    solo_cambiados: bool = False,
    posicion: int = 0,
    limite: int | None = None,
) -> list[BultoLoteOut]:
    """Los bultos de un lote que se muestra como `estado`; sin `limite`, todos."""
    p = {
        "l": lote_id,
        "solo_cambiados": solo_cambiados,
        "pos": posicion,
        "lim": limite,
        **PARAMETROS_RIGE,
    }
    salida = []
    for f in s.execute(_BULTOS_LOTE, p):
        marcas: list[MarcaBulto] = []
        if estado == "CON_DIFERENCIAS" and f.estado_operativo == "EN_DEVOLUCION":
            marcas.append("DIFERENCIA")
        if f.por_imile:
            marcas.append("ENTREGADO_POR_IMILE")
        # Con diferencias, la acción va en ellas y no en la lista de bultos (`detalle`).
        siniestrable = estado == "CON_SALIDA" and f.estado_operativo == "EN_DEVOLUCION"
        salida.append(
            BultoLoteOut(
                bulto_id=f.bulto_id,
                envio_id=f.envio_id,
                guia=f.guia,
                referencia=f.referencia,
                codigo_mostrado=codigo_de(f, f.guia),
                estado_operativo=f.estado_operativo,
                motivo=f.motivo,
                leido_por_nombre=f.leido_por_nombre,
                leido_en=f.leido_en,
                marcas=marcas,
                acciones=["DECLARAR_SINIESTRO"] if siniestrable else [],
            )
        )
    return salida


def listar_bultos(s: Session, lote_id: uuid.UUID, *, posicion: int, limite: int) -> PaginaBultosLote:
    """Los bultos del lote, por guía (404 si el lote no existe)."""
    estado = resumen(s, lote_id).estado
    total = s.execute(_TOTAL_BULTOS, {"l": lote_id}).scalar_one()
    items = bultos_del_lote(s, lote_id, estado, posicion=posicion, limite=limite)
    return PaginaBultosLote(total=total, posicion=posicion, limite=limite, items=items)


def bultos_por_confirmar(s: Session, lote_id: uuid.UUID) -> list[BultoLoteOut]:
    """Todos los bultos que todavía puede traer un recibo, sin paginar (el tope del lote los acota); ninguno
    si el lote no ha salido (404 si no existe)."""
    estado = resumen(s, lote_id).estado
    return pendientes(bultos_del_lote(s, lote_id, estado)) if estado in ESTADOS_POR_RECIBIR else []


def pendientes(bultos: Iterable[BultoLoteOut]) -> list[BultoLoteOut]:
    """Los que siguen EN_DEVOLUCION. Pura."""
    return [b for b in bultos if b.estado_operativo is EstadoOperativo.EN_DEVOLUCION]


def recibos_del_lote(s: Session, lote_id: uuid.UUID, *, ve_quien_recibio: bool) -> list[ReciboLoteOut]:
    """Los recibos, el primero antes. El nombre y la fecha, solo si quien consulta puede verlos (T-4.1-37)."""
    recibos = [ReciboLoteOut.model_validate(dict(f)) for f in s.execute(_RECIBOS, {"l": lote_id}).mappings()]
    if ve_quien_recibio:
        return recibos
    return [r.model_copy(update={"recibio_nombre": None, "fecha_recibo": None}) for r in recibos]


def listar_faltantes(s: Session, lote_id: uuid.UUID, *, posicion: int, limite: int) -> PaginaFaltantesLote:
    """Envíos con bultos por escanear de un lote abierto, incompletos primero; en los demás estados, ninguno
    (404 si el lote no existe)."""
    lote = resumen(s, lote_id)
    if lote.estado != "ABIERTO":
        return PaginaFaltantesLote(total=0, posicion=posicion, limite=limite, items=[])
    p = {"l": lote_id, "c": lote.cuenta_id, **PARAMETROS_RIGE}
    total = s.execute(_TOTAL_FALTANTES, p).scalar_one()
    filas = s.execute(_FALTANTES, {**p, "pos": posicion, "lim": limite}).mappings()
    items = [FaltanteLoteOut.model_validate(dict(f)) for f in filas]
    return PaginaFaltantesLote(total=total, posicion=posicion, limite=limite, items=items)


def razones_cierre(en_lote: int, incompletos: int, cambiaron: int) -> list[RazonCierreOut]:
    """Por qué un lote abierto no se puede cerrar, con su cantidad. Pura."""
    if en_lote == 0:
        return [RazonCierreOut(codigo="VACIO", cantidad=0)]
    razones = []
    if incompletos:
        razones.append(RazonCierreOut(codigo="INCOMPLETOS", cantidad=incompletos))
    if cambiaron:
        razones.append(RazonCierreOut(codigo="CAMBIARON", cantidad=cambiaron))
    return razones


def impedimentos(s: Session, lote_id: uuid.UUID, cuenta_id: uuid.UUID) -> list[BultoImpedimentoOut]:
    """Los bultos detrás de CAMBIARON e INCOMPLETOS, con la misma regla de la ficha; ninguno si el lote se
    puede cerrar (que tenga bultos lo dicen las cifras)."""
    salida = [
        BultoImpedimentoOut(
            bulto_id=b.bulto_id, guia=b.guia, codigo_mostrado=b.codigo_mostrado, razon="CAMBIO"
        )
        for b in bultos_del_lote(s, lote_id, "ABIERTO", solo_cambiados=True)
    ]
    for f in s.execute(_SIN_ESCANEAR, {"l": lote_id, "c": cuenta_id, **PARAMETROS_RIGE}):
        codigo = codigo_de(f, f.guia)
        salida.append(
            BultoImpedimentoOut(
                bulto_id=f.bulto_id, guia=f.guia, codigo_mostrado=codigo, razon="POR_ESCANEAR"
            )
        )
    return salida


def bultos_del_acta(s: Session, lote_id: uuid.UUID) -> Sequence[Row[Any]]:
    """Los bultos del lote con lo que congelan el acta y los eventos, por envío."""
    return s.execute(_BULTOS_ACTA, {"l": lote_id}).all()


def verificar_huella(lote_id: uuid.UUID, contenido: Mapping[str, Any], guardada: str) -> None:
    """Si la huella recalculada del contenido congelado no es la guardada, aviso sin valores y 500
    INTEGRIDAD_LOTE."""
    if huella(contenido) != guardada:
        sentry_sdk.capture_message(
            "devoluciones: huella de lote no coincide", level="error", tags={"lote_id": str(lote_id)}
        )
        raise IntegridadLote()


def acta_congelada(s: Session, lote_id: uuid.UUID) -> RowMapping:
    """`contenido` (verificado contra su huella) y `referencia_aliado` de un lote cerrado (404; 409
    LOTE_SIN_ACTA)."""
    fila = s.execute(_CONGELADA, {"l": lote_id}).mappings().one_or_none()
    if fila is None:
        raise LoteNoEncontrado()
    if fila["contenido"] is None:
        raise LoteSinActa()
    verificar_huella(lote_id, fila["contenido"], fila["huella"])
    return fila


def url_pdf(s: Session, lote_id: uuid.UUID) -> str:
    """URL firmada (300 s) del PDF del acta en el bucket privado (404; 409 LOTE_SIN_ACTA si el lote no se
    cerró y PDF_EN_PROCESO si el job aún no lo generó)."""
    fila = s.execute(_PDF, {"l": lote_id}).one_or_none()
    if fila is None:
        raise LoteNoEncontrado()
    if not fila.cerrado:
        raise LoteSinActa()
    if fila.pdf_ruta is None:
        raise PdfEnProceso()
    return storage.firmar_lectura(get_settings().storage_bucket_actas, fila.pdf_ruta, SEGUNDOS_URL_PDF)


def _acta(lote_id: uuid.UUID, fila: RowMapping) -> ActaLoteOut | None:
    """El acta de un lote que ya se cerró, o None (500 INTEGRIDAD_LOTE)."""
    if fila["contenido"] is None:
        return None
    verificar_huella(lote_id, fila["contenido"], fila["huella"])
    contenido = ContenidoActaDevolucion.model_validate(fila["contenido"])
    return ActaLoteOut(
        numero=contenido.numero,
        cerrada_en=contenido.cerrada_en,
        cerrada_por_nombre=fila["cerrada_por_nombre"],
        envios=contenido.totales.envios,
        bultos=contenido.totales.bultos,
        huella=fila["huella"],
    )


def acciones_del_lote(estado: EstadoLote, *, correo_fallido: bool = False) -> list[AccionLote]:
    """Lo que la consola puede ofrecer (regla 5) según el estado que se muestra y si su correo falló. Pura."""
    if estado == "ABIERTO":
        return ["ESCANEAR", "CERRAR", "ANULAR", "EDITAR_REFERENCIA"]
    acciones: list[AccionLote] = []
    if estado in ("CERRADO", "LISTO_PARA_RECOGER"):
        acciones.append("REGISTRAR_SALIDA")
    if estado in ESTADOS_POR_RECIBIR:
        acciones.append("CONFIRMAR_RECIBO")
    if correo_fallido:
        acciones.append("REENVIAR_CORREO")
    if estado not in ESTADOS_TERMINADOS:
        acciones.append("EDITAR_REFERENCIA")
    return acciones


def _correo(s: Session, lote_id: uuid.UUID, cuenta_id: uuid.UUID) -> CorreoLoteOut | None:
    fila = s.execute(_CORREO, {"l": lote_id}).mappings().one_or_none()
    if fila is None:
        return None
    sin_correos = fila["estado"] == "FALLIDA" and not destinatarios(s, cuenta_id)
    return CorreoLoteOut.model_validate({**fila, "sin_correos": sin_correos})


def detalle(s: Session, lote_id: uuid.UUID, *, ve_quien_recibio: bool) -> LoteDetalleOut:
    """La ficha del lote con su avance y lo que impide cerrarlo, o su acta, sus recibos y sus diferencias (404
    si no existe; 500 INTEGRIDAD_LOTE si el acta no coincide con su huella)."""
    fila = s.execute(_FICHA, {"l": lote_id}).mappings().one_or_none()
    if fila is None:
        raise LoteNoEncontrado()
    estado: EstadoLote = fila["estado"]
    cambiaron: list[BultoLoteOut] = []
    razones: list[RazonCierreOut] = []
    recibos: list[ReciboLoteOut] = []
    diferencias: list[DiferenciaLoteOut] = []
    por_imile: list[BultoLoteOut] = []
    para_otro = 0
    if estado == "ABIERTO":
        c = cifras(s, lote_id, fila["cuenta_id"])
        avance = AvanceLoteOut.model_validate(dict(c))
        envios, para_otro = c["envios"], c["envios_para_otro_lote"]
        cambiaron = bultos_del_lote(s, lote_id, estado, solo_cambiados=True)
        razones = razones_cierre(avance.en_lote, avance.envios_incompletos, len(cambiaron))
    else:
        bultos = bultos_del_lote(s, lote_id, estado)
        envios = len({b.envio_id for b in bultos})
        avance = AvanceLoteOut(en_lote=len(bultos), por_escanear=0, envios_incompletos=0)
        recibos = recibos_del_lote(s, lote_id, ve_quien_recibio=ve_quien_recibio)
        por_imile = [b for b in bultos if "ENTREGADO_POR_IMILE" in b.marcas]
        if estado == "CON_DIFERENCIAS":
            propios = {"desde": recibos[0].registrado_en, "acciones": ["DECLARAR_SINIESTRO"]}
            diferencias = [DiferenciaLoteOut(**{**dict(b), **propios}) for b in pendientes(bultos)]
    correo = _correo(s, lote_id, fila["cuenta_id"])
    return LoteDetalleOut(
        **fila,
        envios=envios,
        avance=avance,
        puede_cerrar=estado == "ABIERTO" and not razones,
        razones=razones,
        cambiaron=cambiaron,
        envios_para_otro_lote=para_otro,
        acta=_acta(lote_id, fila),
        salida=None if fila["modalidad"] is None else SalidaLoteOut.model_validate(dict(fila)),
        correo=correo,
        recibos=recibos,
        diferencias=diferencias,
        entregados_por_imile=por_imile,
        acciones_permitidas=acciones_del_lote(
            estado, correo_fallido=correo is not None and correo.estado == "FALLIDA"
        ),
    )
