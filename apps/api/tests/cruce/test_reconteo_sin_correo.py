"""El reconteo del día sin encender el reporte de IMILE (ADR-038 §9; D-06, T-4.4-27).

Se corre en memoria: nunca escribe reportes, sus eventos informados ni notificaciones.
"""

import json
import uuid
from datetime import date, datetime, time
from typing import Any

import pytest
import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.cruce import reconteo_dia
from app.modules.cruce.reconteo_dia import EstadoReconteo, recontar_dia
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.reportes.activacion import inicio_del_tramo
from app.modules.reportes.reconteo import Conteo, Total
from tests.envios.conftest import UBICACION, datos_envio, nuevo_evento

DIA = date(2026, 10, 5)

_CONTEOS = text(
    "select (select count(*) from app.reportes_diarios), (select count(*) from app.reporte_diario_eventos),"
    " (select count(*) from app.notificaciones)"
)


def a_las(dia: date, hora: int) -> datetime:
    return datetime.combine(dia, time(hora), BOGOTA)


def llegar_y_entregar(s: Session, cuenta: uuid.UUID, dia: date = DIA) -> uuid.UUID:
    guia = f"RCT{uuid.uuid4().hex[:12].upper()}"
    envio = registrar_evento(
        s,
        nuevo_evento(
            TipoEvento.IMILE_LLEGADA,
            ActorTipo.CONECTOR,
            ubicacion_id=UBICACION,
            hora_dispositivo=a_las(dia, 8),
        ),
        envio_nuevo=datos_envio(cuenta, guia),
    ).envio_id
    registrar_evento(
        s,
        nuevo_evento(
            TipoEvento.IMILE_ENTREGA, ActorTipo.CONECTOR, envio_id=envio, hora_dispositivo=a_las(dia, 15)
        ),
    )
    return envio


def emitir_a_mano(s: Session, cuenta: uuid.UUID, reconteo: dict[str, Any] | None) -> None:
    s.execute(
        text(
            "insert into app.reportes_diarios (cuenta_id, dia, contenido, huella, totales, con_contenido,"
            " datos_hasta, datos_incompletos, reconteo, reconteo_en) values (:c, :d, '{}', repeat('0', 64),"
            " '{}', false, now(), false, cast(:r as jsonb), case when :r is null then null else now() end)"
        ),
        {"c": cuenta, "d": DIA, "r": None if reconteo is None else json.dumps(reconteo)},
    )


def no_recalcular(monkeypatch: pytest.MonkeyPatch) -> None:
    def falla(*_a: Any, **_kw: Any) -> None:
        raise AssertionError("con un reporte emitido no se recalcula")

    monkeypatch.setattr(reconteo_dia, "calcular_diario", falla)
    monkeypatch.setattr(reconteo_dia, "recontar", falla)


def test_una_cuenta_sin_tramo_recuenta_y_no_escribe_nada(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    llegar_y_entregar(s, cuenta_imile)
    antes = tuple(s.execute(_CONTEOS).one())

    r = recontar_dia(s, cuenta_imile, DIA)

    assert (r.estado, r.diferencias) == (EstadoReconteo.COINCIDE, ())
    assert tuple(s.execute(_CONTEOS).one()) == antes
    assert inicio_del_tramo(s, cuenta_imile, DIA) is None


def test_lo_que_no_coincide_sale_envio_por_envio(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    ajeno = uuid.uuid4()
    real = reconteo_dia.recontar

    def con_uno_de_mas(*a: Any, **kw: Any) -> Conteo:
        conteo = real(*a, **kw)
        envios = {t: conteo[t] | ({ajeno} if t is Total.PENDIENTES else set()) for t in Total}
        return Conteo(envios, {**conteo.guias, ajeno: "LUCG-AJENO"})

    monkeypatch.setattr(reconteo_dia, "recontar", con_uno_de_mas)

    r = recontar_dia(sesion_lucg, cuenta_imile, DIA)

    assert r.estado is EstadoReconteo.CON_DIFERENCIAS
    assert [(d.envio_id, d.total) for d in r.diferencias] == [(ajeno, Total.PENDIENTES)]


def test_con_un_reporte_emitido_usa_su_reconteo_guardado(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    envio = llegar_y_entregar(sesion_lucg, cuenta_imile)
    diferencia = {
        "envio_id": str(envio),
        "guia_lucg": "LUCG-1",
        "total": "ENTREGADOS",
        "situacion": "SOLO_REPORTE",
    }
    emitir_a_mano(sesion_lucg, cuenta_imile, {"estado": "CON_DIFERENCIAS", "diferencias": [diferencia]})
    no_recalcular(monkeypatch)

    r = recontar_dia(sesion_lucg, cuenta_imile, DIA)

    assert r.estado is EstadoReconteo.CON_DIFERENCIAS
    assert [(d.envio_id, d.total) for d in r.diferencias] == [(envio, Total.ENTREGADOS)]


def test_un_reporte_emitido_sin_reconteo_queda_pendiente(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    emitir_a_mano(sesion_lucg, cuenta_imile, None)
    no_recalcular(monkeypatch)

    r = recontar_dia(sesion_lucg, cuenta_imile, DIA)

    assert (r.estado, r.diferencias) == (EstadoReconteo.PENDIENTE, ())


def test_un_fallo_deja_pendiente_y_la_transaccion_sigue_viva(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    avisos: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda m, **kw: avisos.append((m, kw)))

    def falla(s: Session, *_a: Any, **_kw: Any) -> None:
        s.execute(text("select 1 / 0"))

    monkeypatch.setattr(reconteo_dia, "recontar", falla)

    r = recontar_dia(sesion_lucg, cuenta_imile, DIA)

    assert (r.estado, r.diferencias) == (EstadoReconteo.PENDIENTE, ())
    assert sesion_lucg.execute(text("select 1")).scalar_one() == 1
    assert avisos == [("cruce: reconteo fallido (DataError)", {"level": "warning"})]
