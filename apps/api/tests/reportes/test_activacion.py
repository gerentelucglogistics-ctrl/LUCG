"""Qué cuentas reciben el reporte de un día y desde cuándo (D-07, D-09, D-19 de 4.2), y las fixtures del
módulo (`conftest.py`), que son un contrato para los planes 06 a 16."""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session

from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.reportes.activacion import (
    cuentas_activas,
    inicio_del_tramo,
    tramo_activo,
    ultimos_dias,
)
from tests.envios.conftest import (
    UBICACION,
    Actores,
    actor_para,
    datos_envio,
    nuevo_evento,
)
from tests.fabricas import crear_cuenta, poner_estado_cuenta
from tests.reportes.conftest import (
    DIA,
    Tramo,
    ahora_de,
    contratos_en_tramos,
    cuentas_confirmadas,
    registrar_en,
)

HOY = datetime.now(BOGOTA).date()
INICIO = date(2020, 1, 1)
VISPERA = DIA - timedelta(days=1)


def _contrato(desde: date, hasta: date | None, formato: Any) -> dict[str, Any]:
    return {"vigente_desde": desde, "vigente_hasta": hasta, "formato_reporte": formato}


def _cuenta(s: Session, *tramos: Tramo) -> uuid.UUID:
    cuenta = crear_cuenta(s, tipo="DIRECTO")
    contratos_en_tramos(s, cuenta, tramos)
    return cuenta


def _activas(s: Session, dia: date, *cuentas: uuid.UUID) -> list[uuid.UUID]:
    """Solo las cuentas de la prueba: la base compartida puede tener otras encendidas."""
    return [c for c in cuentas_activas(s, dia) if c in cuentas]


def _a_medianoche(dia: date) -> datetime:
    return datetime(dia.year, dia.month, dia.day, 5, tzinfo=UTC)  # 00:00 de Bogotá


# --- tramo activo (puro) -------------------------------------------------------------------------------

ON = {"envio_diario": True}
OFF = {"envio_diario": False}


@pytest.mark.parametrize("formato", [OFF, {}, {"envio_diario": "true"}, None])
def test_interruptor_apagado_no_tiene_tramo(formato: Any) -> None:
    assert tramo_activo([_contrato(INICIO, None, formato)], DIA) is None


def test_sin_contrato_ese_dia_no_tiene_tramo() -> None:
    assert tramo_activo([], DIA) is None
    assert tramo_activo([_contrato(INICIO, VISPERA, ON)], DIA) is None
    assert tramo_activo([_contrato(DIA + timedelta(days=1), None, ON)], DIA) is None


def test_tres_contratos_contiguos_encendidos_empiezan_en_el_primero() -> None:
    cadena = [
        _contrato(DIA, None, ON),
        _contrato(INICIO, date(2030, 12, 31), ON),
        _contrato(date(2031, 1, 1), VISPERA, ON),
    ]
    assert tramo_activo(cadena, DIA) == INICIO


def test_uno_apagado_en_medio_corta_el_tramo() -> None:
    cadena = [
        _contrato(INICIO, date(2030, 12, 31), ON),
        _contrato(date(2031, 1, 1), VISPERA, OFF),
        _contrato(DIA, None, ON),
    ]
    assert tramo_activo(cadena, DIA) == DIA


def test_un_hueco_corta_el_tramo() -> None:
    cadena = [_contrato(INICIO, DIA - timedelta(days=2), ON), _contrato(DIA, None, ON)]
    assert tramo_activo(cadena, DIA) == DIA


# --- con la base ---------------------------------------------------------------------------------------


def test_encendida_y_activa(sesion_lucg: Session, cuenta_con_reporte: uuid.UUID) -> None:
    assert _activas(sesion_lucg, DIA, cuenta_con_reporte) == [cuenta_con_reporte]
    assert inicio_del_tramo(sesion_lucg, cuenta_con_reporte, DIA) == _a_medianoche(INICIO)


def test_apagada_sin_contrato_o_inactiva(sesion_lucg: Session) -> None:
    s = sesion_lucg
    apagada = _cuenta(s, (INICIO, None, False))
    vacia = crear_cuenta(s, tipo="DIRECTO")
    s.execute(
        text("insert into app.contratos (cuenta_id, vigente_desde) values (:c, :d)"),
        {"c": vacia, "d": HOY},
    )
    sin_contrato = crear_cuenta(s, tipo="DIRECTO")
    vencida = _cuenta(s, (INICIO, VISPERA, True))
    inactiva = _cuenta(s, (INICIO, None, True))
    poner_estado_cuenta(s, inactiva, "INACTIVA")
    assert _activas(s, DIA, apagada, vacia, sin_contrato, vencida, inactiva) == []
    for cuenta in (apagada, vacia, sin_contrato, vencida):
        assert inicio_del_tramo(s, cuenta, DIA) is None


def test_primer_dia_de_vigencia(sesion_lucg: Session) -> None:
    cuenta = _cuenta(sesion_lucg, (INICIO, VISPERA, False), (DIA, None, True))
    assert _activas(sesion_lucg, DIA, cuenta) == [cuenta]
    assert _activas(sesion_lucg, VISPERA, cuenta) == []
    assert inicio_del_tramo(sesion_lucg, cuenta, DIA) == _a_medianoche(DIA)


def test_apagar_desde_manana_deja_salir_el_reporte_de_hoy(sesion_lucg: Session) -> None:
    manana = HOY + timedelta(days=1)
    cuenta = _cuenta(sesion_lucg, (INICIO, HOY, True), (manana, None, False))
    assert _activas(sesion_lucg, HOY, cuenta) == [cuenta]
    assert _activas(sesion_lucg, manana, cuenta) == []
    assert _activas(sesion_lucg, manana + timedelta(days=30), cuenta) == []


def test_un_contrato_contiguo_encendido_no_reinicia_el_tramo(sesion_lucg: Session) -> None:
    seguido = _cuenta(
        sesion_lucg, (INICIO, VISPERA, True), (DIA, DIA, True), (DIA + timedelta(days=1), None, True)
    )
    cortado = _cuenta(
        sesion_lucg, (INICIO, VISPERA, True), (DIA, DIA, False), (DIA + timedelta(days=1), None, True)
    )
    despues = DIA + timedelta(days=5)
    assert inicio_del_tramo(sesion_lucg, seguido, despues) == _a_medianoche(INICIO)
    assert inicio_del_tramo(sesion_lucg, cortado, despues) == _a_medianoche(DIA + timedelta(days=1))


def test_cuentas_activas_ordenadas_y_sin_repetir(sesion_lucg: Session) -> None:
    cuentas = [_cuenta(sesion_lucg, (INICIO, VISPERA, True), (DIA, None, True)) for _ in range(3)]
    todas = cuentas_activas(sesion_lucg, DIA)
    assert todas == sorted(set(todas))
    assert set(cuentas) <= set(todas)


# --- fixtures ------------------------------------------------------------------------------------------


def test_ahora_de_son_las_siete_de_bogota_del_dia_siguiente() -> None:
    assert ahora_de(DIA) == datetime(2040, 3, 13, 12, tzinfo=UTC)


def _crear_envio(s: Session, actores: Actores, cuenta: uuid.UUID, hora: datetime, hecho: datetime) -> Any:
    tipo = TipoEvento.ENVIO_CREADO
    ev = nuevo_evento(tipo, ActorTipo.USUARIO, actor_id=actor_para(actores, tipo))
    guia = f"RPT-{uuid.uuid4().hex[:10]}"
    return registrar_en(s, ev, hecho_en=hecho, registrado_en=hora, envio_nuevo=datos_envio(cuenta, guia))


def _guardado(s: Session, evento_id: uuid.UUID) -> tuple[datetime, datetime]:
    fila = s.execute(
        text("select hora_servidor, hora_dispositivo from app.eventos where id = :i"), {"i": evento_id}
    ).one()
    return fila.hora_servidor, fila.hora_dispositivo


def test_registrar_en_guarda_las_horas_pedidas(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    for dia in (DIA, DIA + timedelta(days=9)):
        registrado = ahora_de(dia) - timedelta(hours=20)
        hecho = registrado - timedelta(days=1)
        r = _crear_envio(sesion_lucg, actores, cuenta_con_reporte, registrado, hecho)
        assert r.hora_servidor == registrado
        assert _guardado(sesion_lucg, r.evento_id) == (registrado, hecho)


def test_registrar_en_rechaza_horas_no_crecientes_o_pasadas(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s = sesion_lucg
    hora = ahora_de(DIA)
    envio = _crear_envio(s, actores, cuenta_con_reporte, hora, hora).envio_id
    contar = text("select count(*) from app.eventos where cuenta_id = :c")
    antes = s.execute(contar, {"c": cuenta_con_reporte}).scalar_one()
    tipo = TipoEvento.RECEPCION_ESCANEO
    ev = nuevo_evento(
        tipo,
        ActorTipo.USUARIO,
        envio_id=envio,
        actor_id=actor_para(actores, tipo),
        ubicacion_id=UBICACION,
    )
    for registrado in (hora, hora - timedelta(seconds=1)):
        with pytest.raises(ValueError, match="última del envío"):
            registrar_en(s, ev, hecho_en=hora, registrado_en=registrado)
    with pytest.raises(ValueError, match="inicio de la transacción"):
        _crear_envio(s, actores, cuenta_con_reporte, datetime(2025, 1, 1, tzinfo=UTC), hora)
    assert s.execute(contar, {"c": cuenta_con_reporte}).scalar_one() == antes
    despues = hora + timedelta(seconds=1)
    assert registrar_en(s, ev, hecho_en=hora, registrado_en=despues).hora_servidor == despues


_ESTADO = text("select estado from app.cuentas where id = :c")


def test_cuenta_confirmada_queda_inactiva_aunque_la_prueba_falle(engine_admin: Engine) -> None:
    creadas: list[uuid.UUID] = []
    with pytest.raises(RuntimeError), cuentas_confirmadas(engine_admin) as crear:
        creadas.append(crear())
        creadas.append(crear(((INICIO, HOY, True), (HOY + timedelta(days=1), None, False))))
        with Session(engine_admin) as s:  # otra conexión: quedaron confirmadas y activas
            assert _activas(s, HOY, *creadas) == sorted(creadas)
        raise RuntimeError("la prueba falla")
    with Session(engine_admin) as s:
        assert [s.execute(_ESTADO, {"c": c}).scalar_one() for c in creadas] == ["INACTIVA", "INACTIVA"]


def test_la_fixture_confirma_de_verdad(
    cuenta_confirmada: Callable[..., uuid.UUID], engine_admin: Engine
) -> None:
    cuenta = cuenta_confirmada(((INICIO, None, True),))
    with Session(engine_admin) as s:
        assert _activas(s, DIA, cuenta) == [cuenta]


def test_cierre_de_cuenta_confirmada_descarta_el_correo_pendiente(conexion: Connection) -> None:
    """Sobre una transacción que se revierte: un reporte no se puede borrar."""
    s = Session(bind=conexion, join_transaction_mode="create_savepoint")
    with cuentas_confirmadas(conexion) as crear:
        cuenta = crear()
        reporte = s.execute(
            text(
                "insert into app.reportes_diarios (cuenta_id, dia, contenido, huella, totales,"
                " con_contenido, datos_hasta, datos_incompletos) values (:c, :d, cast('{}' as jsonb), :h,"
                " cast('{}' as jsonb), false, now(), false) returning id"
            ),
            {"c": cuenta, "d": DIA, "h": "0" * 64},
        ).scalar_one()
        s.execute(
            text("insert into app.notificaciones (cuenta_id, reporte_diario_id) values (:c, :r)"),
            {"c": cuenta, "r": reporte},
        )
        s.commit()
    assert s.execute(_ESTADO, {"c": cuenta}).scalar_one() == "INACTIVA"
    estados = s.execute(text("select estado from app.notificaciones where cuenta_id = :c"), {"c": cuenta})
    assert estados.scalars().all() == ["FALLIDA"]
    s.close()


# --- último día de un tramo cerrado (D-09, D-19) -------------------------------------------------------


def _ultimos(s: Session, desde: date, hasta: date, *cuentas: uuid.UUID) -> list[tuple[uuid.UUID, date]]:
    return sorted((c, d) for c, d in ultimos_dias(s, desde, hasta) if c in cuentas)


def test_ultimos_dias_de_los_tramos_cerrados(sesion_lucg: Session) -> None:
    s = sesion_lucg
    siguiente = DIA + timedelta(days=1)
    apagada = _cuenta(s, (INICIO, DIA, True), (siguiente, None, False))
    sin_contrato_despues = _cuenta(s, (INICIO, DIA, True))
    sigue = _cuenta(s, (INICIO, DIA, True), (siguiente, None, True))
    nunca = _cuenta(s, (INICIO, DIA, False))
    dos_tramos = _cuenta(
        s,
        (INICIO, VISPERA, True),
        (DIA, DIA, False),
        (siguiente, siguiente, True),
        (DIA + timedelta(days=2), None, False),
    )
    inactiva = _cuenta(s, (INICIO, DIA, True))
    poner_estado_cuenta(s, inactiva, "INACTIVA")
    cuentas = (apagada, sin_contrato_despues, sigue, nunca, dos_tramos, inactiva)

    assert _ultimos(s, VISPERA, siguiente, *cuentas) == sorted(
        [(apagada, DIA), (sin_contrato_despues, DIA), (dos_tramos, VISPERA), (dos_tramos, siguiente)]
    )
    # Los dos extremos del rango cuentan y lo de fuera no sale.
    assert _ultimos(s, DIA, DIA, *cuentas) == sorted([(apagada, DIA), (sin_contrato_despues, DIA)])
