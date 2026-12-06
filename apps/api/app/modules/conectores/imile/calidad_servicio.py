"""Hallazgos de calidad persistidos por (cuenta, día de Bogotá) (R25; D-11, D-12, D-14 de 1.3).

Tabla derivada y recalculable: un hallazgo no es un evento ni una proyección (D-11, ADR-011) y recalcular
nunca escribe eventos ni marcas (regla 3: solo `registrar_evento` escribe eventos). Cada recalculo reemplaza
completos los hallazgos del día y deja constancia en el registro de cálculos (huella de los umbrales,
entregas evaluadas, hallazgos).

ADR-006: este módulo no lee las tablas de envíos con SQL propio. Las entregas salen de `envios.consulta` y
las reglas, de `envios.servicio.contrato_vigente`. Solo escribe sus dos tablas: `app.hallazgos_calidad` y
`app.calculos_calidad`. En 1.3 solo se detecta y se lista (D-14): no hay revisión ni descarte.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import fijar_contexto
from app.modules.conectores.imile.calidad import (
    EntregaEvaluada,
    UmbralesCalidad,
    evaluar,
    huella_umbrales,
    umbrales_efectivos,
)
from app.modules.envios.consulta import entregas_imile_del_dia, entregas_por_dia
from app.modules.envios.errores import ReglasContratoInvalidas
from app.modules.envios.servicio import contrato_vigente

_BLOQUEO = text("select pg_advisory_xact_lock(hashtextextended(:k, 0))")
_BORRAR_DIA = text("delete from app.hallazgos_calidad where cuenta_id = :c and dia = :d")
_INSERTAR = text(
    "insert into app.hallazgos_calidad"
    " (cuenta_id, envio_id, evento_id, dia, control, da_normalizado, detalle)"
    " values (:c, :envio_id, :evento_id, :dia, :control, :da, cast(:detalle as jsonb))"
)
_REGISTRAR_CALCULO = text(
    "insert into app.calculos_calidad (cuenta_id, dia, huella_umbrales, entregas, hallazgos)"
    " values (:c, :d, :huella, :entregas, :hallazgos)"
    " on conflict (cuenta_id, dia) do update set huella_umbrales = excluded.huella_umbrales,"
    " entregas = excluded.entregas, hallazgos = excluded.hallazgos, calculado_en = now()"
)


@dataclass(frozen=True)
class ResultadoRecalculo:
    cuenta_id: uuid.UUID
    dia: date
    entregas: int
    hallazgos: int


def _umbrales(s: Session, cuenta_id: uuid.UUID) -> UmbralesCalidad:
    """Umbrales efectivos del contrato vigente (sin contrato, los de D-12).

    Inválidos → ReglasContratoInvalidas, con un mensaje que no repite los valores del contrato.
    """
    contrato = contrato_vigente(s, cuenta_id)
    reglas = {} if contrato is None or contrato["reglas"] is None else contrato["reglas"]
    if not isinstance(reglas, dict):
        raise ReglasContratoInvalidas("las reglas deben ser un objeto JSON")
    try:
        return umbrales_efectivos(reglas)
    except ValueError:
        raise ReglasContratoInvalidas("controles_calidad inválido") from None


def recalcular_dia(s: Session, cuenta_id: uuid.UUID, dia: date) -> ResultadoRecalculo:
    """Reemplaza los hallazgos de (cuenta, día de Bogotá) y registra el cálculo; hace commit.

    Contexto de sistema y bloqueo por (cuenta, día) dentro de la transacción: dos recalculos del mismo día
    se serializan. Con reglas inválidas no borra nada: revierte y lanza `ReglasContratoInvalidas`.
    """
    fijar_contexto(s, None)
    s.execute(_BLOQUEO, {"k": f"calidad:{cuenta_id}:{dia.isoformat()}"})
    try:
        umbrales = _umbrales(s, cuenta_id)
    except ReglasContratoInvalidas:
        s.rollback()
        raise
    entregas = [
        EntregaEvaluada(e.evento_id, e.envio_id, e.hora, e.payload, e.municipio_llegada)
        for e in entregas_imile_del_dia(s, cuenta_id, dia)
    ]
    hallazgos = evaluar(entregas, umbrales)
    s.execute(_BORRAR_DIA, {"c": cuenta_id, "d": dia})
    if hallazgos:
        s.execute(
            _INSERTAR,
            [
                {
                    "c": cuenta_id,
                    "envio_id": h.envio_id,
                    "evento_id": h.evento_id,
                    "dia": h.dia,
                    "control": h.control.value,
                    "da": h.da_normalizado,
                    "detalle": json.dumps(h.detalle),
                }
                for h in hallazgos
            ],
        )
    s.execute(
        _REGISTRAR_CALCULO,
        {
            "c": cuenta_id,
            "d": dia,
            "huella": huella_umbrales(umbrales),
            "entregas": len(entregas),
            "hallazgos": len(hallazgos),
        },
    )
    s.commit()
    return ResultadoRecalculo(cuenta_id, dia, len(entregas), len(hallazgos))


def dias_con_entregas(
    s: Session, cuenta_id: uuid.UUID, *, desde: date | None = None, hasta: date | None = None
) -> list[date]:
    """Días de Bogotá con entregas IMILE de la cuenta (contexto de sistema), ordenados; rango incluido."""
    fijar_contexto(s, None)
    return sorted(entregas_por_dia(s, cuenta_id, desde=desde, hasta=hasta))
