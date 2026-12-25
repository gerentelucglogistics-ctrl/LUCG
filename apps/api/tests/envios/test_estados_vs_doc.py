"""La matriz del código es exactamente la del acta firmada (docs/dominio/transiciones.md). T-01.1-06."""

import re
from functools import cache
from pathlib import Path

from app.modules.envios.estados import (
    CUALQUIERA,
    EVENTOS_SIN_CAMBIO,
    FILA_CORRECCION,
    FILAS,
    IGUAL,
    MATRIZ,
    NO_TERMINAL,
    NO_TERMINALES,
    NUEVO,
    TERMINALES,
    ActorTipo,
    EstadoOperativo,
    TipoEvento,
)

RAIZ = Path(__file__).resolve().parents[4]
TRANSICIONES = RAIZ / "docs" / "dominio" / "transiciones.md"
CAB_MATRIZ = ["desde", "evento", "actor", "hacia", "custodia", "hito", "condición"]
CAB_EVENTOS = ["evento", "actor", "efecto", "hito"]

Fila5 = tuple[str, str, str, str, str]


# Copia de celdas/tablas de scripts/tests/dominio_check.py (no se importa el script).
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
    return [f for cab, fs in _tablas_doc() if cab == cabecera for f in fs]


def _expandir_doc(desde: str) -> list[str]:
    no_terminales = [e.value for e in EstadoOperativo if e not in TERMINALES]
    if desde == NO_TERMINAL:
        return no_terminales
    if desde == CUALQUIERA:
        return [e.value for e in EstadoOperativo]
    return [desde]


def test_filas_literales_iguales_al_documento() -> None:
    """Mismo orden que el acta: CORRECCION cierra la tabla USUARIO/SISTEMA, antes de la de CONECTOR."""
    doc = [tuple(f) for f in _filas_doc(CAB_MATRIZ)]
    usuario = [f for f in FILAS if f.actor is not ActorTipo.CONECTOR]
    conector = [f for f in FILAS if f.actor is ActorTipo.CONECTOR]
    codigo = [
        (f.desde, f.evento.value, f.actor.value, f.hacia, f.custodia, f.hito, f.condicion)
        for f in (*usuario, FILA_CORRECCION, *conector)
    ]
    assert codigo == doc


def test_matriz_expandida_igual_al_documento() -> None:
    doc: set[Fila5] = set()
    for desde, ev, actor, hacia, cust, *_ in _filas_doc(CAB_MATRIZ):
        for origen in _expandir_doc(desde):
            doc.add((origen, ev, actor, hacia, cust))

    codigo: set[Fila5] = set()
    for (origen, ev, actor), destinos in MATRIZ.items():
        for d in destinos:
            cust = IGUAL.value if d.custodia is IGUAL else d.custodia.value
            codigo.add((origen.value if origen else NUEVO, ev.value, actor.value, d.hacia.value, cust))
    f = FILA_CORRECCION
    for origen in _expandir_doc(f.desde):
        codigo.add((origen, f.evento.value, f.actor.value, f.hacia, f.custodia))

    assert codigo == doc


def test_eventos_sin_cambio_iguales_al_documento() -> None:
    doc = {(f[0], f[1]) for f in _filas_doc(CAB_EVENTOS)}
    assert {(e.value, a.value) for e, a in EVENTOS_SIN_CAMBIO} == doc


def test_eventos_sin_cambio_origenes_restringidos() -> None:
    """TRANSFERENCIA solo entre repartidores; el acta cierra también bultos por recibir (D-11 de 2.3)."""
    u = ActorTipo.USUARIO
    assert EVENTOS_SIN_CAMBIO[(TipoEvento.TRANSFERENCIA, u)] == {EstadoOperativo.EN_PODER_REPARTIDOR}
    assert EVENTOS_SIN_CAMBIO[(TipoEvento.RECEPCION_CERRADA, u)] == {
        EstadoOperativo.GUIA_CREADA,
        EstadoOperativo.RECIBIDO_BODEGA,
        EstadoOperativo.CON_DIFERENCIA_RECEPCION,
    }


def test_eventos_sin_cambio_origenes_iguales_al_documento() -> None:
    """Orígenes: los estados que nombra el efecto; si no nombra ninguno, cualquier estado."""
    for evento, actor, efecto, _ in _filas_doc(CAB_EVENTOS):
        nombrados = {e for e in EstadoOperativo if re.search(rf"\b{e.value}\b", efecto)}
        clave = (TipoEvento(evento), ActorTipo(actor))
        assert EVENTOS_SIN_CAMBIO[clave] == (nombrados or set(EstadoOperativo)), evento


def test_filas_de_cierre_y_segunda_visita_de_3_4() -> None:
    """D-11, D-05, D-06 (ADR-033 §1): FALTANTE desde todo estado de calle, otra visita el mismo día y
    NOVEDAD_DECISION sin cambio sobre DISPONIBLE_ASIGNACION."""
    u, e = ActorTipo.USUARIO, EstadoOperativo
    for desde in (e.EN_RUTA, e.EN_PODER_REPARTIDOR, e.CON_NOVEDAD, e.REPROGRAMADO, e.ENTREGADO_PARCIAL):
        (d,) = MATRIZ[(desde, TipoEvento.FALTANTE, u)]
        assert (d.hacia, d.custodia.value) == (e.FALTANTE, "NINGUNA"), desde
    (d,) = MATRIZ[(e.CON_NOVEDAD, TipoEvento.INTENTO_FALLIDO, u)]
    assert (d.hacia, d.custodia) == (e.CON_NOVEDAD, IGUAL)
    assert EVENTOS_SIN_CAMBIO[(TipoEvento.NOVEDAD_DECISION, u)] == {e.DISPONIBLE_ASIGNACION}
    assert (e.DISPONIBLE_ASIGNACION, TipoEvento.NOVEDAD_DECISION, u) not in MATRIZ
    for desde, ev in (
        (e.CON_NOVEDAD, TipoEvento.INTENTO_EXITOSO),
        (e.FALTANTE, TipoEvento.RETORNO_BODEGA),
    ):
        (d,) = MATRIZ[(desde, ev, u)]
        assert "por confirmar" not in d.condicion, (desde, ev)


def test_lote_devolucion_desde_recibido_bodega_de_4_1() -> None:
    """D-14 (ADR-035): se devuelve sin clasificar, custodia igual; nunca desde la calle ni un terminal."""
    u, e, lote = ActorTipo.USUARIO, EstadoOperativo, TipoEvento.LOTE_DEVOLUCION
    (d,) = MATRIZ[(e.RECIBIDO_BODEGA, lote, u)]
    assert (d.hacia, d.custodia) == (e.EN_DEVOLUCION, IGUAL)
    for desde in (e.ASIGNADO, e.EN_RUTA, e.ENTREGADO):
        assert (desde, lote, u) not in MATRIZ, desde


def test_casos_de_borde_del_conector_no_estan_en_la_matriz() -> None:
    """D-12: la derivación los trata como conflicto."""
    c = ActorTipo.CONECTOR
    assert (EstadoOperativo.ENTREGADO, TipoEvento.IMILE_ENTREGA, c) not in MATRIZ
    assert (EstadoOperativo.SINIESTRADO, TipoEvento.IMILE_ENTREGA, c) not in MATRIZ
    assert (EstadoOperativo.RECIBIDO_BODEGA, TipoEvento.IMILE_LLEGADA, c) not in MATRIZ
    # D-09 de 1.2: la llegada tardía es un caso de borde de la derivación, no una fila de la matriz.
    assert (EstadoOperativo.ENTREGADO, TipoEvento.IMILE_LLEGADA, c) not in MATRIZ


def test_ningun_terminal_sale_por_la_matriz() -> None:
    """R14: un terminal solo sale por CORRECCION, que no está en MATRIZ."""
    assert not any(origen in TERMINALES for origen, _, _ in MATRIZ)
    assert all(ev is not TipoEvento.CORRECCION for _, ev, _ in MATRIZ)


def test_conjuntos_de_estados() -> None:
    assert len(TERMINALES) == 5
    assert len(NO_TERMINALES) == 16
    assert TERMINALES | NO_TERMINALES == set(EstadoOperativo)


def test_envio_creado_tiene_dos_destinos() -> None:
    destinos = MATRIZ[(None, TipoEvento.ENVIO_CREADO, ActorTipo.USUARIO)]
    assert [d.hacia for d in destinos] == [EstadoOperativo.GUIA_CREADA, EstadoOperativo.PENDIENTE_RECOGIDA]
    assert all(len(v) == 1 for k, v in MATRIZ.items() if k[1] is not TipoEvento.ENVIO_CREADO)
