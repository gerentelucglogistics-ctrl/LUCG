"""«Precios por resolver»: los envíos sin tarifa o sin peso (fase 5.1, D-11, D-12, D-16, D-22; ADR-040 §5).

`FILTRO` decide qué envíos están pendientes para la página, los totales y la asignación en lote: se asigna
exactamente lo que la lista cuenta. `TARIFA_ASIGNABLE` decide qué tarifa le sirve a una cuenta, y de ella
salen también el motivo y las opciones.
"""

import uuid
from collections.abc import Collection
from datetime import date
from typing import Final

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.tarifas.esquemas_asignacion import (
    AccionPrecio,
    AvisoPrecio,
    MotivoPorResolver,
    PaginaPorResolver,
    PrecioPorResolverOut,
)
from app.modules.tarifas.precios import CONGELADO, ULTIMA_MILLA

#: Condición SQL sobre `app.tarifas_cuenta t` y `app.cuentas c`: ya empezó y es de la cuenta o, si no es un
#: aliado, la general (D-05). Usa `:hoy`.
TARIFA_ASIGNABLE: Final = (
    f"(t.servicio = '{ULTIMA_MILLA}' and t.vigente_desde <= :hoy"
    " and (t.cuenta_id = c.id or (t.cuenta_id is null and c.tipo <> 'ALIADO')))"
)
_HAY_TARIFA = f"exists (select 1 from app.tarifas_cuenta t where {TARIFA_ASIGNABLE})"  # noqa: S608 (constantes)
#: Condición SQL sobre `p`, `e` y `c`: hay algo que resolver y todavía puede cambiar (ADR-040 §7).
PENDIENTE: Final = (
    "((p.situacion_precio = 'SIN_TARIFA' or p.sin_peso) and e.estado_operativo <> 'ANULADO'"
    f" and not {CONGELADO})"
)
#: Expresión SQL: por qué no tiene precio un envío SIN_TARIFA. Solo SIN_DESTINO está guardado (ADR-040 §5).
MOTIVO_SIN_TARIFA: Final = (
    f"case when p.motivo is not null then p.motivo when {_HAY_TARIFA} then 'ANTERIOR_A_LA_TARIFA'"
    " when c.tipo = 'ALIADO' then 'CUENTA_SIN_TARIFA' else 'SIN_TARIFA_GENERAL' end"
)
#: Condición SQL: es un envío sin tarifa y hay al menos una para asignarle.
ASIGNABLE: Final = f"(p.situacion_precio = 'SIN_TARIFA' and {_HAY_TARIFA})"
_AVISO = "case when p.sin_peso then 'SIN_PESO' else 'SIN_TARIFA' end"
#: `from` y `where` de los pendientes, con `:cuenta` y `:aviso` opcionales (nulos).
FILTRO: Final = (
    " from app.precios_envio p join app.envios e on e.id = p.envio_id"
    " join app.cuentas c on c.id = p.cuenta_id"
    f" where {PENDIENTE} and (cast(:cuenta as uuid) is null or p.cuenta_id = :cuenta)"
    f" and (cast(:aviso as text) is null or cast(:aviso as text) = {_AVISO})"
)
_TOTALES = text(f"select count(*) as total, count(*) filter (where {ASIGNABLE}) as asignables{FILTRO}")
# La página se elige antes de buscar nombres y motivos. La zona, solo si el precio salió de su excepción.
_PAGINA = text(
    f"with pagina as (select p.envio_id{FILTRO}"  # noqa: S608 (constantes)
    "   order by p.fecha_aceptacion, p.envio_id offset :pos limit :lim)"
    " select p.envio_id, e.guia_lucg, p.cuenta_id, c.nombre as cuenta, m.nombre as municipio,"
    " z.nombre as zona, p.fecha_aceptacion as aceptado_el, p.fecha_provisional as provisional, e.peso_kg,"
    f" p.total, {_AVISO} as aviso,"
    f" case when p.sin_peso then 'SIN_PESO' else {MOTIVO_SIN_TARIFA} end as motivo"
    " from pagina join app.precios_envio p using (envio_id) join app.envios e on e.id = p.envio_id"
    " join app.cuentas c on c.id = p.cuenta_id"
    " left join app.municipios m on m.codigo = e.municipio_codigo"
    " left join app.tarifa_valores v on v.id = p.valores_id"
    " left join app.zonas z on z.id = v.zona_id and z.id = e.zona_id"
    " order by p.fecha_aceptacion, p.envio_id"
)
#: Qué resuelve cada motivo y el permiso que pide. Los que no están se resuelven cargando una tarifa.
_ACCIONES: dict[MotivoPorResolver, tuple[AccionPrecio, str]] = {
    "ANTERIOR_A_LA_TARIFA": ("ASIGNAR", "precios.resolver"),
    "SIN_DESTINO": ("ASIGNAR", "precios.resolver"),
    "SIN_PESO": ("CORREGIR_PESO", "envios.corregir_peso"),
}


def _acciones(motivo: MotivoPorResolver, permisos: Collection[str]) -> list[AccionPrecio]:
    if motivo not in _ACCIONES:
        return []
    accion, permiso = _ACCIONES[motivo]
    return [accion] if permiso in permisos else []


def listar(
    s: Session,
    *,
    cuenta_id: uuid.UUID | None,
    aviso: AvisoPrecio | None,
    posicion: int,
    limite: int,
    permisos: Collection[str],
    hoy: date,
) -> PaginaPorResolver:
    """El aceptado hace más tiempo primero. `total` y `asignables` son del filtro completo."""
    filtros = {"cuenta": cuenta_id, "aviso": aviso, "hoy": hoy}
    totales = s.execute(_TOTALES, filtros).mappings().one()
    filas = s.execute(_PAGINA, {**filtros, "pos": posicion, "lim": limite}).mappings()
    return PaginaPorResolver(
        total=totales["total"],
        asignables=totales["asignables"],
        posicion=posicion,
        limite=limite,
        items=[
            PrecioPorResolverOut.model_validate(
                {**f, "acciones_permitidas": _acciones(f["motivo"], permisos)}
            )
            for f in filas
        ],
    )
