"""Cierre de mes IMILE: periodo y reporte congelados en una transacción (fase 1.5; D-06..D-08, ADR-018).

Los datos del módulo (llegada, entregas del mes y del día en una cuenta nueva) viven en la transacción del
módulo; cada prueba corre en un SAVEPOINT de `sesion_compartida` y se revierte. Nada se confirma: el periodo y
los reportes son inmutables y no se podrían limpiar. Las aserciones se acotan a la cuenta del módulo, porque
la base local guarda cuentas confirmadas por otras pruebas (CLI, worker).
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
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
)
from app.modules.liquidacion.errores import PeriodoInvalido
from tests.conectores.imile.conftest import ARCHIVOS_FIXTURES, importar_todas
from tests.fabricas import crear_cuenta_imile, sesion_en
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
    yield sesion_compartida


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


def test_tracer_cerrar_mes_congela_periodo_y_reporte(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    s = sesion_lucg
    cerrado = cerrar_mes(s, "2026-10", actor_id=ACTOR, ahora=AHORA_NOV)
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
    assert rep["reporte"]["aviso"]["congelado_en"] is not None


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
    assert r.aviso.congelado_en is None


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


def test_tracer_periodo_sin_cuentas_imile_cierra_con_mapa_vacio(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cerrado = cerrar_mes(s, "2026-08", actor_id=ACTOR, ahora=AHORA_NOV)
    assert cerrado.estado == "CERRADO" and cerrado.reportes == []
    assert _fila_periodo(s, "2026-08")["totales"]["reportes_imile"] == {}


def test_tracer_cerrar_dos_veces_devuelve_lo_congelado(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    s = sesion_lucg
    primero = cerrar_mes(s, "2026-10", actor_id=ACTOR, ahora=AHORA_NOV)
    segundo = cerrar_mes(s, "2026-10", actor_id=uuid.uuid4(), ahora=AHORA_DIC)
    assert segundo.model_dump() == primero.model_dump()
    assert len(_reportes(s, cuenta)) == 1


def test_tracer_cerrar_mes_no_escribe_eventos(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    s = sesion_lucg
    contar = text("select count(*) from app.eventos where cuenta_id = :c")
    antes = s.execute(contar, {"c": cuenta}).scalar_one()
    cerrar_mes(s, "2026-10", actor_id=ACTOR, ahora=AHORA_NOV)
    assert s.execute(contar, {"c": cuenta}).scalar_one() == antes


def test_huella_es_sha256_del_json_canonico_sin_congelado_en(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    s = sesion_lucg
    borrador = calcular_reporte(s, cuenta, "2026-10", ahora=AHORA_NOV)
    cerrado = cerrar_mes(s, "2026-10", actor_id=ACTOR, ahora=AHORA_NOV)
    (mio,) = [r for r in cerrado.reportes if r.cuenta_id == cuenta]
    assert huella_reporte(borrador) == mio.huella
    (rep,) = _reportes(s, cuenta)
    assert cierre_mes._huella(rep["reporte"]) == mio.huella


# --- transacción ----------------------------------------------------------------------------------------


def test_transaccion_rollback_si_falla_el_insert_del_reporte(
    sesion_lucg: Session, cuenta: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sesion_lucg
    # Una huella que la base rechaza (check de 64 hex): el insert falla después del UPDATE del periodo.
    monkeypatch.setattr(cierre_mes, "huella_reporte", lambda _r: "no-es-una-huella")
    with pytest.raises(DBAPIError, match="check"), s.begin_nested():
        cerrar_mes(s, "2026-10", actor_id=ACTOR, ahora=AHORA_NOV)
    fila = _fila_periodo(s, "2026-10")
    assert fila is None or fila["estado"] == "ABIERTO"
    assert _reportes(s, cuenta) == []


def test_transaccion_periodo_no_terminado_no_congela(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    from app.modules.liquidacion.errores import PeriodoNoTerminado

    s = sesion_lucg
    with pytest.raises(PeriodoNoTerminado):
        cerrar_mes(s, "2026-11", actor_id=ACTOR, ahora=AHORA_NOV)
    assert _reportes(s, cuenta) == []
