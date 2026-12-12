"""Asignación por escaneo desde la consola (fase 3.1, R40, R34; D-07, D-09..D-13; ADR-029 §3).

- `leer_para_asignar`: identifica el bulto leído con `identificar_bulto` (nunca adivina; IMILE por su guía,
  sin etiqueta LUCG) y dice qué es para esta hoja, con los avisos calculados aquí (regla 5). No escribe nada.

Los avisos no bloquean (D-10, D-11): ZONA_FUERA (municipio del envío fuera de los del repartidor, solo si su
lista no está vacía, P5), SIN_ZONA, VENCIDO / VENCE_HOY (fecha límite contra `ahora` del servidor, en Bogotá),
CAPACIDAD_SUPERADA (bultos de la hoja + 1 > capacidad del vehículo) y OTRA_HOJA (otro bulto del envío en la
hoja de otro repartidor). Salidas sin datos del destinatario (T-3.1-35). Todas las consultas son constantes.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.bodega.esquemas import CandidatoBultoOut
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.resolver import BultoIdentificado, Terminal, identificar_bulto
from app.modules.envios.vencimientos import es_vencido, vence_hoy
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.hojas_ruta.comun import ADMITE_ASIGNAR, Hoja, hoja_sin_candado
from app.modules.hojas_ruta.esquemas import AvisoAsignacion, LecturaAsignacionOut, OtraHojaOut

_ASIGNADO = EstadoOperativo.ASIGNADO.value
_RETENIDO = EstadoOperativo.BLOQUEADO_BODEGA.value

# Lo que la pantalla muestra del bulto y lo que deciden el resultado y los avisos, en una sola consulta. Sin
# relación (IMILE) la posición es el orden por (codigo, id) dentro del envío; `de_captura`, como en
# bodega/clasificacion.py. El motivo del retenido es el del último BLOQUEADO del bulto (bodega/retenidos.py).
# `otra` es la hoja de otro bulto del envío con otro repartidor (OTRA_HOJA); `vigente`, la hoja del bulto.
_DETALLE = text(
    "select e.municipio_codigo, m.nombre as municipio, c.nombre as cuenta, e.zona_id, e.fecha_limite,"
    " coalesce(rel.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
    " coalesce(rb.posicion, (select count(*) from app.bultos x where x.envio_id = b.envio_id"
    "   and (x.codigo, x.id) <= (b.codigo, b.id))) as posicion,"
    " (select count(*) from app.bultos x where x.envio_id = b.envio_id and x.hoja_ruta_id = :h)"
    "   as del_envio_en_hoja,"
    " (select count(*) from app.bultos x where x.hoja_ruta_id = :h) as en_hoja,"
    " (select ev.payload->>'motivo' from app.eventos ev where ev.envio_id = b.envio_id"
    "   and ev.tipo = 'BLOQUEADO' and (ev.bulto_id = b.id or ev.bulto_id is null)"
    "   order by ev.hora_servidor desc, ev.id desc limit 1) as motivo_retenido,"
    " r.municipios as municipios_repartidor,"
    " vh.id as vigente_id, vh.numero as vigente_numero, vh.fecha as vigente_fecha,"
    " vr.nombre as vigente_repartidor,"
    " otra.id as otra_id, otra.numero as otra_numero, otra.fecha as otra_fecha,"
    " otra.repartidor as otra_repartidor"
    " from app.bultos b join app.envios e on e.id = b.envio_id join app.cuentas c on c.id = e.cuenta_id"
    " cross join app.repartidores r"
    " left join app.municipios m on m.codigo = e.municipio_codigo"
    " left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " left join app.relaciones rel on rel.id = rb.relacion_id"
    " left join app.hojas_ruta vh on vh.id = b.hoja_ruta_id"
    " left join app.repartidores vr on vr.id = vh.repartidor_id"
    " left join lateral ("
    "   select oh.id, oh.numero, oh.fecha, orp.nombre as repartidor from app.bultos x"
    "    join app.hojas_ruta oh on oh.id = x.hoja_ruta_id"
    "    join app.repartidores orp on orp.id = oh.repartidor_id"
    "    where x.envio_id = b.envio_id and x.id <> b.id and oh.repartidor_id <> r.id"
    "    order by oh.fecha desc, oh.numero desc limit 1"
    " ) otra on true"
    " where b.id = :b and r.id = :r"
)


# --- lectura (sin escritura) ------------------------------------------------------------------------------


def leer_para_asignar(
    s: Session, principal: Principal, hoja_id: uuid.UUID, *, codigo: str, ahora: datetime | None = None
) -> LecturaAsignacionOut:
    """Qué es lo leído para esta hoja y qué avisos mostrar (D-09..D-13). No escribe nada; 404 si la hoja no
    existe. `ahora` (por defecto la hora del servidor) decide VENCIDO / VENCE_HOY."""
    fijar_contexto(s, principal)
    hoja = hoja_sin_candado(s, hoja_id)
    identificado = identificar_bulto(s, codigo, admite=ADMITE_ASIGNAR)
    if isinstance(identificado, Terminal):
        return _terminal(identificado)
    return _identificado(s, hoja, identificado, ahora or datetime.now(UTC))


def _terminal(t: Terminal) -> LecturaAsignacionOut:
    if t.resultado == "AMBIGUO":
        candidatos = [
            CandidatoBultoOut(
                bulto_id=c.bulto_id,
                envio_id=c.envio_id,
                guia_lucg=c.guia_lucg,
                cuenta_id=c.cuenta_id,
                cuenta=c.cuenta_nombre,
                posicion=c.posicion,
                admite_etiqueta=c.admite_etiqueta,
            )
            for c in t.candidatos
        ]
        return LecturaAsignacionOut(resultado="AMBIGUO", candidatos=candidatos)
    return LecturaAsignacionOut(resultado=t.resultado)


def _otra_hoja(d: Any, prefijo: str) -> OtraHojaOut | None:
    if d[f"{prefijo}_id"] is None:
        return None
    return OtraHojaOut(
        hoja_ruta_id=d[f"{prefijo}_id"],
        numero=d[f"{prefijo}_numero"],
        fecha=d[f"{prefijo}_fecha"],
        repartidor_nombre=d[f"{prefijo}_repartidor"],
    )


def _avisos(d: Any, hoja: Hoja, ahora: datetime) -> list[AvisoAsignacion]:
    """Avisos de un bulto ASIGNABLE (D-10, D-11); ninguno impide asignar."""
    avisos: list[AvisoAsignacion] = []
    municipios = d["municipios_repartidor"] or []
    if municipios and d["municipio_codigo"] is not None and d["municipio_codigo"] not in municipios:
        avisos.append("ZONA_FUERA")
    if d["zona_id"] is None:
        avisos.append("SIN_ZONA")
    if es_vencido(d["fecha_limite"], ahora):
        avisos.append("VENCIDO")
    elif vence_hoy(d["fecha_limite"], ahora):
        avisos.append("VENCE_HOY")
    if int(d["en_hoja"]) + 1 > hoja.capacidad:
        avisos.append("CAPACIDAD_SUPERADA")
    if d["otra_id"] is not None:
        avisos.append("OTRA_HOJA")
    return avisos


def _identificado(s: Session, hoja: Hoja, b: BultoIdentificado, ahora: datetime) -> LecturaAsignacionOut:
    d = s.execute(_DETALLE, {"b": b.bulto_id, "h": hoja.id, "r": hoja.repartidor_id}).mappings().one()
    posicion = int(d["posicion"])
    comun: dict[str, Any] = {
        "bulto_id": b.bulto_id,
        "envio_id": b.envio_id,
        "guia_lucg": b.guia_lucg,
        "codigo_mostrado": codigo_mostrado(
            b.codigo, de_captura=bool(d["de_captura"]), guia=b.guia_lucg, posicion=posicion
        ),
        "posicion": f"{posicion} de {b.total_bultos}",
        "cuenta_id": b.cuenta_id,
        "cuenta": d["cuenta"],
        "municipio_codigo": d["municipio_codigo"],
        "municipio": d["municipio"],
        "estado_bulto": EstadoOperativo(b.estado),
        "elegido_por_guia": b.nivel in {"guia_lucg", "referencia"} and b.total_bultos > 1,
    }
    del_envio, en_hoja = int(d["del_envio_en_hoja"]), int(d["en_hoja"])

    if d["vigente_id"] == hoja.id:
        return LecturaAsignacionOut(
            resultado="EN_ESTA_HOJA",
            en_esta_hoja=f"{del_envio} de {b.total_bultos}",
            ocupacion=f"{en_hoja} de {hoja.capacidad}",
            **comun,
        )
    if b.estado in ADMITE_ASIGNAR:
        return LecturaAsignacionOut(
            resultado="ASIGNABLE",
            avisos=_avisos(d, hoja, ahora),
            en_esta_hoja=f"{del_envio + 1} de {b.total_bultos}",
            ocupacion=f"{en_hoja + 1} de {hoja.capacidad}",
            otra_hoja=_otra_hoja(d, "otra"),
            **comun,
        )
    if b.estado == _ASIGNADO and d["vigente_id"] is not None:
        return LecturaAsignacionOut(
            resultado="EN_OTRA_HOJA", otra_hoja=_otra_hoja(d, "vigente"), movible=True, **comun
        )
    if b.estado == _RETENIDO:
        return LecturaAsignacionOut(resultado="RETENIDO", motivo_retenido=d["motivo_retenido"], **comun)
    return LecturaAsignacionOut(resultado="NO_ASIGNABLE", **comun)
