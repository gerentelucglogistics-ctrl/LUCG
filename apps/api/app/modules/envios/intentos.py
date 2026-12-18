"""Política de intentos del contrato (fase 3.4; D-05..D-07, A3, A4, A5; ADR-033 §6).

«Intentos agotados» es una marca **derivada en lectura**, nunca guardada en `envios.marcas` (regla 3, D-18):
depende del reloj (la ventana vence sola) y del contrato. `politica` es pura (sin I/O ni reloj: `ahora` llega
como parámetro, como `vencimientos.es_vencido`); `politica_del_envio` y `politicas_de` leen los eventos y el
contrato y la llaman (molde de `hojas_ruta/comun.evaluar_aptitud`).

- D-05: un intento por envío por día calendario de America/Bogota, sobre la hora efectiva del hecho
  (`app.hora_efectiva`, D-17 de 3.3): dos INTENTO_FALLIDO del mismo día (de uno o de varios bultos) cuentan
  uno; el de las 23:50 que sube a las 00:10 cuenta en el día de las 23:50.
- D-06: agotado = no entregado y `usados >= maximo`, con `maximo = intentos_max + intentos extra`
  (NOVEDAD_DECISION `INTENTO_EXTRA`, una por tramo entre fallidos: WR-02 de la revisión de 3.4). A5: un
  intento extra posterior al último INTENTO_FALLIDO es una autorización sin usar: no está agotado hasta el
  siguiente fallido, aunque la ventana haya vencido.
- D-07 (A3): la ventana corre desde el primer INTENTO_FALLIDO en días calendario de Bogotá, inclusiva:
  `ventana_vence = primer_intento + ventana_dias - 1`; hoy > ventana_vence sin entrega → agotado.
- A4: el contrato es el vigente el día de Bogotá del primer intento (`reglas_vigentes(..., o_hoy=True)`); un
  contrato nuevo no mueve una política en curso. Sin la clave se usan los defaults de `ReglasContrato`.
- Fecha acordada vigente: la del último REPROGRAMADO o NOVEDAD_DECISION con `fecha_acordada` posterior al
  último INTENTO_FALLIDO (None si no hay o si el último no trae fecha, «Reprogramado» de D-08 de 0.2).

- D-15 (ADR-034 §11): `reprogramar_hasta` da la fecha acordada más lejana que el REPROGRAMADO aceptaría,
  evaluando la misma `politica` día por día con `momento_del_dia` (como `servicio._exigir_fecha_en_ventana`).
  Solo guía los selectores de fecha; la API sigue rechazando FECHA_FUERA_DE_VENTANA.

Los lectores excluyen los eventos en conflicto (`payload._servidor.conflicto`, ADR-030 §4) y solo miran los de
actor USUARIO. Una decisión del coordinador sobre varios bultos deja un evento por bulto: cuenta como un solo
intento extra porque los extras se cuentan por tramo entre fallidos, no por evento ni por hora.
"""

import re
import uuid
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.cuentas.reglas import ReglasContrato
from app.modules.envios.errores import FechaAcordadaInvalida
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.plazos import BOGOTA

_REGLAS_DEFECTO = ReglasContrato()
INTENTO_EXTRA = "INTENTO_EXTRA"
#: A6: la fecha acordada va del día del hecho (Bogotá) a 7 días después. Igual a
#: `hojas_ruta.comun.MAX_DIAS_ADELANTE` (no se importa: `hojas_ruta` importa `envios`; una prueba los
#: compara).
HORIZONTE_FECHA_ACORDADA_DIAS = 7
_FECHA_ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def validar_fecha_acordada(valor: object, *, dia_del_hecho: date) -> date:
    """La fecha acordada de REPROGRAMADO o de NOVEDAD_DECISION (D-08, A6): texto `YYYY-MM-DD` entre
    `dia_del_hecho` y `dia_del_hecho + HORIZONTE_FECHA_ACORDADA_DIAS`, ambos inclusive. Pura; si no,
    FechaAcordadaInvalida (sin el valor en el mensaje)."""
    if not isinstance(valor, str) or not _FECHA_ISO.fullmatch(valor):
        raise FechaAcordadaInvalida()
    try:
        fecha = date.fromisoformat(valor)
    except ValueError:
        raise FechaAcordadaInvalida() from None
    if not dia_del_hecho <= fecha <= dia_del_hecho + timedelta(days=HORIZONTE_FECHA_ACORDADA_DIAS):
        raise FechaAcordadaInvalida()
    return fecha


@dataclass(frozen=True)
class PoliticaIntentos:
    usados: int  # días de Bogotá distintos con INTENTO_FALLIDO (hora efectiva)
    maximo: int  # intentos_max + intentos extra autorizados
    primer_intento: date | None
    ventana_vence: date | None  # primer_intento + ventana_dias - 1, inclusive (A3)
    agotado: bool
    fecha_acordada: date | None


def _dia(hora: datetime, nombre: str) -> date:
    if hora.tzinfo is None or hora.utcoffset() is None:
        raise ValueError(f"{nombre} debe traer zona horaria")
    return hora.astimezone(BOGOTA).date()


def momento_del_dia(dia: date, ahora: datetime) -> datetime:
    """Instante con el que se evalúa la política para un hecho del día `dia` de Bogotá (CR-01 de la revisión
    de 3.4): `ahora` si `dia` es hoy o ya pasó; si es un día por venir (la hoja de mañana se llena la noche
    anterior), el mediodía de ese día. Así una hoja de fecha futura no recibe un envío cuya ventana vence
    antes (D-07)."""
    if dia <= _dia(ahora, "ahora"):
        return ahora
    return datetime.combine(dia, time(12), tzinfo=BOGOTA)


def politica(
    fallidos: Sequence[datetime],
    extras: Sequence[datetime],
    *,
    intentos_max: int,
    ventana_dias: int,
    entregado: bool,
    ahora: datetime,
    reprogramaciones: Sequence[tuple[datetime, date | None]] = (),
) -> PoliticaIntentos:
    """Política de un envío con las horas efectivas de sus INTENTO_FALLIDO, de sus INTENTO_EXTRA y de sus
    reprogramaciones `(hora, fecha_acordada)`. Pura: el orden de las entradas no importa."""
    hoy = _dia(ahora, "ahora")
    dias = sorted({_dia(h, "la hora del intento") for h in fallidos})
    # A5, WR-02: una autorización por tramo entre fallidos (cuántos fallidos la preceden). Los eventos de
    # una decisión sobre varios bultos o dos decisiones antes del siguiente fallido suben el máximo en uno.
    ordenados = sorted(fallidos)
    maximo = intentos_max + len({bisect_left(ordenados, e) for e in extras})
    ultimo = max(fallidos, default=None)
    posteriores = [r for r in reprogramaciones if ultimo is None or r[0] > ultimo]
    fecha_acordada = max(posteriores, key=lambda r: r[0])[1] if posteriores else None
    if not dias:
        return PoliticaIntentos(0, maximo, None, None, False, fecha_acordada)

    primer = dias[0]
    vence = primer + timedelta(days=ventana_dias - 1)
    autorizacion_sin_usar = ultimo is not None and any(e > ultimo for e in extras)
    agotado = not entregado and not autorizacion_sin_usar and (len(dias) >= maximo or hoy > vence)
    return PoliticaIntentos(len(dias), maximo, primer, vence, agotado, fecha_acordada)


def reprogramar_hasta(
    fallidos: Sequence[datetime],
    extras: Sequence[datetime],
    *,
    intentos_max: int,
    ventana_dias: int,
    entregado: bool,
    ahora: datetime,
    simular_fallido: bool,
    reprogramaciones: Sequence[tuple[datetime, date | None]] = (),
) -> date | None:
    """Último día `d` de hoy a hoy + HORIZONTE_FECHA_ACORDADA_DIAS (Bogotá) para el que `politica` evaluada en
    `momento_del_dia(d, ahora)` no queda agotada; None si ninguno o si el envío ya se entregó (D-15). Con
    `simular_fallido` cuenta además un INTENTO_FALLIDO a la hora `ahora`: el que el repartidor está
    registrando con la novedad. Pura y sin reglas propias: solo llama a `politica` (T-3.5-11)."""
    if entregado:
        return None
    con_hoy = [*fallidos, ahora] if simular_fallido else list(fallidos)
    hoy = _dia(ahora, "ahora")
    hasta: date | None = None
    for n in range(HORIZONTE_FECHA_ACORDADA_DIAS + 1):
        d = hoy + timedelta(days=n)
        p = politica(
            con_hoy,
            extras,
            intentos_max=intentos_max,
            ventana_dias=ventana_dias,
            entregado=False,
            ahora=momento_del_dia(d, ahora),
            reprogramaciones=reprogramaciones,
        )
        if not p.agotado:
            hasta = d
    return hasta


# --- lectores ---------------------------------------------------------------------------------------------

# Hechos de la política por envío, con la hora efectiva (D-17 de 3.3) y sin conflictos (ADR-030 §4).
# WR-04 de la revisión de 3.4 (regla 7): las decisiones y el REPROGRAMADO de la consola se guardan sin hora
# del dispositivo; su hora del hecho es la del servidor. Un INTENTO_FALLIDO sin hora efectiva no cuenta.
_HECHOS = text(
    "select v.envio_id, v.tipo::text as tipo, coalesce(app.hora_efectiva(v), v.hora_servidor) as hora,"
    " v.payload ->> 'decision' as decision, v.payload ->> 'fecha_acordada' as fecha_acordada"
    " from app.eventos v"
    " where v.envio_id = any(:envios) and v.actor_tipo = 'USUARIO'"
    " and v.tipo in ('INTENTO_FALLIDO', 'NOVEDAD_DECISION', 'REPROGRAMADO')"
    " and (v.tipo <> 'INTENTO_FALLIDO' or app.hora_efectiva(v) is not null)"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
)
_ENVIOS = text(
    "select id, cuenta_id, estado_operativo::text = 'ENTREGADO' as entregado from app.envios"
    " where id = any(:envios)"
)


@dataclass
class _Hechos:
    fallidos: list[datetime]
    extras: list[datetime]
    reprogramaciones: list[tuple[datetime, date | None]]


def _hechos(filas: Iterable[RowMapping]) -> dict[uuid.UUID, _Hechos]:
    por_envio: dict[uuid.UUID, _Hechos] = defaultdict(lambda: _Hechos([], [], []))
    for f in filas:
        h = por_envio[f["envio_id"]]
        fecha = f["fecha_acordada"]
        if f["tipo"] == "INTENTO_FALLIDO":
            h.fallidos.append(f["hora"])
        elif f["tipo"] == "NOVEDAD_DECISION" and f["decision"] == INTENTO_EXTRA:
            h.extras.append(f["hora"])  # un evento por bulto: `politica` los cuenta por tramo
        if f["tipo"] == "REPROGRAMADO" or fecha is not None:
            h.reprogramaciones.append((f["hora"], None if fecha is None else date.fromisoformat(fecha)))
    return por_envio


def _regla(reglas: Mapping[str, Any], clave: str) -> int:
    return int(reglas.get(clave, getattr(_REGLAS_DEFECTO, clave)))


@dataclass(frozen=True)
class _Entrada:
    """Lo que la política de un envío necesita: sus hechos, su contrato (A4) y si ya se entregó."""

    hechos: _Hechos
    intentos_max: int
    ventana_dias: int
    entregado: bool


def _entradas(s: Session, envio_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, _Entrada]:
    """Hechos y contrato de cada envío del lote (una consulta de eventos); contexto RLS de `s`."""
    if not envio_ids:
        return {}
    # Import diferido: `servicio` importa los módulos de `envios`, también este (plan 05).
    from app.modules.envios.servicio import reglas_vigentes

    ids = list(envio_ids)
    hechos = _hechos(s.execute(_HECHOS, {"envios": ids, "clave": CLAVE_SERVIDOR}).mappings())
    contratos: dict[tuple[uuid.UUID, date | None], Mapping[str, Any]] = {}
    salida: dict[uuid.UUID, _Entrada] = {}
    for envio in s.execute(_ENVIOS, {"envios": ids}).mappings():
        h = hechos.get(envio["id"], _Hechos([], [], []))
        primer = min(h.fallidos, default=None)
        # A4: el contrato del día del primer intento, leído una vez por cuenta y día.
        clave = (envio["cuenta_id"], None if primer is None else _dia(primer, "la hora del intento"))
        if clave not in contratos:
            contratos[clave] = reglas_vigentes(s, clave[0], en=clave[1], o_hoy=True)
        reglas = contratos[clave]
        salida[envio["id"]] = _Entrada(
            h, _regla(reglas, "intentos_max"), _regla(reglas, "intentos_ventana_dias"), envio["entregado"]
        )
    return salida


def politicas_de(
    s: Session, envio_ids: Sequence[uuid.UUID], ahora: datetime
) -> dict[uuid.UUID, PoliticaIntentos]:
    """Política de cada envío del lote (una consulta de eventos); contexto RLS de `s`. Lista vacía → {}."""
    return {
        envio: politica(
            e.hechos.fallidos,
            e.hechos.extras,
            intentos_max=e.intentos_max,
            ventana_dias=e.ventana_dias,
            entregado=e.entregado,
            ahora=ahora,
            reprogramaciones=e.hechos.reprogramaciones,
        )
        for envio, e in _entradas(s, envio_ids).items()
    }


def reprogramar_hasta_de(
    s: Session, envio_ids: Sequence[uuid.UUID], ahora: datetime, *, simular_fallido: bool
) -> dict[uuid.UUID, date | None]:
    """`reprogramar_hasta` de cada envío del lote con los mismos hechos y contrato que `politicas_de` (hora
    efectiva, sin conflictos); contexto RLS de `s`. Lista vacía → {}."""
    return {
        envio: reprogramar_hasta(
            e.hechos.fallidos,
            e.hechos.extras,
            intentos_max=e.intentos_max,
            ventana_dias=e.ventana_dias,
            entregado=e.entregado,
            ahora=ahora,
            simular_fallido=simular_fallido,
            reprogramaciones=e.hechos.reprogramaciones,
        )
        for envio, e in _entradas(s, envio_ids).items()
    }


def politica_del_envio(s: Session, envio_id: uuid.UUID, ahora: datetime) -> PoliticaIntentos:
    """Política de un envío; KeyError si el envío no existe o la RLS de `s` no lo deja ver."""
    return politicas_de(s, [envio_id], ahora)[envio_id]
