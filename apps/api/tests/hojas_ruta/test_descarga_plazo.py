"""Plazo por parada en la ruta descargada (fase 4.3, plan 17; D-14, ADR-037 §8): dos instantes fijos,
`fecha_limite` y `amarillo_desde`, nunca un nivel; la versión no cambia solo porque pase el tiempo."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.hojas_ruta import descarga
from app.modules.hojas_ruta.descarga import instantanea
from app.modules.hojas_ruta.esquemas import ParadaRutaOut, ReglasEntregaOut, RutaDescargadaOut
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.envios.conftest import Actores, crear_actores
from tests.fabricas import crear_contrato, crear_cuenta
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.hojas_ruta.ayudas_ruta import asignar, contexto_coordinador, disponible, repartidor

LIMITE = datetime(2026, 12, 16, 20, 0, tzinfo=UTC)  # 15:00 en Bogotá


@pytest.fixture
def operacion(sesion_lucg: Session) -> Actores:
    return crear_actores(sesion_lucg)


@pytest.fixture
def rep_a(actores: ActoresRutas) -> Principal:
    return repartidor(actores.repartidor_a.usuario_id)


@pytest.fixture
def hoja_a(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:
    return crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a
    )


def _cuenta(s: Session, **reglas: Any) -> uuid.UUID:
    contexto_coordinador(s)
    cuenta = crear_cuenta(s, f"Cuenta plazo {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    crear_contrato(s, cuenta, reglas)
    return cuenta


def _en_ruta(
    s: Session, operacion: Actores, cuenta: uuid.UUID, hoja: uuid.UUID, limite: datetime | None
) -> uuid.UUID:
    e = disponible(s, cuenta, operacion)
    asignar(s, operacion, e.envio_id, e.bultos, hoja)
    contexto_coordinador(s)
    s.execute(text("update app.envios set fecha_limite = :f where id = :e"), {"f": limite, "e": e.envio_id})
    return e.envio_id


def _paradas(r: RutaDescargadaOut) -> dict[uuid.UUID, ParadaRutaOut]:
    return {p.envio_id: p for p in r.paradas}


def test_descarga_dos_instantes_con_el_umbral_de_cada_cuenta(
    sesion_lucg: Session,
    operacion: Actores,
    rep_a: Principal,
    hoja_a: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    de_24 = _en_ruta(s, operacion, _cuenta(s, semaforo_amarillo_horas=24), hoja_a, LIMITE)
    de_6 = _en_ruta(s, operacion, _cuenta(s, semaforo_amarillo_horas=6), hoja_a, LIMITE)
    sin_plazo = _en_ruta(s, operacion, _cuenta(s), hoja_a, None)
    llamadas: list[int] = []
    original = descarga.horas_amarillo_por_cuenta

    def _contar(s: Session, cuentas: Any) -> Any:
        llamadas.append(len(cuentas))
        return original(s, cuentas)

    monkeypatch.setattr(descarga, "horas_amarillo_por_cuenta", _contar)
    paradas = _paradas(instantanea(s, rep_a))

    assert (paradas[de_24].fecha_limite, paradas[de_24].amarillo_desde) == (
        LIMITE,
        LIMITE - timedelta(hours=24),
    )
    assert paradas[de_6].amarillo_desde == LIMITE - timedelta(hours=6)
    assert (paradas[sin_plazo].fecha_limite, paradas[sin_plazo].amarillo_desde) == (None, None)
    assert paradas[de_24].model_dump(mode="json")["fecha_limite"] == "2026-12-16T20:00:00Z"
    assert llamadas == [3]


def test_descarga_cuenta_sin_contrato_usa_24_horas(
    sesion_lucg: Session, operacion: Actores, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    contexto_coordinador(s)
    cuenta = crear_cuenta(s, f"Cuenta sin contrato {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    envio = _en_ruta(s, operacion, cuenta, hoja_a, LIMITE)

    assert _paradas(instantanea(s, rep_a))[envio].amarillo_desde == LIMITE - timedelta(hours=24)


def test_descarga_misma_version_a_distinta_hora(
    sesion_lucg: Session,
    operacion: Actores,
    rep_a: Principal,
    hoja_a: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    _en_ruta(s, operacion, _cuenta(s), hoja_a, LIMITE)
    momentos: list[datetime] = []

    class _Reloj(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> "_Reloj":
            return cls.fromtimestamp(momentos[-1].timestamp(), tz)

    monkeypatch.setattr(descarga, "datetime", _Reloj)

    def a_las(momento: datetime) -> RutaDescargadaOut:
        momentos.append(momento)
        return instantanea(s, rep_a)

    # 10:00 y 20:00 en Bogotá: antes y después del límite de las 15:00.
    antes = a_las(datetime(2026, 12, 16, 15, 0, tzinfo=UTC))
    despues = a_las(datetime(2026, 12, 17, 1, 0, tzinfo=UTC))

    assert antes.generada_en < LIMITE < despues.generada_en
    assert antes.version == despues.version


def test_descarga_cambiar_las_horas_del_contrato_cambia_la_version(
    sesion_lucg: Session, operacion: Actores, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    cuenta = _cuenta(s, semaforo_amarillo_horas=24)
    _en_ruta(s, operacion, cuenta, hoja_a, LIMITE)
    antes = instantanea(s, rep_a)

    contexto_coordinador(s)
    # Un contrato vigente es inmutable: las reglas cambian cerrándolo y abriendo otro.
    hoy = hoy_bogota()
    s.execute(
        text("update app.contratos set vigente_hasta = :h where cuenta_id = :c"),
        {"h": hoy - timedelta(days=1), "c": cuenta},
    )
    crear_contrato(s, cuenta, {"semaforo_amarillo_horas": 6}, vigente_desde=hoy)
    despues = instantanea(s, rep_a)

    assert despues.paradas[0].amarillo_desde == LIMITE - timedelta(hours=6)
    assert antes.version != despues.version


def test_descarga_sin_nivel_ni_horas_del_contrato(
    sesion_lucg: Session, operacion: Actores, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    _en_ruta(s, operacion, _cuenta(s, semaforo_amarillo_horas=6), hoja_a, LIMITE)

    salida = instantanea(s, rep_a).model_dump_json()

    assert '"nivel"' not in salida and "amarillo_horas" not in salida
    assert not any("amarillo" in campo for campo in ReglasEntregaOut.model_fields)
