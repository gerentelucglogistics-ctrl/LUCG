"""Cada cifra del tablero es el total de la lista que abre (fase 4.3, plan 12; D-06 a D-08; ADR-037 §9)."""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.festivos import sumar_habiles
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.novedades.consulta import listar_novedades
from app.modules.operacion import consulta
from app.modules.operacion.esquemas import ResumenOperacionOut
from app.modules.operacion.resumen import resumen
from app.modules.pqr import servicio
from app.modules.pqr.consulta import FiltrosPqr, lista
from app.modules.pqr.esquemas import PqrIn
from app.modules.pqr.filtros import FiltroPlazoPqr
from tests.envios.conftest import UBICACION, de_usuario, hoja_de, llevar_a_ruta, nuevo_evento, payload_rutas
from tests.fabricas_devoluciones import sembrar_por_devolver
from tests.fabricas_rutas import ActoresRutas
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.novedades.ayudas_consola import con_novedad, devuelto
from tests.operacion.ayudas_tablero import (
    E,
    Tablero,
    actores,  # noqa: F401 (fixture de pytest)
    asignar,
    crear_tablero,
    dentro,
    envio,
    poner_limite,
    por_vencer,
    sesion_lucg,  # noqa: F401 (fixture de pytest)
    vencido,
)
from tests.pqr.conftest import cuerpo_pqr


@pytest.fixture
def tablero(sesion_lucg: Session, actores: ActoresRutas) -> Tablero:  # noqa: F811
    return crear_tablero(sesion_lucg, actores)


def _hoy(ahora: datetime) -> date:
    return ahora.astimezone(BOGOTA).date()


def _pqr(t: Tablero, vence_en: date, cuenta_id: uuid.UUID | None = None, *, cerrada: bool = False) -> None:
    contexto_coordinador(t.s)
    hoy = _hoy(datetime.now(UTC))
    campos: dict[str, Any] = {"recibida_en": hoy.isoformat()}
    if cuenta_id is None:
        campos |= {"clase": "CONSULTA_DATOS", "relacion": "OTRA"}
    else:
        campos |= {"cuenta_id": str(cuenta_id), "relacion": "CUENTA"}
    datos = PqrIn.model_validate(cuerpo_pqr(t.operacion, **campos))
    pqr = servicio.registrar(t.s, t.coordinador, datos, str(uuid.uuid4()), hoy=hoy)
    t.s.execute(text("update app.pqr set vence_en = :v where id = :p"), {"v": vence_en, "p": pqr.id})
    if cerrada:
        t.s.execute(
            text("update app.pqr set estado = 'CERRADA', cerrada_en = now() where id = :p"), {"p": pqr.id}
        )


def _resumen(t: Tablero, cuenta_id: uuid.UUID | None, ahora: datetime | None = None) -> ResumenOperacionOut:
    return resumen(t.s, t.coordinador, cuenta_id=cuenta_id, ahora=ahora or datetime.now(UTC))


def _sembrar(t: Tablero, ahora: datetime) -> None:
    """Algo para cada cifra, en cantidades distintas por cuenta para que un filtro cambiado se note."""
    for veces, cuenta_id in enumerate(t.cuentas, start=1):
        for _ in range(veces):
            envio(t, cuenta_id, limite=vencido(ahora))
            envio(t, cuenta_id, limite=por_vencer(ahora))
        asignado = envio(t, cuenta_id, limite=por_vencer(ahora))
        asignar(t, asignado)
        asignado_vencido = envio(t, cuenta_id, limite=vencido(ahora))
        asignar(t, asignado_vencido)
        envio(t, cuenta_id, limite=dentro(ahora))
        envio(t, cuenta_id)
        envio(t, cuenta_id, estado=E.EN_DEVOLUCION, limite=vencido(ahora))
        llevar_a_ruta(t.s, t.operacion, envio(t, cuenta_id).envio_id)
        _pqr(t, _hoy(ahora), cuenta_id)
    # `de_24` (varios intentos): novedades sin decidir, en la calle y en bodega.
    con_novedad(t.s, t.operacion, t.de_24)
    devuelto(t.s, t.operacion, t.de_24)
    # `de_6` (un intento): dos agotadas, una ya por devolver.
    con_novedad(t.s, t.operacion, t.de_6)
    marcada = devuelto(t.s, t.operacion, t.de_6)
    sembrar_por_devolver(t.s, marcada.envio_id, t.operacion["coordinador"])
    _pqr(t, _hoy(ahora) - timedelta(days=1))


def _cifras(r: ResumenOperacionOut) -> dict[str, int]:
    a, e = r.atencion, r.estado
    return {
        "vencidos": a.vencidos,
        "vencidos_sin_asignar": a.vencidos_sin_asignar,
        "por_vencer": a.por_vencer,
        "por_vencer_sin_asignar": a.por_vencer_sin_asignar,
        "novedades_sin_decidir": a.novedades_sin_decidir,
        "agotados": a.agotados,
        "pqr_por_vencer_o_vencidas": a.pqr_por_vencer_o_vencidas,
        "pqr_vencidas": a.pqr_vencidas,
        "en_bodega": e.en_bodega,
        "asignados": e.asignados,
        "en_ruta": e.en_ruta,
        "devueltos_bodega": e.devueltos_bodega,
        "vencidos_en_devolucion": r.aparte.vencidos_en_devolucion,
        "sin_plazo": r.aparte.sin_plazo,
    }


def _totales_de_las_listas(t: Tablero, cuenta_id: uuid.UUID | None, ahora: datetime) -> dict[str, int]:
    def pendientes(**filtros: Any) -> int:
        return consulta.pendientes(
            t.s, t.coordinador, cuenta_id=cuenta_id, limite=1, ahora=ahora, **filtros
        ).total

    def novedades(**filtros: Any) -> int:
        return len(listar_novedades(t.s, t.coordinador, cuenta_id=cuenta_id, ahora=ahora, **filtros))

    def pqr(plazo: FiltroPlazoPqr) -> int:
        filtros = FiltrosPqr(plazo=plazo, cuenta_id=cuenta_id)
        return lista(t.s, t.coordinador, filtros, 0, 1, hoy=_hoy(ahora)).total

    return {
        "vencidos": pendientes(plazo="vencidos"),
        "vencidos_sin_asignar": pendientes(plazo="vencidos", asignacion="sin_asignar"),
        "por_vencer": pendientes(plazo="por_vencer"),
        "por_vencer_sin_asignar": pendientes(plazo="por_vencer", asignacion="sin_asignar"),
        "novedades_sin_decidir": novedades(decision="pendiente", agotados=False),
        "agotados": novedades(agotados=True),
        "pqr_por_vencer_o_vencidas": pqr("por_vencer_o_vencidas"),
        "pqr_vencidas": pqr("vencidas"),
        "en_bodega": pendientes(plazo="todos", grupo="en-inventario"),
        "asignados": pendientes(plazo="todos", grupo="asignados"),
        "en_ruta": pendientes(plazo="todos", grupo="en-ruta"),
        "devueltos_bodega": pendientes(plazo="todos", grupo="devueltos-bodega"),
        "vencidos_en_devolucion": pendientes(plazo="vencidos_en_devolucion"),
        "sin_plazo": pendientes(plazo="sin_plazo"),
    }


@pytest.mark.parametrize("cual", [None, "de_24", "de_6", "sin_contrato"])
def test_cada_cifra_es_el_total_de_su_lista(tablero: Tablero, cual: str | None) -> None:
    t = tablero
    ahora = datetime.now(UTC)
    _sembrar(t, ahora)
    ahora = datetime.now(UTC)
    cuenta_id = None if cual is None else getattr(t, cual)

    r = _resumen(t, cuenta_id, ahora)
    assert _cifras(r) == _totales_de_las_listas(t, cuenta_id, ahora)
    assert (r.cuenta_id, r.calculado_en, r.hay_envios) == (cuenta_id, ahora, True)


def test_cifras_de_cada_cuenta(tablero: Tablero) -> None:
    """Valores exactos, para que la igualdad de arriba no se cumpla con todo en cero."""
    t = tablero
    ahora = datetime.now(UTC)
    _sembrar(t, ahora)

    de_24, de_6, sin_contrato = (_resumen(t, c) for c in t.cuentas)
    assert (de_24.atencion.vencidos, de_6.atencion.vencidos, sin_contrato.atencion.vencidos) == (2, 3, 4)
    assert (de_24.atencion.vencidos_sin_asignar, de_24.atencion.por_vencer_sin_asignar) == (1, 1)
    assert (de_24.atencion.novedades_sin_decidir, de_24.atencion.agotados) == (2, 0)
    assert (de_6.atencion.novedades_sin_decidir, de_6.atencion.agotados) == (0, 2)
    assert de_6.atencion.agotados_por_devolver == 1
    assert (de_24.estado.asignados, de_24.estado.en_ruta, de_24.estado.devueltos_bodega) == (2, 1, 1)
    assert (de_24.aparte.vencidos_en_devolucion, de_24.aparte.sin_plazo) == (1, 2)
    assert de_24.por_cuenta == [] and de_24.pqr_sin_cuenta == 0
    assert de_24.cuenta_nombre is not None and de_24.cuenta_nombre.startswith("Cuenta novedades")


def test_la_suma_por_cuenta_es_la_cifra_general(tablero: Tablero) -> None:
    t = tablero
    ahora = datetime.now(UTC)
    _sembrar(t, ahora)

    r = _resumen(t, None)
    filas = r.por_cuenta
    assert set(t.cuentas) <= {f.cuenta_id for f in filas}
    a = r.atencion
    assert sum(f.vencidos for f in filas) == a.vencidos
    assert sum(f.por_vencer_sin_asignar for f in filas) == a.por_vencer_sin_asignar
    assert sum(f.novedades_sin_decidir for f in filas) == a.novedades_sin_decidir
    assert sum(f.agotados for f in filas) == a.agotados
    assert r.pqr_sin_cuenta >= 1
    assert sum(f.pqr_por_vencer_o_vencidas for f in filas) + r.pqr_sin_cuenta == a.pqr_por_vencer_o_vencidas
    nombres = {
        f.id: f.nombre for f in t.s.execute(text("select id, nombre from app.cuentas order by nombre, id"))
    }
    assert [f.cuenta_id for f in filas] == [c for c in nombres if c in {f.cuenta_id for f in filas}]
    de_24 = next(f for f in filas if f.cuenta_id == t.de_24)
    sola = consulta.pendientes(t.s, t.coordinador, cuenta_id=t.de_24, plazo="todos", ahora=ahora)
    assert (de_24.nombre, de_24.pendientes) == (nombres[t.de_24], sola.total)


def test_pqr_por_vencer(tablero: Tablero) -> None:
    t = tablero
    hoy = _hoy(datetime.now(UTC))
    _pqr(t, sumar_habiles(hoy, 3), t.de_24)
    _pqr(t, sumar_habiles(hoy, 4), t.de_24)
    _pqr(t, hoy - timedelta(days=1), t.de_24)
    _pqr(t, hoy - timedelta(days=1), t.de_24, cerrada=True)

    r = _resumen(t, t.de_24)
    assert (r.atencion.pqr_por_vencer_o_vencidas, r.atencion.pqr_vencidas) == (2, 1)
    assert r.pqr_sin_cuenta == 0


def _imile_entrega(t: Tablero, envio_id: uuid.UUID, hora: datetime) -> None:
    contexto_coordinador(t.s)
    registrar_evento(
        t.s,
        nuevo_evento(TipoEvento.IMILE_ENTREGA, ActorTipo.CONECTOR, envio_id=envio_id, hora_dispositivo=hora),
    )


def _entrega_en_la_app(t: Tablero, cuenta_id: uuid.UUID) -> uuid.UUID:
    e = envio(t, cuenta_id)
    llevar_a_ruta(t.s, t.operacion, e.envio_id)
    repartidor = t.operacion["repartidor"]
    payload = payload_rutas(TipoEvento.INTENTO_EXITOSO, hoja_de(t.s, repartidor))
    registrar_evento(
        t.s,
        nuevo_evento(
            TipoEvento.INTENTO_EXITOSO,
            ActorTipo.USUARIO,
            actor_id=repartidor,
            envio_id=e.envio_id,
            payload=payload,
        ),
    )
    return e.envio_id


def test_entregados_hoy_por_la_hora_del_hecho(tablero: Tablero) -> None:
    t = tablero
    ahora = datetime.now(UTC)
    medianoche = datetime.combine(_hoy(ahora), datetime.min.time(), BOGOTA)
    _imile_entrega(t, envio(t, t.de_24).envio_id, medianoche - timedelta(minutes=1))
    assert _resumen(t, t.de_24).estado.entregados_hoy == 0

    _imile_entrega(t, envio(t, t.de_24).envio_id, medianoche)
    en_la_app = _entrega_en_la_app(t, t.de_24)
    assert _resumen(t, t.de_24).estado.entregados_hoy == 2

    # El archivo de IMILE confirma la entrega de la app: cuenta una sola vez.
    _imile_entrega(t, en_la_app, datetime.now(UTC))
    assert _resumen(t, t.de_24).estado.entregados_hoy == 2
    # Mañana ya no son de hoy.
    assert _resumen(t, t.de_24, datetime.now(UTC) + timedelta(days=1)).estado.entregados_hoy == 0


def test_una_entrega_corregida_no_cuenta(tablero: Tablero) -> None:
    t = tablero
    entregado = _entrega_en_la_app(t, t.de_24)
    assert _resumen(t, t.de_24).estado.entregados_hoy == 1
    contexto_coordinador(t.s)
    payload = {
        "motivo": "No se entregó",
        "estado_destino": E.DEVUELTO_BODEGA.value,
        "custodia": {"tipo": "BODEGA", "id": str(UBICACION)},
    }
    registrar_evento(t.s, de_usuario(t.operacion, TipoEvento.CORRECCION, envio_id=entregado, payload=payload))
    r = _resumen(t, t.de_24)
    assert (r.estado.entregados_hoy, r.estado.devueltos_bodega) == (0, 1)


def test_agotados_con_uno_por_devolver(tablero: Tablero) -> None:
    t = tablero
    con_novedad(t.s, t.operacion, t.de_6)
    marcada = devuelto(t.s, t.operacion, t.de_6)
    sembrar_por_devolver(t.s, marcada.envio_id, t.operacion["coordinador"])

    a = _resumen(t, t.de_6).atencion
    assert (a.agotados, a.agotados_por_devolver, a.novedades_sin_decidir) == (2, 1, 0)


@pytest.mark.parametrize("cual", ["sin_contrato", None])
def test_sin_envios(tablero: Tablero, cual: str | None) -> None:
    """Una cuenta sin nada, o una que no existe: todo en cero."""
    t = tablero
    cuenta_id = uuid.uuid4() if cual is None else getattr(t, cual)
    r = _resumen(t, cuenta_id)
    assert r.hay_envios is False
    assert set(_cifras(r).values()) == {0}
    assert (r.atencion.agotados_por_devolver, r.estado.entregados_hoy) == (0, 0)
    assert r.por_cuenta == []
    assert (r.cuenta_nombre is None) == (cual is None)


def test_las_consultas_no_crecen_con_las_cuentas(tablero: Tablero) -> None:
    t = tablero
    ahora = datetime.now(UTC)

    def consultas() -> int:
        sentencias: list[str] = []

        def _anotar(_con: Any, _cur: Any, sql: str, *_: Any) -> None:
            sentencias.append(sql)

        con = t.s.connection()
        event.listen(con, "before_cursor_execute", _anotar)
        try:
            _resumen(t, None, ahora)
        finally:
            event.remove(con, "before_cursor_execute", _anotar)
        return len(sentencias)

    poner_limite(t.s, envio(t, t.de_24).envio_id, vencido(ahora))
    antes = consultas()
    for cuenta_id in (t.de_6, t.sin_contrato):
        envio(t, cuenta_id, limite=vencido(ahora))
    contexto_coordinador(t.s)
    assert consultas() == antes
