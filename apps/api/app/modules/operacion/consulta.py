"""Pendientes de todas las cuentas (fase 4.3; D-07, D-08, D-15; ADR-037 §9). Solo lectura.

Una definición por cifra: `SITUACION` dice en qué situación está cada envío sin terminar y si está sin
asignar, y `condicion` traduce los filtros. La lista, el contador y el resumen (`operacion.resumen`) usan las
dos, así una tarjeta cuenta exactamente lo que abre.

- `situacion`, una sola por envío: EN_DEVOLUCION (estado o decisión que rige) manda; después SIN_PLAZO,
  VENCIDO (el límite ya pasó), POR_VENCER (faltan las horas del contrato de su cuenta o menos) y DENTRO.
- `sin_asignar`: fuera de devolución, con al menos un bulto no terminal, distinto de FALTANTE y sin hoja.
- `ahora` siempre llega como parámetro. La RLS del contexto interno ya ve todas las cuentas; el filtro por
  una cuenta se aplica al elegir cuáles entran, sin cambiar de contexto.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.envios.consulta import guias_aliado
from app.modules.envios.devolucion import PARAMETROS_RIGE, RIGE
from app.modules.envios.estados import GRUPO_PANEL, NO_TERMINALES, TERMINALES, EstadoOperativo
from app.modules.envios.semaforo import horas_amarillo_por_cuenta, nivel_de
from app.modules.operacion.esquemas import (
    Asignacion,
    ContadorOperacionOut,
    GrupoPendiente,
    PaginaPendientesOperacionOut,
    PendienteOperacionOut,
    PlazoPendientes,
)

SITUACION = (
    "select e.id as envio_id, e.cuenta_id, h.horas, e.estado_operativo::text as estado_operativo,"  # noqa: S608
    " e.fecha_limite, e.municipio_codigo, d.por_devolver, v.vencido,"
    " case when x.en_devolucion then 'EN_DEVOLUCION'"
    "  when e.fecha_limite is null then 'SIN_PLAZO'"
    "  when v.vencido then 'VENCIDO'"
    "  when e.fecha_limite - make_interval(hours => h.horas) <= cast(:ahora as timestamptz) then 'POR_VENCER'"
    "  else 'DENTRO' end as situacion,"
    " not x.en_devolucion and exists (select 1 from app.bultos b where b.envio_id = e.id"
    "  and b.hoja_ruta_id is null and b.estado::text <> all(:bultos_sin_trabajo)) as sin_asignar"
    " from app.envios e"
    " join unnest(cast(:cuentas as uuid[]), cast(:horas as int[])) as h(cuenta_id, horas)"
    "  on h.cuenta_id = e.cuenta_id"
    " cross join lateral (select exists (select 1 from app.devoluciones d"
    f"  where d.envio_id = e.id and {RIGE}) as por_devolver) d"
    " cross join lateral (select e.estado_operativo = 'EN_DEVOLUCION' or d.por_devolver as en_devolucion) x"
    " cross join lateral (select coalesce(e.fecha_limite < cast(:ahora as timestamptz), false) as vencido) v"
    " where e.estado_operativo = any(cast(:no_terminales as app.estado_operativo[]))"
)

_PLAZO: dict[PlazoPendientes, str] = {
    "por_atender": "(s.situacion = 'VENCIDO' or (s.situacion = 'POR_VENCER' and s.sin_asignar))",
    "todos": "true",
    "vencidos": "s.situacion = 'VENCIDO'",
    "por_vencer": "s.situacion = 'POR_VENCER'",
    "dentro": "s.situacion = 'DENTRO'",
    "sin_plazo": "s.situacion = 'SIN_PLAZO'",
    "vencidos_en_devolucion": "(s.situacion = 'EN_DEVOLUCION' and s.vencido)",
}

_NO_TERMINALES = sorted(e.value for e in NO_TERMINALES)
_BULTOS_SIN_TRABAJO = sorted(e.value for e in TERMINALES | {EstadoOperativo.FALTANTE})


def _parametro_grupo(grupo: str) -> str:
    return "grupo_" + grupo.replace("-", "_")


_GRUPOS = {
    _parametro_grupo(g): sorted(e.value for e in NO_TERMINALES if GRUPO_PANEL[e] == g)
    for g in set(GRUPO_PANEL.values())
}


def condicion(
    plazo: PlazoPendientes = "todos",
    grupo: GrupoPendiente | None = None,
    asignacion: Asignacion | None = None,
) -> str:
    """Los filtros sobre una fila `s` de `SITUACION`. Solo constantes: los valores van ligados."""
    partes = [_PLAZO[plazo]]
    if grupo is not None:
        partes.append(f"s.estado_operativo = any(:{_parametro_grupo(grupo)})")
    if asignacion == "sin_asignar":
        partes.append("s.sin_asignar")
    return " and ".join(partes)


_CUENTAS = text(
    "select id, nombre from app.cuentas where cast(:cuenta as uuid) is null or id = :cuenta"
    " order by nombre, id"
)


@dataclass(frozen=True)
class Universo:
    """Las cuentas que entran (con su nombre, en orden alfabético) y los parámetros de `SITUACION`."""

    nombres: dict[uuid.UUID, str]
    parametros: dict[str, Any]


def universo(s: Session, principal: Principal, cuenta_id: uuid.UUID | None, ahora: datetime) -> Universo:
    """Fija el contexto y lee una vez las cuentas (todas o la pedida, alfabéticas) y sus umbrales."""
    fijar_contexto(s, principal)
    nombres = {f.id: f.nombre for f in s.execute(_CUENTAS, {"cuenta": cuenta_id})}
    horas = horas_amarillo_por_cuenta(s, list(nombres))
    parametros = {
        "ahora": ahora,
        "cuentas": list(horas),
        "horas": list(horas.values()),
        "no_terminales": _NO_TERMINALES,
        "bultos_sin_trabajo": _BULTOS_SIN_TRABAJO,
        **PARAMETROS_RIGE,
        **_GRUPOS,
    }
    return Universo(nombres, parametros)


def _total(s: Session, u: Universo, donde: str) -> int:
    sql = f"with s as ({SITUACION}) select count(*) from s where {donde}"  # noqa: S608 (constantes)
    total: int = s.execute(text(sql), u.parametros).scalar_one()
    return total


_DETALLE = (
    " select p.*, e.guia_lucg, m.nombre as municipio,"
    " (select string_agg(distinct r.nombre, ', ') from app.bultos b"
    "   join app.hojas_ruta h on h.id = b.hoja_ruta_id join app.repartidores r on r.id = h.repartidor_id"
    "   where b.envio_id = p.envio_id and b.estado::text <> all(:terminales)) as repartidor"
    " from p join app.envios e on e.id = p.envio_id"
    " left join app.municipios m on m.codigo = p.municipio_codigo"
    " order by p.fecha_limite, p.envio_id"
)
_TERMINALES = sorted(e.value for e in TERMINALES)


def pendientes(
    s: Session,
    principal: Principal,
    *,
    cuenta_id: uuid.UUID | None = None,
    plazo: PlazoPendientes = "por_atender",
    grupo: GrupoPendiente | None = None,
    asignacion: Asignacion | None = None,
    posicion: int = 0,
    limite: int = 50,
    ahora: datetime,
) -> PaginaPendientesOperacionOut:
    """Envíos sin terminar, los de plazo más próximo primero y los sin plazo al final. `total` es el del
    filtro completo, no el de la página."""
    u = universo(s, principal, cuenta_id, ahora)
    donde = condicion(plazo, grupo, asignacion)
    # El orden ascendente de Postgres ya deja los nulos al final.
    sql = (
        f"with s as ({SITUACION}), p as (select * from s where {donde}"  # noqa: S608 (constantes)
        f" order by s.fecha_limite, s.envio_id limit :limite offset :posicion){_DETALLE}"
    )
    params = {**u.parametros, "limite": limite, "posicion": posicion, "terminales": _TERMINALES}
    filas = s.execute(text(sql), params).mappings().all()
    referencias = guias_aliado(s, [f["envio_id"] for f in filas])
    return PaginaPendientesOperacionOut(
        total=_total(s, u, donde),
        calculado_en=ahora,
        filas=[
            PendienteOperacionOut.model_validate(
                {
                    **f,
                    "referencia": referencias.get(f["envio_id"]),
                    "cuenta_nombre": u.nombres[f["cuenta_id"]],
                    "nivel": nivel_de(f["fecha_limite"], f["horas"], ahora),
                }
            )
            for f in filas
        ],
    )


def contador(s: Session, principal: Principal, *, ahora: datetime) -> ContadorOperacionOut:
    """El número del menú: el total de «Por atender» de todas las cuentas, en una sola cuenta (sin
    novedades: se pide en toda pantalla)."""
    u = universo(s, principal, None, ahora)
    return ContadorOperacionOut(por_atender=_total(s, u, condicion("por_atender")))
