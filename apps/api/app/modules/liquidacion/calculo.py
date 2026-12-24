"""Capa pura de liquidación: fechas, periodos, tarifa vigente, ids deterministas, sugerencia y huella.

No toca la base de datos ni lee la hora del sistema: todo llega como parámetro. La fecha de un cargo es la de
Bogotá de la hora UTC de la entrega (regla 7, D-16); la semana es la ISO. La sugerencia de equivalencia nunca
confirma: una persona decide (D-13).
"""

import hashlib
import json
import re
import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from app.modules.envios.plazos import BOGOTA

# Constante fija: cambiarla rompe la idempotencia de los cargos ya generados (D-02).
NAMESPACE_CARGOS = uuid.UUID("179ae4f2-7b08-4121-a125-e76403405e60")
UMBRAL_SUGERENCIA = 2
# Periodo de liquidación: mes calendario de Bogotá, AAAA-MM; el año 0000 no existe en `datetime`.
FORMATO_PERIODO = re.compile(r"^[1-9][0-9]{3}-(0[1-9]|1[0-2])$")
# Bloqueos de liquidación, siempre en este orden (ADR-016 § Enmienda): periodos, tarifas, `cargos:{cuenta}`
# (cuentas en orden de id) y después las filas. Periodos: el cierre lo toma exclusivo y los demás compartido.
# Tarifas: un cambio de tarifa lo toma exclusivo y los generadores y reversos compartido.
CLAVE_BLOQUEO_PERIODOS = "liquidacion:periodos"
CLAVE_BLOQUEO_TARIFAS = "liquidacion:tarifas"


@dataclass(frozen=True)
class Tarifa:
    id: uuid.UUID
    repartidor_id: uuid.UUID
    valor: Decimal
    vigente_desde: date
    vigente_hasta: date | None
    municipio_codigo: str | None


@dataclass(frozen=True)
class Candidato:
    repartidor_id: uuid.UUID
    nombre_normalizado: str


@dataclass(frozen=True)
class Sugerencia:
    repartidor_id: uuid.UUID | None
    distancia: int | None


def fecha_bogota(hora_utc: datetime) -> date:
    if hora_utc.tzinfo is None or hora_utc.utcoffset() is None:
        raise ValueError("la hora debe traer zona horaria")
    return hora_utc.astimezone(BOGOTA).date()


def periodo_de(fecha: date) -> str:
    return f"{fecha.year:04d}-{fecha.month:02d}"


def semana_iso(fecha: date) -> str:
    iso = fecha.isocalendar()
    return f"{iso.year:04d}-W{iso.week:02d}"


def periodo_siguiente(periodo: str) -> str:
    anio, mes = (int(x) for x in periodo.split("-"))
    anio, mes = (anio + 1, 1) if mes == 12 else (anio, mes + 1)
    return f"{anio:04d}-{mes:02d}"


def periodo_destino(periodo_entrega: str, cerrados: Collection[str]) -> str:
    """Primer periodo >= `periodo_entrega` que no está cerrado (D-17)."""
    periodo = periodo_entrega
    while periodo in cerrados:
        periodo = periodo_siguiente(periodo)
    return periodo


def tarifa_vigente(
    tarifas: Sequence[Tarifa], repartidor_id: uuid.UUID, fecha: date, municipio_codigo: str | None
) -> Tarifa | None:
    """Tarifa vigente en `fecha`: municipio sobre general, luego vigente_desde reciente, luego id menor."""
    candidatas = [
        t
        for t in tarifas
        if t.repartidor_id == repartidor_id
        and t.vigente_desde <= fecha
        and (t.vigente_hasta is None or fecha <= t.vigente_hasta)
        and (t.municipio_codigo is None or t.municipio_codigo == municipio_codigo)
    ]
    if not candidatas:
        return None
    return min(
        candidatas,
        key=lambda t: (t.municipio_codigo is None, -t.vigente_desde.toordinal(), t.id.int),
    )


def id_cargo(evento_entrega_id: uuid.UUID, concepto: str, version: int) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE_CARGOS, f"cargo:{evento_entrega_id}:{concepto}:{version}")


def id_reverso(cargo_id: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE_CARGOS, f"reverso:{cargo_id}")


def distancia(a: str, b: str) -> int:
    """Distancia de Levenshtein.

    Copiado de scripts/imile_da.py (app no importa scripts); paridad en test_sugerencia.py.
    """
    previa = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        actual = [i]
        for j, cb in enumerate(b, start=1):
            actual.append(min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + (ca != cb)))
        previa = actual
    return previa[-1]


def sugerir(da_normalizado: str, candidatos: Iterable[Candidato]) -> Sugerencia:
    """Repartidor más cercano si es único y a <= UMBRAL_SUGERENCIA; empate o lejos, sin candidato (D-13)."""
    minimas: dict[uuid.UUID, int] = {}
    for c in candidatos:
        d = distancia(da_normalizado, c.nombre_normalizado)
        if c.repartidor_id not in minimas or d < minimas[c.repartidor_id]:
            minimas[c.repartidor_id] = d
    if not minimas:
        return Sugerencia(None, None)
    mejor = min(minimas.values())
    ganadores = [r for r, d in minimas.items() if d == mejor]
    if len(ganadores) != 1 or mejor > UMBRAL_SUGERENCIA:
        return Sugerencia(None, None)
    return Sugerencia(ganadores[0], mejor)


def huella_cargos(filas: Iterable[tuple[uuid.UUID, uuid.UUID | None, int, Decimal]]) -> str:
    """sha256 del JSON canónico de las filas ordenadas por id; montos como texto, nunca float."""
    ordenadas = sorted(filas, key=lambda f: f[0].int)
    canonico = json.dumps(
        [[str(i), None if r is None else str(r), v, str(m)] for i, r, v, m in ordenadas],
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonico.encode()).hexdigest()
