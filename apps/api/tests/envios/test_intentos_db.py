"""Lectores de la política de intentos contra la base (D-05..D-07; A4; ADR-033 §6).

`politica_del_envio` y `politicas_de` leen los INTENTO_FALLIDO de USUARIO sin conflicto con la hora efectiva
(`app.hora_efectiva`), los NOVEDAD_DECISION INTENTO_EXTRA, las reprogramaciones con fecha acordada y el
contrato del día del primer intento. Los eventos se registran por `registrar_evento` (nunca un UPDATE) con
payloads que ya cumplen la validación del plan 05: INTENTO_FALLIDO con la hoja vigente EN_CURSO del bulto
por el repartidor que lo tiene, NOVEDAD_DECISION siempre con `decision` y REPROGRAMADO con la hoja vigente y
una fecha acordada entre hoy y siete días. Varios días se simulan con un envío de varios bultos (un
INTENTO_FALLIDO por bulto con la hora del dispositivo del pasado). Todo se revierte con `sesion_lucg`.
"""

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import FechaFueraDeVentana
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.intentos import (
    HORIZONTE_FECHA_ACORDADA_DIAS,
    politica_del_envio,
    politicas_de,
    reprogramar_hasta_de,
)
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import _exigir_fecha_en_ventana, registrar_evento
from tests.envios.conftest import (
    UBICACION,
    Actores,
    HojaPrueba,
    bultos_detalle,
    datos_envio,
    de_usuario,
    entregar_bulto,
    hoja_de,
    llevar_a_ruta,
    nuevo_evento,
)
from tests.fabricas import crear_contrato, crear_cuenta

T = TipoEvento
MOTIVO = "El destinatario pidió otra visita por teléfono"


def _hoy() -> date:
    return datetime.now(BOGOTA).date()


def _mediodia(dias_atras: int) -> datetime:
    """Mediodía de Bogotá de hace `dias_atras` días (hora del dispositivo de un hecho del pasado)."""
    return datetime.combine(_hoy() - timedelta(days=dias_atras), datetime.min.time(), BOGOTA).replace(hour=12)


def _envio_en_ruta(
    s: Session, actores: Actores, cuenta: uuid.UUID, bultos: int
) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """Envío de `bultos` bultos EN_RUTA con el repartidor de `actores` en su hoja EN_CURSO de hoy."""
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    codigos = [guia, *(f"{guia}-{i}" for i in range(2, bultos + 1))]
    r = registrar_evento(
        s,
        nuevo_evento(T.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(cuenta, guia, bultos=codigos),
    )
    llevar_a_ruta(s, actores, r.envio_id)
    return r.envio_id, [b["id"] for b in bultos_detalle(s, r.envio_id)]


def _hoja(s: Session, actores: Actores) -> HojaPrueba:
    return hoja_de(s, actores["repartidor"])


def _fallido(
    s: Session,
    actores: Actores,
    envio: uuid.UUID,
    bulto: uuid.UUID,
    hora: datetime,
    anotaciones: dict[str, Any] | None = None,
) -> None:
    """INTENTO_FALLIDO del repartidor que tiene el bulto, con su hoja vigente EN_CURSO (plan 05)."""
    hoja = _hoja(s, actores)
    payload = {"hoja_ruta_id": str(hoja.id), "vehiculo_id": str(hoja.vehiculo_id), "causa": "AUSENTE"}
    ev = nuevo_evento(
        T.INTENTO_FALLIDO,
        ActorTipo.USUARIO,
        actor_id=actores["repartidor"],
        envio_id=envio,
        bulto_id=bulto,
        hora_dispositivo=hora,
        payload=payload,
    )
    registrar_evento(s, ev, anotaciones=anotaciones)


def _intento_extra(s: Session, actores: Actores, envio: uuid.UUID, bultos: list[uuid.UUID]) -> None:
    """Retorno a bodega y decisión INTENTO_EXTRA del coordinador, un evento por bulto con la misma hora."""
    hoja = _hoja(s, actores)
    hora = datetime.now(UTC)
    for b in bultos:
        retorno = de_usuario(
            actores,
            T.RETORNO_BODEGA,
            envio_id=envio,
            bulto_id=b,
            ubicacion_id=UBICACION,
            payload={"hoja_ruta_id": str(hoja.id)},
        )
        registrar_evento(s, retorno)
    for b in bultos:
        decision = de_usuario(
            actores,
            T.NOVEDAD_DECISION,
            envio_id=envio,
            bulto_id=b,
            hora_dispositivo=hora,
            payload={"decision": "INTENTO_EXTRA", "motivo": MOTIVO},
        )
        registrar_evento(s, decision)


# --- un envío ---------------------------------------------------------------------------------------------


def test_un_intento_por_dia_de_bogota_entre_bultos(sesion_lucg: Session, actores: Actores) -> None:
    """D-05: dos bultos fallidos el mismo día cuentan uno; un tercero otro día suma el segundo."""
    s = sesion_lucg
    envio, bultos = _envio_en_ruta(s, actores, crear_cuenta(s), 3)
    _fallido(s, actores, envio, bultos[0], _mediodia(2))
    _fallido(s, actores, envio, bultos[1], _mediodia(2) + timedelta(hours=5))
    _fallido(s, actores, envio, bultos[2], _mediodia(1))

    p = politica_del_envio(s, envio, datetime.now(UTC))

    assert (p.usados, p.maximo) == (2, 3)
    assert p.primer_intento == _hoy() - timedelta(days=2)
    assert p.ventana_vence == _hoy()
    assert p.agotado is False
    assert p.fecha_acordada is None
    marcas = s.execute(text("select marcas from app.envios where id = :e"), {"e": envio}).scalar_one()
    assert not [m for m in marcas if "INTENTO" in m.upper()], "la política no se guarda en envios.marcas"


def test_ventana_vencida_agota_aunque_queden_intentos(sesion_lucg: Session, actores: Actores) -> None:
    """D-07 (A3): primer intento hace 3 días con ventana de 3 → la ventana venció ayer; hoy está agotado."""
    s = sesion_lucg
    envio, bultos = _envio_en_ruta(s, actores, crear_cuenta(s), 1)
    _fallido(s, actores, envio, bultos[0], _mediodia(3))

    p = politica_del_envio(s, envio, datetime.now(UTC))

    assert (p.usados, p.ventana_vence, p.agotado) == (1, _hoy() - timedelta(days=1), True)


def test_intento_extra_reabre_y_cuenta_una_vez_por_decision(sesion_lucg: Session, actores: Actores) -> None:
    """D-06 (A5): agotado por máximo; la decisión INTENTO_EXTRA sobre dos bultos (un evento por bulto con la
    misma hora del hecho) sube el máximo en uno y lo saca del bloqueo; agotado otra vez, la reprogramación
    posterior no admite fecha acordada (WR-03)."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta, {"intentos_max": 2})
    envio, bultos = _envio_en_ruta(s, actores, cuenta, 3)
    _fallido(s, actores, envio, bultos[0], _mediodia(2))
    _fallido(s, actores, envio, bultos[1], _mediodia(1))
    agotado = politica_del_envio(s, envio, datetime.now(UTC))
    assert (agotado.usados, agotado.maximo, agotado.agotado) == (2, 2, True)

    _intento_extra(s, actores, envio, bultos[:2])
    hoja = _hoja(s, actores)
    acordada = _hoy() + timedelta(days=2)
    # El tercer bulto sigue EN_RUTA: su fallido de hoy (tercer día, después del extra) lo vuelve a agotar.
    _fallido(s, actores, envio, bultos[2], datetime.now(UTC))

    def reprogramado(**fecha: str) -> Any:
        payload = {"hoja_ruta_id": str(hoja.id), **fecha}
        return de_usuario(actores, T.REPROGRAMADO, envio_id=envio, bulto_id=bultos[2], payload=payload)

    # WR-03 (revisión de 3.4): agotado, ninguna fecha acordada pasaría la asignación; sin fecha, sí.
    with pytest.raises(FechaFueraDeVentana):
        registrar_evento(s, reprogramado(fecha_acordada=acordada.isoformat()))
    registrar_evento(s, reprogramado())

    p = politica_del_envio(s, envio, datetime.now(UTC))
    assert (p.usados, p.maximo, p.agotado) == (3, 3, True)
    assert p.fecha_acordada is None


def test_extra_sin_fallido_posterior_no_esta_agotado(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta, {"intentos_max": 2})
    envio, bultos = _envio_en_ruta(s, actores, cuenta, 2)
    _fallido(s, actores, envio, bultos[0], _mediodia(2))
    _fallido(s, actores, envio, bultos[1], _mediodia(1))
    _intento_extra(s, actores, envio, bultos)

    p = politica_del_envio(s, envio, datetime.now(UTC))

    assert (p.usados, p.maximo, p.agotado) == (2, 3, False)


def test_contrato_del_dia_del_primer_intento(sesion_lucg: Session, actores: Actores) -> None:
    """A4: un contrato nuevo no mueve una política en curso; un envío que empieza después usa el nuevo."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta, {"intentos_max": 2}, _hoy() - timedelta(days=30), _hoy() - timedelta(days=4))
    crear_contrato(s, cuenta, {"intentos_max": 5, "intentos_ventana_dias": 10}, _hoy() - timedelta(days=3))
    viejo, b_viejo = _envio_en_ruta(s, actores, cuenta, 1)
    nuevo, b_nuevo = _envio_en_ruta(s, actores, cuenta, 1)
    _fallido(s, actores, viejo, b_viejo[0], _mediodia(5))
    _fallido(s, actores, nuevo, b_nuevo[0], _mediodia(2))

    politicas = politicas_de(s, [viejo, nuevo], datetime.now(UTC))

    assert (politicas[viejo].maximo, politicas[viejo].ventana_vence) == (2, _hoy() - timedelta(days=3))
    assert (politicas[nuevo].maximo, politicas[nuevo].ventana_vence) == (5, _hoy() + timedelta(days=7))


# --- lote -------------------------------------------------------------------------------------------------


def test_politicas_de_un_lote(sesion_lucg: Session, actores: Actores) -> None:
    """Tres envíos en una consulta: sin intentos, en curso y agotado; el entregado nunca está agotado."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    limpio, _ = _envio_en_ruta(s, actores, cuenta, 1)
    en_curso, b_curso = _envio_en_ruta(s, actores, cuenta, 1)
    agotado, b_agotado = _envio_en_ruta(s, actores, cuenta, 3)
    entregado, b_entregado = _envio_en_ruta(s, actores, cuenta, 1)
    _fallido(s, actores, en_curso, b_curso[0], _mediodia(1))
    for i, b in enumerate(b_agotado):
        _fallido(
            s, actores, agotado, b, _mediodia(2 - i) if i < 2 else datetime.now(UTC) - timedelta(minutes=1)
        )
    _fallido(s, actores, entregado, b_entregado[0], _mediodia(5))
    entregar_bulto(s, actores, entregado, b_entregado[0])

    politicas = politicas_de(s, [limpio, en_curso, agotado, entregado], datetime.now(UTC))

    assert set(politicas) == {limpio, en_curso, agotado, entregado}
    assert (politicas[limpio].usados, politicas[limpio].agotado) == (0, False)
    assert (politicas[en_curso].usados, politicas[en_curso].agotado) == (1, False)
    assert (politicas[agotado].usados, politicas[agotado].agotado) == (3, True)
    assert (politicas[entregado].usados, politicas[entregado].agotado) == (1, False)
    assert politicas_de(s, [], datetime.now(UTC)) == {}


# --- hora efectiva y conflictos ---------------------------------------------------------------------------


def test_hora_descartada_cuenta_con_la_del_servidor(sesion_lucg: Session, actores: Actores) -> None:
    """D-05 + D-17 de 3.3: una hora del teléfono descartada (FUTURA) cuenta en el día del servidor."""
    s = sesion_lucg
    envio, bultos = _envio_en_ruta(s, actores, crear_cuenta(s), 1)
    _fallido(
        s,
        actores,
        envio,
        bultos[0],
        datetime.now(UTC) + timedelta(days=20),
        anotaciones={"hora_dispositivo_descartada": "FUTURA"},
    )

    p = politica_del_envio(s, envio, datetime.now(UTC))

    assert (p.usados, p.primer_intento) == (1, _hoy())


def test_conflictos_y_otros_actores_no_cuentan(sesion_lucg: Session, actores: Actores) -> None:
    """T-3.4-13: un INTENTO_FALLIDO con `_servidor.conflicto` o de un actor que no es USUARIO no suma."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio, bultos = _envio_en_ruta(s, actores, cuenta, 1)
    _fallido(s, actores, envio, bultos[0], _mediodia(1))
    insertar = text(
        "insert into app.eventos (id, envio_id, cuenta_id, bulto_id, tipo, hora_servidor, hora_dispositivo,"
        " actor_tipo, actor_id, payload) values (:id, :e, :c, :b, 'INTENTO_FALLIDO', clock_timestamp(), :hd,"
        " cast(:a as app.actor_tipo), :actor, cast(:p as jsonb))"
    )
    for dias, actor, payload in (
        (3, "USUARIO", {"_servidor": {"conflicto": "llegó contra un envío entregado"}}),
        (4, "CONECTOR", {}),
    ):
        s.execute(
            insertar,
            {
                "id": uuid.uuid4(),
                "e": envio,
                "c": cuenta,
                "b": bultos[0],
                "hd": _mediodia(dias),
                "a": actor,
                "actor": actores["repartidor"] if actor == "USUARIO" else None,
                "p": json.dumps(payload),
            },
        )

    p = politica_del_envio(s, envio, datetime.now(UTC))

    assert (p.usados, p.primer_intento) == (1, _hoy() - timedelta(days=1))


# --- fecha máxima de reprogramación (D-15, ADR-034 §11) -------------------------------------------------


def test_reprogramar_hasta_de_un_lote(sesion_lucg: Session, actores: Actores) -> None:
    """Los mismos hechos que `politicas_de`: sin intentos, uno de ayer, agotado y entregado; lista
    vacía → {}."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    limpio, _ = _envio_en_ruta(s, actores, cuenta, 1)
    ayer, b_ayer = _envio_en_ruta(s, actores, cuenta, 1)
    agotado, b_agotado = _envio_en_ruta(s, actores, cuenta, 3)
    entregado, b_entregado = _envio_en_ruta(s, actores, cuenta, 1)
    _fallido(s, actores, ayer, b_ayer[0], _mediodia(1))
    for i, b in enumerate(b_agotado):
        _fallido(
            s, actores, agotado, b, _mediodia(2 - i) if i < 2 else datetime.now(UTC) - timedelta(minutes=1)
        )
    _fallido(s, actores, entregado, b_entregado[0], _mediodia(1))
    entregar_bulto(s, actores, entregado, b_entregado[0])
    ids, ahora = [limpio, ayer, agotado, entregado], datetime.now(UTC)

    simulado = reprogramar_hasta_de(s, ids, ahora, simular_fallido=True)
    registrado = reprogramar_hasta_de(s, ids, ahora, simular_fallido=False)

    hoy = _hoy()
    assert simulado == {
        limpio: hoy + timedelta(days=2),
        ayer: hoy + timedelta(days=1),
        agotado: None,
        entregado: None,
    }
    assert registrado == {
        limpio: hoy + timedelta(days=HORIZONTE_FECHA_ACORDADA_DIAS),
        ayer: hoy + timedelta(days=1),
        agotado: None,
        entregado: None,
    }
    assert reprogramar_hasta_de(s, [], ahora, simular_fallido=True) == {}


def test_paridad_reprogramar_hasta_con_la_validacion_del_reprogramado(
    sesion_lucg: Session, actores: Actores
) -> None:
    """Regla 5 y T-3.5-11: con un fallido de hoy, toda fecha hasta `reprogramar_hasta` pasa
    `_exigir_fecha_en_ventana` y la siguiente se rechaza FECHA_FUERA_DE_VENTANA, también de punta a punta con
    un REPROGRAMADO registrado."""
    s = sesion_lucg
    envio, bultos = _envio_en_ruta(s, actores, crear_cuenta(s), 1)
    _fallido(s, actores, envio, bultos[0], datetime.now(UTC) - timedelta(minutes=1))
    ahora = datetime.now(UTC)
    hasta = reprogramar_hasta_de(s, [envio], ahora, simular_fallido=True)[envio]
    assert hasta == _hoy() + timedelta(days=2)
    assert reprogramar_hasta_de(s, [envio], ahora, simular_fallido=False)[envio] == hasta

    for n in range(HORIZONTE_FECHA_ACORDADA_DIAS + 1):
        fecha = _hoy() + timedelta(days=n)
        if fecha <= hasta:
            _exigir_fecha_en_ventana(s, envio, fecha, ahora)
        else:
            with pytest.raises(FechaFueraDeVentana):
                _exigir_fecha_en_ventana(s, envio, fecha, ahora)

    hoja = _hoja(s, actores)

    def reprogramado(fecha: date) -> Any:
        payload = {"hoja_ruta_id": str(hoja.id), "fecha_acordada": fecha.isoformat()}
        return de_usuario(actores, T.REPROGRAMADO, envio_id=envio, bulto_id=bultos[0], payload=payload)

    with pytest.raises(FechaFueraDeVentana) as rechazo:
        registrar_evento(s, reprogramado(hasta + timedelta(days=1)))
    assert rechazo.value.codigo == "FECHA_FUERA_DE_VENTANA"
    registrar_evento(s, reprogramado(hasta))
    assert politica_del_envio(s, envio, datetime.now(UTC)).fecha_acordada == hasta
