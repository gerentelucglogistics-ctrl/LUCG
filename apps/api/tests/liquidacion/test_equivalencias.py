"""Equivalencias: lista, confirmar, no liquidable y reasignar con reversos (fase 1.4; D-09, D-10, D-13, D-14).

Todo corre en el SAVEPOINT de `sesion_lucg`. `generar_cargos_cuenta` deja el contexto de sistema: cada prueba
vuelve al de coordinador antes de llamar a los servicios, que son los que llama el router.
"""

import time
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import CorreccionSinPermiso
from app.modules.liquidacion.cargos_servicio import generar_cargos_cuenta
from app.modules.liquidacion.equivalencias import (
    confirmar,
    confirmar_por_da,
    listar_equivalencias,
    marcar_no_liquidable,
    reasignar,
)
from app.modules.liquidacion.errores import (
    EquivalenciaNoConfirmada,
    EquivalenciaNoEncontrada,
    EquivalenciaYaConfirmada,
    RepartidorInactivo,
    RepartidorNoEncontrado,
)
from app.modules.liquidacion.esquemas import ConfirmarEquivalenciaIn, NoLiquidableIn, ReasignarEquivalenciaIn
from tests.fabricas import CONTEXTO_COORDINADOR, crear_actor, fijar_contexto
from tests.liquidacion.conftest import (
    T1,
    T2,
    DatosLiquidacion,
    confirmar_da,
    crear_repartidor,
    crear_tarifa,
    foto_liquidacion,
    marcar_cerrado,
    sufijo,
)

DESDE = date(2026, 10, 1)
MOTIVO = "Cambio de ruta de la semana"


def da(n: int) -> str:
    return f"repartidor {n:02d}"


@pytest.fixture
def cuenta(datos_liquidacion: DatosLiquidacion) -> uuid.UUID:
    return datos_liquidacion.cuenta


def coordinador(s: Session) -> None:
    fijar_contexto(s, CONTEXTO_COORDINADOR["t"], CONTEXTO_COORDINADOR["o"], CONTEXTO_COORDINADOR["r"])  # type: ignore[arg-type]


def sistema(s: Session) -> None:
    fijar_contexto(s, "lucg", None, ["sistema"])


def _equivalencia(s: Session, cuenta: uuid.UUID, da_normalizado: str) -> uuid.UUID:
    return uuid.UUID(
        str(
            s.execute(
                text(
                    "select id from app.equivalencias_repartidor"
                    " where cuenta_id = :c and nombre_externo_normalizado = :d"
                ),
                {"c": cuenta, "d": da_normalizado},
            ).scalar_one()
        )
    )


def _neto(s: Session, cuenta: uuid.UUID, repartidor: uuid.UUID) -> tuple[int, Decimal]:
    n, v = s.execute(
        text(
            "select coalesce(sum(cantidad), 0), coalesce(sum(valor), 0) from app.cargos"
            " where cuenta_id = :c and repartidor_id = :r"
        ),
        {"c": cuenta, "r": repartidor},
    ).one()
    return int(n), Decimal(v)


def _auditoria(s: Session, objeto: str, objeto_id: uuid.UUID | None = None) -> list[dict[str, object]]:
    filas = s.execute(
        text(
            "select accion, actor_id, motivo, valor_anterior, valor_nuevo from app.auditoria"
            " where objeto = :o and (cast(:i as uuid) is null or objeto_id = :i) order by id"
        ),
        {"o": objeto, "i": objeto_id},
    ).mappings()
    return [dict(f) for f in filas]


def _pendientes(s: Session, cuenta: uuid.UUID) -> None:
    generar_cargos_cuenta(s, cuenta)
    coordinador(s)


def _con_cargos_de_da1(s: Session, cuenta: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """DA 01 confirmado con A (T1), cargos generados (15) y un repartidor D con tarifa T2."""
    suf = sufijo()
    a = crear_repartidor(s, f"Repartidor A {suf}")
    d = crear_repartidor(s, f"Repartidor D {suf}")
    crear_tarifa(s, a, T1, DESDE)
    crear_tarifa(s, d, T2, DESDE)
    confirmar_da(s, cuenta, da(1), a)
    assert generar_cargos_cuenta(s, cuenta).generados == 15
    coordinador(s)
    return a, d, _equivalencia(s, cuenta, da(1))


# --- lista (D-13) --------------------------------------------------------------------------------------


def test_listar_pendientes_con_conteos_y_entregas(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    _pendientes(sesion_lucg, cuenta)
    pagina = listar_equivalencias(sesion_lucg, cuenta, estado=None, posicion=0, limite=100)
    assert pagina.total == 21 and len(pagina.items) == 21
    assert pagina.conteos.model_dump() == {"PENDIENTE": 21, "CONFIRMADA": 0, "NO_LIQUIDABLE": 0}
    assert {i.estado for i in pagina.items} == {"PENDIENTE"}
    por_da = {i.da: i for i in pagina.items}
    assert por_da[da(2)].entregas == 80 and por_da[da(1)].entregas == 15
    assert pagina.items[0].entregas == max(i.entregas for i in pagina.items)
    assert all(i.sugerencia is None for i in pagina.items)
    assert listar_equivalencias(sesion_lucg, cuenta, estado="CONFIRMADA", posicion=0, limite=10).total == 0


def test_listar_sugerencia_filtra_y_pagina(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    uno = crear_repartidor(sesion_lucg, "Repartidor 01")
    _pendientes(sesion_lucg, cuenta)
    p = listar_equivalencias(sesion_lucg, cuenta, estado="PENDIENTE", posicion=0, limite=5)
    sugeridas = {i.da: i.sugerencia for i in p.items if i.sugerencia is not None}
    assert (p.total, len(p.items), p.posicion, p.limite) == (21, 5, 0, 5)
    siguiente = listar_equivalencias(sesion_lucg, cuenta, estado="PENDIENTE", posicion=5, limite=5)
    assert len(siguiente.items) == 5 and not {i.id for i in siguiente.items} & {i.id for i in p.items}
    todas = listar_equivalencias(sesion_lucg, cuenta, estado=None, posicion=0, limite=100)
    sug1 = next(i for i in todas.items if i.da == da(1)).sugerencia
    assert sug1 is not None and (sug1.repartidor_id, sug1.distancia) == (uno, 0)
    assert sug1.nombre == "Repartidor 01" and set(sugeridas) <= {i.da for i in todas.items}


# --- confirmar -----------------------------------------------------------------------------------------


def test_confirmar_deja_auditoria(sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID) -> None:
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    _pendientes(sesion_lucg, cuenta)
    eq = _equivalencia(sesion_lucg, cuenta, da(3))
    r = confirmar(
        sesion_lucg, eq, ConfirmarEquivalenciaIn(repartidor_id=a, motivo="Es el mismo"), actor_id=actor
    )
    assert (r.estado, r.repartidor_id, r.confirmado_por, r.entregas) == ("CONFIRMADA", a, actor, 95)
    assert r.confirmado_en is not None and r.sugerencia is None
    filas = _auditoria(sesion_lucg, "equivalencias_repartidor", eq)
    assert len(filas) == 1
    assert (filas[0]["accion"], filas[0]["actor_id"], filas[0]["motivo"]) == (
        "EQUIVALENCIA_CONFIRMADA",
        actor,
        "Es el mismo",
    )
    assert filas[0]["valor_anterior"] == {"estado": "PENDIENTE", "repartidor_id": None}
    assert filas[0]["valor_nuevo"] == {"estado": "CONFIRMADA", "repartidor_id": str(a)}


def test_confirmar_repetido_otro_inactivo_e_inexistente(
    sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID
) -> None:
    suf = sufijo()
    a = crear_repartidor(sesion_lucg, f"Repartidor A {suf}")
    b = crear_repartidor(sesion_lucg, f"Repartidor B {suf}")
    inactivo = crear_repartidor(sesion_lucg, f"Repartidor I {suf}", activo=False)
    _pendientes(sesion_lucg, cuenta)
    eq = _equivalencia(sesion_lucg, cuenta, da(4))
    with pytest.raises(RepartidorInactivo):
        confirmar(sesion_lucg, eq, ConfirmarEquivalenciaIn(repartidor_id=inactivo), actor_id=actor)
    with pytest.raises(RepartidorNoEncontrado):
        confirmar(sesion_lucg, eq, ConfirmarEquivalenciaIn(repartidor_id=uuid.uuid4()), actor_id=actor)
    confirmar(sesion_lucg, eq, ConfirmarEquivalenciaIn(repartidor_id=a), actor_id=actor)
    otra = confirmar(sesion_lucg, eq, ConfirmarEquivalenciaIn(repartidor_id=a), actor_id=actor)
    assert otra.estado == "CONFIRMADA" and len(_auditoria(sesion_lucg, "equivalencias_repartidor", eq)) == 1
    with pytest.raises(EquivalenciaYaConfirmada):
        confirmar(sesion_lucg, eq, ConfirmarEquivalenciaIn(repartidor_id=b), actor_id=actor)
    with pytest.raises(EquivalenciaNoEncontrada):
        confirmar(sesion_lucg, uuid.uuid4(), ConfirmarEquivalenciaIn(repartidor_id=a), actor_id=actor)


# --- no liquidable (D-09) ------------------------------------------------------------------------------


def test_no_liquidable_pendiente_no_genera_cargos(
    sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID
) -> None:
    _pendientes(sesion_lucg, cuenta)
    eq = _equivalencia(sesion_lucg, cuenta, da(5))
    r = marcar_no_liquidable(sesion_lucg, eq, NoLiquidableIn(motivo="Personal de bodega"), actor_id=actor)
    assert (r.estado, r.repartidor_id, r.motivo) == ("NO_LIQUIDABLE", None, "Personal de bodega")
    p = listar_equivalencias(sesion_lucg, cuenta, estado="PENDIENTE", posicion=0, limite=100)
    assert p.total == 20 and da(5) not in {i.da for i in p.items}
    assert p.conteos.model_dump() == {"PENDIENTE": 20, "CONFIRMADA": 0, "NO_LIQUIDABLE": 1}
    assert generar_cargos_cuenta(sesion_lucg, cuenta).generados == 0
    assert foto_liquidacion(sesion_lucg, cuenta) == ((), ())
    assert [f["accion"] for f in _auditoria(sesion_lucg, "equivalencias_repartidor", eq)] == [
        "EQUIVALENCIA_NO_LIQUIDABLE"
    ]
    coordinador(sesion_lucg)
    repetido = marcar_no_liquidable(sesion_lucg, eq, NoLiquidableIn(motivo="Otra vez"), actor_id=actor)
    assert repetido.motivo == "Personal de bodega"
    assert len(_auditoria(sesion_lucg, "equivalencias_repartidor", eq)) == 1


def test_no_liquidable_sobre_confirmada_con_cargos_reversa(
    sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID
) -> None:
    a, _, eq = _con_cargos_de_da1(sesion_lucg, cuenta)
    assert _neto(sesion_lucg, cuenta, a) == (15, 15 * T1)
    r = marcar_no_liquidable(sesion_lucg, eq, NoLiquidableIn(motivo="No era repartidor"), actor_id=actor)
    assert (r.estado, r.repartidor_id) == ("NO_LIQUIDABLE", None)
    assert _neto(sesion_lucg, cuenta, a) == (0, Decimal(0))
    assert generar_cargos_cuenta(sesion_lucg, cuenta).generados == 0


# --- reasignar (D-14) ----------------------------------------------------------------------------------


def test_reasignar_reversa_y_regenera(sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID) -> None:
    a, d, eq = _con_cargos_de_da1(sesion_lucg, cuenta)
    originales = (
        sesion_lucg.execute(
            text("select id from app.cargos where cuenta_id = :c and cantidad = 1 order by id"), {"c": cuenta}
        )
        .scalars()
        .all()
    )
    r = reasignar(sesion_lucg, eq, ReasignarEquivalenciaIn(repartidor_id=d, motivo=MOTIVO), actor_id=actor)
    assert (r.estado, r.repartidor_id, r.confirmado_por) == ("CONFIRMADA", d, actor)
    assert _neto(sesion_lucg, cuenta, a) == (0, Decimal(0))
    assert _neto(sesion_lucg, cuenta, d) == (15, 15 * T2)
    reversos = (
        sesion_lucg.execute(
            text(
                "select id, revierte_cargo_id, cantidad, valor_unitario, motivo from app.cargos"
                " where cuenta_id = :c and cantidad = -1"
            ),
            {"c": cuenta},
        )
        .mappings()
        .all()
    )
    assert len(reversos) == 15 and {f["revierte_cargo_id"] for f in reversos} == set(originales)
    assert {f["valor_unitario"] for f in reversos} == {T1} and {f["motivo"] for f in reversos} == {MOTIVO}
    nuevos = sesion_lucg.execute(
        text(
            "select version, valor_unitario from app.cargos"
            " where cuenta_id = :c and repartidor_id = :r and cantidad = 1"
        ),
        {"c": cuenta, "r": d},
    ).all()
    assert {(v, x) for v, x in nuevos} == {(2, T2)}
    eventos = sesion_lucg.execute(
        text(
            "select actor_id, corrige_evento_id from app.eventos where cuenta_id = :c and tipo = 'CORRECCION'"
        ),
        {"c": cuenta},
    ).all()
    assert (
        len(eventos) == 15
        and {e[0] for e in eventos} == {actor}
        and {e[1] for e in eventos} == set(originales)
    )
    assert [f["accion"] for f in _auditoria(sesion_lucg, "equivalencias_repartidor", eq)] == [
        "EQUIVALENCIA_REASIGNADA"
    ]
    assert len(_auditoria(sesion_lucg, "envios")) >= 15
    # Regenerar no vuelve a cambiar nada.
    foto = foto_liquidacion(sesion_lucg, cuenta)
    assert generar_cargos_cuenta(sesion_lucg, cuenta).generados == 0
    assert foto_liquidacion(sesion_lucg, cuenta) == foto


def test_reasignar_mismo_destino_inactivo_y_pendiente(
    sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID
) -> None:
    a, _, eq = _con_cargos_de_da1(sesion_lucg, cuenta)
    inactivo = crear_repartidor(sesion_lucg, f"Repartidor I {sufijo()}", activo=False)
    foto = foto_liquidacion(sesion_lucg, cuenta)
    igual = reasignar(
        sesion_lucg, eq, ReasignarEquivalenciaIn(repartidor_id=a, motivo=MOTIVO), actor_id=actor
    )
    assert igual.repartidor_id == a and foto_liquidacion(sesion_lucg, cuenta) == foto
    with pytest.raises(RepartidorInactivo):
        reasignar(
            sesion_lucg, eq, ReasignarEquivalenciaIn(repartidor_id=inactivo, motivo=MOTIVO), actor_id=actor
        )
    pendiente = _equivalencia(sesion_lucg, cuenta, da(6))
    with pytest.raises(EquivalenciaNoConfirmada):
        reasignar(
            sesion_lucg, pendiente, ReasignarEquivalenciaIn(repartidor_id=a, motivo=MOTIVO), actor_id=actor
        )
    assert _auditoria(sesion_lucg, "equivalencias_repartidor", eq) == []


def test_reasignar_a_null_solo_reversa(sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID) -> None:
    a, _, eq = _con_cargos_de_da1(sesion_lucg, cuenta)
    r = reasignar(sesion_lucg, eq, ReasignarEquivalenciaIn(repartidor_id=None, motivo=MOTIVO), actor_id=actor)
    assert (r.estado, r.repartidor_id, r.motivo) == ("NO_LIQUIDABLE", None, MOTIVO)
    assert _neto(sesion_lucg, cuenta, a) == (0, Decimal(0))
    activos = sesion_lucg.execute(
        text(
            "select count(*) from app.cargos c where cuenta_id = :c and cantidad = 1"
            " and not exists (select 1 from app.cargos r where r.revierte_cargo_id = c.id)"
        ),
        {"c": cuenta},
    ).scalar_one()
    assert activos == 0


def test_reasignar_sin_tarifa_solo_reversa(sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID) -> None:
    a, _, eq = _con_cargos_de_da1(sesion_lucg, cuenta)
    sin_tarifa = crear_repartidor(sesion_lucg, f"Repartidor S {sufijo()}")
    reasignar(
        sesion_lucg, eq, ReasignarEquivalenciaIn(repartidor_id=sin_tarifa, motivo=MOTIVO), actor_id=actor
    )
    assert _neto(sesion_lucg, cuenta, a) == (0, Decimal(0))
    assert _neto(sesion_lucg, cuenta, sin_tarifa) == (0, Decimal(0))
    crear_tarifa(sesion_lucg, sin_tarifa, T2, DESDE)
    assert generar_cargos_cuenta(sesion_lucg, cuenta).generados == 15
    assert _neto(sesion_lucg, cuenta, sin_tarifa) == (15, 15 * T2)


def test_reasignar_periodo_cerrado_va_al_primero_abierto(
    sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID
) -> None:
    a, d, eq = _con_cargos_de_da1(sesion_lucg, cuenta)
    marcar_cerrado(sesion_lucg, "2026-10")
    cerrado = "select * from app.cargos where cuenta_id = :c and periodo = '2026-10' order by id"
    antes = sesion_lucg.execute(text(cerrado), {"c": cuenta}).all()
    assert len(antes) == 14
    reasignar(sesion_lucg, eq, ReasignarEquivalenciaIn(repartidor_id=d, motivo=MOTIVO), actor_id=actor)
    assert sesion_lucg.execute(text(cerrado), {"c": cuenta}).all() == antes
    filas = sesion_lucg.execute(
        text(
            "select periodo, periodo_entrega, cantidad, repartidor_id from app.cargos"
            " where cuenta_id = :c and id not in (select id from app.cargos where periodo = '2026-10')"
        ),
        {"c": cuenta},
    ).all()
    octubre = [f for f in filas if f[1] == "2026-10"]
    assert len(octubre) == 28 and {f[0] for f in octubre} == {"2026-11"}
    assert _neto(sesion_lucg, cuenta, a) == (0, Decimal(0))
    assert _neto(sesion_lucg, cuenta, d) == (15, 15 * T2)


def test_reasignar_con_contexto_de_sistema_no_puede(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    """D-06 de 2.2: el contexto de sistema no presta permisos; un actor sin envios.corregir no reasigna."""
    _, d, eq = _con_cargos_de_da1(sesion_lucg, cuenta)
    foto = foto_liquidacion(sesion_lucg, cuenta)
    sin_permiso = crear_actor(sesion_lucg, "bodega")
    sistema(sesion_lucg)
    with pytest.raises(CorreccionSinPermiso):
        reasignar(
            sesion_lucg, eq, ReasignarEquivalenciaIn(repartidor_id=d, motivo=MOTIVO), actor_id=sin_permiso
        )
    assert foto_liquidacion(sesion_lucg, cuenta) == foto


def test_varios_da_suman_al_mismo_repartidor(
    sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID
) -> None:
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    crear_tarifa(sesion_lucg, a, T1, DESDE)
    _pendientes(sesion_lucg, cuenta)
    for n in (1, 2):
        confirmar(
            sesion_lucg,
            _equivalencia(sesion_lucg, cuenta, da(n)),
            ConfirmarEquivalenciaIn(repartidor_id=a),
            actor_id=actor,
        )
    assert generar_cargos_cuenta(sesion_lucg, cuenta).generados == 95
    assert _neto(sesion_lucg, cuenta, a) == (95, 95 * T1)


def test_tiempo_de_reasignar_el_da_mas_grande(
    sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID
) -> None:
    suf = sufijo()
    a = crear_repartidor(sesion_lucg, f"Repartidor A {suf}")
    d = crear_repartidor(sesion_lucg, f"Repartidor D {suf}")
    crear_tarifa(sesion_lucg, a, T1, DESDE)
    crear_tarifa(sesion_lucg, d, T2, DESDE)
    confirmar_da(sesion_lucg, cuenta, da(2), a)
    assert generar_cargos_cuenta(sesion_lucg, cuenta).generados == 80
    coordinador(sesion_lucg)
    eq = _equivalencia(sesion_lucg, cuenta, da(2))
    inicio = time.perf_counter()
    reasignar(sesion_lucg, eq, ReasignarEquivalenciaIn(repartidor_id=d, motivo=MOTIVO), actor_id=actor)
    segundos = time.perf_counter() - inicio
    print(f"\nMEDICION reasignar DA 02 (80 cargos): {segundos:.2f} s")
    assert _neto(sesion_lucg, cuenta, d) == (80, 80 * T2)


# --- para el CLI ---------------------------------------------------------------------------------------


def test_confirmar_por_da(sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID) -> None:
    suf = sufijo()
    a = crear_repartidor(sesion_lucg, f"Repartidor A {suf}")
    b = crear_repartidor(sesion_lucg, f"Repartidor B {suf}")
    nuevo = "DA Nuevo del CLI"
    por = {"repartidor_id": a, "motivo": None, "actor_id": actor}
    assert confirmar_por_da(sesion_lucg, cuenta, nuevo, **por) == "CREADA"  # type: ignore[arg-type]
    assert confirmar_por_da(sesion_lucg, cuenta, nuevo, **por) == "SIN_CAMBIO"  # type: ignore[arg-type]
    otro = confirmar_por_da(sesion_lucg, cuenta, nuevo, repartidor_id=b, motivo=None, actor_id=actor)
    assert otro == "CONFLICTO"
    _pendientes(sesion_lucg, cuenta)
    assert confirmar_por_da(sesion_lucg, cuenta, da(7), **por) == "CONFIRMADA"  # type: ignore[arg-type]
    assert (
        confirmar_por_da(sesion_lucg, cuenta, da(8), repartidor_id=None, motivo="Bodega", actor_id=actor)
        == "NO_LIQUIDABLE"
    )
    assert (
        confirmar_por_da(
            sesion_lucg, cuenta, "DA Sin Destino", repartidor_id=None, motivo="Bodega", actor_id=actor
        )
        == "CREADA"
    )
    eq = _equivalencia(sesion_lucg, cuenta, da(7))
    assert [f["accion"] for f in _auditoria(sesion_lucg, "equivalencias_repartidor", eq)] == [
        "EQUIVALENCIA_CONFIRMADA"
    ]


def test_confirmar_por_da_exige_repartidor_activo(
    sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID
) -> None:
    """Como la API: el CLI no confirma un DA a un repartidor inactivo o inexistente (fila con error)."""
    inactivo = crear_repartidor(sesion_lucg, f"Repartidor Inactivo {sufijo()}", activo=False)
    with pytest.raises(RepartidorInactivo):
        confirmar_por_da(
            sesion_lucg, cuenta, "DA Inactivo", repartidor_id=inactivo, motivo=None, actor_id=actor
        )
    _pendientes(sesion_lucg, cuenta)
    with pytest.raises(RepartidorInactivo):
        confirmar_por_da(sesion_lucg, cuenta, da(7), repartidor_id=inactivo, motivo=None, actor_id=actor)
    with pytest.raises(RepartidorNoEncontrado):
        confirmar_por_da(sesion_lucg, cuenta, da(7), repartidor_id=uuid.uuid4(), motivo=None, actor_id=actor)
    existe = sesion_lucg.execute(
        text(
            "select count(*) from app.equivalencias_repartidor"
            " where cuenta_id = :c and nombre_externo_normalizado = 'da inactivo'"
        ),
        {"c": cuenta},
    ).scalar_one()
    assert existe == 0
