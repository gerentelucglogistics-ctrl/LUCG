"""Fixtures IMILE anonimizadas contra la skill imile-conector (D-06).

Las comprobaciones salen de la skill (`.claude/skills/imile-conector/SKILL.md`), no de lo que
traigan los Excel: si la estructura real difiere, se corrige la skill y las constantes de abajo
(plan 00.2-08). Los mensajes de fallo nombran filas por número y columnas por nombre, nunca
vuelcan valores de celdas.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from imile_comun import (
    CABECERAS_ENTREGAS,
    CABECERAS_LLEGADA,
    CREADOR,
    hash_contenido,
    normalizar,
)
from openpyxl import load_workbook

FIXTURES = Path(__file__).parent / "fixtures" / "imile"

pytestmark = pytest.mark.skipif(
    not (FIXTURES / "llegada.xlsx").exists(),
    reason="fixtures IMILE llegan en el plan 00.2-09",
)

COLUMNAS_LLEGADA = 31
COLUMNAS_ENTREGAS = 32
HOJA_LLEGADA = "sheet1"
HOJA_ENTREGAS = "Delivered"
USADAS_LLEGADA = [
    "Scan Time",
    "Waybill Number",
    "UUID",
    "Client Code",
    "Client Name",
    "Destination City",
    "Consignee ZipCode",
    "Operator",
]
USADAS_ENTREGAS = [
    "Waybill No.",
    "Order No.",
    "Delivered time",
    "DA",
    "Recipient City",
    "Consignee",
    "Signer Name",
    "Signer Relationship",
    "Feedback coordinates",
    "POD Shoot Coordinate",
    "Data source",
    "Operate Device",
    "Offline Delivered time",
    "POD Source",
]
ARCHIVOS_ENTREGAS = ["entregas_mes.xlsx", "entregas_dia.xlsx"]
# Alias de municipios del seed (supabase/seed.sql), ya normalizados: lo demás es fuera_cobertura.
ALIAS_COBERTURA = {
    normalizar(a)
    for a in [
        "APARTADO",
        "CAREPA",
        "CHIGORODO",
        "MUTATA",
        "NECOCLI",
        "SAN PEDRO DE URABA",
        "SAN JUAN DE URABA",
        "ARBOLETES",
        "TURBO",
    ]
}
SIN_COORD = "0.00000,0.00000"
CELULAR = re.compile(r"\b3\d{9}\b")
ALIAS_DA = re.compile(r"^repartidor \d\d")
ALIAS_OPERADOR = re.compile(r"^operador \d\d")


def _leer(nombre: str, hoja: str) -> tuple[list[str], list[dict[str, Any]]]:
    wb = load_workbook(FIXTURES / nombre, read_only=True, data_only=True)
    try:
        assert hoja in wb.sheetnames, f"{nombre}: falta la hoja {hoja}"
        filas = wb[hoja].iter_rows(values_only=True)
        cab = [str(v) if v is not None else "" for v in next(filas, ())]
        return cab, [dict(zip(cab, f, strict=False)) for f in filas]
    finally:
        wb.close()


def _vacio(v: Any) -> bool:
    return v is None or str(v).strip() == ""


def _hora(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return v
    if _vacio(v):
        return None
    return datetime.fromisoformat(str(v).strip())


@pytest.fixture(scope="module")
def llegada() -> tuple[list[str], list[dict[str, Any]]]:
    return _leer("llegada.xlsx", HOJA_LLEGADA)


@pytest.fixture(scope="module")
def entregas() -> dict[str, tuple[list[str], list[dict[str, Any]]]]:
    return {n: _leer(n, HOJA_ENTREGAS) for n in ARCHIVOS_ENTREGAS}


@pytest.fixture(scope="module")
def entregas_filas(entregas: dict[str, tuple[list[str], list[dict[str, Any]]]]) -> list[dict[str, Any]]:
    return [f for _, filas in entregas.values() for f in filas]


# --- estructura (skill, sección «Archivos») -------------------------------------------------


@pytest.mark.parametrize("nombre", ["llegada.xlsx", *ARCHIVOS_ENTREGAS])
def test_existen_los_tres_fixtures(nombre: str) -> None:
    assert (FIXTURES / nombre).exists(), f"falta {nombre}"


def test_llegada_estructura(llegada: tuple[list[str], list[dict[str, Any]]]) -> None:
    cab, filas = llegada
    assert len(cab) == COLUMNAS_LLEGADA, f"llegada: {len(cab)} columnas, la skill dice {COLUMNAS_LLEGADA}"
    assert CABECERAS_LLEGADA <= set(cab), "llegada: la detección exige Waybill Number y Scan Type"
    faltan = [c for c in USADAS_LLEGADA if c not in cab]
    assert not faltan, f"llegada: faltan columnas usadas {faltan}"
    assert filas, "llegada: sin filas"


@pytest.mark.parametrize("nombre", ARCHIVOS_ENTREGAS)
def test_entregas_estructura(
    nombre: str, entregas: dict[str, tuple[list[str], list[dict[str, Any]]]]
) -> None:
    cab, filas = entregas[nombre]
    assert len(cab) == COLUMNAS_ENTREGAS, f"{nombre}: {len(cab)} columnas, la skill dice {COLUMNAS_ENTREGAS}"
    assert CABECERAS_ENTREGAS <= set(cab), f"{nombre}: la detección exige Waybill No. y Delivered time"
    faltan = [c for c in USADAS_ENTREGAS if c not in cab]
    assert not faltan, f"{nombre}: faltan columnas usadas {faltan}"
    assert filas, f"{nombre}: sin filas"


def test_la_deteccion_no_confunde_los_tipos(
    llegada: tuple[list[str], list[dict[str, Any]]],
    entregas: dict[str, tuple[list[str], list[dict[str, Any]]]],
) -> None:
    assert not CABECERAS_ENTREGAS <= set(llegada[0])
    for nombre, (cab, _) in entregas.items():
        assert not CABECERAS_LLEGADA <= set(cab), f"{nombre}: se detectaría como llegada"


# --- anonimización ---------------------------------------------------------------------------


@pytest.mark.parametrize("nombre", ["llegada.xlsx", *ARCHIVOS_ENTREGAS])
def test_marca_de_anonimizado(nombre: str) -> None:
    wb = load_workbook(FIXTURES / nombre, read_only=True)
    try:
        assert wb.properties.creator == CREADOR, f"{nombre}: sin marca de creador del anonimizador"
        assert wb.properties.description == "contenido:" + hash_contenido(FIXTURES / nombre), (
            f"{nombre}: el contenido no coincide con su marca"
        )
    finally:
        wb.close()


def test_repartidores_y_operadores_son_alias(
    llegada: tuple[list[str], list[dict[str, Any]]], entregas_filas: list[dict[str, Any]]
) -> None:
    for i, f in enumerate(llegada[1], start=2):
        if not _vacio(f["Operator"]):
            assert ALIAS_OPERADOR.match(normalizar(str(f["Operator"]))), (
                f"llegada fila {i}: Operator no es alias"
            )
    for i, f in enumerate(entregas_filas, start=2):
        if not _vacio(f["DA"]):
            assert ALIAS_DA.match(normalizar(str(f["DA"]))), f"entregas fila {i}: DA no es alias"


@pytest.mark.parametrize("nombre", ["llegada.xlsx", *ARCHIVOS_ENTREGAS])
def test_ninguna_celda_parece_celular(nombre: str) -> None:
    hoja = HOJA_LLEGADA if nombre == "llegada.xlsx" else HOJA_ENTREGAS
    cab, filas = _leer(nombre, hoja)
    for i, f in enumerate(filas, start=2):
        for col in cab:
            v = f[col]
            if isinstance(v, str) and CELULAR.search(v):
                pytest.fail(f"{nombre} fila {i} columna {col}: parece un celular")


# --- cruce llegada / entregas ---------------------------------------------------------------


def _guias_llegada(llegada: tuple[list[str], list[dict[str, Any]]]) -> set[str]:
    return {str(f["Waybill Number"]).strip() for f in llegada[1] if not _vacio(f["Waybill Number"])}


def test_entregas_sin_llegada_son_un_conjunto_no_vacio(
    llegada: tuple[list[str], list[dict[str, Any]]], entregas_filas: list[dict[str, Any]]
) -> None:
    """Regla 4: la entrega sin llegada existe y se crea con marca sin_llegada_registrada."""
    sin_llegada = {str(f["Waybill No."]).strip() for f in entregas_filas} - _guias_llegada(llegada)
    assert len(sin_llegada) >= 1, "ninguna entrega sin llegada: falta el caso sin_llegada_registrada"


# --- controles de calidad (skill, sección «Controles de calidad») ---------------------------


def _por_da(filas: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grupos: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in filas:
        if not _vacio(f["DA"]) and _hora(f["Delivered time"]):
            grupos[normalizar(str(f["DA"]))].append(f)
    return grupos


def test_caso_web_sin_app(entregas_filas: list[dict[str, Any]]) -> None:
    assert any(normalizar(str(f["Data source"] or "")) == "web" for f in entregas_filas), (
        "falta caso WEB_SIN_APP"
    )


def test_caso_sin_coordenadas(entregas_filas: list[dict[str, Any]]) -> None:
    assert any(str(f["POD Shoot Coordinate"] or "").strip() == SIN_COORD for f in entregas_filas), (
        "falta caso SIN_COORDENADAS"
    )


def test_caso_mismo_punto(entregas_filas: list[dict[str, Any]]) -> None:
    cuenta: Counter[tuple[str, str, str]] = Counter()
    for da, filas in _por_da(entregas_filas).items():
        for f in filas:
            coord = str(f["POD Shoot Coordinate"] or "").strip()
            if coord and coord != SIN_COORD:
                hora = _hora(f["Delivered time"])
                assert hora is not None
                cuenta[(da, hora.date().isoformat(), coord)] += 1
    assert any(n > 5 for n in cuenta.values()), "falta caso MISMO_PUNTO (>5/día, mismo DA y coordenada)"


def test_caso_rafaga(entregas_filas: list[dict[str, Any]]) -> None:
    for filas in _por_da(entregas_filas).values():
        horas = sorted(h for f in filas if (h := _hora(f["Delivered time"])))
        if any(b - a < timedelta(seconds=60) for a, b in pairwise(horas)):
            return
    pytest.fail("falta caso RAFAGA (<60 s entre entregas del mismo DA)")


def test_caso_receptor_otros_sin_nombre(entregas_filas: list[dict[str, Any]]) -> None:
    assert any(
        normalizar(str(f["Signer Relationship"] or "")) == "otros" and _vacio(f["Signer Name"])
        for f in entregas_filas
    ), "falta caso RECEPTOR_OTROS_SIN_NOMBRE"


def test_caso_fuera_horario(entregas_filas: list[dict[str, Any]]) -> None:
    horas = [h for f in entregas_filas if (h := _hora(f["Delivered time"]))]
    assert any(h.time() < time(6, 0) or h.time() > time(21, 0) for h in horas), (
        "falta caso FUERA_HORARIO (<06:00 o >21:00)"
    )


def test_caso_offline_tardio(entregas_filas: list[dict[str, Any]]) -> None:
    for f in entregas_filas:
        off, entrega = _hora(f["Offline Delivered time"]), _hora(f["Delivered time"])
        if off and entrega and abs(entrega - off) > timedelta(hours=6):
            return
    pytest.fail("falta caso OFFLINE_TARDIO (>6 h entre Offline Delivered time y Delivered time)")


def test_caso_municipio_distinto(
    llegada: tuple[list[str], list[dict[str, Any]]], entregas_filas: list[dict[str, Any]]
) -> None:
    destino = {
        str(f["Waybill Number"]).strip(): normalizar(str(f["Destination City"] or ""))
        for f in llegada[1]
        if not _vacio(f["Waybill Number"])
    }
    assert any(
        (g := str(f["Waybill No."]).strip()) in destino
        and destino[g]
        and normalizar(str(f["Recipient City"] or "")) != destino[g]
        for f in entregas_filas
    ), "falta caso MUNICIPIO_DISTINTO"


# --- reglas de importación ------------------------------------------------------------------


def test_caso_municipio_fuera_de_cobertura(
    llegada: tuple[list[str], list[dict[str, Any]]], entregas_filas: list[dict[str, Any]]
) -> None:
    """Regla 6: fila válida pero marcada fuera_cobertura (ciudad sin alias en el seed)."""
    ciudades = {
        normalizar(str(f["Destination City"])) for f in llegada[1] if not _vacio(f["Destination City"])
    }
    ciudades |= {
        normalizar(str(f["Recipient City"])) for f in entregas_filas if not _vacio(f["Recipient City"])
    }
    assert ciudades - ALIAS_COBERTURA, "falta caso fuera_cobertura (toda ciudad tiene alias en el seed)"


def test_caso_variante_de_da(entregas_filas: list[dict[str, Any]]) -> None:
    """Regla 5: dos valores crudos distintos que normalizan igual (espacios, mayúsculas)."""
    crudos: dict[str, set[str]] = defaultdict(set)
    for f in entregas_filas:
        if not _vacio(f["DA"]):
            crudos[normalizar(str(f["DA"]))].add(str(f["DA"]))
    assert any(len(v) > 1 for v in crudos.values()), "falta caso de variante de DA"


def _hash_fila(tipo: str, guia: Any, hora: Any) -> str:
    return hashlib.sha256(f"{tipo}|{str(guia).strip()}|{hora}".encode()).hexdigest()


def test_idempotencia_por_fila(
    llegada: tuple[list[str], list[dict[str, Any]]],
    entregas: dict[str, tuple[list[str], list[dict[str, Any]]]],
) -> None:
    """Regla 2: hash(tipo, guía, hora); reimportar = mismo conjunto, sin repetidas salvo las marcadas."""
    series = {"llegada.xlsx": ("llegada", "Waybill Number", "Scan Time", llegada[1])}
    for nombre, (_, filas) in entregas.items():
        series[nombre] = ("entrega", "Waybill No.", "Delivered time", filas)
    for nombre, (tipo, col_guia, col_hora, filas) in series.items():
        hashes = [_hash_fila(tipo, f[col_guia], f[col_hora]) for f in filas]
        repetidas = len(hashes) - len(set(hashes))
        assert hashes == [_hash_fila(tipo, f[col_guia], f[col_hora]) for f in filas], (
            f"{nombre}: no determinista"
        )
        assert repetidas <= REPETIDAS_MARCADAS.get(nombre, 0), (
            f"{nombre}: {repetidas} filas repetidas sin marcar (ver REPETIDAS_MARCADAS)"
        )


# Filas con el mismo hash (tipo, guía, hora) que los fixtures declaran a propósito, por archivo.
REPETIDAS_MARCADAS: dict[str, int] = {}
