"""Lecturas de las tarifas de cuenta (fase 5.1). El día es el de Bogotá y lo entrega quien llama."""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.tarifas.errores import TarifaCuentaNoEncontrada
from app.modules.tarifas.esquemas import (
    EstadoTarifa,
    ExcepcionTarifaOut,
    TarifaCuentaOut,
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
