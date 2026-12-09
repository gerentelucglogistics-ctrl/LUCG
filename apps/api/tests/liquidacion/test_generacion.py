"""Generación idempotente de cargos, pendientes y clasificación (fase 1.4; D-03, D-04, D-13, D-19).

Todo corre en el SAVEPOINT de `sesion_lucg` (= `sesion_compartida`): `generar_cargos_cuenta` hace commit,
pero el commit solo libera el savepoint de su sesión y nada queda en la base (app.cargos es inmutable).
"""

import uuid
from collections import Counter
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import fijar_contexto as fijar_contexto_db
from app.modules.conectores.imile.normalizacion import normalizar_texto
from app.modules.envios.consulta import entregas_para_cargos, entregas_por_da, guias_aliado
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion import calculo, cargos_servicio
from app.modules.liquidacion.cargos_servicio import (
    clasificar_entregas,
    cuentas_por_reconciliar,
    generar_cargos_cuenta,
)
from app.modules.liquidacion.equivalencias import reasignar
from app.modules.liquidacion.esquemas import ReasignarEquivalenciaIn
from tests.conectores.imile.conftest import importar_bytes, importar_fixture, libro_de, valores_fila
from tests.envios.conftest import nuevo_evento
from tests.fabricas import fijar_contexto
from tests.liquidacion.conftest import (
    T1,
    T2,
    T_C,
    DatosLiquidacion,
    confirmar_da,
    crear_repartidor,
    crear_tarifa,
    foto_liquidacion,
    marcar_cerrado,
    sufijo,
)

DESDE = date(2026, 10, 1)
CAMBIO_TARIFA = date(2026, 10, 23)


def da(n: int) -> str:
    return f"repartidor {n:02d}"


@pytest.fixture
def cuenta(datos_liquidacion: DatosLiquidacion) -> uuid.UUID:
    return datos_liquidacion.cuenta


def _equivalencias(s: Session, cuenta: uuid.UUID) -> dict[str, Any]:
    filas = s.execute(
        text(
            "select nombre_externo_normalizado as da, confirmado, repartidor_id,"
            " sugerido_repartidor_id as sug, distancia from app.equivalencias_repartidor where cuenta_id = :c"
        ),
        {"c": cuenta},
    ).mappings()
    return {f["da"]: f for f in filas}


def _escenario(s: Session, cuenta: uuid.UUID) -> dict[str, uuid.UUID]:
    """A con DA 01 y 02; B con DA 03 y cambio de tarifa; DA 05 no liquidable; C con DA 11 sin tarifa."""
    suf = sufijo()
    a = crear_repartidor(s, f"Repartidor A {suf}")
    b = crear_repartidor(s, f"Repartidor B {suf}")
    c = crear_repartidor(s, f"Repartidor C {suf}")
    crear_tarifa(s, a, T1, DESDE)
    crear_tarifa(s, b, T1, DESDE, CAMBIO_TARIFA - date.resolution)
    crear_tarifa(s, b, T2, CAMBIO_TARIFA)
    for n in (1, 2):
        confirmar_da(s, cuenta, da(n), a)
    confirmar_da(s, cuenta, da(3), b)
    confirmar_da(s, cuenta, da(5), None, "No es repartidor de la operación")
    confirmar_da(s, cuenta, da(11), c)
    return {"a": a, "b": b, "c": c}


def _totales(s: Session, cuenta: uuid.UUID) -> dict[tuple[str, uuid.UUID], tuple[int, Decimal]]:
    filas = s.execute(
        text(
            "select periodo, repartidor_id, count(*), sum(valor) from app.cargos where cuenta_id = :c"
            " group by periodo, repartidor_id"
        ),
        {"c": cuenta},
    )
    return {(p, r): (int(n), Decimal(v)) for p, r, n, v in filas}


# --- pendientes y sugerencia (D-13) --------------------------------------------------------------------


def test_pendientes_sin_repartidores(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    activos = sesion_lucg.execute(text("select count(*) from app.repartidores where activo")).scalar_one()
    assert activos == 0
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert (r.generados, r.pendientes, r.das_nuevos, r.sin_tarifa, r.no_liquidables) == (0, 516, 21, 0, 0)
    eqs = _equivalencias(sesion_lucg, cuenta)
    assert len(eqs) == 21
    assert all(not e["confirmado"] and e["repartidor_id"] is None and e["sug"] is None for e in eqs.values())
    assert foto_liquidacion(sesion_lucg, cuenta) == ((), ())


def test_sugerencia_no_confirma(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    uno = crear_repartidor(sesion_lucg, "Repartidor 01")
    crear_repartidor(sesion_lucg, "Repartidor 03")
    generar_cargos_cuenta(sesion_lucg, cuenta)
    eqs = _equivalencias(sesion_lucg, cuenta)
    assert (eqs[da(1)]["sug"], eqs[da(1)]["distancia"], eqs[da(1)]["confirmado"]) == (uno, 0, False)
    assert eqs[da(2)]["sug"] is None  # empate entre 01 y 03: sin candidato
    assert not any(e["confirmado"] for e in eqs.values())
    # Repetir refresca sin confirmar y sin duplicar filas.
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert r.das_nuevos == 0 and len(_equivalencias(sesion_lucg, cuenta)) == 21


def test_sugerencia_se_refresca_y_confirmadas_no_cambian(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    generar_cargos_cuenta(sesion_lucg, cuenta)
    nuevo = crear_repartidor(sesion_lucg, f"Repartidor 02 {sufijo()}")
    confirmar_da(sesion_lucg, cuenta, da(7), nuevo)
    generar_cargos_cuenta(sesion_lucg, cuenta)
    eqs = _equivalencias(sesion_lucg, cuenta)
    assert eqs[da(7)]["repartidor_id"] == nuevo and eqs[da(7)]["sug"] is None
    # Un DA confirmado es candidato de los demás: "repartidor 08" queda a distancia 1 de "repartidor 07".
    assert (eqs[da(8)]["sug"], eqs[da(8)]["distancia"]) == (nuevo, 1)


# --- generación ---------------------------------------------------------------------------------------


def test_genera_cargos_con_su_evento(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    tarifa = crear_tarifa(sesion_lucg, a, T1, DESDE)
    confirmar_da(sesion_lucg, cuenta, da(1), a)
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert r.generados == 15
    filas = (
        sesion_lucg.execute(
            text("select * from app.cargos where cuenta_id = :c order by fecha_entrega"), {"c": cuenta}
        )
        .mappings()
        .all()
    )
    assert Counter(f["periodo"] for f in filas) == {"2026-10": 14, "2026-11": 1}
    for f in filas:
        assert f["id"] == calculo.id_cargo(f["evento_entrega_id"], "PAGO_ENTREGA", 1)
        assert (f["cantidad"], f["version"], f["valor"], f["valor_unitario"]) == (1, 1, T1, T1)
        assert (f["repartidor_id"], f["tarifa_id"], f["periodo"]) == (a, tarifa, f["periodo_entrega"])
        assert f["semana_iso"] == calculo.semana_iso(f["fecha_entrega"])
        ev = sesion_lucg.execute(
            text("select tipo::text, payload from app.eventos where id = :i"), {"i": f["id"]}
        ).one()
        assert ev[0] == "CARGO_GENERADO"
        assert ev[1]["valor"] == "1000.00" and ev[1]["version"] == 1
    periodos = sesion_lucg.execute(
        text("select periodo, estado from app.periodos_liquidacion where periodo in ('2026-10', '2026-11')")
    ).all()
    assert {p: e for p, e in periodos} == {"2026-10": "ABIERTO", "2026-11": "ABIERTO"}


def test_sin_tarifa_no_genera_hasta_tenerla(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    c = crear_repartidor(sesion_lucg, f"Repartidor C {sufijo()}")
    confirmar_da(sesion_lucg, cuenta, da(11), c)
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert (r.generados, r.sin_tarifa) == (0, 9)
    assert foto_liquidacion(sesion_lucg, cuenta) == ((), ())
    crear_tarifa(sesion_lucg, c, T_C, DESDE)
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert (r.generados, r.sin_tarifa) == (9, 0)
    assert _totales(sesion_lucg, cuenta) == {("2026-10", c): (9, 9 * T_C)}


def test_no_liquidable_no_genera(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    confirmar_da(sesion_lucg, cuenta, da(5), None, "Personal de bodega")
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert (r.generados, r.no_liquidables) == (0, 5)


def test_idempotente(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    _escenario(sesion_lucg, cuenta)
    primera = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert primera.generados > 0
    foto = foto_liquidacion(sesion_lucg, cuenta)
    segunda = generar_cargos_cuenta(sesion_lucg, cuenta, lote=7)
    assert segunda.generados == 0
    assert foto_liquidacion(sesion_lucg, cuenta) == foto


def test_lotes_pequenos_generan_lo_mismo(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    _escenario(sesion_lucg, cuenta)
    assert generar_cargos_cuenta(sesion_lucg, cuenta, lote=10).generados == 190


def test_periodo_cerrado_va_al_siguiente(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    marcar_cerrado(sesion_lucg, "2026-10")
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    crear_tarifa(sesion_lucg, a, T1, DESDE)
    confirmar_da(sesion_lucg, cuenta, da(1), a)
    generar_cargos_cuenta(sesion_lucg, cuenta)
    filas = sesion_lucg.execute(
        text("select periodo, periodo_entrega, count(*) from app.cargos where cuenta_id = :c group by 1, 2"),
        {"c": cuenta},
    ).all()
    assert {(p, pe): n for p, pe, n in filas} == {("2026-11", "2026-10"): 14, ("2026-11", "2026-11"): 1}


# --- inconsistentes (Pregunta abierta 3) -------------------------------------------------------------


def _avisos(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    avisos: list[dict[str, Any]] = []

    def captura(mensaje: str, **kw: Any) -> None:
        avisos.append({"mensaje": mensaje, **kw})

    monkeypatch.setattr(sentry_sdk, "capture_message", captura)
    return avisos


def test_inconsistentes_por_equivalencia_cambiada(
    sesion_lucg: Session, cuenta: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    avisos = _avisos(monkeypatch)
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    otro = crear_repartidor(sesion_lucg, f"Repartidor B {sufijo()}")
    crear_tarifa(sesion_lucg, a, T1, DESDE)
    crear_tarifa(sesion_lucg, otro, T2, DESDE)
    confirmar_da(sesion_lucg, cuenta, da(1), a)
    assert generar_cargos_cuenta(sesion_lucg, cuenta).inconsistentes == 0
    assert avisos == []
    foto = foto_liquidacion(sesion_lucg, cuenta)
    confirmar_da(sesion_lucg, cuenta, da(1), otro)  # cambio a mano sin reversar
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert (r.generados, r.inconsistentes) == (0, 15)
    assert foto_liquidacion(sesion_lucg, cuenta) == foto
    [aviso] = avisos
    assert aviso["tags"] == {"cuenta_id": str(cuenta), "inconsistentes": "15"}


def test_inconsistentes_por_tarifa_distinta(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    confirmar_da(sesion_lucg, cuenta, da(1), a)
    tarifa = crear_tarifa(sesion_lucg, a, T1, DESDE)
    generar_cargos_cuenta(sesion_lucg, cuenta)
    sesion_lucg.execute(
        text("update app.tarifas_repartidor set valor = :v where id = :i"), {"v": T2, "i": tarifa}
    )
    assert generar_cargos_cuenta(sesion_lucg, cuenta).inconsistentes == 15


def _sacar_de_entregado(s: Session, envio_id: uuid.UUID, actor: uuid.UUID) -> None:
    """CORRECCION de un coordinador real (`actor`) que devuelve el envío a bodega."""
    fijar_contexto(s, "lucg", None, ["coordinador"])
    registrar_evento(
        s,
        nuevo_evento(
            TipoEvento.CORRECCION,
            ActorTipo.USUARIO,
            envio_id=envio_id,
            actor_id=actor,
            payload={"estado_destino": "RECIBIDO_BODEGA", "motivo": "Entrega registrada por error"},
        ),
    )


def test_envio_fuera_de_entregado(sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID) -> None:
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    crear_tarifa(sesion_lucg, a, T1, DESDE)
    confirmar_da(sesion_lucg, cuenta, da(1), a)
    del_da = [e for e in entregas_para_cargos(sesion_lucg, cuenta) if e.da_normalizado == da(1)]
    sin_cargo, con_cargo = del_da[0], del_da[1]
    _sacar_de_entregado(sesion_lucg, sin_cargo.envio_id, actor)
    clases = {c.entrega.evento_id: c.clase for c in clasificar_entregas(sesion_lucg, cuenta).items}
    assert clases[sin_cargo.evento_id] == "NO_ENTREGADO"
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert r.generados == 14
    existe = sesion_lucg.execute(
        text("select count(*) from app.cargos where evento_entrega_id = :e"), {"e": sin_cargo.evento_id}
    ).scalar_one()
    assert existe == 0
    # Con cargo activo: se cuenta como inconsistente y no se reversa.
    _sacar_de_entregado(sesion_lucg, con_cargo.envio_id, actor)
    antes = foto_liquidacion(sesion_lucg, cuenta)
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert (r.generados, r.inconsistentes) == (0, 1)
    assert foto_liquidacion(sesion_lucg, cuenta) == antes


# --- clasificación -------------------------------------------------------------------------------------


def test_clasificar_una_clase_por_entrega(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    _escenario(sesion_lucg, cuenta)
    total = len(entregas_para_cargos(sesion_lucg, cuenta))
    antes = clasificar_entregas(sesion_lucg, cuenta).items
    assert len(antes) == total == len({c.entrega.evento_id for c in antes})
    cuenta_antes = Counter(c.clase for c in antes)
    assert cuenta_antes["POR_GENERAR"] == 82 + 13 + 95 and cuenta_antes["CON_CARGO"] == 0
    assert cuenta_antes["SIN_TARIFA"] == 9 and cuenta_antes["NO_LIQUIDABLE"] == 5
    generar_cargos_cuenta(sesion_lucg, cuenta)
    despues = Counter(c.clase for c in clasificar_entregas(sesion_lucg, cuenta).items)
    assert despues["CON_CARGO"] == 190 and despues["POR_GENERAR"] == 0
    assert sum(despues.values()) == total


def test_cuentas_por_reconciliar(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    assert cuenta in cuentas_por_reconciliar(sesion_lucg)


# --- cuadre D-19 ----------------------------------------------------------------------------------------


def test_cuadre_por_repartidor_y_periodo(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    ids = _escenario(sesion_lucg, cuenta)
    a, b, c = ids["a"], ids["b"], ids["c"]
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert _totales(sesion_lucg, cuenta) == {
        ("2026-10", a): (82, 82 * T1),
        ("2026-10", b): (95, 62 * T1 + 33 * T2),
        ("2026-11", a): (13, 13 * T1),
    }
    assert (r.generados, r.sin_tarifa, r.no_liquidables, r.pendientes, r.inconsistentes) == (
        190,
        9,
        5,
        312,
        0,
    )
    assert c not in {rep for _, rep in _totales(sesion_lucg, cuenta)}
    por_da = entregas_por_da(sesion_lucg, cuenta)
    sin_confirmar = sum(n for d, n in por_da.items() if d not in {da(1), da(2), da(3), da(5), da(11)})
    assert r.pendientes == sin_confirmar
    clases = Counter((x.periodo_entrega, x.clase) for x in clasificar_entregas(sesion_lucg, cuenta).items)
    assert clases[("2026-10", "SIN_TARIFA")] == 9 and clases[("2026-10", "NO_LIQUIDABLE")] == 5


def test_reimportar_no_cambia_nada(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    _escenario(sesion_lucg, cuenta)
    generar_cargos_cuenta(sesion_lucg, cuenta)
    foto, totales = foto_liquidacion(sesion_lucg, cuenta), _totales(sesion_lucg, cuenta)
    importar_fixture(sesion_lucg, cuenta, "entregas_mes.xlsx")
    importar_fixture(sesion_lucg, cuenta, "entregas_dia.xlsx")
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert r.generados == 0
    assert foto_liquidacion(sesion_lucg, cuenta) == foto and _totales(sesion_lucg, cuenta) == totales


def test_invariante_un_cargo_activo_por_entrega(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    _escenario(sesion_lucg, cuenta)
    generar_cargos_cuenta(sesion_lucg, cuenta)
    generar_cargos_cuenta(sesion_lucg, cuenta)
    maximo = sesion_lucg.execute(
        text(
            "select coalesce(max(n), 0) from (select count(*) n from app.cargos c where c.cuenta_id = :c"
            " and c.cantidad = 1 and not exists (select 1 from app.cargos r where r.revierte_cargo_id = c.id)"
            " group by c.evento_entrega_id, c.concepto) t"
        ),
        {"c": cuenta},
    ).scalar_one()
    assert maximo == 1


def test_municipio_tiene_precedencia(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    crear_tarifa(sesion_lucg, a, T1, DESDE)
    crear_tarifa(sesion_lucg, a, T2, DESDE, municipio="05045")
    for n in (1, 2):
        confirmar_da(sesion_lucg, cuenta, da(n), a)
    generar_cargos_cuenta(sesion_lucg, cuenta)
    del_da = [e for e in entregas_para_cargos(sesion_lucg, cuenta) if e.da_normalizado in (da(1), da(2))]
    esperado = {e.evento_id: T2 if e.municipio_codigo == "05045" else T1 for e in del_da}
    reales = {
        f["evento_entrega_id"]: f["valor"]
        for f in sesion_lucg.execute(
            text("select evento_entrega_id, valor from app.cargos where cuenta_id = :c"), {"c": cuenta}
        ).mappings()
    }
    assert reales == esperado and T2 in reales.values() and T1 in reales.values()


def test_nombre_normalizado_del_repartidor(sesion_lucg: Session) -> None:
    r = crear_repartidor(sesion_lucg, "  Repartidor 01 ")
    n = sesion_lucg.execute(
        text("select nombre_normalizado from app.repartidores where id = :i"), {"i": r}
    ).scalar_one()
    assert n == normalizar_texto("Repartidor 01")


# --- un solo pago por envío (code-review de 1.4) --------------------------------------------------------


def _segunda_entrega(s: Session, cuenta: uuid.UUID, envio_id: uuid.UUID, hora: str) -> uuid.UUID:
    """IMILE reporta otra vez la entrega del envío (misma guía, otra hora); devuelve el evento nuevo."""
    (guia,) = guias_aliado(s, [envio_id]).values()
    fila = valores_fila("entregas_mes.xlsx")
    fila.update({"Waybill No.": guia, "DA": "Repartidor 01", "Delivered time": hora, "Scan time": hora})
    importar_bytes(s, cuenta, libro_de("entregas_mes.xlsx", [fila]))
    fijar_contexto(s, "lucg", None, ["coordinador"])
    (nueva,) = [
        e
        for e in entregas_para_cargos(s, cuenta)
        if e.envio_id == envio_id and calculo.fecha_bogota(e.hora) == date.fromisoformat(hora[:10])
    ]
    return nueva.evento_id


def _activos_del_envio(s: Session, envio_id: uuid.UUID) -> int:
    return int(
        s.execute(
            text(
                "select count(*) from app.cargos c where c.envio_id = :e and c.cantidad = 1"
                " and not exists (select 1 from app.cargos r where r.revierte_cargo_id = c.id)"
            ),
            {"e": envio_id},
        ).scalar_one()
    )


def test_una_entrega_repetida_del_envio_no_paga_dos_veces(
    sesion_lucg: Session, cuenta: uuid.UUID, storage_compartido: dict[str, bytes], actor: uuid.UUID
) -> None:
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    crear_tarifa(sesion_lucg, a, T1, DESDE)
    confirmar_da(sesion_lucg, cuenta, da(1), a)
    generar_cargos_cuenta(sesion_lucg, cuenta)
    primera = next(e for e in entregas_para_cargos(sesion_lucg, cuenta) if e.da_normalizado == da(1))
    assert _activos_del_envio(sesion_lucg, primera.envio_id) == 1
    _sacar_de_entregado(sesion_lucg, primera.envio_id, actor)
    nueva = _segunda_entrega(sesion_lucg, cuenta, primera.envio_id, "2026-10-30 12:00:00")
    assert nueva != primera.evento_id
    clases = {c.entrega.evento_id: c.clase for c in clasificar_entregas(sesion_lucg, cuenta).items}
    assert clases[nueva] != "POR_GENERAR"
    r = generar_cargos_cuenta(sesion_lucg, cuenta)
    assert r.generados == 0
    assert _activos_del_envio(sesion_lucg, primera.envio_id) == 1


def test_reasignar_no_regenera_un_envio_fuera_de_entregado_y_la_nueva_entrega_paga_una_vez(
    sesion_lucg: Session, cuenta: uuid.UUID, storage_compartido: dict[str, bytes], actor: uuid.UUID
) -> None:
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    d = crear_repartidor(sesion_lucg, f"Repartidor D {sufijo()}")
    crear_tarifa(sesion_lucg, a, T1, DESDE)
    crear_tarifa(sesion_lucg, d, T2, DESDE)
    eq = confirmar_da(sesion_lucg, cuenta, da(1), a)
    generar_cargos_cuenta(sesion_lucg, cuenta)
    primera = next(e for e in entregas_para_cargos(sesion_lucg, cuenta) if e.da_normalizado == da(1))
    _sacar_de_entregado(sesion_lucg, primera.envio_id, actor)
    reasignar(sesion_lucg, eq, ReasignarEquivalenciaIn(repartidor_id=d, motivo="Lo cubrió D"), actor_id=actor)
    # El reverso sí; el cargo nuevo no: el envío ya no está ENTREGADO (los demás del DA sí se regeneran).
    assert _activos_del_envio(sesion_lucg, primera.envio_id) == 0
    activos_d = sesion_lucg.execute(
        text(
            "select count(*) from app.cargos c where c.cuenta_id = :c and c.repartidor_id = :r"
            " and c.cantidad = 1"
        ),
        {"c": cuenta, "r": d},
    ).scalar_one()
    assert activos_d == 14
    # IMILE vuelve a reportar la entrega: se paga una vez, con la entrega nueva; la vieja queda REEMPLAZADA.
    nueva = _segunda_entrega(sesion_lucg, cuenta, primera.envio_id, "2026-10-30 12:00:00")
    clases = {c.entrega.evento_id: c.clase for c in clasificar_entregas(sesion_lucg, cuenta).items}
    assert (clases[primera.evento_id], clases[nueva]) == ("REEMPLAZADA", "POR_GENERAR")
    assert generar_cargos_cuenta(sesion_lucg, cuenta).generados == 1
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    assert _activos_del_envio(sesion_lucg, primera.envio_id) == 1
    assert clasificar_entregas(sesion_lucg, cuenta).inconsistentes == 0


def test_cada_lote_relee_las_entregas(
    sesion_lucg: Session, cuenta: uuid.UUID, monkeypatch: pytest.MonkeyPatch, actor: uuid.UUID
) -> None:
    """Entre lotes se sueltan los bloqueos: una corrección hecha entonces se ve en el lote siguiente."""
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    crear_tarifa(sesion_lucg, a, T1, DESDE)
    confirmar_da(sesion_lucg, cuenta, da(1), a)
    objetivo = [e for e in entregas_para_cargos(sesion_lucg, cuenta) if e.da_normalizado == da(1)][-1]
    original = cargos_servicio.crear_cargo
    corregido: list[bool] = []

    def crear_y_corregir_una_vez(s: Session, *args: Any) -> uuid.UUID:
        cargo = original(s, *args)
        if not corregido:
            corregido.append(True)
            _sacar_de_entregado(s, objetivo.envio_id, actor)  # otra petición, entre este lote y el siguiente
            fijar_contexto_db(s, None)
        return cargo

    monkeypatch.setattr(cargos_servicio, "crear_cargo", crear_y_corregir_una_vez)
    r = generar_cargos_cuenta(sesion_lucg, cuenta, lote=1)
    assert r.generados == 14
    existe = sesion_lucg.execute(
        text("select count(*) from app.cargos where evento_entrega_id = :e"), {"e": objetivo.evento_id}
    ).scalar_one()
    assert existe == 0
