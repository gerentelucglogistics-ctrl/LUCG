"""Estados «en inventario» y eventos que pueden mover inventario, derivados de la matriz (D-09, ADR-028 §6).

Pruebas puras: sin base de datos.
"""

from app.modules.envios.estados import (
    EN_INVENTARIO,
    EVENTOS_QUE_MUEVEN_INVENTARIO,
    GRUPO_PANEL,
    MATRIZ,
    ActorTipo,
    EstadoOperativo,
    TipoEvento,
)

E = EstadoOperativo
T = TipoEvento


def test_en_inventario_es_el_grupo_del_panel() -> None:
    assert frozenset({e for e, g in GRUPO_PANEL.items() if g == "en-inventario"}) == EN_INVENTARIO
    assert EN_INVENTARIO == {
        E.RECIBIDO_BODEGA,
        E.CON_DIFERENCIA_RECEPCION,
        E.DISPONIBLE_ASIGNACION,
        E.BLOQUEADO_BODEGA,
    }


def _recalculado() -> frozenset[TipoEvento]:
    """Recalcula desde MATRIZ: un destino sin `hacia` cuenta como el origen; un origen None, fuera del grupo."""
    movidos = set()
    for (desde, evento, _), destinos in MATRIZ.items():
        for d in destinos:
            hacia = desde if d.hacia is None else d.hacia
            if (desde in EN_INVENTARIO) != (hacia in EN_INVENTARIO):
                movidos.add(evento)
    return frozenset(movidos | {T.CORRECCION, T.IMILE_LLEGADA, T.IMILE_ENTREGA, T.SINIESTRO})


def test_eventos_que_mueven_inventario_salen_de_la_matriz() -> None:
    assert _recalculado() == EVENTOS_QUE_MUEVEN_INVENTARIO


def test_eventos_que_mueven_inventario_lista_fija() -> None:
    """Fija la lista de hoy: un cambio de la matriz que la altere debe revisarse a conciencia (D-09)."""
    assert (
        frozenset(
            {
                T.ASIGNADO,
                T.BLOQUEADO,
                T.DESASIGNADO,
                T.ENTREGA_TRANSPORTADOR_TERCERO,
                T.IMILE_ENTREGA,
                T.IMILE_LLEGADA,
                T.LOTE_DEVOLUCION,
                T.NOVEDAD_DECISION,
                T.RECEPCION_ESCANEO,
                T.SINIESTRO,
                T.CORRECCION,
            }
        )
        == EVENTOS_QUE_MUEVEN_INVENTARIO
    )


def test_clasificar_y_desbloquear_no_mueven_inventario() -> None:
    """Pasan entre estados del mismo grupo: no cambian la pertenencia al inventario."""
    assert T.CLASIFICADO not in EVENTOS_QUE_MUEVEN_INVENTARIO
    assert T.DESBLOQUEADO not in EVENTOS_QUE_MUEVEN_INVENTARIO


def test_bloqueado_esta_por_la_fila_desde_devuelto_bodega() -> None:
    """BLOQUEADO entra por DEVUELTO_BODEGA → BLOQUEADO_BODEGA; desde RECIBIDO_BODEGA no mueve el bulto, por
    eso el conjunto es solo un prefiltro por tipo (ADR-028 §6)."""
    assert T.BLOQUEADO in EVENTOS_QUE_MUEVEN_INVENTARIO
    (d,) = MATRIZ[(E.DEVUELTO_BODEGA, T.BLOQUEADO, ActorTipo.USUARIO)]
    assert E.DEVUELTO_BODEGA not in EN_INVENTARIO
    assert d.hacia in EN_INVENTARIO
    (desde_recibido,) = MATRIZ[(E.RECIBIDO_BODEGA, T.BLOQUEADO, ActorTipo.USUARIO)]
    assert {E.RECIBIDO_BODEGA, desde_recibido.hacia} <= EN_INVENTARIO
