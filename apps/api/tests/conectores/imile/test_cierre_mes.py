"""Cierre de mes IMILE: periodo y reporte congelados en una transacción (fase 1.5; D-06..D-08, ADR-018).

Los datos del módulo (llegada, entregas del mes y del día en una cuenta nueva) viven en la transacción del
módulo; cada prueba corre en un SAVEPOINT de `sesion_compartida` y se revierte. Nada se confirma: el periodo y
los reportes son inmutables y no se podrían limpiar. Las aserciones se acotan a la cuenta del módulo, porque
la base local guarda cuentas confirmadas por otras pruebas (CLI, worker).
"""

import json
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.modules.conectores.imile import cierre_mes
from app.modules.conectores.imile.cierre_mes import (
    calcular_reporte,
    cerrar_mes,
    corte_del_periodo,
    huella_reporte,
    obtener_reporte,
)
from app.modules.conectores.imile.errores import IntegridadReporte, ReporteNoExiste
from app.modules.conectores.imile.esquemas_cierre import (
    CierreMesOut,
    EntregasMesImile,
    ReporteImile,
)
from app.modules.envios.esquemas_seguimiento import AvisoDatosOut, MultaOut
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.envios.vencimientos import LEYENDA_POR_CONFIRMAR
from app.modules.liquidacion.errores import PeriodoInvalido
from tests.conectores.imile.conftest import (
    ARCHIVOS_FIXTURES,
    importar_bytes,
    importar_todas,
    libro_de,
    valores_fila,
)
from tests.envios.conftest import nuevo_evento
from tests.fabricas import (
    PLAZO_IMILE,
    crear_contrato,
    crear_cuenta,
    crear_cuenta_imile,
    fijar_contexto,
    sesion_en,
)
from tests.liquidacion.conftest import confirmar_da, crear_repartidor, sufijo

AHORA_NOV = datetime(2026, 11, 15, 12, 0, tzinfo=UTC)
AHORA_DIC = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
ACTOR = uuid.uuid4()


@pytest.fixture(scope="module")
def cuenta(conexion_compartida: Connection, storage_compartido: dict[str, bytes]) -> uuid.UUID:
    with sesion_en(conexion_compartida) as s:
        cuenta = crear_cuenta_imile(s)
        importar_todas(s, cuenta, *ARCHIVOS_FIXTURES)
    return cuenta


@pytest.fixture
def sesion_lucg(sesion_compartida: Session) -> Iterator[Session]:
    """Savepoint de la prueba con ACTOR como coordinador activo en app.usuarios (cerrar_mes lo valida)."""
    sesion_compartida.execute(
        text(
            "insert into app.usuarios (id, org_tipo, nombre, roles, estado)"
            " values (:i, 'lucg', 'Usuario de prueba', array['coordinador'], 'ACTIVO')"
        ),
        {"i": ACTOR},
    )
    yield sesion_compartida


Cerrar = Callable[..., CierreMesOut]


@pytest.fixture
def cerrar(sesion_lucg: Session, cierre_sin_bloqueos: Callable[[Session], None]) -> Cerrar:
    """`cerrar_mes` sin los bloqueos de D-09 de ninguna cuenta (DA resueltos en el savepoint)."""

    def _cerrar(periodo: str, *, actor_id: uuid.UUID = ACTOR, ahora: datetime) -> CierreMesOut:
        cierre_sin_bloqueos(sesion_lucg)
        return cerrar_mes(sesion_lucg, periodo, actor_id=actor_id, ahora=ahora)

    return _cerrar


def _ultimas_en(s: Session, cuenta: uuid.UUID, periodo: str) -> int:
    """Conteo independiente: envíos cuya última IMILE_ENTREGA sin conflicto cae en el mes de Bogotá."""
    return int(
        s.execute(
            text(
                "select count(*) from (select distinct on (envio_id) envio_id, hora_dispositivo"
                " from app.eventos"
                " where cuenta_id = :c and tipo = 'IMILE_ENTREGA' and (payload -> '_servidor') is null"
                " order by envio_id, hora_dispositivo desc, id desc) x"
                " where to_char(x.hora_dispositivo at time zone 'America/Bogota', 'YYYY-MM') = :p"
            ),
            {"c": cuenta, "p": periodo},
        ).scalar_one()
    )


def _fila_periodo(s: Session, periodo: str) -> Any:
    return (
        s.execute(
            text("select estado, totales from app.periodos_liquidacion where periodo = :p"), {"p": periodo}
        )
        .mappings()
        .first()
    )


def _reportes(s: Session, cuenta: uuid.UUID) -> list[Any]:
    return list(
        s.execute(
            text(
                "select periodo, corte, reporte, huella, cerrado_por, cerrado_en"
                " from app.reportes_cierre_imile where cuenta_id = :c order by periodo"
            ),
            {"c": cuenta},
        ).mappings()
    )


# --- corte ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("periodo", "esperado"),
    [
        ("2026-11", datetime(2026, 12, 1, 4, 59, 59, 999999, tzinfo=UTC)),
        ("2026-12", datetime(2027, 1, 1, 4, 59, 59, 999999, tzinfo=UTC)),
        ("2026-02", datetime(2026, 3, 1, 4, 59, 59, 999999, tzinfo=UTC)),
    ],
)
def test_corte_ultimo_instante_del_mes_en_bogota(periodo: str, esperado: datetime) -> None:
    corte = corte_del_periodo(periodo)
    assert corte == esperado and corte.tzinfo == UTC


def test_corte_periodo_invalido() -> None:
    with pytest.raises(PeriodoInvalido):
        corte_del_periodo("2026-13")


# --- tracer: cierre conjunto ----------------------------------------------------------------------------


def test_tracer_cerrar_mes_congela_periodo_y_reporte(
    sesion_lucg: Session, cuenta: uuid.UUID, cerrar: Cerrar
) -> None:
    s = sesion_lucg
    cerrado = cerrar("2026-10", ahora=AHORA_NOV)
    assert cerrado.estado == "CERRADO" and cerrado.cerrado_por == ACTOR and len(cerrado.huella or "") == 64
    (mio,) = [r for r in cerrado.reportes if r.cuenta_id == cuenta]

    fila = _fila_periodo(s, "2026-10")
    assert fila["estado"] == "CERRADO"
    assert fila["totales"]["reportes_imile"][str(cuenta)] == mio.huella
    assert set(fila["totales"]["reportes_imile"]) == {str(r.cuenta_id) for r in cerrado.reportes}

    (rep,) = _reportes(s, cuenta)
    assert (rep["periodo"], rep["huella"], rep["cerrado_por"]) == ("2026-10", mio.huella, ACTOR)
    assert rep["corte"] == corte_del_periodo("2026-10") and rep["cerrado_en"] == AHORA_NOV
    assert rep["reporte"]["entregas"]["total"] == _ultimas_en(s, cuenta, "2026-10") > 0
    assert "congelado_en" not in rep["reporte"]["aviso"]  # la hora del congelado es la de la fila


def test_tracer_reporte_de_entregas_por_municipio_y_repartidor(
    sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    r = calcular_reporte(sesion_lucg, cuenta, "2026-10", ahora=AHORA_NOV)
    e = r.entregas
    assert e.total == sum(m.entregas for m in e.por_municipio) == sum(x.entregas for x in e.por_repartidor)
    # Sin equivalencias confirmadas todo es PENDIENTE, con sus DA.
    assert {x.clase for x in e.por_repartidor} == {"PENDIENTE"}
    assert all(x.repartidor_id is None and x.nombre is None for x in e.por_repartidor)
    assert e.por_repartidor[0].das == sorted(e.por_repartidor[0].das) and e.por_repartidor[0].das
    assert r.corte == corte_del_periodo("2026-10") and r.aviso.calculado_en == r.corte


def test_tracer_reporte_agrupa_por_repartidor_confirmado(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    s = sesion_lucg
    nombre = f"Repartidor cierre {sufijo()}"
    rep = crear_repartidor(s, nombre)
    confirmar_da(s, cuenta, "repartidor 01", rep)
    confirmar_da(s, cuenta, "repartidor 02", rep)
    confirmar_da(s, cuenta, "repartidor 05", None, "No es repartidor de la operación")
    filas = calcular_reporte(s, cuenta, "2026-10", ahora=AHORA_NOV).entregas.por_repartidor
    assert [f.clase for f in filas][:2] == ["LIQUIDABLE", "NO_LIQUIDABLE"]
    liquidable, no_liquidable = filas[0], filas[1]
    assert (liquidable.repartidor_id, liquidable.nombre) == (rep, nombre)
    assert liquidable.das == ["repartidor 01", "repartidor 02"] and liquidable.entregas > 0
    assert (no_liquidable.repartidor_id, no_liquidable.nombre, no_liquidable.das) == (
        None,
        None,
        ["repartidor 05"],
    )
    assert all(f.clase == "PENDIENTE" for f in filas[2:])


def test_tracer_cuentas_del_cierre_hasta_el_corte(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    s = sesion_lucg
    otra = crear_cuenta_imile(s)  # sin eventos IMILE: no entra
    cuentas = cierre_mes._cuentas_del_cierre(s, corte_del_periodo("2026-10"))
    assert cuenta in cuentas and otra not in cuentas
    assert cuenta not in cierre_mes._cuentas_del_cierre(s, corte_del_periodo("2026-08"))


def test_tracer_periodo_sin_cuentas_imile_cierra_con_mapa_vacio(sesion_lucg: Session, cerrar: Cerrar) -> None:
    s = sesion_lucg
    cerrado = cerrar("2026-08", ahora=AHORA_NOV)
    assert cerrado.estado == "CERRADO" and cerrado.reportes == []
    assert _fila_periodo(s, "2026-08")["totales"]["reportes_imile"] == {}


def test_tracer_cerrar_dos_veces_devuelve_lo_congelado(
    sesion_lucg: Session, cuenta: uuid.UUID, cerrar: Cerrar
) -> None:
    s = sesion_lucg
    primero = cerrar("2026-10", ahora=AHORA_NOV)
    segundo = cerrar("2026-10", actor_id=uuid.uuid4(), ahora=AHORA_DIC)
    assert segundo.model_dump() == primero.model_dump()
    assert len(_reportes(s, cuenta)) == 1


def test_tracer_cerrar_mes_no_escribe_eventos(
    sesion_lucg: Session, cuenta: uuid.UUID, cerrar: Cerrar
) -> None:
    s = sesion_lucg
    contar = text("select count(*) from app.eventos where cuenta_id = :c")
    antes = s.execute(contar, {"c": cuenta}).scalar_one()
    cerrar("2026-10", ahora=AHORA_NOV)
    assert s.execute(contar, {"c": cuenta}).scalar_one() == antes


def test_huella_es_sha256_del_json_canonico_entero(
    sesion_lucg: Session, cuenta: uuid.UUID, cerrar: Cerrar, cierre_sin_bloqueos: Callable[[Session], None]
) -> None:
    s = sesion_lucg
    cierre_sin_bloqueos(s)  # antes del borrador: resolver los DA cambia su clase en el reporte
    borrador = calcular_reporte(s, cuenta, "2026-10", ahora=AHORA_NOV)
    cerrado = cerrar("2026-10", ahora=AHORA_NOV)
    (mio,) = [r for r in cerrado.reportes if r.cuenta_id == cuenta]
    assert huella_reporte(borrador) == mio.huella
    (rep,) = _reportes(s, cuenta)
    assert cierre_mes._huella(rep["reporte"]) == mio.huella


# --- transacción ----------------------------------------------------------------------------------------


def test_transaccion_rollback_si_falla_el_insert_del_reporte(
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    cerrar: Cerrar,
) -> None:
    s = sesion_lucg
    # Una huella que la base rechaza (check de 64 hex): el insert falla después del UPDATE del periodo.
    monkeypatch.setattr(cierre_mes, "_huella", lambda _d: "no-es-una-huella")
    with pytest.raises(DBAPIError, match="check"), s.begin_nested():
        cerrar("2026-10", ahora=AHORA_NOV)
    fila = _fila_periodo(s, "2026-10")
    assert fila is None or fila["estado"] == "ABIERTO"
    assert _reportes(s, cuenta) == []


def test_transaccion_periodo_no_terminado_no_congela(
    sesion_lucg: Session, cuenta: uuid.UUID, cerrar: Cerrar
) -> None:
    from app.modules.liquidacion.errores import PeriodoNoTerminado

    s = sesion_lucg
    with pytest.raises(PeriodoNoTerminado):
        cerrar("2026-11", ahora=AHORA_NOV)
    assert _reportes(s, cuenta) == []


# --- al corte (Task 2): escenario sintético ------------------------------------------------------------
#
# Plazo de 2 días a fin de día (23:59 Bogotá). Guías (llegada → límite; entrega):
#   A: 26/11 → 28/11; entregada el 02/12  → vencida al corte de noviembre, no es «tarde» de noviembre
#   B: 01/12 → 03/12; sin entrega         → fuera del reporte de noviembre
#   C: 20/11 → 22/11; entregada el 28/11  → «tarde» de noviembre
#   D: 23/11 → 25/11; entregada el 03/12  → vencida al corte de noviembre, «tarde» de diciembre
#   E: 30/11 → 02/12; sin entrega         → pendiente al corte de noviembre, no vencida

LLEGADAS = {
    "A": "2026-11-26 10:00:00",
    "B": "2026-12-01 08:00:00",
    "C": "2026-11-20 10:00:00",
    "D": "2026-11-23 10:00:00",
    "E": "2026-11-30 08:00:00",
}
ENTREGA_D = "2026-12-03 10:00:00"
DIA_2 = datetime(2026, 12, 2, 18, 0, tzinfo=UTC)
DIA_5 = datetime(2026, 12, 5, 18, 0, tzinfo=UTC)
CORTE_NOV = datetime(2026, 12, 1, 4, 59, 59, 999999, tzinfo=UTC)


def _bogota(texto: str) -> datetime:
    return datetime.strptime(texto, "%Y-%m-%d %H:%M:%S").replace(tzinfo=BOGOTA)


def _limite(llegada: str) -> datetime:
    dia = _bogota(llegada).date() + timedelta(days=2)
    return datetime(dia.year, dia.month, dia.day, 23, 59, tzinfo=BOGOTA)


@dataclass(frozen=True)
class Escenario:
    cuenta: uuid.UUID
    guias: dict[str, str]


def _importar_llegadas(s: Session, cuenta: uuid.UUID, guias: dict[str, str]) -> None:
    filas = []
    for clave, hora in LLEGADAS.items():
        fila = valores_fila("llegada.xlsx")
        fila.update({"Waybill Number": guias[clave], "Scan Time": hora})
        filas.append(fila)
    importar_bytes(s, cuenta, libro_de("llegada.xlsx", filas))


def _importar_entregas(s: Session, cuenta: uuid.UUID, entregas: list[tuple[str, str]]) -> None:
    filas = []
    for guia, hora in entregas:
        fila = valores_fila("entregas_dia.xlsx")
        fila.update({"Waybill No.": guia, "Delivered time": hora, "Offline Delivered time": None})
        filas.append(fila)
    importar_bytes(s, cuenta, libro_de("entregas_dia.xlsx", filas))


def _armar(s: Session, cuenta: uuid.UUID) -> Escenario:
    guias = {k: f"77{uuid.uuid4().int % 10**11:011d}" for k in LLEGADAS}
    _importar_llegadas(s, cuenta, guias)
    _importar_entregas(s, cuenta, [(guias["C"], "2026-11-28 10:00:00"), (guias["A"], "2026-12-02 10:00:00")])
    return Escenario(cuenta, guias)


@pytest.fixture
def escenario(sesion_lucg: Session, storage_compartido: dict[str, bytes]) -> Escenario:
    return _armar(sesion_lucg, crear_cuenta_imile(sesion_lucg))


def _por_guia(filas: list[Any]) -> dict[str, Any]:
    return {f.guia: f for f in filas}


def test_corte_pendiente_el_30_y_entregado_el_02_es_vencido_no_tarde(
    sesion_lucg: Session, escenario: Escenario
) -> None:
    r = calcular_reporte(sesion_lucg, escenario.cuenta, "2026-11", ahora=DIA_5)
    a = escenario.guias["A"]
    vencido = _por_guia(r.vencidos)[a]
    assert vencido.entregado_en is None  # lo de después del corte no entra en lo congelado
    assert vencido.fecha_limite == _limite(LLEGADAS["A"])
    assert vencido.retraso_dias == 3  # corte - 28/11 23:59 = 2 días y 59,999999 s
    assert a not in _por_guia(r.tarde)


def test_corte_llegada_del_01_12_queda_fuera(sesion_lucg: Session, escenario: Escenario) -> None:
    r = calcular_reporte(sesion_lucg, escenario.cuenta, "2026-11", ahora=DIA_5)
    b = escenario.guias["B"]
    assert b not in _por_guia(r.vencidos) and b not in _por_guia(r.tarde)
    # Pendientes al corte: A, D y E (B llegó después del corte).
    assert r.pendientes_al_corte == 3


def test_corte_entregado_tarde_el_28_es_tarde(sesion_lucg: Session, escenario: Escenario) -> None:
    r = calcular_reporte(sesion_lucg, escenario.cuenta, "2026-11", ahora=DIA_5)
    c = escenario.guias["C"]
    tarde = _por_guia(r.tarde)[c]
    assert tarde.entregado_en == _bogota("2026-11-28 10:00:00")
    assert tarde.retraso_dias == 6  # 28/11 10:00 - 22/11 23:59 = 5 días y 10 h
    assert tarde.multa_estado == "POR_CONFIRMAR" and tarde.multa_monto is None
    assert c not in _por_guia(r.vencidos)
    assert [f.guia for f in r.tarde] == [c]
    assert r.entregas.total == 1  # solo C se entregó en noviembre


def test_corte_entregado_el_03_12_con_limite_25_11_vencido_en_nov_y_tarde_en_dic(
    sesion_lucg: Session, escenario: Escenario
) -> None:
    s, d = sesion_lucg, escenario.guias["D"]
    _importar_entregas(s, escenario.cuenta, [(d, ENTREGA_D)])
    nov = calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_5)
    assert _por_guia(nov.vencidos)[d].retraso_dias == 6  # corte - 25/11 23:59
    assert d not in _por_guia(nov.tarde)
    dic = calcular_reporte(s, escenario.cuenta, "2026-12", ahora=DIA_5)
    assert _por_guia(dic.tarde)[d].entregado_en == _bogota(ENTREGA_D)
    assert d not in _por_guia(dic.vencidos)
    assert {f.guia for f in nov.vencidos} == {escenario.guias["A"], d}


def test_corte_borrador_del_dia_2_y_del_dia_5_misma_huella(
    sesion_lucg: Session, escenario: Escenario
) -> None:
    s = sesion_lucg
    dia2 = calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_2)
    dia5 = calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_5)
    assert huella_reporte(dia2) == huella_reporte(dia5)
    assert dia2.aviso.calculado_en == dia5.aviso.calculado_en == CORTE_NOV


def test_corte_importar_entrega_del_mes_siguiente_no_cambia_la_huella(
    sesion_lucg: Session, escenario: Escenario
) -> None:
    s = sesion_lucg
    antes = calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_2)
    _importar_entregas(s, escenario.cuenta, [(escenario.guias["D"], ENTREGA_D)])
    despues = calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_5)
    assert huella_reporte(antes) == huella_reporte(despues)
    # La última entrega importada del aviso se mide hasta el corte.
    assert despues.aviso.ultima_entrega_importada == _bogota("2026-11-28 10:00:00")


def test_corte_aviso_acotado_al_periodo_y_dentro_de_la_huella(
    sesion_lucg: Session, escenario: Escenario
) -> None:
    """La última importación de entregas del aviso es la terminada dentro del periodo hasta el corte: una
    importación de diciembre no la mueve, así que entra en la huella (CR-8, AL-1)."""
    s = sesion_lucg
    fijar_contexto(s, "lucg", None, ["coordinador"])
    s.execute(
        text("update app.importaciones set terminado_en = :t where cuenta_id = :c and tipo = 'ENTREGAS'"),
        {"c": escenario.cuenta, "t": _bogota("2026-11-29 09:00:00")},
    )
    antes = calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_2)
    assert antes.aviso.ultima_importacion_entregas == _bogota("2026-11-29 09:00:00")
    assert antes.aviso.ultima_entrega_importada == _bogota("2026-11-28 10:00:00")
    # Termina «ahora» (reloj real), después del corte de noviembre.
    _importar_entregas(s, escenario.cuenta, [(escenario.guias["D"], ENTREGA_D)])
    despues = calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_5)
    assert despues.aviso == antes.aviso
    assert huella_reporte(despues) == huella_reporte(antes)
    fijar_contexto(s, "lucg", None, ["coordinador"])
    s.execute(
        text("update app.importaciones set terminado_en = :t where cuenta_id = :c and tipo = 'ENTREGAS'"),
        {"c": escenario.cuenta, "t": _bogota("2026-11-30 09:00:00")},
    )
    otra = calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_5)
    assert huella_reporte(otra) != huella_reporte(antes)  # dentro del periodo sí cuenta


def test_corte_segunda_entrega_del_mes_siguiente_no_saca_la_del_mes(
    sesion_lucg: Session, escenario: Escenario
) -> None:
    """C se entregó el 28/11; se corrige fuera de ENTREGADO e IMILE la reporta otra vez el 02/12 (sin
    conflicto): noviembre la sigue contando como entrega del mes y su huella no cambia (CR-6)."""
    s, c = sesion_lucg, escenario.guias["C"]
    antes = calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_2)
    (envio_c,) = s.execute(
        text("select envio_id from app.referencias_externas where tipo = 'guia_aliado' and valor = :g"),
        {"g": c},
    ).scalars()
    # Pitfall 1 de 2.2: la CORRECCION la registra un coordinador real (ACTOR, activo en app.usuarios).
    fijar_contexto(s, "lucg", None, ["coordinador"], ACTOR)
    registrar_evento(
        s,
        nuevo_evento(
            TipoEvento.CORRECCION,
            ActorTipo.USUARIO,
            envio_id=envio_c,
            actor_id=ACTOR,
            payload={"estado_destino": "RECIBIDO_BODEGA", "motivo": "Entrega registrada por error"},
        ),
    )
    _importar_entregas(s, escenario.cuenta, [(c, "2026-12-02 12:00:00")])
    sin_conflicto = s.execute(
        text(
            "select count(*) from app.eventos where envio_id = :e and tipo = 'IMILE_ENTREGA'"
            " and (payload -> '_servidor') is null"
        ),
        {"e": envio_c},
    ).scalar_one()
    assert sin_conflicto == 2
    despues = calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_5)
    assert despues.entregas.total == antes.entregas.total == 1
    assert huella_reporte(despues) == huella_reporte(antes)
    assert calcular_reporte(s, escenario.cuenta, "2026-12", ahora=DIA_5).entregas.total == 2  # A y C


def test_corte_multa_por_confirmar_con_leyenda(sesion_lucg: Session, escenario: Escenario) -> None:
    r = calcular_reporte(sesion_lucg, escenario.cuenta, "2026-11", ahora=DIA_5)
    assert (r.multa.estado, r.multa.total, r.multa.leyenda) == ("POR_CONFIRMAR", None, LEYENDA_POR_CONFIRMAR)
    assert all(f.multa_estado == "POR_CONFIRMAR" for f in r.vencidos + r.tarde)


def test_corte_cierre_congela_vencidos_y_tarde(
    sesion_lucg: Session, escenario: Escenario, cerrar: Cerrar, cierre_sin_bloqueos: Callable[[Session], None]
) -> None:
    s = sesion_lucg
    s.execute(
        text(
            "insert into app.periodos_liquidacion (periodo, estado, totales, huella, cerrado_en)"
            " select p, 'CERRADO', '{}'::jsonb, 'prueba', now() from unnest(array['2026-10']) p"
            " on conflict (periodo) do nothing"
        )
    )
    cierre_sin_bloqueos(s)  # antes del borrador: resolver los DA cambia su clase en el reporte
    borrador = calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_5)
    cerrar("2026-11", ahora=DIA_5)
    (rep,) = _reportes(s, escenario.cuenta)
    assert rep["huella"] == huella_reporte(borrador)
    assert {f["guia"] for f in rep["reporte"]["vencidos"]} == {escenario.guias["A"], escenario.guias["D"]}
    assert rep["reporte"]["pendientes_al_corte"] == 3


def _contratos_nov_y_dic(s: Session, cuenta: uuid.UUID) -> None:
    """Noviembre con la multa en null; desde diciembre FIJO_POR_DIA (valor sintético, D-09 de 1.3)."""
    crear_contrato(s, cuenta, PLAZO_IMILE, vigente_desde=date(2026, 11, 1), vigente_hasta=date(2026, 11, 30))
    dic = {**PLAZO_IMILE, "multa": {"tipo": "FIJO_POR_DIA", "valor": 1000}}
    crear_contrato(s, cuenta, dic, vigente_desde=date(2026, 12, 1))


def test_contrato_en_fecha_del_corte(sesion_lucg: Session, storage_compartido: dict[str, bytes]) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s, f"IMILE {uuid.uuid4().hex[:8]}")
    _contratos_nov_y_dic(s, cuenta)
    esc = _armar(s, cuenta)
    nov = calcular_reporte(s, cuenta, "2026-11", ahora=DIA_5)
    assert (nov.multa.estado, nov.multa.leyenda) == ("POR_CONFIRMAR", LEYENDA_POR_CONFIRMAR)
    assert _por_guia(nov.vencidos)[esc.guias["A"]].multa_monto is None
    dic = calcular_reporte(s, cuenta, "2026-12", ahora=DIA_5)
    assert dic.multa.estado == "CALCULADA" and dic.multa.leyenda is None
    a = _por_guia(dic.tarde)[esc.guias["A"]]  # 02/12 10:00 - 28/11 23:59 → 4 días iniciados
    assert (a.multa_estado, a.multa_monto) == ("CALCULADA", Decimal("4000.00"))
    assert dic.multa.total == sum((f.multa_monto or Decimal(0)) for f in dic.vencidos + dic.tarde)


def test_corte_montos_y_horas_como_texto_en_el_json(
    sesion_lucg: Session, storage_compartido: dict[str, bytes]
) -> None:
    s = sesion_lucg
    # El reporte lee el contrato vigente el 30/11: la cuenta nace con la multa en su contrato (D-07).
    cuenta = crear_cuenta(s, f"IMILE {uuid.uuid4().hex[:8]}")
    crear_contrato(
        s,
        cuenta,
        {**PLAZO_IMILE, "multa": {"tipo": "FIJO_POR_DIA", "valor": 1000}},
        vigente_desde=date(2026, 11, 1),
    )
    escenario = _armar(s, cuenta)
    datos = json.loads(calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_5).model_dump_json())
    # Vencidos A (3 días) y D (6 días) más C tarde (6 días): 15 días a 1 000.
    assert datos["multa"] == {
        "estado": "CALCULADA",
        "tipo": "FIJO_POR_DIA",
        "total": "15000.00",
        "leyenda": None,
    }
    assert all(isinstance(f["multa_monto"], str) for f in datos["vencidos"] + datos["tarde"])
    assert datos["corte"] == "2026-12-01T04:59:59.999999Z"
    assert all(f["fecha_limite"].endswith("Z") for f in datos["vencidos"])


# --- lectura del reporte (Task 3): borrador o congelado con huella verificada ----------------------------


def reporte_minimo(periodo: str) -> ReporteImile:
    """Reporte válido y sin datos para armar estados a mano (también lo usa test_migracion_0009)."""
    corte = corte_del_periodo(periodo)
    return ReporteImile(
        periodo=periodo,
        corte=corte,
        entregas=EntregasMesImile(total=1, por_municipio=[], por_repartidor=[]),
        pendientes_al_corte=0,
        vencidos=[],
        tarde=[],
        multa=MultaOut(estado="POR_CONFIRMAR", tipo=None, total=None, leyenda=LEYENDA_POR_CONFIRMAR),
        aviso=AvisoDatosOut(
            calculado_en=corte,
            ultima_entrega_importada=None,
            ultima_importacion_entregas=None,
        ),
    )


def _congelar_a_mano(
    s: Session, cuenta: uuid.UUID, periodo: str, datos: dict[str, Any], huella: str, encadenada: str
) -> None:
    """Periodo CERRADO y reporte de la cuenta escritos sin el servicio (solo pruebas)."""
    s.execute(
        text(
            "insert into app.periodos_liquidacion (periodo, estado, totales, huella, cerrado_en)"
            " values (:p, 'CERRADO', cast(:t as jsonb), 'prueba', now())"
        ),
        {"p": periodo, "t": json.dumps({"reportes_imile": {str(cuenta): encadenada}})},
    )
    s.execute(
        cierre_mes.INSERTAR_REPORTE,
        {
            "c": cuenta,
            "p": periodo,
            "corte": corte_del_periodo(periodo),
            "reporte": json.dumps(datos),
            "huella": huella,
            "actor": ACTOR,
            "ahora": AHORA_NOV,
        },
    )


def _avisos(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    avisos: list[dict[str, Any]] = []
    monkeypatch.setattr(
        cierre_mes.sentry_sdk, "capture_message", lambda m, **kw: avisos.append({"m": m, **kw})
    )
    return avisos


def test_huella_borrador_de_periodo_abierto(sesion_lucg: Session, escenario: Escenario) -> None:
    s = sesion_lucg
    nov = obtener_reporte(s, "2026-11", escenario.cuenta, ahora=DIA_5)
    assert (nov.estado, nov.mes_terminado, nov.huella, nov.congelado_en, nov.cerrado_por) == (
        "BORRADOR",
        True,
        None,
        None,
        None,
    )
    assert (nov.periodo, nov.cuenta_id, nov.corte) == ("2026-11", escenario.cuenta, CORTE_NOV)
    assert nov.reporte == calcular_reporte(s, escenario.cuenta, "2026-11", ahora=DIA_5)
    # Mes que no ha terminado: se mide a `ahora`, no al corte.
    dic = obtener_reporte(s, "2026-12", escenario.cuenta, ahora=DIA_5)
    assert (dic.estado, dic.mes_terminado, dic.reporte.aviso.calculado_en) == ("BORRADOR", False, DIA_5)


def test_huella_cerrado_lee_lo_congelado(
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    storage_compartido: dict[str, bytes],
    cerrar: Cerrar,
) -> None:
    s = sesion_lucg
    cerrado = cerrar("2026-10", ahora=AHORA_NOV)
    (mio,) = [r for r in cerrado.reportes if r.cuenta_id == cuenta]
    leido = obtener_reporte(s, "2026-10", cuenta, ahora=AHORA_DIC)
    assert (leido.estado, leido.mes_terminado, leido.huella) == ("CERRADO", True, mio.huella)
    assert (leido.congelado_en, leido.cerrado_por) == (AHORA_NOV, ACTOR)
    total = leido.reporte.entregas.total

    # Una entrega de octubre importada después del cierre no cambia lo congelado.
    fila = valores_fila("entregas_mes.xlsx")
    fila.update(
        {"Waybill No.": f"77{uuid.uuid4().int % 10**11:011d}", "Delivered time": "2026-10-20 10:00:00"}
    )
    importar_bytes(s, cuenta, libro_de("entregas_mes.xlsx", [fila]))
    assert calcular_reporte(s, cuenta, "2026-10", ahora=AHORA_DIC).entregas.total == total + 1
    despues = obtener_reporte(s, "2026-10", cuenta, ahora=AHORA_DIC)
    assert despues == leido


def test_huella_json_alterado_da_integridad_y_avisa_sin_valores(
    sesion_lucg: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    reporte = reporte_minimo("2026-07")
    huella = huella_reporte(reporte)
    alterado = reporte.model_dump(mode="json")
    alterado["entregas"]["total"] = 999
    _congelar_a_mano(s, cuenta, "2026-07", alterado, huella, huella)
    avisos = _avisos(monkeypatch)
    with pytest.raises(IntegridadReporte) as e:
        obtener_reporte(s, "2026-07", cuenta, ahora=AHORA_NOV)
    assert (e.value.codigo, e.value.status) == ("INTEGRIDAD_REPORTE", 500)
    assert avisos == [
        {
            "m": "imile: huella de reporte de cierre no coincide",
            "level": "error",
            "tags": {"periodo": "2026-07"},
        }
    ]
    assert "999" not in str(avisos) and str(cuenta) not in str(avisos)


def test_huella_distinta_de_la_encadenada_en_el_periodo(
    sesion_lucg: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    reporte = reporte_minimo("2026-07")
    huella = huella_reporte(reporte)
    _congelar_a_mano(s, cuenta, "2026-07", reporte.model_dump(mode="json"), huella, "b" * 64)
    avisos = _avisos(monkeypatch)
    with pytest.raises(IntegridadReporte):
        obtener_reporte(s, "2026-07", cuenta, ahora=AHORA_NOV)
    assert len(avisos) == 1 and avisos[0]["tags"] == {"periodo": "2026-07"}


def test_huella_congelada_consistente_se_lee(sesion_lucg: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    reporte = reporte_minimo("2026-07")
    huella = huella_reporte(reporte)
    _congelar_a_mano(s, cuenta, "2026-07", reporte.model_dump(mode="json"), huella, huella)
    avisos = _avisos(monkeypatch)
    leido = obtener_reporte(s, "2026-07", cuenta, ahora=AHORA_NOV)
    assert (leido.estado, leido.huella, leido.reporte) == ("CERRADO", huella, reporte)
    assert avisos == []


def test_huella_periodo_cerrado_sin_reporte_de_la_cuenta(sesion_lucg: Session, cerrar: Cerrar) -> None:
    s = sesion_lucg
    cerrar("2026-08", ahora=AHORA_NOV)
    with pytest.raises(ReporteNoExiste) as e:
        obtener_reporte(s, "2026-08", crear_cuenta_imile(s), ahora=AHORA_NOV)
    assert (e.value.codigo, e.value.status) == ("REPORTE_NO_EXISTE", 404)


def test_huella_periodo_invalido(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    with pytest.raises(PeriodoInvalido):
        obtener_reporte(sesion_lucg, "2026-13", cuenta, ahora=AHORA_NOV)
