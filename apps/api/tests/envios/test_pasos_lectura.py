"""Lectura por lotes de historias y contrato por fecha (R52; D-10, D-11 de 4.2).

Todo corre en la transacción externa de `sesion_lucg` (contexto interno coordinador) y se revierte al final.
`sembrar_envio` inserta los eventos tal cual: horas del pasado y marcas del servidor.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.modules.envios.consulta import PAYLOAD_SENSIBLE
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.horas import MARCA_HORA_DESCARTADA
from app.modules.envios.pasos import (
    LOTE_HISTORIAS,
    Historia,
    facturable_por_fecha,
    hecho_facturable,
    leer_historias,
    pasos,
)
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    UBICACION,
    Actores,
    EventoSembrado,
    datos_envio,
    de_usuario,
    nuevo_evento,
    sembrar_envio,
)
from tests.fabricas import crear_contrato, crear_cuenta, fijar_contexto

T = TipoEvento
E = EstadoOperativo


def _hora(dia: int, hora: int = 12) -> datetime:
    return datetime(2026, 11, dia, hora, tzinfo=UTC)


def _leer(s: Session, envio_id: uuid.UUID) -> Historia:
    (h,) = leer_historias(s, [envio_id])
    return h


def _hechos(h: Historia) -> dict[TipoEvento, datetime]:
    return {e.evento.tipo: e.hecho_en for e in h.eventos}


def test_501_envios_en_dos_sentencias_y_completos(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    ids = [
        sembrar_envio(s, cuenta, [], estado=E.RECIBIDO_BODEGA, bultos=1) for _ in range(LOTE_HISTORIAS + 1)
    ]
    sentencias: list[str] = []

    def contar(*args: Any) -> None:
        sentencias.append(args[2])

    conexion = s.connection()
    event.listen(conexion, "before_cursor_execute", contar)
    try:
        leidas = list(leer_historias(s, ids))
    finally:
        event.remove(conexion, "before_cursor_execute", contar)

    assert len(sentencias) == 2
    assert sorted(h.envio_id for h in leidas) == sorted(ids)
    assert all(h.cuenta_id == cuenta and len(h.bultos) == 1 and len(h.eventos) == 1 for h in leidas)


def test_sin_ids_no_consulta(sesion_lucg: Session) -> None:
    assert list(leer_historias(sesion_lucg, [])) == []


def test_hecho_en_es_la_hora_efectiva(sesion_lucg: Session) -> None:
    s = sesion_lucg
    envio = sembrar_envio(
        s,
        crear_cuenta(s),
        [
            EventoSembrado(T.IMILE_LLEGADA, _hora(1), hora_servidor=_hora(2)),
            EventoSembrado(
                T.IMILE_ENTREGA,
                _hora(3),
                hora_servidor=_hora(4),
                servidor={MARCA_HORA_DESCARTADA: "futura"},
            ),
            EventoSembrado(T.CLASIFICADO, None, hora_servidor=_hora(5)),  # type: ignore[arg-type]
        ],
        estado=E.ENTREGADO,
    )
    h = _leer(s, envio)
    hechos = _hechos(h)
    assert (hechos[T.IMILE_LLEGADA], hechos[T.IMILE_ENTREGA], hechos[T.CLASIFICADO]) == (
        _hora(1),
        _hora(4),
        _hora(5),
    )
    assert [e.evento.hora_servidor for e in h.eventos][:3] == [_hora(2), _hora(4), _hora(5)]


def test_devuelto_fecha_el_recibo_con_tope_en_la_hora_del_servidor(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)

    def recibo(fecha: date, registrado: datetime) -> datetime:
        devuelto = EventoSembrado(
            T.DEVUELTO,
            None,  # type: ignore[arg-type]
            hora_servidor=registrado,
            payload={"fecha_recibo": fecha.isoformat()},
        )
        envio = sembrar_envio(s, cuenta, [devuelto], estado=E.DEVUELTO_REMITENTE)
        return _hechos(_leer(s, envio))[T.DEVUELTO]

    fin_del_3 = datetime(2026, 11, 3, 23, 59, 59, 999999, tzinfo=BOGOTA)
    assert recibo(date(2026, 11, 3), _hora(10)) == fin_del_3
    assert recibo(date(2026, 11, 10), _hora(10)) == _hora(10)


def test_el_payload_no_trae_datos_sensibles(sesion_lucg: Session) -> None:
    s = sesion_lucg
    payload = dict.fromkeys(PAYLOAD_SENSIBLE, "123456") | {"motivo": "prueba"}
    envio = sembrar_envio(
        s,
        crear_cuenta(s),
        [EventoSembrado(T.INTENTO_EXITOSO, _hora(1), payload=payload)],
        estado=E.ENTREGADO,
    )
    (leido,) = [e.evento for e in _leer(s, envio).eventos if e.evento.tipo is T.INTENTO_EXITOSO]
    assert leido.payload == {"motivo": "prueba"}


def test_entrega_deshecha_con_correccion_queda_sin_hecho_y_sigue_facturable(
    sesion_lucg: Session, actores: Actores
) -> None:
    s = sesion_lucg
    cuenta, guia = crear_cuenta(s), f"GUIA{uuid.uuid4().hex[:10].upper()}"
    llegada = registrar_evento(
        s,
        nuevo_evento(T.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(cuenta, guia),
    )
    entrega = nuevo_evento(T.IMILE_ENTREGA, ActorTipo.CONECTOR, envio_id=llegada.envio_id)
    registrar_evento(s, entrega)
    deshacer = de_usuario(
        actores,
        T.CORRECCION,
        envio_id=llegada.envio_id,
        payload={"estado_destino": E.EN_RUTA.value, "motivo": "Entrega registrada por error"},
    )
    registrar_evento(s, deshacer)

    h = _leer(s, llegada.envio_id)
    hecho = hecho_facturable(pasos(h, facturable_por_fecha(s, cuenta)))
    assert hecho.paso is None
    assert hecho.deshecho is not None and hecho.deshecho.evento.id == entrega.id
    assert hecho.correccion is not None and hecho.correccion.evento.id == deshacer.id
    facturacion = s.execute(
        text("select estado_facturacion::text from app.envios where id = :id"), {"id": llegada.envio_id}
    ).scalar_one()
    assert facturacion == "FACTURABLE"


def test_facturable_por_fecha(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    hoy = date.today()
    cambio = hoy - timedelta(days=10)
    crear_contrato(
        s,
        cuenta,
        {"evento_facturable": "RECIBIDO_BODEGA"},
        vigente_desde=hoy - timedelta(days=60),
        vigente_hasta=cambio - timedelta(days=1),
    )
    crear_contrato(s, cuenta, {"evento_facturable": "EN_RUTA"}, vigente_desde=cambio)
    en = facturable_por_fecha(s, cuenta)
    assert [en(d) for d in (hoy - timedelta(days=61), cambio - timedelta(days=1), cambio, hoy)] == [
        "ENTREGADO",
        "RECIBIDO_BODEGA",
        "EN_RUTA",
        "EN_RUTA",
    ]
    assert facturable_por_fecha(s, crear_cuenta(s))(hoy) == "ENTREGADO"


def test_lee_bajo_la_rls_de_la_sesion(sesion_lucg: Session) -> None:
    s = sesion_lucg
    envio = sembrar_envio(s, crear_cuenta(s), [], estado=E.RECIBIDO_BODEGA)
    otra = crear_cuenta(s)
    fijar_contexto(s, "cuenta", otra, ["cliente_admin"])
    assert list(leer_historias(s, [envio])) == []
