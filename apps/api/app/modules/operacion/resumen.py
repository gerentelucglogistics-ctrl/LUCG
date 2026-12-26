"""Resumen del tablero «Operación» (fase 4.3; D-06 a D-08; ADR-037 §9). Solo lectura.

Ninguna cifra con lista tiene definición propia: las de envíos cuentan `consulta.SITUACION` con la misma
`consulta.condicion` de «Pendientes», las de novedades salen de `listar_novedades` y las de PQR, de
`pqr.filtros`. Todo se lee una vez para todas las cuentas y se agrupa aquí.

«Entregados hoy» no abre lista: envíos hoy entregados cuya hora del hecho (la de `envios.seguimiento`) cae en
el día de Bogotá de `ahora`. Una entrega corregida deja el estado entregado y ya no cuenta.
"""

import uuid
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.estados import GRUPO_PANEL, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.seguimiento import ENTREGA_APP_SQL, ENTREGA_IMILE_SQL
from app.modules.novedades.consulta import listar_novedades, sin_decidir
from app.modules.operacion import consulta
from app.modules.operacion.esquemas import (
    AparteOperacionOut,
    AtencionOperacionOut,
    CuentaOperacionOut,
    EstadoOperacionOut,
    ResumenOperacionOut,
)
from app.modules.pqr.filtros import contar_por_plazo

#: Cifra → filtros de «Pendientes» que la abren (`pendientes` es el total de la tabla por cuenta).
_CIFRAS = {
    "pendientes": consulta.condicion(),
    "vencidos": consulta.condicion("vencidos"),
    "vencidos_sin_asignar": consulta.condicion("vencidos", asignacion="sin_asignar"),
    "por_vencer": consulta.condicion("por_vencer"),
    "por_vencer_sin_asignar": consulta.condicion("por_vencer", asignacion="sin_asignar"),
    "vencidos_en_devolucion": consulta.condicion("vencidos_en_devolucion"),
    "sin_plazo": consulta.condicion("sin_plazo"),
    "en_bodega": consulta.condicion(grupo="en-inventario"),
    "asignados": consulta.condicion(grupo="asignados"),
    "en_ruta": consulta.condicion(grupo="en-ruta"),
    "devueltos_bodega": consulta.condicion(grupo="devueltos-bodega"),
}
_ENVIOS = text(
    f"with s as ({consulta.SITUACION}) select s.cuenta_id, "  # noqa: S608 (constantes)
    + ", ".join(f"count(*) filter (where {donde}) as {cifra}" for cifra, donde in _CIFRAS.items())
    + " from s group by s.cuenta_id"
)
_HAY_ENVIOS = text("select exists (select 1 from app.envios where cuenta_id = any(:cuentas))")

# Candidatos por índice: los que tienen desde hoy un evento que puede entregar (los de la consola no traen
# hora del teléfono y van aparte, como en `operacion.lectura`).
_DE_HOY = (
    "select v.envio_id from app.eventos v where v.cuenta_id = any(:cuentas)"
    " and v.tipo = any(cast(:tipos as app.tipo_evento[]))"
)
_ENTREGADOS_HOY = text(
    "select count(*) from app.envios e"  # noqa: S608 (constantes)
    f" cross join lateral (select least({ENTREGA_IMILE_SQL}, {ENTREGA_APP_SQL},"
    "  (select min(coalesce(app.hora_efectiva(v), v.hora_servidor)) from app.eventos v"
    "    where v.envio_id = e.id and v.tipo = cast(:tercero as app.tipo_evento)"
    "    and (v.payload -> :clave_servidor -> 'conflicto') is null)) as en) h"
    " where e.id in ("
    f" {_DE_HOY} and app.hora_efectiva(v) >= :inicio"
    f" union {_DE_HOY} and v.hora_dispositivo is null and v.hora_servidor >= :inicio)"
    " and e.estado_operativo = any(cast(:entregados as app.estado_operativo[]))"
    " and h.en >= :inicio and h.en < :fin"
)
_ENTREGADOS = sorted(e.value for e, g in GRUPO_PANEL.items() if g == "entregados")
_TIPOS_ENTREGA = (
    TipoEvento.IMILE_ENTREGA,
    TipoEvento.INTENTO_EXITOSO,
    TipoEvento.CORRECCION,
    TipoEvento.ENTREGA_TRANSPORTADOR_TERCERO,
)


def _entregados_hoy(s: Session, cuentas: list[uuid.UUID], ahora: datetime) -> int:
    inicio = datetime.combine(ahora.astimezone(BOGOTA).date(), time.min, BOGOTA)
    total: int = s.execute(
        _ENTREGADOS_HOY,
        {
            "cuentas": cuentas,
            "tipos": [t.value for t in _TIPOS_ENTREGA],
            "entrega": TipoEvento.IMILE_ENTREGA.value,
            "exito": TipoEvento.INTENTO_EXITOSO.value,
            "tercero": TipoEvento.ENTREGA_TRANSPORTADOR_TERCERO.value,
            "clave_servidor": CLAVE_SERVIDOR,
            "entregados": _ENTREGADOS,
            "inicio": inicio,
            "fin": inicio + timedelta(days=1),
        },
    ).scalar_one()
    return total


def resumen(
    s: Session, principal: Principal, *, cuenta_id: uuid.UUID | None = None, ahora: datetime
) -> ResumenOperacionOut:
    """Las cifras del tablero, de todas las cuentas o de una."""
    u = consulta.universo(s, principal, cuenta_id, ahora)
    cuentas = list(u.nombres)
    por_cuenta: defaultdict[uuid.UUID | None, Counter[str]] = defaultdict(Counter)

    for f in s.execute(_ENVIOS, u.parametros).mappings():
        por_cuenta[f["cuenta_id"]].update({cifra: f[cifra] for cifra in _CIFRAS})
    for n in listar_novedades(s, principal, cuenta_id=cuenta_id, ahora=ahora):
        cifras = por_cuenta[n.cuenta_id]
        if n.agotado:
            cifras["agotados"] += 1
            cifras["agotados_por_devolver"] += n.por_devolver
        elif sin_decidir(n.decisiones_permitidas, n.fecha_acordada):
            cifras["novedades_sin_decidir"] += 1
    for p in contar_por_plazo(s, cuenta_id=cuenta_id, hoy=ahora.astimezone(BOGOTA).date()):
        por_cuenta[p.cuenta_id].update(
            pqr_por_vencer_o_vencidas=p.por_vencer_o_vencidas, pqr_vencidas=p.vencidas
        )

    total: Counter[str] = sum(por_cuenta.values(), Counter())
    columnas = [c for c in CuentaOperacionOut.model_fields if c not in {"cuenta_id", "nombre"}]
    filas = [
        CuentaOperacionOut(
            cuenta_id=c,
            nombre=nombre,
            **{k: por_cuenta[c][k] for k in columnas},
        )
        for c, nombre in u.nombres.items()
        if cuenta_id is None and c in por_cuenta
    ]
    return ResumenOperacionOut(
        calculado_en=ahora,
        cuenta_id=cuenta_id,
        cuenta_nombre=None if cuenta_id is None else u.nombres.get(cuenta_id),
        hay_envios=s.execute(_HAY_ENVIOS, {"cuentas": cuentas}).scalar_one(),
        atencion=AtencionOperacionOut(**{k: total[k] for k in AtencionOperacionOut.model_fields}),
        estado=EstadoOperacionOut(
            entregados_hoy=_entregados_hoy(s, cuentas, ahora),
            **{k: total[k] for k in EstadoOperacionOut.model_fields if k != "entregados_hoy"},
        ),
        aparte=AparteOperacionOut(**{k: total[k] for k in AparteOperacionOut.model_fields}),
        por_cuenta=filas,
        pqr_sin_cuenta=por_cuenta[None]["pqr_por_vencer_o_vencidas"],
    )
