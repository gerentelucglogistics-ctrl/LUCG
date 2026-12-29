"""La tarea que completa los precios que falten (D-06, D-21; ADR-040 §10; T-5.1-13, T-5.1-14).

La API anterior se imita registrando eventos sin el gancho del precio. La base local trae envíos pendientes de
otras corridas: `sin_ajenos` los aparta dentro de la transacción de la prueba. Montos ficticios.
"""

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from datetime import date
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from app.jobs import worker
from app.modules.envios.servicio import registrar_evento
from app.modules.tarifas import completar as modulo
from app.modules.tarifas import precios
from app.modules.tarifas.completar import completar
from tests.envios.conftest import Actores, de_usuario
from tests.fabricas import crear_cuenta_imile, crear_tarifa_cuenta, fijar_contexto
from tests.tarifas.test_precios import (
    VALORES,
    T,
    a_las,
    anunciado,
    asignar_a_mano,
    causas,
    corregir,
    del_conector,
    dia,
    en_lista,
    foto,
    guia_nueva,
    recibir,
)
from tests.tarifas.test_recorrido import _fila as fila_de
from tests.tarifas.test_recorrido import _historial as historial_de
from tests.tarifas.test_recorrido import _sentencias as sentencias

#: Por encima de lo que una prueba deja pendiente.
TODOS = 50
Antigua = Callable[[], Any]


@pytest.fixture(autouse=True)
def sin_ajenos(sesion_lucg: Session) -> None:
    """Lo pendiente de otras corridas deja de estarlo, solo en esta transacción."""
    s = sesion_lucg
    s.execute(
        text(
            "insert into app.precios_envio (envio_id, cuenta_id, situacion_precio, asignada_a_mano)"
            " select e.id, e.cuenta_id, 'PRECIO_AL_LLEGAR', true from app.envios e"
            " where not exists (select 1 from app.precios_envio p where p.envio_id = e.id)"
        )
    )
    s.execute(
        text(
            "update app.precios_envio p set asignada_a_mano = true"
            " where (p.situacion_precio = 'PRECIO_AL_LLEGAR' or p.fecha_provisional)"
            " and not exists (select 1 from app.lista_facturable_envios l"
            "   where l.envio_id = p.envio_id and l.cobrado)"
        )
    )


@pytest.fixture
def api_anterior(monkeypatch: pytest.MonkeyPatch) -> Antigua:
    """Contexto en el que `registrar_evento` no toca los precios, como la API sin el gancho."""

    @contextmanager
    def _sin_gancho() -> Iterator[None]:
        with monkeypatch.context() as m:
            m.setattr(precios, "al_registrar", lambda *_a, **_kw: None)
            yield

    return _sin_gancho


def sin_fila(s: Session, envio: uuid.UUID) -> bool:
    consulta = text("select count(*) from app.precios_envio where envio_id = :e")
    return s.execute(consulta, {"e": envio}).scalar_one() == 0


def resumen(s: Session, envio: uuid.UUID) -> tuple[str, date | None, bool, int | None]:
    f = fila_de(s, envio)
    return f["situacion_precio"], f["fecha_aceptacion"], f["fecha_provisional"], f["total"]


# --- sin fila -------------------------------------------------------------------------------------------


def test_un_envio_sin_fila_queda_con_su_precio_o_su_situacion(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    cuenta_imile: uuid.UUID,
    api_anterior: Antigua,
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_directo, dia(0), VALORES)
    crear_tarifa_cuenta(s, cuenta_imile, dia(-2), {"base": 1000})
    otra = crear_cuenta_imile(s, "IMILE sin tarifa")
    with api_anterior():
        directo = anunciado(s, actores, cuenta_directo)
        llegado = del_conector(s, cuenta_imile, guia_nueva(), T.IMILE_LLEGADA, a_las(-1)).envio_id
        futuro = del_conector(s, cuenta_imile, guia_nueva(), T.IMILE_LLEGADA, a_las(1)).envio_id
        recibido = anunciado(s, actores, cuenta_imile)
        recibir(s, actores, recibido, a_las(-1))
        entregado = del_conector(s, cuenta_imile, guia_nueva(), T.IMILE_ENTREGA, a_las(-1)).envio_id
        sin_tarifa = del_conector(s, otra, guia_nueva(), T.IMILE_LLEGADA).envio_id
        en_camino = anunciado(s, actores, cuenta_imile)
        anulado = anunciado(s, actores, cuenta_imile)
        corregir(s, actores, anulado, estado_destino="ANULADO")
    assert sin_fila(s, directo)

    assert completar(s, TODOS) == 8

    assert resumen(s, directo) == ("CON_PRECIO", dia(0), False, 8000)
    assert resumen(s, llegado) == ("CON_PRECIO", dia(-1), False, 1000)
    assert resumen(s, futuro) == ("CON_PRECIO", dia(0), False, 1000)
    assert resumen(s, recibido) == ("CON_PRECIO", dia(0), False, 1000)
    assert resumen(s, entregado) == ("CON_PRECIO", dia(-1), True, 1000)
    assert resumen(s, sin_tarifa) == ("SIN_TARIFA", dia(0), False, None)
    assert resumen(s, en_camino) == ("PRECIO_AL_LLEGAR", None, False, None)
    assert resumen(s, anulado) == ("PRECIO_AL_LLEGAR", None, False, None)
    (inicial,) = historial_de(s, directo)
    assert (inicial["causa"], inicial["antes"], inicial["actor_id"]) == ("INICIAL", None, None)
    assert completar(s, TODOS) == 0


def test_un_envio_cobrado_sin_fila_queda_sin_tarifa_y_no_detiene_el_lote(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, api_anterior: Antigua
) -> None:
    """La base rechaza cambiar el precio de un envío cobrado: nace con su fecha y sin precio, como en 0034."""
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_directo, dia(0), VALORES)
    with api_anterior():
        cobrado = anunciado(s, actores, cuenta_directo)
        otro = anunciado(s, actores, cuenta_directo)
    en_lista(s, cobrado, cuenta_directo, "FACTURABLE")

    assert completar(s, TODOS) == 2

    assert resumen(s, cobrado) == ("SIN_TARIFA", dia(0), False, None)
    assert resumen(s, otro) == ("CON_PRECIO", dia(0), False, 8000)
    assert completar(s, TODOS) == 0


# --- PRECIO_AL_LLEGAR que ya se aceptó --------------------------------------------------------------------


def test_un_precio_al_llegar_ya_aceptado_toma_la_fecha_real(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID, api_anterior: Antigua
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(-5), VALORES)
    llegado = anunciado(s, actores, cuenta_imile)
    devuelto = anunciado(s, actores, cuenta_imile)
    en_camino = anunciado(s, actores, cuenta_imile)
    with api_anterior():
        recibir(s, actores, llegado)
        # El día que vale es el del primer hecho terminal, no el de la corrección siguiente.
        corregir(s, actores, devuelto, a_las(-2), estado_destino="ENTREGADO")
        corregir(s, actores, devuelto, a_las(-1), estado_destino="DEVUELTO_REMITENTE")

    assert completar(s, TODOS) == 2

    assert resumen(s, llegado) == ("CON_PRECIO", dia(0), False, 8000)
    assert resumen(s, devuelto) == ("CON_PRECIO", dia(-2), True, 8000)
    assert resumen(s, en_camino)[0] == "PRECIO_AL_LLEGAR"
    assert (causas(s, llegado), causas(s, devuelto)) == (["INICIAL"], ["INICIAL"])


def test_con_varios_bultos_vale_el_hecho_que_termina_el_envio(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID, api_anterior: Antigua
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(-5), VALORES)
    guia = guia_nueva()
    envio = anunciado(s, actores, cuenta_imile, bultos=[guia, f"{guia}-2"])
    ids = s.execute(
        text("select id from app.bultos where envio_id = :e order by codigo"), {"e": envio}
    ).scalars()
    with api_anterior():
        for bulto, cuando in zip(ids.all(), (-3, -1), strict=True):
            ev = de_usuario(
                actores,
                T.CORRECCION,
                envio_id=envio,
                bulto_id=bulto,
                hora_dispositivo=a_las(cuando),
                payload={"motivo": "Prueba de precios", "estado_destino": "ENTREGADO"},
            )
            registrar_evento(s, ev)

    completar(s, TODOS)

    assert resumen(s, envio) == ("CON_PRECIO", dia(-1), True, 8000)


# --- fecha provisional con llegada (D-21) ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("llegada", "esperado"),
    [
        pytest.param(-4, ("CON_PRECIO", dia(-4), False, 1000), id="otro-total"),
        pytest.param(-2, ("CON_PRECIO", dia(-2), False, 8000), id="el-mismo-total"),
        pytest.param(-20, ("SIN_TARIFA", dia(-20), False, None), id="antes-de-la-primera-tarifa"),
    ],
)
def test_una_llegada_sin_gancho_reemplaza_la_fecha_provisional(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    api_anterior: Antigua,
    llegada: int,
    esperado: tuple[str, date, bool, int | None],
) -> None:
    s, guia = sesion_lucg, guia_nueva()
    crear_tarifa_cuenta(s, cuenta_imile, dia(-9), {"base": 1000}, vigente_hasta=dia(-3))
    crear_tarifa_cuenta(s, cuenta_imile, dia(-2), VALORES)
    envio = del_conector(s, cuenta_imile, guia, T.IMILE_ENTREGA, a_las(-1)).envio_id
    assert completar(s, TODOS) == 0  # sin llegada, la espera
    with api_anterior():
        del_conector(s, cuenta_imile, guia, T.IMILE_LLEGADA, a_las(llegada))

    assert completar(s, TODOS) == 1

    assert resumen(s, envio) == esperado
    assert causas(s, envio) == ["INICIAL", "LLEGADA"]
    despues = foto(s, envio)
    assert completar(s, TODOS) == 0
    assert foto(s, envio) == despues


def provisional_devuelto(s: Session, actores: Actores, cuenta: uuid.UUID) -> uuid.UUID:
    """Devuelto sin llegada, con la fecha provisional, y una recepción posterior que no vio el gancho: la que
    dejaría una segunda corrección a DEVUELTO_REMITENTE."""
    envio = anunciado(s, actores, cuenta)
    corregir(s, actores, envio, a_las(-1), estado_destino="DEVUELTO_REMITENTE")
    corregir(s, actores, envio, estado_destino="GUIA_CREADA")
    with pytest.MonkeyPatch.context() as m:
        m.setattr(precios, "al_registrar", lambda *_a, **_kw: None)
        recibir(s, actores, envio)
        corregir(s, actores, envio, estado_destino="DEVUELTO_REMITENTE")
    return envio


@pytest.mark.parametrize("caso", ["cobrado", "devuelto-sin-valor", "a-mano", "llegada-en-conflicto"])
def test_no_se_elige_lo_que_no_puede_cambiar(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID, api_anterior: Antigua, caso: str
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(-5), VALORES)
    if caso == "llegada-en-conflicto":
        envio = anunciado(s, actores, cuenta_imile)
        referencia = text("select valor from app.referencias_externas where envio_id = :e")
        guia = s.execute(referencia, {"e": envio}).scalar_one()
        corregir(s, actores, envio, estado_destino="DEVUELTO_REMITENTE")
        llegada = del_conector(s, cuenta_imile, guia, T.IMILE_LLEGADA)
        assert (llegada.envio_id, llegada.conflicto is None) == (envio, False)
    else:
        envio = provisional_devuelto(s, actores, cuenta_imile)
        if caso == "a-mano":
            asignar_a_mano(s, envio)
        else:
            en_lista(s, envio, cuenta_imile, "FACTURABLE" if caso == "cobrado" else "DEVUELTO")
    antes = foto(s, envio)
    assert antes[0]["fecha_provisional"]

    assert completar(s, TODOS) == 0

    assert foto(s, envio) == antes


def test_el_mismo_provisional_sin_proteger_si_se_elige(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(-5), VALORES)
    envio = provisional_devuelto(s, actores, cuenta_imile)

    assert completar(s, TODOS) == 1

    assert resumen(s, envio) == ("CON_PRECIO", dia(0), False, 8000)


# --- lotes, candados y consultas (T-5.1-14) ---------------------------------------------------------------


def con_id(s: Session, actores: Actores, cuenta: uuid.UUID, n: int) -> uuid.UUID:
    """Un aliado anunciado cuyo id queda antes que cualquiera al azar."""
    envio = uuid.UUID(int=n)
    s.execute(text("insert into app.envios (id, cuenta_id) values (:e, :c)"), {"e": envio, "c": cuenta})
    s.execute(
        text("insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :k)"),
        {"e": envio, "c": cuenta, "k": f"B{n}"},
    )
    precios.nacer(s, envio, cuenta)
    registrar_evento(s, de_usuario(actores, T.ENVIO_CREADO, envio_id=envio))
    return envio


def test_lo_que_no_se_puede_completar_no_ocupa_el_lote(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID, api_anterior: Antigua
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(-5), VALORES)
    lista = None
    for n in range(1, 8):
        corregir(s, actores, con_id(s, actores, cuenta_imile, n), estado_destino="ANULADO")
    for n in range(8, 15):
        congelado = con_id(s, actores, cuenta_imile, n)
        corregir(s, actores, congelado, a_las(-1), estado_destino="DEVUELTO_REMITENTE")
        corregir(s, actores, congelado, estado_destino="GUIA_CREADA")
        with api_anterior():
            recibir(s, actores, congelado)
            corregir(s, actores, congelado, estado_destino="DEVUELTO_REMITENTE")
        lista = en_lista(s, congelado, cuenta_imile, "DEVUELTO", lista)
    completable = anunciado(s, actores, cuenta_imile)
    with api_anterior():
        recibir(s, actores, completable)

    assert completar(s, 5) == 1

    assert resumen(s, completable) == ("CON_PRECIO", dia(0), False, 8000)


def test_el_lote_respeta_el_limite(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, api_anterior: Antigua
) -> None:
    s = sesion_lucg
    with api_anterior():
        for _ in range(3):
            anunciado(s, actores, cuenta_directo)

    assert [completar(s, 2), completar(s, 2), completar(s, 2)] == [2, 1, 0]


def test_sin_pendientes_hace_una_sola_consulta(conexion: Connection, sesion_lucg: Session) -> None:
    with sentencias(conexion) as anotadas:
        assert completar(sesion_lucg, TODOS) == 0

    sql = [x for cuando, x in anotadas if cuando == "empieza" and "app." in x]
    assert len(sql) == 1


def test_lo_que_otro_completa_mientras_se_espera_no_se_repite(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    api_anterior: Antigua,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La consulta que elige toma su foto antes de bloquear: otra vuelta pudo terminar entre las dos."""
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_directo, dia(0), VALORES)
    with api_anterior():
        envio = anunciado(s, actores, cuenta_directo)
    compartir = precios.compartir

    def _otra_vuelta(sesion: Session) -> None:
        monkeypatch.setattr(precios, "compartir", compartir)
        assert completar(sesion, TODOS) == 1
        compartir(sesion)

    monkeypatch.setattr(precios, "compartir", _otra_vuelta)

    assert completar(s, TODOS) == 0

    assert causas(s, envio) == ["INICIAL"]


def test_un_envio_bloqueado_queda_para_la_siguiente_vuelta(
    engine_admin: Engine,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    api_anterior: Antigua,
) -> None:
    """El envío que otra transacción tiene tomado se confirma de verdad (el candado es de otra conexión)."""
    s = sesion_lucg
    with Session(engine_admin) as real:
        cuenta = crear_cuenta_imile(real, "IMILE precio bloqueado")
        fijar_contexto(real, "lucg", None, ["coordinador"])
        with api_anterior():
            tomado = del_conector(real, cuenta, guia_nueva(), T.IMILE_LLEGADA).envio_id
        real.commit()
    with api_anterior():
        libre = anunciado(s, actores, cuenta_directo)

    with engine_admin.connect() as otra, otra.begin():
        otra.execute(text("select 1 from app.envios where id = :e for update"), {"e": tomado})
        assert completar(s, TODOS) == 1
        assert (sin_fila(s, tomado), sin_fila(s, libre)) == (True, False)

    assert completar(s, TODOS) == 1
    assert resumen(s, tomado) == ("SIN_TARIFA", dia(0), False, None)


# --- el worker ------------------------------------------------------------------------------------------


def test_periodica_cada_10_minutos_y_una_a_la_vez() -> None:
    periodicas = {p.task.name: p for p in worker.app.periodic_registry.periodic_tasks.values()}
    assert periodicas["completar_precios"].cron == "*/10 * * * *"
    assert worker.completar_precios.queueing_lock == "completar_precios"


def test_la_tarea_completa_en_silencio(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    api_anterior: Antigua,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    s = sesion_lucg
    with api_anterior():
        envio = anunciado(s, actores, cuenta_directo)
    monkeypatch.setattr(worker, "SessionLocal", lambda: nullcontext(s))

    worker.completar_precios.func(timestamp=0)

    assert not sin_fila(s, envio)
    assert (capsys.readouterr().out, caplog.text) == ("", "")


def test_el_error_de_la_tarea_sale_sin_valores(monkeypatch: pytest.MonkeyPatch) -> None:
    def _falla(*_a: object) -> int:
        raise DataError("insert", {"guia": "GUIA-SECRETA"}, Exception("8000"))

    monkeypatch.setattr(worker, "SessionLocal", lambda: nullcontext(None))
    monkeypatch.setattr(worker, "fijar_contexto", lambda *_a: None)
    monkeypatch.setattr(modulo, "completar", _falla)

    with pytest.raises(worker.FalloImportacion) as e:
        worker.completar_precios.func(timestamp=0)

    assert (str(e.value), e.value.__context__) == ("DataError", None)
