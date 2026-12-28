"""Qué resultado tiene un día del cruce y qué hace con los diez días seguidos (ADR-038 §5; D-07, D-08, D-10).

Es la regla de la compuerta H4 y vive solo aquí. Puro: sin base y sin reloj; `hasta` lo da quien llama.
"""

import uuid
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Final

from app.modules.cruce.tipos import Resultado
from app.modules.envios.plazos import BOGOTA

#: Días de operación seguidos que pide la compuerta.
META: Final = 10
#: Código de `app.causas_cruce` que reinicia los días seguidos.
CAUSA_ERROR_PLATAFORMA: Final = "ERROR_PLATAFORMA"

#: Guía, concepto y situación: lo que identifica una diferencia dentro de un día y su causa (ADR-038 §6).
type Llave = tuple[str, str, str]


class Efecto(StrEnum):
    ANTES_DEL_INICIO = "ANTES_DEL_INICIO"
    NO_SUMA = "NO_SUMA"
    REINICIA = "REINICIA"
    DETIENE = "DETIENE"
    POR_DEFINIR = "POR_DEFINIR"
    SUMA = "SUMA"


class SituacionAvance(StrEnum):
    SIN_INICIO = "SIN_INICIO"
    EN_CURSO = "EN_CURSO"
    COMPLETO = "COMPLETO"


@dataclass(frozen=True)
class DiaCruce:
    """Un día medido. `error_desde` es cuándo se anotó el último error vigente del día; corregir su nota no lo
    anota de nuevo.

    Con `error_desde`, el día tiene error aunque su resultado ya no lo diga (la diferencia desapareció).
    """

    dia: date
    resultado: Resultado
    hubo_operacion: bool
    sin_causa: int
    error_desde: datetime | None
    #: La medición de la que sale; None en un día sin medir.
    medicion_id: uuid.UUID | None = None


@dataclass(frozen=True)
class EfectoDia:
    efecto: Efecto
    #: El número del día en la racha; solo con SUMA.
    numero: int | None = None


@dataclass(frozen=True)
class Casilla:
    numero: int
    dia: date


@dataclass(frozen=True)
class Reinicio:
    error: date
    corregido_el: date
    vuelve_a_empezar: date


@dataclass(frozen=True)
class Aviso:
    """El día con problema más antiguo. `tipo` es POR_EXPLICAR, ERROR_PLATAFORMA o EN_ESPERA."""

    tipo: Resultado
    dia: date
    #: Diferencias sin causa; solo con POR_EXPLICAR.
    cantidad: int | None


@dataclass(frozen=True)
class Avance:
    """`completado_el` sale de estos días; que el logro no se retire lo garantiza quien lo guarda."""

    situacion: SituacionAvance
    numero: int
    casillas: tuple[Casilla, ...]
    reinicio: Reinicio | None
    aviso: Aviso | None
    completado_el: date | None
    #: Los días recibidos anteriores al inicio y cada día del calendario desde el inicio hasta `hasta`.
    efectos: Mapping[date, EfectoDia]


def resultado_del_dia(
    *,
    en_espera: bool,
    hubo_operacion: bool,
    diferencias: Collection[Llave],
    causas: Mapping[Llave, str],
) -> Resultado:
    """El primero que se cumple gana. `diferencias` son todas, también las del reconteo."""
    if en_espera:
        return Resultado.EN_ESPERA
    anotadas = [causas.get(llave) for llave in diferencias]
    if CAUSA_ERROR_PLATAFORMA in anotadas:
        return Resultado.ERROR_PLATAFORMA
    if None in anotadas:
        return Resultado.POR_EXPLICAR
    if anotadas:
        return Resultado.EXPLICADO
    return Resultado.SIN_DIFERENCIAS if hubo_operacion else Resultado.SIN_MOVIMIENTO


def correccion_vigente(error_desde: datetime | None, corregido_en: datetime | None) -> datetime | None:
    """La corrección, si vale: solo una posterior a la última causa; sin la hora de la causa, ninguna."""
    if corregido_en and error_desde and corregido_en > error_desde:
        return corregido_en
    return None


def avance(
    dias: Iterable[DiaCruce],
    inicio: date | None,
    errores_corregidos: Mapping[date, datetime],
    *,
    hasta: date,
    primer_inicio: date | None = None,
) -> Avance:
    """Recorre el calendario desde `inicio` hasta `hasta`; un día sin medición cuenta como en espera.

    `errores_corregidos` es la última corrección marcada de cada día. `primer_inicio`: el que se registró
    primero. Mover el inicio no saca del cálculo los errores desde ese día (ADR-038 §7).
    """
    medidos = {d.dia: d for d in dias}
    efectos = {
        dia: EfectoDia(Efecto.ANTES_DEL_INICIO) for dia in sorted(medidos) if inicio is None or dia < inicio
    }
    if inicio is None:
        return Avance(SituacionAvance.SIN_INICIO, 0, (), None, None, None, efectos)

    racha: list[date] = []
    aviso: Aviso | None = None
    reinicio: Reinicio | None = None
    completado_el: date | None = None
    sin_corregir = False
    no_suma_hasta = date.min  # la última corrección: hasta ese día, incluido, nada suma
    por_definir = False
    desde = min(primer_inicio or inicio, inicio)
    for n in range((hasta - desde).days + 1):
        dia = desde + timedelta(days=n)
        antes = dia < inicio
        medido = medidos.get(dia) or DiaCruce(dia, Resultado.EN_ESPERA, False, 0, None)
        con_error = medido.resultado is Resultado.ERROR_PLATAFORMA or medido.error_desde is not None
        if antes and not con_error:
            continue
        quieto = medido.resultado is Resultado.SIN_MOVIMIENTO or (
            medido.resultado is Resultado.EXPLICADO and not medido.hubo_operacion
        )
        corregido_el: date | None = None
        if con_error:
            corregido_en = correccion_vigente(medido.error_desde, errores_corregidos.get(dia))
            if corregido_en:
                corregido_el = corregido_en.astimezone(BOGOTA).date()

        if antes:
            efecto = EfectoDia(Efecto.ANTES_DEL_INICIO)
        elif quieto and not con_error:
            efecto = EfectoDia(Efecto.NO_SUMA)
        elif con_error:
            efecto = EfectoDia(Efecto.REINICIA)
            racha = []
        elif sin_corregir or dia <= no_suma_hasta:
            efecto = EfectoDia(Efecto.NO_SUMA)
        elif medido.resultado is Resultado.POR_EXPLICAR:
            efecto = EfectoDia(Efecto.DETIENE)
        elif por_definir or medido.resultado is Resultado.EN_ESPERA:
            efecto = EfectoDia(Efecto.POR_DEFINIR)
        else:
            racha.append(dia)
            efecto = EfectoDia(Efecto.SUMA, len(racha))
            if len(racha) == META and completado_el is None:
                completado_el = dia
        efectos[dia] = efecto

        # Un día en espera o por explicar deja sin definir lo que sigue, aunque él mismo no sume.
        problema: Resultado | None = None
        if con_error:
            if corregido_el is None:
                sin_corregir = True
                problema = Resultado.ERROR_PLATAFORMA
            else:
                no_suma_hasta = max(no_suma_hasta, corregido_el)
                vuelve = corregido_el >= inicio  # corregido antes del inicio, no reinicia nada
                if vuelve and (reinicio is None or corregido_el >= reinicio.corregido_el):
                    reinicio = Reinicio(dia, corregido_el, corregido_el + timedelta(days=1))
        if not antes and medido.resultado in (Resultado.EN_ESPERA, Resultado.POR_EXPLICAR):
            por_definir = True
            problema = problema or medido.resultado
        if problema and aviso is None:
            cantidad = medido.sin_causa if problema is Resultado.POR_EXPLICAR else None
            aviso = Aviso(problema, dia, cantidad)

    return Avance(
        SituacionAvance.EN_CURSO if completado_el is None else SituacionAvance.COMPLETO,
        len(racha),
        tuple(Casilla(numero, dia) for numero, dia in enumerate(racha[:META], start=1)),
        # Con un error sin corregir todavía no ha vuelto a empezar.
        None if sin_corregir else reinicio,
        aviso,
        completado_el,
        efectos,
    )
