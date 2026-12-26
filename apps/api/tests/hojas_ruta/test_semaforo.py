"""Semáforo en el armado de la hoja (fase 4.3, plan 17; D-14, ADR-037 §8): límite y nivel de cada bulto, leído
o ya asignado, con el umbral del contrato de cada cuenta. «Mi hoja» del repartidor no los lleva."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.plazos import BOGOTA
from app.modules.hojas_ruta import hojas
from app.modules.hojas_ruta.asignacion import asignar as asignar_leido
from app.modules.hojas_ruta.asignacion import leer_para_asignar
from app.modules.hojas_ruta.esquemas import AsignacionIn, BultoHojaOut, HojaOut, LecturaAsignacionOut
from app.modules.hojas_ruta.hojas import detalle_hoja
from app.modules.hojas_ruta.repartidor import mi_hoja
from tests.envios.conftest import Actores, crear_actores, entregar_bulto, llevar_a_ruta
from tests.fabricas import crear_contrato, crear_cuenta
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.hojas_ruta.ayudas_ruta import (
    asignar,
    contexto_coordinador,
    disponible,
    operacion_de,
    repartidor,
)

E = EstadoOperativo


@pytest.fixture
def operacion(sesion_lucg: Session) -> Actores:
    return crear_actores(sesion_lucg)


@pytest.fixture
def coordinador(actores: ActoresRutas) -> Principal:
    return Principal(
        user_id=str(actores.coordinador), org_tipo="lucg", org_id=None, roles=["coordinador"]
    )


@pytest.fixture
def hoja_a(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:
    return crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a
    )


def _cuenta(s: Session, **reglas: Any) -> uuid.UUID:
    contexto_coordinador(s)
    cuenta = crear_cuenta(s, f"Cuenta semáforo {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    crear_contrato(s, cuenta, reglas)
    return cuenta


def _con_limite(s: Session, envio_id: uuid.UUID, limite: datetime | None) -> None:
    contexto_coordinador(s)
    s.execute(text("update app.envios set fecha_limite = :f where id = :e"), {"f": limite, "e": envio_id})


def _en_hoja(
    s: Session,
    operacion: Actores,
    cuenta: uuid.UUID,
    hoja: uuid.UUID,
    limite: datetime | None,
) -> EnvioBultos:
    e = disponible(s, cuenta, operacion)
    asignar(s, operacion, e.envio_id, e.bultos, hoja)
    _con_limite(s, e.envio_id, limite)
    return e


def _bultos(h: HojaOut) -> dict[uuid.UUID, BultoHojaOut]:
    return {b.envio_id: b for b in [*h.asignados, *h.recibidos]}


def _leer(
    s: Session, principal: Principal, hoja: uuid.UUID, codigo: str, ahora: datetime
) -> LecturaAsignacionOut:
    return leer_para_asignar(s, principal, hoja, codigo=codigo, ahora=ahora)


def test_hoja_trae_limite_nivel_y_hora_del_calculo(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    cuenta = _cuenta(s)
    antes = datetime.now(UTC)
    vencido = _en_hoja(s, operacion, cuenta, hoja_a, antes - timedelta(hours=1))
    lejano = _en_hoja(s, operacion, cuenta, hoja_a, antes + timedelta(days=30))
    sin_plazo = _en_hoja(s, operacion, cuenta, hoja_a, None)

    h = detalle_hoja(s, coordinador, hoja_a)

    assert h.calculado_en is not None and antes <= h.calculado_en <= datetime.now(UTC)
    filas = _bultos(h)
    a, b, c = (filas[e.envio_id] for e in (vencido, lejano, sin_plazo))
    assert (a.fecha_limite, a.nivel) == (antes - timedelta(hours=1), "error")
    assert (b.fecha_limite, b.nivel) == (antes + timedelta(days=30), "ok")
    assert (c.fecha_limite, c.nivel) == (None, None)


def test_hoja_usa_el_umbral_de_cada_cuenta_con_una_consulta(
    sesion_lucg: Session,
    operacion: Actores,
    coordinador: Principal,
    hoja_a: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    limite = datetime.now(UTC) + timedelta(hours=10)
    de_24 = _en_hoja(s, operacion, _cuenta(s, semaforo_amarillo_horas=24), hoja_a, limite)
    de_6 = _en_hoja(s, operacion, _cuenta(s, semaforo_amarillo_horas=6), hoja_a, limite)
    llamadas: list[int] = []
    original = hojas.horas_amarillo_por_cuenta

    def _contar(s: Session, cuentas: Any) -> Any:
        llamadas.append(len(cuentas))
        return original(s, cuentas)

    monkeypatch.setattr(hojas, "horas_amarillo_por_cuenta", _contar)
    filas = _bultos(detalle_hoja(s, coordinador, hoja_a))

    assert (filas[de_24.envio_id].nivel, filas[de_6.envio_id].nivel) == ("alerta", "ok")
    assert llamadas == [2]


def test_bulto_entregado_en_la_hoja_sin_nivel(
    sesion_lucg: Session, actores: ActoresRutas, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    operacion = operacion_de(actores)
    cuenta = _cuenta(s)
    e = crear_envio_bultos(s, cuenta, n=1, actores=operacion)
    llevar_a_ruta(s, operacion, e.envio_id)
    entregar_bulto(s, operacion, e.envio_id)
    limite = datetime.now(UTC) - timedelta(hours=5)
    _con_limite(s, e.envio_id, limite)

    b = _bultos(detalle_hoja(s, coordinador, hoja_a))[e.envio_id]

    assert (b.estado, b.fecha_limite, b.nivel) == (E.ENTREGADO, limite, None)


def test_mi_hoja_sin_plazo_ni_lectura_de_umbrales(
    sesion_lucg: Session,
    operacion: Actores,
    actores: ActoresRutas,
    hoja_a: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    _en_hoja(s, operacion, _cuenta(s), hoja_a, datetime.now(UTC) - timedelta(hours=1))

    def _prohibido(*_: Any) -> Any:
        raise AssertionError("«Mi hoja» no lee umbrales")

    monkeypatch.setattr(hojas, "horas_amarillo_por_cuenta", _prohibido)
    h = mi_hoja(s, repartidor(actores.repartidor_a.usuario_id)).hoja

    assert h is not None and [(b.fecha_limite, b.nivel) for b in h.por_recibir] == [(None, None)]


def test_leer_un_vencido_lo_asigna_con_su_aviso_y_nivel_error(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    e = disponible(s, _cuenta(s), operacion)
    ahora = datetime.now(UTC)
    _con_limite(s, e.envio_id, ahora - timedelta(hours=1))

    r = _leer(s, coordinador, hoja_a, e.codigos[0], ahora)

    assert r.resultado == "ASIGNABLE" and "VENCIDO" in r.avisos
    assert (r.fecha_limite, r.nivel, r.calculado_en) == (ahora - timedelta(hours=1), "error", ahora)
    hecho = asignar_leido(
        s,
        coordinador,
        hoja_a,
        AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=ahora),
        str(uuid.uuid4()),
    )
    assert hecho.resultado == "ASIGNADO"


def test_vence_esta_noche_con_umbral_de_una_hora_sigue_en_ok(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    e = disponible(s, _cuenta(s, semaforo_amarillo_horas=1), operacion)
    hoy = datetime.now(BOGOTA).date()
    ahora = datetime(hoy.year, hoy.month, hoy.day, 9, 0, tzinfo=BOGOTA).astimezone(UTC)
    limite = ahora + timedelta(hours=12)
    _con_limite(s, e.envio_id, limite)

    r = _leer(s, coordinador, hoja_a, e.codigos[0], ahora)

    assert "VENCE_HOY" in r.avisos and r.nivel == "ok" and r.fecha_limite == limite


@pytest.mark.parametrize("estado", [E.ENTREGADO, E.SINIESTRADO])
def test_leer_un_terminal_vencido_trae_limite_sin_nivel(
    sesion_lucg: Session,
    operacion: Actores,
    coordinador: Principal,
    hoja_a: uuid.UUID,
    estado: EstadoOperativo,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, _cuenta(s), n=1, estado=estado, actores=operacion)
    ahora = datetime.now(UTC)
    limite = ahora - timedelta(days=1)
    _con_limite(s, e.envio_id, limite)

    r = _leer(s, coordinador, hoja_a, e.codigos[0], ahora)

    assert r.estado_bulto == estado
    assert (r.fecha_limite, r.nivel, r.calculado_en) == (limite, None, ahora)


def test_lectura_sin_bulto_sin_plazo(
    sesion_lucg: Session, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    r = _leer(sesion_lucg, coordinador, hoja_a, "NO-EXISTE-123", datetime.now(UTC))

    assert r.resultado == "NO_ENCONTRADO"
    assert (r.fecha_limite, r.nivel, r.calculado_en) == (None, None, None)
