"""Reporte del conteo al cierre: lógico, grupos y «se movió durante el conteo» (D-07, D-09, D-11; ADR-028 §6).

`calcular_reporte` corre en la transacción del cierre, con la cabecera ya tomada FOR UPDATE:

- Lógico al cierre (D-09): bultos en `EN_INVENTARIO` con custodia BODEGA de la bodega del conteo (custodia_id
  nulo = bodega principal, Pitfall 1), filtrados por cuenta o por zona efectiva (la del envío o, si es nula,
  la única zona activa de su municipio, Pitfall 6).
- Grupos (D-07, D-11): PRESENTE (leído y en el lógico), NO_ENCONTRADO (en el lógico, no leído, sin moverse),
  FUERA_DE_INVENTARIO (leído, fuera del lógico y de la bodega, sin moverse; estado y custodia actuales),
  MOVIDO, NO_IDENTIFICADO (lecturas NO_IDENTIFICADO y AMBIGUO por código, con las veces) y FUERA_DEL_FILTRO
  (leído, en la bodega, de otra cuenta o zona: informativo, Pitfall 10).
- MOVIDO: un candidato (no encontrado, fuera de inventario o saliente) cuya pertenencia al grupo de la bodega
  cambió con algún evento en [abierto_en, cerrado_en]. `EVENTOS_QUE_MUEVEN_INVENTARIO` solo prefiltra los
  envíos; la decisión es por bulto re-aplicando los eventos del envío con `aplicar_envio` (`bultos_movidos`).
  Un BLOQUEADO desde RECIBIDO_BODEGA o una CORRECCION solo de zona no cambian la pertenencia: el faltante
  sigue visible. Saliente: bulto no leído, fuera del lógico al cierre, de un envío del filtro con un evento
  que mueve inventario en la ventana; si no cambió de pertenencia en la ventana no aparece en ningún grupo.

Sin datos de la persona que recibe el envío. Solo lecturas: nunca escribe.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

import sentry_sdk
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.envios.derivacion import EstadoBulto, EventoAplicable, aplicar_envio, inicial_envio
from app.modules.envios.estados import (
    EN_INVENTARIO,
    EVENTOS_QUE_MUEVEN_INVENTARIO,
    ActorTipo,
    TipoCustodia,
    TipoEvento,
)
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.inventario.contenido import GRUPOS, ContenidoConteo, GrupoConteo, RenglonConteo
from app.modules.recepcion.lecturas import bodega_principal

_EN_INVENTARIO = sorted(e.value for e in EN_INVENTARIO)
_TIPOS_QUE_MUEVEN = sorted(t.value for t in EVENTOS_QUE_MUEVEN_INVENTARIO)

# --- SQL ------------------------------------------------------------------------------------------------

# Zona efectiva: la del envío o, si es nula, la única zona activa de su municipio (Pitfall 6).
_ZONA_EFECTIVA = (
    "coalesce(e.zona_id, (select (array_agg(z.id))[1] from app.zonas z"
    " where z.municipio_codigo = e.municipio_codigo and z.activo having count(*) = 1))"
)
# En el grupo de la bodega del conteo (Pitfall 1: custodia_id nulo = bodega principal).
_EN_BODEGA = (
    "(b.estado::text = any(:en_inventario) and b.custodia_tipo::text = 'BODEGA'"
    " and coalesce(b.custodia_id, cast(:principal as uuid)) = :bodega)"
)
_EN_FILTRO = (
    "((cast(:cuenta as uuid) is null or e.cuenta_id = :cuenta)"
    f" and (cast(:zona as uuid) is null or {_ZONA_EFECTIVA} = :zona))"
)
_LOGICO = text(
    "select b.id from app.bultos b join app.envios e on e.id = b.envio_id"  # noqa: S608 (constantes)
    f" where {_EN_BODEGA} and {_EN_FILTRO}"
)
# Datos de presentación de los bultos (código como en recepcion/lecturas.py, sin datos del destinatario).
_BULTOS = text(
    "select b.id as bulto_id, b.envio_id, e.cuenta_id, cu.nombre as cuenta, e.guia_lucg, b.codigo,"  # noqa: S608 (constantes)
    " b.estado::text as estado, b.custodia_tipo::text as custodia_tipo, b.custodia_id, zn.nombre as zona,"
    f" {_EN_BODEGA} as en_bodega,"
    " coalesce(r.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
    " coalesce(rb.posicion, (select count(*) from app.bultos x where x.envio_id = b.envio_id"
    "   and (x.codigo, x.id) <= (b.codigo, b.id))) as posicion"
    " from app.bultos b join app.envios e on e.id = b.envio_id join app.cuentas cu on cu.id = e.cuenta_id"
    f" left join app.zonas zn on zn.id = {_ZONA_EFECTIVA}"
    " left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " left join app.relaciones r on r.id = rb.relacion_id"
    " where b.id = any(:ids)"
)
_LECTURAS = text("select bulto_id, resultado, codigo_leido from app.conteo_lecturas where conteo_id = :c")
# Prefiltro de movidos: envíos con un evento que puede mover inventario en la ventana, de un candidato o del
# filtro del conteo. `en_filtro` decide si sus bultos no leídos pueden ser salientes.
_ENVIOS_CON_MOVIMIENTO = text(
    f"select distinct x.envio_id, {_EN_FILTRO} as en_filtro"  # noqa: S608 (constantes)
    " from app.eventos x join app.envios e on e.id = x.envio_id"
    " where x.hora_servidor between :desde and :hasta and x.tipo::text = any(:tipos)"
    f" and (x.envio_id = any(:candidatos) or {_EN_FILTRO})"
)
# Lo que necesita la re-aplicación (los mismos campos que `custodia._DATOS`), en el orden de la derivación.
_MONTOS = text("select id, monto_recaudo from app.envios where id = any(:ids)")
_BULTOS_DE = text(
    "select envio_id, id, codigo from app.bultos where envio_id = any(:ids) order by codigo, id"
)
_EVENTOS_DE = text(
    "select envio_id, id, tipo::text as tipo, actor_tipo::text as actor_tipo, actor_id, bulto_id,"
    " hora_servidor, ubicacion_id, payload from app.eventos where envio_id = any(:ids)"
    " order by hora_servidor, id"
)
_NOMBRES = text("select id, nombre from app.usuarios where id = any(:ids)")


# --- movidos (pura) -------------------------------------------------------------------------------------


def _en_grupo(b: EstadoBulto, bodega: uuid.UUID, principal: uuid.UUID | None) -> bool:
    """Pertenencia al grupo de la bodega: no mira zona ni cuenta (CORRECCION solo de zona no mueve, D-06)."""
    return (
        b.estado in EN_INVENTARIO
        and b.custodia_tipo is TipoCustodia.BODEGA
        and (b.custodia_id or principal) == bodega
    )


def bultos_movidos(
    bultos: Sequence[tuple[uuid.UUID, str]],
    eventos: Iterable[EventoAplicable],
    *,
    candidatos: frozenset[uuid.UUID],
    bodega: uuid.UUID,
    principal: uuid.UUID | None,
    desde: datetime,
    hasta: datetime,
    monto_recaudo: Decimal | None,
) -> frozenset[uuid.UUID]:
    """Candidatos cuya pertenencia al grupo de `bodega` cambió con algún evento de `[desde, hasta]`. Sin I/O.

    Fold de `aplicar_envio` desde `inicial_envio` en orden (hora_servidor, id); lanza los errores de dominio
    de la derivación si los eventos no derivan."""
    p = inicial_envio(bultos, monto_recaudo)
    movidos: set[uuid.UUID] = set()
    for e in sorted(eventos, key=lambda e: (e.hora_servidor, e.id)):
        nueva = aplicar_envio(p, e).proyeccion
        if desde <= e.hora_servidor <= hasta:
            antes = {b.id: _en_grupo(b, bodega, principal) for b in p.bultos}
            movidos.update(
                b.id
                for b in nueva.bultos
                if b.id in candidatos and _en_grupo(b, bodega, principal) != antes.get(b.id, False)
            )
        p = nueva
    return frozenset(movidos)


# --- reporte --------------------------------------------------------------------------------------------


def _aplicable(f: RowMapping) -> EventoAplicable:
    return EventoAplicable(
        id=f["id"],
        tipo=TipoEvento(f["tipo"]),
        actor_tipo=ActorTipo(f["actor_tipo"]),
        hora_servidor=f["hora_servidor"],
        actor_id=f["actor_id"],
        ubicacion_id=f["ubicacion_id"],
        payload=f["payload"] or {},
        bulto_id=f["bulto_id"],
    )


def _movidos(
    s: Session,
    conteo: RowMapping,
    parametros: dict[str, Any],
    *,
    candidatos: frozenset[uuid.UUID],
    envios_candidatos: set[uuid.UUID],
    excluidos: frozenset[uuid.UUID],
) -> tuple[frozenset[uuid.UUID], frozenset[uuid.UUID]]:
    """(movidos, salientes): re-aplica solo los envíos del prefiltro. Salientes = bultos no leídos y fuera
    del lógico (`excluidos`) de los envíos del filtro."""
    envios = s.execute(
        _ENVIOS_CON_MOVIMIENTO,
        {**parametros, "tipos": _TIPOS_QUE_MUEVEN, "candidatos": list(envios_candidatos)},
    ).all()
    if not envios:
        return frozenset(), frozenset()
    ids = [f.envio_id for f in envios]
    del_filtro = {f.envio_id for f in envios if f.en_filtro}
    montos = {f.id: f.monto_recaudo for f in s.execute(_MONTOS, {"ids": ids})}
    bultos: dict[uuid.UUID, list[tuple[uuid.UUID, str]]] = defaultdict(list)
    for f in s.execute(_BULTOS_DE, {"ids": ids}):
        bultos[f.envio_id].append((f.id, f.codigo))
    eventos: dict[uuid.UUID, list[EventoAplicable]] = defaultdict(list)
    for ev in s.execute(_EVENTOS_DE, {"ids": ids}).mappings():
        eventos[ev["envio_id"]].append(_aplicable(ev))

    movidos: set[uuid.UUID] = set()
    salientes: set[uuid.UUID] = set()
    for envio_id in ids:
        propios = {b for b, _ in bultos[envio_id]}
        de_salida = (propios - excluidos) if envio_id in del_filtro else set()
        try:
            movidos |= bultos_movidos(
                bultos[envio_id],
                eventos[envio_id],
                candidatos=candidatos | de_salida,
                bodega=conteo["bodega_id"],
                principal=parametros["principal"],
                desde=parametros["desde"],
                hasta=parametros["hasta"],
                monto_recaudo=montos.get(envio_id),
            )
        except ErrorDominio:
            # Eventos que no derivan: sus bultos cuentan como no movidos (el faltante queda visible).
            sentry_sdk.capture_message(
                "inventario: eventos de un envío no derivan al cerrar el conteo",
                level="warning",
                tags={"conteo_id": str(conteo["id"])},
            )
            continue
        salientes |= de_salida
    return frozenset(movidos), frozenset(salientes)


def _info(s: Session, parametros: dict[str, Any], ids: frozenset[uuid.UUID]) -> dict[Any, RowMapping]:
    return {f["bulto_id"]: f for f in s.execute(_BULTOS, {**parametros, "ids": list(ids)}).mappings()}


def _renglon(grupo: GrupoConteo, b: RowMapping) -> RenglonConteo:
    return RenglonConteo(
        grupo=grupo,
        bulto_id=b["bulto_id"],
        envio_id=b["envio_id"],
        cuenta_id=b["cuenta_id"],
        cuenta=b["cuenta"],
        guia_lucg=b["guia_lucg"],
        codigo_mostrado=codigo_mostrado(
            b["codigo"], de_captura=bool(b["de_captura"]), guia=b["guia_lucg"], posicion=int(b["posicion"])
        ),
        estado=b["estado"],
        custodia_tipo=b["custodia_tipo"],
        custodia_id=b["custodia_id"],
        zona=b["zona"],
    )


def _datos(s: Session, conteo: RowMapping, cerrado_en: datetime, cerrado_por: uuid.UUID) -> dict[str, Any]:
    nombres = {f.id: f.nombre for f in s.execute(_NOMBRES, {"ids": [conteo["abierto_por"], cerrado_por]})}
    return {
        "numero": conteo["numero"],
        "bodega_id": conteo["bodega_id"],
        "bodega_nombre": conteo["bodega"],
        "filtro_cuenta_id": conteo["filtro_cuenta_id"],
        "filtro_cuenta": conteo["cuenta"],
        "filtro_zona_id": conteo["filtro_zona_id"],
        "filtro_zona": conteo["zona"],
        "abierto_en": conteo["abierto_en"],
        "abierto_por": conteo["abierto_por"],
        "abierto_por_nombre": nombres.get(conteo["abierto_por"]),
        "cerrado_en": cerrado_en,
        "cerrado_por": cerrado_por,
        "cerrado_por_nombre": nombres.get(cerrado_por),
    }


def calcular_reporte(
    s: Session, conteo: RowMapping, cerrado_en: datetime, *, cerrado_por: uuid.UUID
) -> ContenidoConteo:
    """Contenido del conteo al cierre. `conteo` es la fila de `conteos._CONTEO` (id, numero, bodega_id,
    bodega, filtro_cuenta_id, cuenta, filtro_zona_id, zona, abierto_por, abierto_en)."""
    parametros: dict[str, Any] = {
        "en_inventario": _EN_INVENTARIO,
        "principal": bodega_principal(s),
        "bodega": conteo["bodega_id"],
        "cuenta": conteo["filtro_cuenta_id"],
        "zona": conteo["filtro_zona_id"],
        "desde": conteo["abierto_en"],
        "hasta": cerrado_en,
    }
    logico = frozenset(s.execute(_LOGICO, parametros).scalars())
    lecturas = s.execute(_LECTURAS, {"c": conteo["id"]}).all()
    leidos = frozenset(f.bulto_id for f in lecturas if f.bulto_id is not None)
    sin_identificar = Counter(f.codigo_leido for f in lecturas if f.bulto_id is None)

    info = _info(s, parametros, logico | leidos)
    no_leidos = logico - leidos
    leidos_fuera = leidos - logico
    del_filtro_fuera = frozenset(b for b in leidos_fuera if info[b]["en_bodega"])  # en la bodega, otro filtro
    fuera = leidos_fuera - del_filtro_fuera
    candidatos = no_leidos | fuera
    movidos, salientes = _movidos(
        s,
        conteo,
        parametros,
        candidatos=candidatos,
        envios_candidatos={info[b]["envio_id"] for b in candidatos},
        excluidos=logico | leidos,
    )
    salientes_movidos = salientes & movidos
    if salientes_movidos:
        info |= _info(s, parametros, salientes_movidos)

    por_grupo: dict[GrupoConteo, Iterable[uuid.UUID]] = {
        "PRESENTE": logico & leidos,
        "NO_ENCONTRADO": no_leidos - movidos,
        "FUERA_DE_INVENTARIO": fuera - movidos,
        "MOVIDO": (candidatos & movidos) | salientes_movidos,
        "FUERA_DEL_FILTRO": del_filtro_fuera,
    }
    renglones = [_renglon(grupo, info[b]) for grupo, ids in por_grupo.items() for b in ids]
    renglones += [
        RenglonConteo(grupo="NO_IDENTIFICADO", codigo_leido=codigo, veces=veces)
        for codigo, veces in sin_identificar.items()
    ]
    totales = dict.fromkeys(GRUPOS, 0) | Counter(r.grupo for r in renglones)
    return ContenidoConteo(
        conteo=_datos(s, conteo, cerrado_en, cerrado_por),
        totales=totales,
        renglones=renglones,
    )
