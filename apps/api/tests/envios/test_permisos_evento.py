"""Cada tipo de evento de actor USUARIO tiene un permiso de negocio (D-06) con el reparto de D-07, D-08 y D-09.

La parte contra Postgres (sin permiso → 403 sin insertar) la agrega el plan 08 en este mismo archivo.
"""

import re
from pathlib import Path

import pytest

from app.core.permisos import EXTERNOS, PERMISOS, permisos_de
from app.modules.envios.estados import (
    EVENTOS_SIN_CAMBIO,
    FILA_CORRECCION,
    FILAS,
    ActorTipo,
    TipoEvento,
)
from app.modules.envios.permisos_evento import PERMISO_EVENTO, permiso_de_evento

RAIZ = Path(__file__).resolve().parents[4]
DOC = RAIZ / "docs" / "dominio" / "permisos.md"
_T = TipoEvento


# Copia de celdas/tablas de tests/test_permisos.py (no se importa entre pruebas).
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


def _permitidos(rol: str) -> frozenset[TipoEvento]:
    suyos = permisos_de([rol])
    return frozenset(t for t, p in PERMISO_EVENTO.items() if p in suyos)


def test_todo_evento_usuario_tiene_permiso() -> None:
    """T-2.2-08: ni faltan tipos de USUARIO ni sobran tipos solo de CONECTOR o SISTEMA."""
    de_usuario = (
        {f.evento for f in FILAS if f.actor == ActorTipo.USUARIO}
        | {t for t, a in EVENTOS_SIN_CAMBIO if a == ActorTipo.USUARIO}
        | {FILA_CORRECCION.evento}
    )
    assert de_usuario == set(PERMISO_EVENTO)


def test_permisos_existen() -> None:
    assert set(PERMISO_EVENTO.values()) <= set(PERMISOS)


def test_evento_permiso_igual_al_documento() -> None:
    encontradas = [t for t in tablas(DOC.read_text(encoding="utf-8")) if t[0] == ["evento", "permiso"]]
    assert len(encontradas) == 1
    filas = encontradas[0][1]
    doc = {TipoEvento(f[0]): f[1] for f in filas}
    assert len(doc) == len(filas), "evento repetido en el documento"
    assert doc == dict(PERMISO_EVENTO)


@pytest.mark.parametrize("rol", ["administrador", "operador"])
def test_externos_solo_crean_y_anulan(rol: str) -> None:
    """D-08, T-2.2-09."""
    assert {PERMISO_EVENTO[t] for t in _permitidos(rol)} <= {"envios.crear", "envios.anular"}
    assert _permitidos(rol) == {_T.ENVIO_CREADO, _T.RELACION_IMPORTADA, _T.ANULADO}


def test_consulta_no_registra() -> None:
    assert _permitidos("consulta") == frozenset()


def test_siniestro_solo_coordinador() -> None:
    """D-09, T-2.2-10."""
    assert PERMISOS[PERMISO_EVENTO[_T.SINIESTRO]] == {"superadministrador", "coordinador"}


_BODEGA = frozenset(
    {
        _T.RECEPCION_ESCANEO,
        _T.RECEPCION_CERRADA,
        _T.DIFERENCIA_RECEPCION,
        _T.CLASIFICADO,
        _T.BLOQUEADO,
        _T.RETORNO_BODEGA,
    }
)
_REPARTIDOR = frozenset(
    {
        _T.CUSTODIA_REPARTIDOR,
        _T.TRANSFERENCIA,
        _T.RUTA_INICIADA,
        _T.INTENTO_EXITOSO,
        _T.INTENTO_PARCIAL,
        _T.INTENTO_FALLIDO,
        _T.REPROGRAMADO,
        _T.RECAUDO_COBRADO,
    }
)
_COORDINADOR = _BODEGA | {
    _T.ENVIO_CREADO,
    _T.RELACION_IMPORTADA,
    _T.ANULADO,
    _T.DESBLOQUEADO,
    _T.ASIGNADO,
    _T.DESASIGNADO,
    _T.FALTANTE,
    _T.REPROGRAMADO,
    _T.NOVEDAD_DECISION,
    _T.LOTE_DEVOLUCION,
    _T.DEVUELTO,
    _T.ENTREGA_TRANSPORTADOR_TERCERO,
    _T.SINIESTRO,
    _T.CORRECCION,
    _T.RECAUDO_COBRADO,
    _T.RECAUDO_LEGALIZADO,
    _T.RECAUDO_GIRADO,
}


@pytest.mark.parametrize(
    ("rol", "esperados"),
    [("bodega", _BODEGA), ("coordinador", _COORDINADOR), ("repartidor", _REPARTIDOR)],
)
def test_reparto_d07(rol: str, esperados: frozenset[TipoEvento]) -> None:
    assert _permitidos(rol) == esperados


def test_superadministrador_registra_todo() -> None:
    assert _permitidos("superadministrador") == set(PERMISO_EVENTO)


def test_fisico_es_interno() -> None:
    """T-2.2-09: ningún rol externo registra un evento físico."""
    fisicos = {
        _T.RECEPCION_ESCANEO,
        _T.CUSTODIA_REPARTIDOR,
        _T.TRANSFERENCIA,
        _T.INTENTO_EXITOSO,
        _T.INTENTO_PARCIAL,
        _T.INTENTO_FALLIDO,
        _T.RETORNO_BODEGA,
    }
    for t in fisicos:
        assert PERMISOS[PERMISO_EVENTO[t]].isdisjoint(EXTERNOS), t


def test_eventos_sin_permiso_lanzan_keyerror() -> None:
    assert permiso_de_evento(_T.SINIESTRO) == "envios.siniestro"
    for t in (_T.IMILE_LLEGADA, _T.IMILE_ENTREGA, _T.CARGO_GENERADO):
        with pytest.raises(KeyError):
            permiso_de_evento(t)
