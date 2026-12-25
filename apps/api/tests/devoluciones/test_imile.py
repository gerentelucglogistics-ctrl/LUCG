"""Entregas de IMILE sobre un lote de devolución y corte del mes (fase 4.1, D-15, D-16; ADR-035 §9, §10)."""

import uuid
from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios import seguimiento
from app.modules.envios.estados import MARCA_CONFLICTO, EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from tests.conftest import StorageFalso
from tests.devoluciones.ayudas_recibo import (
    Consola,
    LoteListo,
    consola_de,
    estados,
    eventos,
    ficha,
    rechazo,
    recibo,
)
from tests.devoluciones.test_consulta_lote import entrega_imile
from tests.envios.conftest import Actores, EventoSembrado, sembrar_envio
from tests.fabricas import crear_cuenta_imile
from tests.fabricas_devoluciones import sembrar_lote, sembrar_por_devolver
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras
from tests.novedades.ayudas_consola import envio as envio_de_un_bulto

ENTREGADO = ("ENTREGADO", "DESTINATARIO")
EN_CAMINO = ("EN_DEVOLUCION", "BODEGA")
DEVUELTO = ("DEVUELTO_REMITENTE", "REMITENTE")


@pytest.fixture
def consola(
    api: TestClient,
    cabeceras: Cabeceras,
    storage_falso: StorageFalso,
    sesion_lucg: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Consola]:
    with consola_de(api, cabeceras, sesion_lucg, monkeypatch) as c:
        yield c


def _lote_imile(s: Session, actores: Actores, n: int, estado: str = "CON_SALIDA") -> LoteListo:
    contexto_coordinador(s)
    c = crear_cuenta_imile(s)
    creados = [envio_de_un_bulto(s, c, actores) for _ in range(n)]
    bultos = [e.bultos[0] for e in creados]
    lote = sembrar_lote(s, c, bultos, estado, actor=actores["coordinador"])
    return LoteListo(lote, c, [e.envio_id for e in creados], bultos)


def _acta(s: Session, lote: uuid.UUID) -> tuple[str, object]:
    contexto_coordinador(s)
    sql = "select huella, contenido from app.lotes_devolucion where id = :l"
    huella, contenido = s.execute(text(sql), {"l": lote}).one()
    return huella, contenido


@pytest.mark.parametrize("estado", ["CERRADO", "CON_SALIDA"])
def test_antes_del_recibo_la_entrega_de_imile_saca_el_bulto_de_lo_pendiente(
    sesion_lucg: Session, actores: Actores, consola: Consola, estado: str
) -> None:
    s = sesion_lucg
    lote = _lote_imile(s, actores, 2, estado)
    acta = _acta(s, lote.id)
    assert ficha(consola, lote.id)["entregados_por_imile"] == []

    entrega_imile(s, lote.envios[0])
    assert estados(s, lote.bultos) == [ENTREGADO, EN_CAMINO]
    vista = ficha(consola, lote.id, rol="bodega")
    [entregado] = vista["entregados_por_imile"]
    guia = s.execute(text("select guia_lucg from app.envios where id = :e"), {"e": lote.envios[0]}).scalar()
    assert (entregado["bulto_id"], entregado["guia"]) == (str(lote.bultos[0]), guia)
    assert entregado["marcas"] == ["ENTREGADO_POR_IMILE"] and entregado["acciones"] == []
    assert vista["estado"] == estado
    assert _acta(s, lote.id) == acta

    if estado == "CON_SALIDA":
        [pendiente] = consola("GET", f"/lotes/{lote.id}/por-confirmar").json()
        assert pendiente["bulto_id"] == str(lote.bultos[1])
        r = consola("POST", f"/lotes/{lote.id}/recibos", recibo(consola, lote.id, lote.bultos))
        assert rechazo(r) == (409, "BULTOS_CAMBIARON")
        assert [b["bulto_id"] for b in r.json()["extra"]["bultos"]] == [str(lote.bultos[0])]
        assert eventos(s, lote.envios, "DEVUELTO") == []

    entrega_imile(s, lote.envios[1])
    final = ficha(consola, lote.id)
    assert (final["estado"], final["recibos"], final["acciones_permitidas"]) == ("SIN_RECIBO", [], [])
    assert len(final["entregados_por_imile"]) == 2
    assert _acta(s, lote.id) == acta


def test_con_diferencias_la_entrega_de_imile_resuelve_la_que_faltaba(
    sesion_lucg: Session, actores: Actores, consola: Consola
) -> None:
    s = sesion_lucg
    lote = _lote_imile(s, actores, 2)
    r = consola("POST", f"/lotes/{lote.id}/recibos", recibo(consola, lote.id, lote.bultos[:1]))
    assert r.status_code == 201, r.text
    entrega_imile(s, lote.envios[1])
    final = ficha(consola, lote.id)
    assert (final["estado"], final["diferencias"]) == ("RECIBIDO", [])
    assert [b["bulto_id"] for b in final["entregados_por_imile"]] == [str(lote.bultos[1])]


def test_despues_del_recibo_solo_queda_la_marca_de_conflicto(
    sesion_lucg: Session, actores: Actores, consola: Consola
) -> None:
    s = sesion_lucg
    lote = _lote_imile(s, actores, 1)
    r = consola("POST", f"/lotes/{lote.id}/recibos", recibo(consola, lote.id, lote.bultos))
    assert r.status_code == 201, r.text
    entrega_imile(s, lote.envios[0])
    assert estados(s, lote.bultos) == [DEVUELTO]
    estado, marcas = s.execute(
        text("select estado_operativo::text, marcas from app.envios where id = :e"), {"e": lote.envios[0]}
    ).one()
    assert estado == "DEVUELTO_REMITENTE" and MARCA_CONFLICTO in marcas
    final = ficha(consola, lote.id)
    assert (final["estado"], final["entregados_por_imile"]) == ("RECIBIDO", [])


# --- el corte del mes (D-16) ------------------------------------------------------------------------------

DESDE_OCT = datetime(2026, 10, 1, tzinfo=BOGOTA)
CORTE_OCT = datetime(2026, 11, 1, tzinfo=BOGOTA) - timedelta(microseconds=1)


def _oct(dia: int) -> datetime:
    return datetime(2026, 10, dia, 9, 0, tzinfo=BOGOTA)


def _lote_de_octubre(s: Session, actores: Actores) -> LoteListo:
    """Envío vencido antes del 31/10, en un lote cerrado el 28 y con salida el 29.

    Las horas pasadas no se pueden registrar por las rutas: los eventos y el lote se siembran con ellas. El
    recibo sí va por la suya."""
    contexto_coordinador(s)
    c = crear_cuenta_imile(s)
    llegada = EventoSembrado(TipoEvento.IMILE_LLEGADA, _oct(20))
    cierre = EventoSembrado(TipoEvento.LOTE_DEVOLUCION, _oct(28), 0)
    e = sembrar_envio(s, c, [llegada, cierre], estado=EstadoOperativo.EN_DEVOLUCION, fecha_limite=_oct(25))
    # La proyección del bulto la anuncia el último evento del envío (ADR-011).
    s.execute(
        text(
            "select set_config('app.evento_en_curso', id::text, true) from app.eventos"
            " where envio_id = :e order by hora_servidor desc limit 1"
        ),
        {"e": e},
    )
    bulto = s.execute(
        text("update app.bultos set estado = 'EN_DEVOLUCION' where envio_id = :e returning id"), {"e": e}
    ).scalar_one()
    s.execute(text("select set_config('app.evento_en_curso', '', true)"))
    decision = sembrar_por_devolver(s, e, actores["coordinador"])
    lote = sembrar_lote(s, c, [bulto], actor=actores["coordinador"])
    p = {"l": lote, "u": actores["coordinador"], "cierre": _oct(28), "salida": _oct(29), "d": decision}
    s.execute(
        text(
            "update app.lotes_devolucion set estado = 'CERRADO', cerrado_por = :u, cerrado_en = :cierre,"
            " contenido = '{}', huella = repeat('0', 64) where id = :l"
        ),
        p,
    )
    s.execute(text("update app.devoluciones set estado = 'EN_LOTE', lote_id = :l where id = :d"), p)
    s.execute(
        text(
            "update app.lotes_devolucion set estado = 'CON_SALIDA', modalidad = 'LUCG_ENVIA',"
            " salida_en = :salida, salida_registrada_por = :u where id = :l"
        ),
        p,
    )
    return LoteListo(lote, c, [e], [bulto])


def test_confirmar_el_recibo_despues_del_corte_no_cambia_el_mes_anterior(
    sesion_lucg: Session, actores: Actores, consola: Consola
) -> None:
    s = sesion_lucg
    lote = _lote_de_octubre(s, actores)

    def _corte() -> seguimiento.CorteImile:
        contexto_coordinador(s)
        return seguimiento.al_corte(s, lote.cuenta, corte=CORTE_OCT, periodo_desde=DESDE_OCT)

    antes = _corte()
    assert [f.envio_id for f in antes.en_devolucion] == lote.envios
    assert (antes.pendientes, antes.vencidos, antes.tarde) == (1, [], [])

    cinco = date(2026, 11, 5).isoformat()
    cuerpo = recibo(consola, lote.id, lote.bultos, fecha_recibo=cinco)
    r = consola("POST", f"/lotes/{lote.id}/recibos", cuerpo)
    assert r.status_code == 201, r.text
    assert estados(s, lote.bultos) == [DEVUELTO]
    assert _corte() == antes
    # En noviembre ya no cuenta: se recibió el 5.
    fin = datetime(2026, 12, 1, tzinfo=BOGOTA) - timedelta(microseconds=1)
    contexto_coordinador(s)
    nov = seguimiento.al_corte(s, lote.cuenta, corte=fin, periodo_desde=CORTE_OCT + timedelta(microseconds=1))
    assert (nov.pendientes, nov.en_devolucion, nov.vencidos) == (0, [], [])
