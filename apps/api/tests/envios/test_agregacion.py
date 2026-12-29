"""Agregación de bultos al envío (D-02): paridad con `docs/dominio/transiciones.md` y propiedades.

T-2.2-01 (la agregación del código es la del documento) y T-2.2-02 (envío terminal si y solo si todos sus
bultos son terminales, sobre las 441 combinaciones de dos bultos).
"""

import itertools
import re
from functools import cache
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.modules.envios.estados import (
    ORDEN_FLUJO,
    POR_RECIBIR,
    POSICION,
    REGLAS_AGREGACION,
    TERMINALES,
    EstadoOperativo,
    agregar_estado,
    devuelto_completo,
    indice_representante,
    regla_agregacion,
)

E = EstadoOperativo
RAIZ = Path(__file__).resolve().parents[4]
TRANSICIONES = RAIZ / "docs" / "dominio" / "transiciones.md"
CAB_REGLAS = ["regla", "condición", "estado del envío"]
CAB_ORDEN = ["posición", "estado"]
PARES = list(itertools.product(EstadoOperativo, repeat=2))


# Copia de celdas/tablas de tests/envios/test_estados_vs_doc.py (no se importa otro módulo de pruebas).
def celdas(linea: str) -> list[str]:
    return [c.strip() for c in linea.strip().strip("|").split("|")]


def tablas(texto: str) -> list[tuple[list[str], list[list[str]]]]:
    res: list[tuple[list[str], list[list[str]]]] = []
    lineas = texto.split("\n")
    i = 0
    while i < len(lineas):
        linea = lineas[i]
        if linea.startswith("|") and i + 1 < len(lineas) and re.match(r"^\|[\s:|-]+\|?\s*$", lineas[i + 1]):
            cab = celdas(linea)
            filas = []
            i += 2
            while i < len(lineas) and lineas[i].startswith("|"):
                filas.append(celdas(lineas[i]))
                i += 1
            res.append((cab, filas))
            continue
        i += 1
    return res


@cache
def _tablas_doc() -> list[tuple[list[str], list[list[str]]]]:
    return tablas(TRANSICIONES.read_text(encoding="utf-8"))


def _filas_doc(cabecera: list[str]) -> list[list[str]]:
    encontradas = [filas for cab, filas in _tablas_doc() if cab == cabecera]
    assert len(encontradas) == 1, f"transiciones.md debe tener una tabla con cabecera {cabecera}"
    return encontradas[0]


def test_reglas_iguales_al_documento() -> None:
    def destino(celda: str) -> E | None:
        return None if celda.startswith("(") else E(celda)

    doc = {r: destino(d) for r, _, d in _filas_doc(CAB_REGLAS)}
    assert list(doc) == ["A1", "A2", "A3", "A4"]
    assert doc == dict(REGLAS_AGREGACION)
    assert REGLAS_AGREGACION["A2"] is E.ENTREGADO_PARCIAL
    assert REGLAS_AGREGACION["A3"] is E.CON_DIFERENCIA_RECEPCION
    # La condición de A3 nombra exactamente los estados por recibir del código.
    condicion_a3 = _filas_doc(CAB_REGLAS)[2][1]
    assert set(re.findall(r"[A-Z][A-Z_]+[A-Z]", condicion_a3)) == {str(e) for e in POR_RECIBIR}


def test_orden_igual_al_documento() -> None:
    doc = [(int(p), E(e)) for p, e in _filas_doc(CAB_ORDEN)]
    assert doc == list(enumerate(ORDEN_FLUJO, 1))
    assert sorted(ORDEN_FLUJO) == sorted(EstadoOperativo)
    assert len(ORDEN_FLUJO) == 21
    assert dict(POSICION) == {e: i for i, e in enumerate(ORDEN_FLUJO, 1)}


def test_terminales_detras_de_los_no_terminales() -> None:
    assert {e for e in ORDEN_FLUJO[-len(TERMINALES) :]} == TERMINALES


@pytest.mark.parametrize(("a", "b"), PARES, ids=[f"{a}+{b}" for a, b in PARES])
def test_441_combinaciones(a: E, b: E) -> None:
    assert agregar_estado([a, b]) in EstadoOperativo
    assert regla_agregacion([a, b]) in REGLAS_AGREGACION


def test_terminal_si_y_solo_si_todos_terminales() -> None:
    for a, b in PARES:
        terminal = agregar_estado([a, b]) in TERMINALES
        assert terminal == (a in TERMINALES and b in TERMINALES), (a, b)


def test_simetria_e_idempotencia() -> None:
    for a, b in PARES:
        assert agregar_estado([a, b]) == agregar_estado([b, a]), (a, b)
    for a in EstadoOperativo:
        assert agregar_estado([a, a]) == a
        assert agregar_estado([a]) == a
        assert regla_agregacion([a]) == "A1"


@given(st.lists(st.sampled_from(list(EstadoOperativo)), min_size=1, max_size=6))
def test_n_bultos(estados: list[E]) -> None:
    assert agregar_estado(estados) == agregar_estado(sorted(set(estados)))
    assert regla_agregacion(estados) == regla_agregacion(sorted(set(estados)))
    assert agregar_estado(estados) in EstadoOperativo
    assert (agregar_estado(estados) in TERMINALES) == all(e in TERMINALES for e in estados)


@pytest.mark.parametrize(
    ("estados", "esperado", "regla"),
    [
        ([E.ENTREGADO, E.EN_RUTA], E.ENTREGADO_PARCIAL, "A2"),
        ([E.RECIBIDO_BODEGA, E.GUIA_CREADA], E.CON_DIFERENCIA_RECEPCION, "A3"),
        ([E.EN_RUTA, E.SINIESTRADO], E.EN_RUTA, "A4"),
        ([E.ENTREGADO, E.SINIESTRADO], E.SINIESTRADO, "A4"),
        ([E.ENTREGADO, E.DEVUELTO_REMITENTE], E.ENTREGADO, "A4"),
        ([E.ENTREGADO, E.FALTANTE], E.ENTREGADO_PARCIAL, "A2"),
        ([E.ANULADO, E.ENTREGADO], E.ENTREGADO, "A4"),
        ([E.GUIA_CREADA, E.PENDIENTE_RECOGIDA], E.GUIA_CREADA, "A4"),
        ([E.GUIA_CREADA, E.ANULADO], E.GUIA_CREADA, "A4"),
    ],
)
def test_casos_documentados(estados: list[E], esperado: E, regla: str) -> None:
    assert agregar_estado(estados) == esperado
    assert regla_agregacion(estados) == regla


def test_indice_representante() -> None:
    assert indice_representante([E.ENTREGADO, E.EN_RUTA]) == 1
    assert indice_representante([E.EN_RUTA, E.ENTREGADO, E.EN_RUTA]) == 0
    assert indice_representante([E.RECIBIDO_BODEGA, E.GUIA_CREADA]) == 0
    assert indice_representante([E.SINIESTRADO]) == 0
    # A2 sin bulto ENTREGADO_PARCIAL: el no terminal de menor posición (EN_PODER_REPARTIDOR 11 < EN_RUTA 14).
    assert indice_representante([E.ENTREGADO, E.EN_RUTA, E.EN_PODER_REPARTIDOR]) == 2
    # A3: el no terminal fuera de por recibir de menor posición, sin contar los por recibir.
    assert indice_representante([E.GUIA_CREADA, E.EN_RUTA, E.RECIBIDO_BODEGA]) == 2
    # Un bulto ya ENTREGADO_PARCIAL es candidato directo.
    assert indice_representante([E.ENTREGADO, E.EN_RUTA, E.ENTREGADO_PARCIAL]) == 2


def test_representante_tiene_estado_coherente() -> None:
    for a, b in PARES:
        i = indice_representante([a, b])
        representante = [a, b][i]
        agregado = agregar_estado([a, b])
        if representante != agregado:
            assert regla_agregacion([a, b]) in ("A2", "A3"), (a, b)
            assert representante not in TERMINALES
            assert regla_agregacion([a, b]) == "A2" or representante not in POR_RECIBIR


def test_lista_vacia() -> None:
    with pytest.raises(ValueError):
        agregar_estado([])
    with pytest.raises(ValueError):
        regla_agregacion([])
    with pytest.raises(ValueError):
        indice_representante([])


@pytest.mark.parametrize(
    ("estados", "esperado"),
    [
        ([E.DEVUELTO_REMITENTE], True),
        ([E.DEVUELTO_REMITENTE, E.SINIESTRADO], True),
        ([E.DEVUELTO_REMITENTE, E.ENTREGADO], False),
        ([E.DEVUELTO_REMITENTE, E.SINIESTRADO, E.ENTREGADO], False),
        ([E.DEVUELTO_REMITENTE, E.EN_RUTA], False),
        ([E.SINIESTRADO], False),
        ([], False),
    ],
)
def test_devuelto_completo(estados: list[E], esperado: bool) -> None:
    """También con los textos que llegan de la base."""
    assert devuelto_completo(estados) is esperado
    assert devuelto_completo([e.value for e in estados]) is esperado
