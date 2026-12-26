"""La consulta de indicadores: rango validado, lectura y cálculo (R53; D-13 de 4.3; ADR-037 §10, §11).

La pantalla y el Excel salen de `indicadores`, así muestran las mismas cifras. Solo lectura y en vivo.
"""

import uuid
from collections.abc import Sequence
from datetime import date, datetime
from typing import Final

import sentry_sdk
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.envios.plazos import BOGOTA
from app.modules.operacion.errores import FechaFutura, RangoInvalido, RangoMuyLargo
from app.modules.operacion.esquemas import (
    FilaIndicadoresOut,
    IndicadoresOut,
    OrigenesNovedadOut,
    PorcentajeOut,
)
from app.modules.operacion.indicadores import FilaIndicadores, calcular, porcentaje
from app.modules.operacion.lectura import (
    MAX_DIAS_INDICADORES,
    candidatos,
    conflictos_sin_hoja_de,
    hojas_de,
    identidades,
    leer,
)

#: Primer día que se puede consultar; antes no hay datos.
FECHA_MINIMA: Final = date(2020, 1, 1)


def _validar(desde: date, hasta: date, hoy: date) -> None:
    """Acota el trabajo antes de leer (T-4.3-26)."""
    if desde > hasta:
        raise RangoInvalido("La fecha inicial no puede ser posterior a la final.")
    if hasta > hoy:
        raise FechaFutura
    if desde < FECHA_MINIMA:
        raise RangoInvalido("La fecha inicial no puede ser anterior al 1 de enero de 2020.")
    if (hasta - desde).days >= MAX_DIAS_INDICADORES:
        raise RangoMuyLargo(MAX_DIAS_INDICADORES)


def _porcentaje(numerador: int, divisor: int) -> PorcentajeOut:
    return PorcentajeOut(numerador=numerador, divisor=divisor, porcentaje=porcentaje(numerador, divisor))


def _filas(filas: Sequence[FilaIndicadores]) -> list[FilaIndicadoresOut]:
    return [
        FilaIndicadoresOut(
            nombre=f.nombre,
            recibidos=f.recibidos,
            envios_recibidos=f.envios_recibidos,
            entrega_sobre_recibidos=_porcentaje(f.entregados_de_recibidos, f.recibidos),
            cumplimiento=_porcentaje(f.a_tiempo, f.con_limite),
            tasa_novedades=_porcentaje(f.con_novedad, f.recibidos),
            novedades_por_origen=OrigenesNovedadOut.model_validate(
                {origen.lower(): n for origen, n in f.origenes.items()}
            ),
            intentos=f.intentos,
            pendientes_cierre=f.pendientes_cierre,
            entregados=f.entregados,
            entregas_sin_hoja=f.sin_hoja,
        )
        for f in filas
    ]


def indicadores(
    s: Session,
    principal: Principal,
    *,
    desde: date,
    hasta: date,
    cuenta_id: uuid.UUID | None = None,
    ahora: datetime,
) -> IndicadoresOut:
    """Las tres tablas del rango (días de Bogotá, con los dos extremos), de todas las cuentas o de una."""
    _validar(desde, hasta, ahora.astimezone(BOGOTA).date())
    fijar_contexto(s, principal)

    filas = candidatos(s, desde, hasta, cuenta_id)
    lectura = leer(s, filas)
    envios = list(lectura)  # una sola lectura: identidades y `calcular` la recorren
    cuentas = [cuenta_id] if cuenta_id is not None else list({f.cuenta_id for f in filas})
    quienes = identidades(s, cuentas, hojas_de(envios), conflictos_sin_hoja_de(envios))
    resultado = calcular(envios, quienes, desde=desde, hasta=hasta, ahora=ahora)

    if lectura.errores:
        # Una vez por consulta, solo con tipos de error y conteo.
        sentry_sdk.capture_message(
            "indicadores: historias que no se pueden leer",
            level="warning",
            tags={"tipos": ",".join(sorted(set(lectura.errores))), "envios": str(lectura.no_derivables)},
        )

    return IndicadoresOut(
        desde=desde,
        hasta=hasta,
        cuenta_id=cuenta_id,
        cuenta_nombre=None if cuenta_id is None else quienes.cuentas.get(cuenta_id),
        calculado_en=ahora,
        maximo_dias=MAX_DIAS_INDICADORES,
        no_derivables=lectura.no_derivables,
        por_repartidor=_filas(resultado.por_repartidor),
        por_municipio=_filas(resultado.por_municipio),
        por_cuenta=_filas(resultado.por_cuenta),
    )
