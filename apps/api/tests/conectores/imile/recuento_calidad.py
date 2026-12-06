"""Recuento independiente de RAFAGA y MISMO_PUNTO sobre los Excel de fixtures (D-17 de 1.3).

Módulo de prueba, no de la aplicación: lee los Excel con openpyxl y reimplementa los dos controles de grupo
sin importar nada del conector (ni la capa pura de calidad, ni la normalización, ni los payloads). Sirve de
segunda opinión para los conteos de referencia de la prueba `fixtures` de `test_calidad_servicio.py`.

Reproduce lo que la importación deja como eventos, con la misma regla de la plataforma:
- Una fila sin guía o sin hora legible no genera evento.
- La guía se compara sin espacios en los extremos y en mayúsculas. La primera fila de una guía crea su
  entrega; las siguientes (repetidas o en conflicto con otra hora) no cuentan.
- Grupo = (DA en minúsculas, sin acentos y con espacios simples; día de Bogotá de «Delivered time»).
- Punto = «POD Shoot Coordinate» o, si falta, «Feedback coordinates»; «0.00000,0.00000» = sin punto.
- MISMO_PUNTO: entregas del grupo a <= 20 m (haversine propia, incluida ella) > 5.
- RAFAGA: ordenadas por hora, dos consecutivas a < 60 s se marcan las dos. Los empates de hora se ordenan
  por guía (la prueba usa el id del evento; con 0 s ambas quedan marcadas igual).
"""

import math
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from itertools import pairwise
from pathlib import Path

from openpyxl import load_workbook

COL_GUIA = "Waybill No."
COL_DA = "DA"
COL_HORA = "Delivered time"
COL_FOTO = "POD Shoot Coordinate"
COL_REPORTADA = "Feedback coordinates"

MAX_POR_DIA = 5
RADIO_M = 20.0
MIN_SEGUNDOS = 60
_RADIO_TIERRA = 6_371_008.8


@dataclass(frozen=True)
class _Entrega:
    guia: str
    da: str | None
    hora: datetime  # hora de Bogotá, sin zona (el día es el de Bogotá)
    punto: tuple[float, float] | None


def _da(valor: object) -> str | None:
    if valor is None:
        return None
    texto = "".join(c for c in unicodedata.normalize("NFKD", str(valor)) if not unicodedata.combining(c))
    texto = " ".join(texto.split()).lower()
    return texto or None


def _punto(valor: object) -> tuple[float, float] | None:
    if not isinstance(valor, str) or valor.strip() in ("", "0.00000,0.00000"):
        return None
    partes = valor.strip().split(",")
    if len(partes) != 2:
        return None
    try:
        lat, lng = float(partes[0]), float(partes[1])
    except ValueError:
        return None
    return (lat, lng) if math.isfinite(lat) and math.isfinite(lng) else None


def _guia(valor: object) -> str | None:
    if isinstance(valor, str):
        return valor.strip().upper() or None
    if isinstance(valor, int | float) and not isinstance(valor, bool) and float(valor).is_integer():
        return str(int(valor))
    return None


def _hora(valor: object) -> datetime | None:
    if isinstance(valor, datetime):
        return valor.replace(microsecond=0)
    if isinstance(valor, str):
        try:
            return datetime.strptime(valor.strip(), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
    return None


def _filas(ruta: Path) -> Iterable[dict[str, object]]:
    libro = load_workbook(ruta, read_only=True, data_only=True)
    try:
        hoja = libro.active
        assert hoja is not None
        filas = hoja.iter_rows(values_only=True)
        cabecera = [str(c) if c is not None else "" for c in next(filas)]
        for fila in filas:
            yield dict(zip(cabecera, fila, strict=False))
    finally:
        libro.close()


def guias(ruta: Path) -> set[str]:
    """Guías (normalizadas) de un archivo de entregas."""
    return {g for f in _filas(ruta) if (g := _guia(f.get(COL_GUIA))) is not None}


def _entregas(rutas: Sequence[Path]) -> list[_Entrega]:
    vistas: dict[str, _Entrega] = {}
    for ruta in rutas:
        for f in _filas(ruta):
            guia, hora = _guia(f.get(COL_GUIA)), _hora(f.get(COL_HORA))
            if guia is None or hora is None or guia in vistas:
                continue
            punto = _punto(f.get(COL_FOTO)) or _punto(f.get(COL_REPORTADA))
            vistas[guia] = _Entrega(guia, _da(f.get(COL_DA)), hora, punto)
    return list(vistas.values())


def _distancia(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = (math.radians(x) for x in (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * _RADIO_TIERRA * math.asin(math.sqrt(h))


def marcadas(rutas: Sequence[Path]) -> dict[str, set[str]]:
    """Guías marcadas por RAFAGA y MISMO_PUNTO con los archivos de entregas en el orden de importación."""
    grupos: defaultdict[tuple[str, date], list[_Entrega]] = defaultdict(list)
    for e in _entregas(rutas):
        if e.da is not None:
            grupos[(e.da, e.hora.date())].append(e)
    resultado: dict[str, set[str]] = {"RAFAGA": set(), "MISMO_PUNTO": set()}
    for grupo in grupos.values():
        con_punto = [e for e in grupo if e.punto is not None]
        for e in con_punto:
            assert e.punto is not None
            vecinos = sum(
                1 for o in con_punto if o.punto is not None and _distancia(e.punto, o.punto) <= RADIO_M
            )
            if vecinos > MAX_POR_DIA:
                resultado["MISMO_PUNTO"].add(e.guia)
        for a, b in pairwise(sorted(grupo, key=lambda e: (e.hora, e.guia))):
            if (b.hora - a.hora).total_seconds() < MIN_SEGUNDOS:
                resultado["RAFAGA"].update((a.guia, b.guia))
    return resultado


def contar(rutas: Sequence[Path], solo: set[str] | None = None) -> dict[str, int]:
    """Conteo de RAFAGA y MISMO_PUNTO; con `solo`, únicamente las entregas de esas guías."""
    return {c: len(g if solo is None else g & solo) for c, g in marcadas(rutas).items()}
