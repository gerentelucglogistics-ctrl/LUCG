"""Lecturas de las tarifas de cuenta y del precio de un envío (fase 5.1).

El día es el de Bogotá y lo entrega quien llama.
"""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.tarifas.calculo import lineas
from app.modules.tarifas.errores import TarifaCuentaNoEncontrada
from app.modules.tarifas.esquemas import (
    DestinoPrecioOut,
    EstadoTarifa,
    ExcepcionTarifaOut,
    LineaPrecioOut,
    PrecioEnvioOut,
    TarifaCuentaOut,
    TarifaDelPrecioOut,
    ValoresTarifaOut,
)

_EXISTE_CUENTA = text("select 1 from app.cuentas where id = :c")
_COLUMNAS = "select id, cuenta_id, servicio, vigente_desde, vigente_hasta, revision_actual"
_UNA = text(_COLUMNAS + " from app.tarifas_cuenta where id = :id")
_DE_LA_CUENTA = text(_COLUMNAS + " from app.tarifas_cuenta where cuenta_id = :c order by vigente_desde desc")
#: Los de la revisión actual; primero el de todos los destinos.
_VALORES = text(
    "select r.tarifa_id, v.municipio_codigo, v.zona_id, v.base, v.kilos_incluidos, v.kilo_adicional,"
    " v.bulto_adicional, v.devolucion"
    " from app.tarifas_cuenta t"
    " join app.tarifa_revisiones r on r.tarifa_id = t.id and r.numero = t.revision_actual"
    " join app.tarifa_valores v on v.revision_id = r.id"
    " where t.id = any(cast(:ids as uuid[]))"
    " order by v.municipio_codigo nulls first, v.zona_id nulls first"
)


def _estado(f: RowMapping, hoy: date) -> EstadoTarifa:
    if f["vigente_desde"] > hoy:
        return "PROGRAMADA"
    if f["vigente_hasta"] is not None and f["vigente_hasta"] < hoy:
        return "CERRADA"
    return "VIGENTE"


def _salidas(s: Session, filas: list[RowMapping], hoy: date) -> list[TarifaCuentaOut]:
    valores: dict[uuid.UUID, list[dict[str, Any]]] = {f["id"]: [] for f in filas}
    for v in s.execute(_VALORES, {"ids": list(valores)}).mappings():
        valores[v["tarifa_id"]].append(dict(v))
    salidas = []
    for f in filas:
        general, *excepciones = valores[f["id"]]
        salidas.append(
            TarifaCuentaOut(
                **f,
                estado=_estado(f, hoy),
                valores=ValoresTarifaOut.model_validate(general),
                excepciones=[ExcepcionTarifaOut.model_validate(e) for e in excepciones],
            )
        )
    return salidas


def obtener(s: Session, tarifa_id: uuid.UUID, *, hoy: date) -> TarifaCuentaOut:
    fila = s.execute(_UNA, {"id": tarifa_id}).mappings().one_or_none()
    if fila is None:  # no existe o la RLS no la deja ver
        raise TarifaCuentaNoEncontrada()
    return _salidas(s, [fila], hoy)[0]


def listar(s: Session, cuenta_id: uuid.UUID, *, hoy: date) -> list[TarifaCuentaOut]:
    """Tarifas de la cuenta, la más reciente primero."""
    if s.execute(_EXISTE_CUENTA, {"c": cuenta_id}).first() is None:
        raise CuentaNoEncontrada()
    filas = list(s.execute(_DE_LA_CUENTA, {"c": cuenta_id}).mappings())
    return _salidas(s, filas, hoy)


_PRECIO = text(
    "select p.situacion_precio, p.motivo, p.total, p.base, p.kilos_incluidos, p.kilo_adicional,"
    " p.kilos_adicionales, p.bulto_adicional, p.bultos_adicionales, p.fecha_aceptacion, p.fecha_provisional,"
    " p.sin_peso, p.tarifa_id, p.valores_id, t.cuenta_id is null as general, t.vigente_desde,"
    " m.nombre as municipio, z.nombre as zona"
    " from app.precios_envio p"
    " left join app.tarifas_cuenta t on t.id = p.tarifa_id"
    " left join app.tarifa_valores v on v.id = p.valores_id"
    " left join app.municipios m on m.codigo = v.municipio_codigo"
    " left join app.zonas z on z.id = v.zona_id"
    " where p.envio_id = :e"
)


def _lineas(f: RowMapping) -> list[LineaPrecioOut]:
    if f["total"] is None:
        return []
    sumandos = lineas(
        f["base"], f["kilos_adicionales"], f["kilo_adicional"], f["bultos_adicionales"], f["bulto_adicional"]
    )
    return [
        LineaPrecioOut(concepto=x.concepto, cantidad=x.cantidad, unitario=x.unitario, subtotal=x.subtotal)
        for x in sumandos
        if x.subtotal
    ]


def precio_de_envio(s: Session, envio_id: uuid.UUID) -> PrecioEnvioOut | None:
    """El precio guardado del envío; None si no tiene fila. No mira permisos: quien llama lo hace solo con
    `tarifas.ver` (D-16)."""
    f = s.execute(_PRECIO, {"e": envio_id}).mappings().one_or_none()
    if f is None:
        return None
    tarifa = None
    if f["tarifa_id"] is not None:
        destino = DestinoPrecioOut(municipio=f["municipio"], zona=f["zona"]) if f["valores_id"] else None
        tarifa = TarifaDelPrecioOut(
            id=f["tarifa_id"], general=f["general"], vigente_desde=f["vigente_desde"], destino=destino
        )
    return PrecioEnvioOut(
        situacion=f["situacion_precio"],
        motivo=f["motivo"],
        total=f["total"],
        lineas=_lineas(f),
        kilos_incluidos=f["kilos_incluidos"] if f["kilo_adicional"] else None,
        tarifa=tarifa,
        aceptado_el=f["fecha_aceptacion"],
        provisional=f["fecha_provisional"],
        sin_peso=f["sin_peso"],
    )
