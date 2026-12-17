"""Guardiana del invariante de hora efectiva (ADR-030 §4, D-17 de 3.3).

Toda consulta que usa la hora del dispositivo como hora del hecho (filtros, ventanas, orden, mínimos y
máximos, día de Bogotá) usa `app.hora_efectiva(v)`, nunca la columna `hora_dispositivo` sola: el servidor
puede haberla descartado por absurda (`payload._servidor.hora_dispositivo_descartada`). La columna se lee
cruda solo para la idempotencia, para mostrarla junto a la marca y en los INSERT.

La prueba recorre las constantes `TextClause` de nivel de módulo de `app.modules` (sin ejecutar SQL) y
busca `hora_dispositivo` junto a una comparación, `order by`, `min(`/`max(`, `between` o `at time zone`.
Cada hallazgo tiene que estar en `EXCEPCIONES` con su justificación; una excepción que ya no aparece
también falla (no se acumulan entradas obsoletas), como `EXCEPCIONES_SIN_CUENTA` de `test_rls_completa.py`.
"""

import importlib
import inspect
import pkgutil
import re
from types import ModuleType

from sqlalchemy.sql.elements import TextClause

import app.modules

#: "modulo.CONSTANTE" (relativo a `app.modules`) → justificación. Hoy ninguna constante necesita leer la
#: columna cruda en una comparación: la idempotencia compara en Python y el resto solo la selecciona.
EXCEPCIONES: dict[str, str] = {}

# `hora_dispositivo` como columna (con o sin alias de tabla), no `salida_hora_dispositivo` ni la marca
# `hora_dispositivo_descartada`.
_COLUMNA = re.compile(r"(?<![\w])(?:\w+\.)?hora_dispositivo(?![\w])", re.IGNORECASE)
# Lo que viene justo después: comparación, rango o cambio de zona horaria.
_DESPUES = re.compile(r"^\s*(?:<=|>=|<>|<|>|between\b|at\s+time\s+zone\b)", re.IGNORECASE)
# Lo que viene justo antes: el otro lado de una comparación, min/max o una lista de `order by`
# (también la de `row_number() over (... order by ...)`).
_ANTES = re.compile(
    r"(?:(?:<=|>=|<>|<|>|\bbetween)\s*|\b(?:min|max)\s*\(\s*"
    r"|\border\s+by\s+(?:[\w.()]+(?:\s+(?:asc|desc))?(?:\s+nulls\s+(?:first|last))?\s*,\s*)*"
    # segundo extremo de un `between`
    r"|\bbetween\b[^()]*\band\s*)$",
    re.IGNORECASE,
)


def _sospechoso(sql: str) -> bool:
    return any(
        _DESPUES.match(sql[m.end() :]) or _ANTES.search(sql[: m.start()]) for m in _COLUMNA.finditer(sql)
    )


def _modulos() -> list[ModuleType]:
    return [
        importlib.import_module(info.name)
        for info in pkgutil.walk_packages(app.modules.__path__, prefix="app.modules.")
    ]


def _constantes() -> dict[str, str]:
    """ "modulo.CONSTANTE" → texto SQL de cada `TextClause` definida (no importada) en el módulo."""
    salida: dict[str, str] = {}
    for modulo in _modulos():
        try:
            fuente = inspect.getsource(modulo)
        except (OSError, TypeError):
            continue
        relativo = modulo.__name__.removeprefix("app.modules.")
        for nombre, valor in vars(modulo).items():
            if isinstance(valor, TextClause) and re.search(rf"^{re.escape(nombre)}\b[^=\n]*=", fuente, re.M):
                salida[f"{relativo}.{nombre}"] = valor.text
    return salida


def hallazgos() -> set[str]:
    return {nombre for nombre, sql in _constantes().items() if _sospechoso(sql)}


def test_ninguna_consulta_compara_hora_dispositivo_cruda() -> None:
    sin_justificar = sorted(hallazgos() - set(EXCEPCIONES))
    assert not sin_justificar, (
        "Usar app.hora_efectiva(v) en vez de hora_dispositivo (ADR-030 §4, D-17) o justificar en"
        f" EXCEPCIONES: {sin_justificar}"
    )


def test_excepciones_justificadas() -> None:
    assert not [n for n, j in EXCEPCIONES.items() if not j.strip()], "justificación vacía"
    obsoletas = sorted(set(EXCEPCIONES) - hallazgos())
    assert not obsoletas, f"entradas obsoletas en EXCEPCIONES (ya no leen la columna cruda): {obsoletas}"


def test_la_guardiana_detecta_los_usos_crudos() -> None:
    """La detección misma: cada forma prohibida se ve y las permitidas no."""
    prohibidas = [
        "where v.hora_dispositivo >= :inicio",
        "where :corte >= v.hora_dispositivo",
        "and v.hora_dispositivo < :fin",
        "where hora_dispositivo between :a and :b",
        "where :x between v.hora_servidor and v.hora_dispositivo",
        "order by v.hora_dispositivo, v.id",
        "order by v.id desc, hora_dispositivo",
        "row_number() over (partition by v.envio_id order by v.hora_dispositivo desc)",
        "select min(v.hora_dispositivo) from app.eventos v",
        "select max( hora_dispositivo ) from app.eventos",
        "select (v.hora_dispositivo at time zone 'America/Bogota')::date",
    ]
    permitidas = [
        "select v.hora_dispositivo, v.hora_servidor from app.eventos v",
        "insert into app.eventos (id, hora_dispositivo, hora_servidor) values (:id, :hd, :hs)",
        "'hora_dispositivo', v.hora_dispositivo, 'ubicacion_id', v.ubicacion_id",
        "where app.hora_efectiva(v) >= :inicio order by app.hora_efectiva(v), v.id",
        "update app.hojas_ruta set salida_hora_dispositivo = :hd where salida_hora_dispositivo < :x",
        "where v.payload -> '_servidor' ? 'hora_dispositivo_descartada'",
        "where v.id = :id and v.hora_dispositivo is not null",
    ]
    assert [p for p in prohibidas if not _sospechoso(p)] == []
    assert [p for p in permitidas if _sospechoso(p)] == []
