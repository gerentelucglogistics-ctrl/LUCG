"""Periodos de liquidación: resumen, detalle, cierre con huella, tardía y concurrencia (fase 1.4; D-16, D-17).

Casi todo corre en el SAVEPOINT de `sesion_lucg`. Las dos pruebas de concurrencia abren conexiones reales pero
NO hacen commit: solo prueban el `lock_timeout` y se revierten (nada queda en la base).
"""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.modules.liquidacion import calculo, periodos
from app.modules.liquidacion.cargos_servicio import (
    asegurar_periodo,
    cargos_activos,
    clasificar_entregas,
    generar_cargos_cuenta,
)
from app.modules.liquidacion.errores import (
    IntegridadPeriodo,
    PeriodoAnteriorAbierto,
    PeriodoInvalido,
    PeriodoNoTerminado,
)
from app.modules.liquidacion.esquemas import PeriodoOut
from app.modules.liquidacion.periodos import (
    detalle,
    filas_exportable,
    listar_periodos,
    resumen,
)
from app.modules.liquidacion.reversos import revertir_y_regenerar
from tests.conectores.imile.conftest import importar_bytes, libro_de, valores_fila
from tests.fabricas import CONTEXTO_COORDINADOR, fijar_contexto
from tests.liquidacion.conftest import (
    T1,
    T2,
    DatosLiquidacion,
    confirmar_da,
    crear_repartidor,
    crear_tarifa,
    marcar_cerrado,
    sufijo,
)

DESDE = date(2026, 10, 1)
CAMBIO_TARIFA = date(2026, 10, 23)
AHORA = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
BOGOTA = timezone(timedelta(hours=-5))
ACTOR = uuid.uuid4()
ESPERA = "300ms"


def cerrar_periodo(s: Session, periodo: str, *, actor_id: uuid.UUID, ahora: datetime) -> PeriodoOut:
    """La parte de liquidación del cierre, con los mismos pasos de `cierre_mes.cerrar_mes` (bloqueo, lo ya
    cerrado, mes terminado, periodo anterior y `cerrar_con`) pero sin la verificación IMILE de D-09 ni el
    actor en app.usuarios: esas las prueban test_cierre_mes y test_api_cierre. En la API y el CLI la única vía
    de cierre es `cerrar_mes` (ADR-018)."""
    periodos.validar(periodo)
    s.execute(periodos.BLOQUEO_CIERRE)
    fila = s.execute(periodos.PERIODO, {"p": periodo}).mappings().first()
    if fila is not None and fila["estado"] == "CERRADO":
        return periodos.periodo_out(fila)
    if not periodos.mes_terminado(periodo, ahora):
        raise PeriodoNoTerminado()
    if periodos.anterior_abierto(s, periodo):
        raise PeriodoAnteriorAbierto()
    partes = periodos.parciales(s, periodo, periodos.cuentas_del_periodo(s, periodo))
    return periodos.cerrar_con(s, periodo, partes, actor_id=actor_id, ahora=ahora, reportes_imile={})


def da(n: int) -> str:
    return f"repartidor {n:02d}"


@pytest.fixture
def cuenta(datos_liquidacion: DatosLiquidacion) -> uuid.UUID:
    return datos_liquidacion.cuenta


def coordinador(s: Session) -> None:
    fijar_contexto(s, CONTEXTO_COORDINADOR["t"], CONTEXTO_COORDINADOR["o"], CONTEXTO_COORDINADOR["r"])  # type: ignore[arg-type]


def _escenario(s: Session, cuenta: uuid.UUID, *, documento_a: str | None = None) -> dict[str, uuid.UUID]:
    """A con DA 01 y 02; B con DA 03 y cambio de tarifa; DA 05 no liquidable; C con DA 11 sin tarifa."""
    suf = sufijo()
    a = crear_repartidor(
        s,
        f"Repartidor A {suf}",
        tipo_documento="CC" if documento_a else None,
        documento=documento_a,
    )
    b = crear_repartidor(s, f"Repartidor B {suf}")
    c = crear_repartidor(s, f"Repartidor C {suf}")
    crear_tarifa(s, a, T1, DESDE)
    crear_tarifa(s, b, T1, DESDE, CAMBIO_TARIFA - timedelta(days=1))
    crear_tarifa(s, b, T2, CAMBIO_TARIFA)
    for n in (1, 2):
        confirmar_da(s, cuenta, da(n), a)
    confirmar_da(s, cuenta, da(3), b)
    confirmar_da(s, cuenta, da(5), None, "No es repartidor de la operación")
    confirmar_da(s, cuenta, da(11), c)
    return {"a": a, "b": b, "c": c}


def _generado(s: Session, cuenta: uuid.UUID, **kw: Any) -> dict[str, uuid.UUID]:
    ids = _escenario(s, cuenta, **kw)
    generar_cargos_cuenta(s, cuenta)
    coordinador(s)  # el generador deja el contexto de sistema
    return ids


def _fila(r: Any, repartidor: uuid.UUID) -> Any:
    (f,) = [x for x in r.por_repartidor if x.repartidor_id == repartidor]
    return f


# --- resumen de un periodo abierto --------------------


def test_resumen_abierto_cuadra_con_el_generador(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    ids = _generado(sesion_lucg, cuenta)
    r = resumen(sesion_lucg, "2026-10", cuenta_id=cuenta, ahora=AHORA)
    assert (r.estado, r.calculado_en, r.huella, r.cerrado_en, r.cerrado_por) == (
        "ABIERTO",
        AHORA,
        None,
        None,
        None,
    )
    a, b, c = (_fila(r, ids[k]) for k in ("a", "b", "c"))
    assert (a.entregas_liquidadas, a.valor_bruto) == (82, 82 * T1)
    assert (b.entregas_liquidadas, b.valor_bruto) == (95, 62 * T1 + 33 * T2)
    assert (c.entregas_liquidadas, c.valor_bruto, c.entregas_sin_tarifa) == (0, Decimal(0), 9)
    assert (a.reversos, a.de_periodo_anterior, a.entregas_por_generar) == (0, 0, 0)
    assert [x.nombre for x in r.por_repartidor] == sorted(x.nombre for x in r.por_repartidor)
    assert (r.no_liquidables.das, r.no_liquidables.entregas) == (1, 5)
    assert r.inconsistentes == 0 and r.no_entregados.entregas == 0
    d = r.descuentos
    assert (d.DESCUENTO_FALTANTE, d.MULTA_RETRASO, d.PERDIDO, d.leyenda) == (0, 0, 0, "por aprobar: gerencia")
    # Lo pendiente de octubre y noviembre es todo lo que ningún DA confirmado cubre (312 en el cuadre).
    r11 = resumen(sesion_lucg, "2026-11", cuenta_id=cuenta, ahora=AHORA)
    assert r.pendientes.entregas + r11.pendientes.entregas == 312
    clases = [x for x in clasificar_entregas(sesion_lucg, cuenta).items if x.periodo_entrega == "2026-10"]
    assert r.pendientes.entregas == sum(1 for x in clases if x.clase == "PENDIENTE")
    assert _fila(r11, ids["a"]).entregas_liquidadas == 13


def test_resumen_global_incluye_la_cuenta(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    ids = _generado(sesion_lucg, cuenta)
    r = resumen(sesion_lucg, "2026-10", ahora=AHORA)
    assert _fila(r, ids["a"]).entregas_liquidadas == 82


def test_resumen_con_reverso(sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID) -> None:
    ids = _generado(sesion_lucg, cuenta)
    del_a = [c for c in cargos_activos(sesion_lucg, cuenta, repartidor_id=ids["a"]) if c.periodo == "2026-10"]
    revertir_y_regenerar(
        sesion_lucg,
        cuenta_id=cuenta,
        cargos=del_a[:1],
        repartidor_nuevo=None,
        actor_id=actor,  # el reverso es una CORRECCION: exige un actor real con envios.corregir (D-06)
        motivo="Entrega mal asignada",
    )
    f = _fila(resumen(sesion_lucg, "2026-10", cuenta_id=cuenta, ahora=AHORA), ids["a"])
    assert (f.entregas_liquidadas, f.reversos, f.valor_bruto) == (81, 1, 81 * T1)


def test_resumen_sin_documento(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    ids = _generado(sesion_lucg, cuenta, documento_a=f"9{uuid.uuid4().int % 10**9}")
    r = resumen(sesion_lucg, "2026-10", cuenta_id=cuenta, ahora=AHORA)
    assert r.repartidores_sin_documento == 2  # B y C; A tiene documento
    assert not _fila(r, ids["a"]).sin_documento and _fila(r, ids["b"]).sin_documento


def test_resumen_periodo_con_formato_invalido(sesion_lucg: Session) -> None:
    with pytest.raises(PeriodoInvalido):
        resumen(sesion_lucg, "2026-13", ahora=AHORA)


# --- detalle --------------------


def test_detalle_pagina_y_filtra(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    ids = _generado(sesion_lucg, cuenta)
    p = detalle(sesion_lucg, "2026-10", cuenta_id=cuenta, posicion=0, limite=10)
    assert (p.total, p.posicion, p.limite, len(p.items)) == (177, 0, 10, 10)
    claves = [(x.fecha_entrega, x.id) for x in p.items]
    assert claves == sorted(claves)
    sig = detalle(sesion_lucg, "2026-10", cuenta_id=cuenta, posicion=10, limite=10)
    assert {x.id for x in sig.items}.isdisjoint({x.id for x in p.items})
    solo_a = detalle(sesion_lucg, "2026-10", repartidor_id=ids["a"], cuenta_id=cuenta, posicion=0, limite=5)
    assert solo_a.total == 82 and {x.repartidor_id for x in solo_a.items} == {ids["a"]}
    fin = detalle(sesion_lucg, "2026-10", cuenta_id=cuenta, posicion=170, limite=50)
    assert (fin.total, len(fin.items)) == (177, 7)
    assert not any(x.de_periodo_anterior for x in p.items)


# --- cierre --------------------


def test_cerrar_no_terminado(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    _generado(sesion_lucg, cuenta)
    with pytest.raises(PeriodoNoTerminado):
        cerrar_periodo(
            sesion_lucg, "2026-10", actor_id=ACTOR, ahora=datetime(2026, 10, 31, 23, 0, tzinfo=BOGOTA)
        )


def test_cerrar_anterior_abierto(sesion_lucg: Session) -> None:
    asegurar_periodo(sesion_lucg, "2026-10")
    with pytest.raises(PeriodoAnteriorAbierto):
        cerrar_periodo(sesion_lucg, "2026-11", actor_id=ACTOR, ahora=AHORA)


def test_cerrar_con_mes_anterior_sin_fila_pero_con_entregas(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    """2026-10 tiene entregas pero ningún cargo (todo PENDIENTE), así que no tiene fila: sigue abierto."""
    assert sesion_lucg.execute(text("select count(*) from app.periodos_liquidacion")).scalar_one() == 0
    with pytest.raises(PeriodoAnteriorAbierto):
        cerrar_periodo(sesion_lucg, "2026-11", actor_id=ACTOR, ahora=AHORA)
    cerrar_periodo(sesion_lucg, "2026-10", actor_id=ACTOR, ahora=AHORA)
    assert cerrar_periodo(sesion_lucg, "2026-11", actor_id=ACTOR, ahora=AHORA).estado == "CERRADO"


def _auditorias(s: Session, periodo: str) -> list[Any]:
    return list(
        s.execute(
            text(
                "select actor_id, valor_nuevo from app.auditoria where accion = 'PERIODO_CERRADO'"
                " and valor_nuevo->>'periodo' = :p"
            ),
            {"p": periodo},
        ).mappings()
    )


def test_cerrar_congela_totales_y_huella(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    ids = _generado(sesion_lucg, cuenta)
    # 2026-11-01 00:30 en Bogotá ya es el mes siguiente.
    ahora = datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    p = cerrar_periodo(sesion_lucg, "2026-10", actor_id=ACTOR, ahora=ahora)
    filas = sesion_lucg.execute(
        text("select id, repartidor_id, cantidad, valor from app.cargos where periodo = '2026-10'")
    ).all()
    esperada = calculo.huella_cargos((f[0], f[1], f[2], f[3]) for f in filas)
    assert (p.estado, p.cerrado_por, p.cerrado_en, p.huella) == ("CERRADO", ACTOR, ahora, esperada)
    fila = sesion_lucg.execute(
        text("select totales, huella from app.periodos_liquidacion where periodo = '2026-10'")
    ).one()
    assert fila.huella == esperada and set(fila.totales) == {"global", "por_cuenta", "reportes_imile"}
    assert str(cuenta) in fila.totales["por_cuenta"]
    (aud,) = _auditorias(sesion_lucg, "2026-10")
    assert aud["actor_id"] == ACTOR and aud["valor_nuevo"]["huella"] == esperada
    # El resumen cerrado sale de lo congelado.
    r = resumen(sesion_lucg, "2026-10", cuenta_id=cuenta, ahora=AHORA + timedelta(days=30))
    assert (r.estado, r.huella, r.cerrado_en, r.cerrado_por) == ("CERRADO", esperada, ahora, ACTOR)
    assert r.calculado_en == ahora and _fila(r, ids["a"]).entregas_liquidadas == 82
    vacio = resumen(sesion_lucg, "2026-10", cuenta_id=uuid.uuid4(), ahora=AHORA)
    assert (vacio.estado, vacio.por_repartidor) == ("CERRADO", [])
    assert any(x.entregas_liquidadas for x in resumen(sesion_lucg, "2026-10", ahora=AHORA).por_repartidor)


def test_cerrar_idempotente(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    _generado(sesion_lucg, cuenta)
    uno = cerrar_periodo(sesion_lucg, "2026-10", actor_id=ACTOR, ahora=AHORA)
    dos = cerrar_periodo(sesion_lucg, "2026-10", actor_id=uuid.uuid4(), ahora=AHORA + timedelta(days=1))
    assert dos == uno
    assert len(_auditorias(sesion_lucg, "2026-10")) == 1


def test_integridad_si_la_huella_no_coincide(
    sesion_lucg: Session, cuenta: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    _generado(sesion_lucg, cuenta)
    avisos: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "app.modules.liquidacion.periodos.sentry_sdk.capture_message",
        lambda mensaje, **kw: avisos.append({"m": mensaje, **kw}),
    )
    marcar_cerrado(sesion_lucg, "2026-10")  # huella «prueba»: no es la de sus filas
    with pytest.raises(IntegridadPeriodo):
        resumen(sesion_lucg, "2026-10", cuenta_id=cuenta, ahora=AHORA)
    with pytest.raises(IntegridadPeriodo):
        filas_exportable(sesion_lucg, "2026-10")
    assert len(avisos) == 2 and avisos[0]["tags"] == {"periodo": "2026-10"}
    assert "prueba" not in str(avisos)


# --- tardía (D-17) --------------------


def test_tardia_va_al_primer_periodo_abierto(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    ids = _generado(sesion_lucg, cuenta)
    cerrado = cerrar_periodo(sesion_lucg, "2026-10", actor_id=ACTOR, ahora=AHORA)
    nueva = valores_fila("entregas_mes.xlsx")
    nueva.update(
        {
            "Waybill No.": f"TARDIA-{sufijo()}",
            "DA": "Repartidor 01",
            "Delivered time": "2026-10-30 12:00:00",
            "Scan time": "2026-10-30 12:00:00",
        }
    )
    importar_bytes(sesion_lucg, cuenta, libro_de("entregas_mes.xlsx", [nueva]))
    generar_cargos_cuenta(sesion_lucg, cuenta)
    coordinador(sesion_lucg)
    fila = sesion_lucg.execute(
        text(
            "select periodo, periodo_entrega, fecha_entrega, semana_iso from app.cargos"
            " where cuenta_id = :c and periodo = '2026-11' and periodo_entrega = '2026-10'"
        ),
        {"c": cuenta},
    ).one()
    assert (fila.periodo, fila.periodo_entrega, fila.fecha_entrega, fila.semana_iso) == (
        "2026-11",
        "2026-10",
        date(2026, 10, 30),
        "2026-W44",
    )
    huella = sesion_lucg.execute(
        text("select huella from app.periodos_liquidacion where periodo = '2026-10'")
    ).scalar_one()
    assert huella == cerrado.huella
    assert resumen(sesion_lucg, "2026-10", cuenta_id=cuenta, ahora=AHORA).huella == cerrado.huella
    assert (
        _fila(resumen(sesion_lucg, "2026-11", cuenta_id=cuenta, ahora=AHORA), ids["a"]).de_periodo_anterior
        == 1
    )


def test_lo_pendiente_de_un_mes_cerrado_cuenta_en_el_primer_abierto(
    sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    """Las 9 entregas sin tarifa de C son de 2026-10; cerrado 2026-10, se liquidarían en 2026-11 (D-17)."""
    ids = _generado(sesion_lucg, cuenta)
    assert (
        _fila(resumen(sesion_lucg, "2026-10", cuenta_id=cuenta, ahora=AHORA), ids["c"]).entregas_sin_tarifa
        == 9
    )
    abierto = resumen(sesion_lucg, "2026-11", cuenta_id=cuenta, ahora=AHORA)
    assert ids["c"] not in {f.repartidor_id for f in abierto.por_repartidor}
    no_liquidables = abierto.no_liquidables.entregas
    cerrar_periodo(sesion_lucg, "2026-10", actor_id=ACTOR, ahora=AHORA)
    abierto = resumen(sesion_lucg, "2026-11", cuenta_id=cuenta, ahora=AHORA)
    assert _fila(abierto, ids["c"]).entregas_sin_tarifa == 9
    assert abierto.no_liquidables.entregas == no_liquidables + 5


# --- concurrencia (dos conexiones reales, sin commit) --------------------


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    e = create_engine(os.environ["DATABASE_URL"])
    yield e
    e.dispose()


def _sesion(engine: Engine, *, espera: bool = False) -> Session:
    s = Session(engine)
    s.begin()
    fijar_contexto(s, "lucg", None, ["coordinador"])
    if espera:
        s.execute(text(f"set local lock_timeout = '{ESPERA}'"))
    return s


def test_concurrencia_el_cierre_espera_a_un_generador(engine: Engine) -> None:
    a, b = _sesion(engine), _sesion(engine, espera=True)
    try:
        a.execute(text("select pg_advisory_xact_lock_shared(hashtextextended('liquidacion:periodos', 0))"))
        with pytest.raises(OperationalError):
            cerrar_periodo(b, "2099-01", actor_id=uuid.uuid4(), ahora=datetime(2099, 2, 15, tzinfo=UTC))
    finally:
        a.rollback()
        b.rollback()
        a.close()
        b.close()


def test_concurrencia_un_generador_espera_a_un_cierre(engine: Engine) -> None:
    a, b = _sesion(engine, espera=True), _sesion(engine)
    try:
        b.execute(text("select pg_advisory_xact_lock(hashtextextended('liquidacion:periodos', 0))"))
        with pytest.raises(OperationalError):
            generar_cargos_cuenta(a, uuid.uuid4())
    finally:
        a.rollback()
        b.rollback()
        a.close()
        b.close()


# --- lista --------------------


def test_listar_periodos(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    marcar_cerrado(sesion_lucg, "2026-10")
    por = {p.periodo: p for p in listar_periodos(sesion_lucg)}
    assert por["2026-10"].estado == "CERRADO" and por["2026-11"].estado == "ABIERTO"
    periodos = [p.periodo for p in listar_periodos(sesion_lucg)]
    assert periodos == sorted(periodos, reverse=True)
