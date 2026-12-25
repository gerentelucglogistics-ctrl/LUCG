"""Emisión congelada del reporte diario (D-05, D-06, D-08, D-09, D-17, D-19 de 4.2, ADR-036).

Todo corre en la transacción de `sesion_lucg` y se revierte; la foto única y la concurrencia se prueban en
`test_concurrencia.py`. Los envíos se arman por la matriz con días de 2040 (ver `test_calculo_diario.py`).
Las listas se comparan solo con las cuentas de la prueba: la base compartida puede tener otras encendidas.
"""

import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.recepcion.contenido import huella
from app.modules.reportes import diario
from app.modules.reportes.contenido import CodigoMovimiento, ContenidoDiario
from app.modules.reportes.diario import (
    Emision,
    cierre_del_dia,
    dias_perdidos,
    emitir,
    hora_de_la_base,
    por_emitir,
    recontar_pendiente,
    sin_reconteo,
)
from app.modules.reportes.errores import DiaNoTerminado
from tests.envios.conftest import Actores, sembrar_envio
from tests.fabricas import crear_cuenta, poner_estado_cuenta
from tests.reportes.conftest import DIA, Tramo, ahora_de, contratos_en_tramos
from tests.reportes.test_calculo_diario import Envio, crear, hora

T = TipoEvento
E = EstadoOperativo
M = CodigoMovimiento

INICIO = date(2020, 1, 1)
#: El reporte se apaga a partir del día siguiente a `DIA`.
APAGADO: tuple[Tramo, ...] = ((INICIO, DIA, True), (DIA + timedelta(days=1), None, False))


# --- ayudantes ----------------------------------------------------------------------------------------


def dia_(n: int) -> date:
    return DIA + timedelta(days=n)


def cuenta_de(s: Session, *tramos: Tramo) -> uuid.UUID:
    cuenta = crear_cuenta(s, tipo="DIRECTO")
    contratos_en_tramos(s, cuenta, tramos)
    return cuenta


def emitir_dia(s: Session, cuenta: uuid.UUID, n: int = 0, *, ahora: datetime | None = None) -> Emision:
    e = emitir(s, cuenta, dia_(n), ahora=ahora or ahora_de(dia_(n)))
    assert e is not None
    return e


def fila(s: Session, reporte_id: uuid.UUID) -> RowMapping:
    return (
        s.execute(text("select * from app.reportes_diarios where id = :r"), {"r": reporte_id})
        .mappings()
        .one()
    )


def contenido_de(s: Session, e: Emision) -> ContenidoDiario:
    return ContenidoDiario.model_validate(fila(s, e.reporte_id)["contenido"])


def movimientos_de(s: Session, e: Emision) -> list[tuple[str, CodigoMovimiento]]:
    return [(f.guia_lucg, f.movimiento) for f in contenido_de(s, e).movimientos]


def informados(s: Session, reporte_id: uuid.UUID) -> set[uuid.UUID]:
    consulta = text("select evento_id from app.reporte_diario_eventos where reporte_id = :r")
    return set(s.execute(consulta, {"r": reporte_id}).scalars())


def filas_de(s: Session, cuenta: uuid.UUID) -> int:
    consulta = text("select count(*) from app.reportes_diarios where cuenta_id = :c")
    n: int = s.execute(consulta, {"c": cuenta}).scalar_one()
    return n


def pendientes_de_emitir(s: Session, n: int, *cuentas: uuid.UUID, h: int = 7) -> list[tuple[uuid.UUID, date]]:
    """`por_emitir` a las `h`:00 de Bogotá del día `DIA + n`."""
    return [(c, d) for c, d in por_emitir(s, ahora=hora(n, h)) if c in cuentas]


def perdidos(s: Session, n: int) -> int:
    """`dias_perdidos` a las 07:00 del día `DIA + n`. Cuenta todo lo visible: se compara por diferencias."""
    return dias_perdidos(s, ahora=hora(n, 7))


def entregado(s: Session, actores: Actores, cuenta: uuid.UUID) -> Envio:
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))
    envio.intento(T.INTENTO_EXITOSO, hora(0, 15))
    return envio


@pytest.fixture
def avisos(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, Any]]]:
    """Lo que se habría mandado a Sentry: (mensaje, argumentos)."""
    vistos: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(diario.sentry_sdk, "capture_message", lambda m, **kw: vistos.append((m, kw)))
    return vistos


def sin_el_de_anteayer(avisos: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, dict[str, Any]]]:
    """Las cuentas de estas pruebas vienen activas desde 2020 sin reportes: ese aviso tiene sus pruebas."""
    return [a for a in avisos if a[0] != "reportes: cuenta activa sin el reporte del día anterior"]


# --- a quién y qué día --------------------------------------------------------------------------------


def test_por_emitir_antes_y_despues_de_las_siete(sesion_lucg: Session) -> None:
    s = sesion_lucg
    una = cuenta_de(s, (INICIO, None, True))
    otra = cuenta_de(s, (INICIO, None, True))

    assert pendientes_de_emitir(s, 1, una, otra, h=6) == []
    assert por_emitir(s, ahora=hora(1, 6, 50)) == []
    assert pendientes_de_emitir(s, 1, una, otra) == sorted([(una, DIA), (otra, DIA)])

    emitir_dia(s, una, ahora=hora(1, 9))

    assert pendientes_de_emitir(s, 1, una, otra, h=9) == [(otra, DIA)]


def test_por_emitir_el_primero_de_enero_da_el_31_de_diciembre(sesion_lucg: Session) -> None:
    cuenta = cuenta_de(sesion_lucg, (INICIO, None, True))
    ahora = datetime.combine(date(2041, 1, 1), time(7), BOGOTA)

    assert [x for x in por_emitir(sesion_lucg, ahora=ahora) if x[0] == cuenta] == [
        (cuenta, date(2040, 12, 31))
    ]


def test_por_emitir_va_del_dia_mas_viejo_al_mas_nuevo(sesion_lucg: Session) -> None:
    s = sesion_lucg
    apagada = cuenta_de(s, *APAGADO)
    activa = cuenta_de(s, (INICIO, None, True))

    assert pendientes_de_emitir(s, 3, apagada, activa) == [(apagada, DIA), (activa, dia_(2))]


def test_cuenta_activa_no_recupera_anteayer(sesion_lucg: Session) -> None:
    cuenta = cuenta_de(sesion_lucg, (INICIO, None, True))

    assert pendientes_de_emitir(sesion_lucg, 2, cuenta) == [(cuenta, dia_(1))]


@pytest.mark.parametrize("reactivada", [False, True], ids=["apagada", "encendida_otra_vez"])
def test_el_ultimo_dia_de_un_tramo_se_recupera_hasta_siete_dias(
    sesion_lucg: Session, reactivada: bool
) -> None:
    s = sesion_lucg
    tramos: tuple[Tramo, ...] = APAGADO
    if reactivada:
        tramos = ((INICIO, DIA, True), (dia_(1), dia_(1), False), (dia_(2), None, True))
    cuenta = cuenta_de(s, *tramos)
    otros = [(cuenta, dia_(n - 1)) for n in (7, 8)] if reactivada else []
    antes = perdidos(s, 7), perdidos(s, 8)

    assert (cuenta, DIA) in pendientes_de_emitir(s, 2, cuenta)
    assert pendientes_de_emitir(s, 7, cuenta) == [(cuenta, DIA), *otros[:1]]
    assert pendientes_de_emitir(s, 8, cuenta) == otros[1:]
    assert antes[1] - antes[0] == 1  # a los 7 días todavía no está perdido; a los 8, sí


@pytest.mark.parametrize("causa", ["emitido_sin_contenido", "cuenta_inactiva"])
def test_dias_perdidos_no_cuenta_lo_emitido_ni_las_inactivas(sesion_lucg: Session, causa: str) -> None:
    s = sesion_lucg
    # A las 07:00 de DIA+8, DIA ya no se emite; se avisa hasta DIA+30.
    base = {n: perdidos(s, n) for n in (8, 30, 31)}
    cuenta = cuenta_de(s, *APAGADO)
    assert [perdidos(s, n) - base[n] for n in (8, 30, 31)] == [1, 1, 0]

    if causa == "cuenta_inactiva":
        poner_estado_cuenta(s, cuenta, "INACTIVA")
    else:
        assert emitir_dia(s, cuenta).con_contenido is False

    assert [perdidos(s, n) - base[n] for n in (8, 30, 31)] == [0, 0, 0]


def test_la_hora_de_la_base_avanza_dentro_de_la_transaccion(sesion_lucg: Session) -> None:
    inicio = sesion_lucg.execute(text("select now()")).scalar_one()
    una = hora_de_la_base(sesion_lucg)

    assert una.tzinfo is not None and inicio < una < hora_de_la_base(sesion_lucg)


# --- emisión ------------------------------------------------------------------------------------------


def test_emitir_congela_el_reporte_y_sus_eventos(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))
    envio = entregado(s, actores, cuenta)

    e = emitir_dia(s, cuenta)

    assert (e.nuevo, e.con_contenido) == (True, True)
    f = fila(s, e.reporte_id)
    assert (f["dia"], f["datos_hasta"], f["emitido_en"]) == (DIA, ahora_de(DIA), ahora_de(DIA))
    assert f["huella"] == huella(f["contenido"]) and f["totales"] == f["contenido"]["totales"]
    assert f["datos_incompletos"] is False and f["xlsx_ruta"] is None
    assert f["reconteo"] == {"estado": "COINCIDE", "diferencias": []} and f["reconteo_en"] is not None
    assert informados(s, e.reporte_id) == {
        envio.eventos[T.RECEPCION_ESCANEO],
        envio.eventos[T.INTENTO_EXITOSO],
    }


def test_emitir_lleva_el_telefono_configurado(sesion_lucg: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(diario.get_settings(), "telefono_coordinacion", "3000000000")
    cuenta = cuenta_de(sesion_lucg, (INICIO, None, True))

    assert contenido_de(sesion_lucg, emitir_dia(sesion_lucg, cuenta)).telefono == "3000000000"


def test_emitir_dos_veces_no_cambia_nada(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))
    entregado(s, actores, cuenta)
    primero = emitir_dia(s, cuenta)
    antes = dict(fila(s, primero.reporte_id))
    crear(s, actores, cuenta, hora(0, 16)).recibir(hora(0, 17))

    segundo = emitir_dia(s, cuenta, ahora=hora(1, 9))

    assert (segundo.reporte_id, segundo.nuevo, segundo.con_contenido) == (primero.reporte_id, False, True)
    assert dict(fila(s, primero.reporte_id)) == antes
    assert filas_de(s, cuenta) == 1 and len(informados(s, primero.reporte_id)) == 2


@pytest.mark.parametrize("causa", ["sin_tramo", "cuenta_inactiva"])
def test_cuenta_no_activa_ese_dia_no_tiene_reporte(sesion_lucg: Session, causa: str) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, causa == "cuenta_inactiva"))
    if causa == "cuenta_inactiva":
        poner_estado_cuenta(s, cuenta, "INACTIVA")

    assert emitir(s, cuenta, DIA, ahora=ahora_de(DIA)) is None
    assert filas_de(s, cuenta) == 0


def test_no_se_emite_un_dia_sin_terminar(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))

    with pytest.raises(DiaNoTerminado):
        emitir(s, cuenta, DIA, ahora=cierre_del_dia(DIA))

    assert filas_de(s, cuenta) == 0
    assert cierre_del_dia(DIA) == hora(1, 0) - timedelta(microseconds=1)
    assert emitir_dia(s, cuenta, ahora=hora(1, 0)).nuevo


def test_dia_sin_movimientos_ni_pendientes_queda_anotado(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))

    e = emitir_dia(s, cuenta)

    f = fila(s, e.reporte_id)
    assert (e.nuevo, e.con_contenido, f["con_contenido"]) == (True, False, False)
    assert f["reconteo"] == {"estado": "COINCIDE", "diferencias": []}
    assert informados(s, e.reporte_id) == set()


# --- cuenta apagada (D-19) ----------------------------------------------------------------------------


def test_el_ultimo_dia_sale_tarde_con_lo_que_habia_al_cierre(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, *APAGADO)
    abierto = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))
    cerrado = entregado(s, actores, cuenta)
    abierto.intento(T.INTENTO_EXITOSO, hora(1, 9))  # ocurre después del cierre de DIA

    (pedido,) = pendientes_de_emitir(s, 2, cuenta)
    e = emitir_dia(s, pedido[0], ahora=hora(2, 7))

    c = contenido_de(s, e)
    assert c.dia == DIA
    assert [f.envio_id for f in c.pendientes] == [abierto.id]
    assert (c.totales.recibidos, c.totales.entregados) == (2, 1)
    assert (cerrado.guia, M.ENTREGADO) in movimientos_de(s, e)


@pytest.mark.parametrize("primero", [0, 2], ids=["tardio_primero", "nuevo_primero"])
def test_un_movimiento_no_sale_en_el_tardio_y_en_el_tramo_nuevo(
    sesion_lucg: Session, actores: Actores, primero: int
) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, DIA, True), (dia_(1), dia_(1), False), (dia_(2), None, True))
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))
    # Ocurre el último día del tramo viejo y se registra ya en el nuevo: cabe en los dos reportes.
    entrega = envio.intento(T.INTENTO_EXITOSO, hora(2, 10), hecho=hora(0, 16))

    orden = [primero, 2 - primero]
    emisiones = [emitir_dia(s, cuenta, n, ahora=ahora_de(dia_(2))) for n in orden]

    assert [entrega in informados(s, e.reporte_id) for e in emisiones] == [True, False]
    entregas = [m for e in emisiones for m in movimientos_de(s, e) if m == (envio.guia, M.ENTREGADO)]
    assert len(entregas) == 1


def test_cuatro_dias_cada_movimiento_sale_exactamente_una_vez(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, dia_(1), True), (dia_(2), dia_(2), False), (dia_(3), None, True))

    def en_ruta(creado: int) -> Envio:
        envio = crear(s, actores, cuenta, hora(creado, 8)).recibir(hora(creado, 9))
        return envio.a_ruta(hora(creado, 10))

    a_tiempo, tarde, corregida = en_ruta(0), en_ruta(0), en_ruta(0)
    a_tiempo.intento(T.INTENTO_EXITOSO, hora(0, 15))
    tarde.intento(T.INTENTO_EXITOSO, hora(1, 10), hecho=hora(0, 16))
    corregida.intento(T.INTENTO_EXITOSO, hora(0, 17))
    corregida.corregir(E.EN_RUTA, hora(1, 11), hecho=hora(0, 18))
    apagado = crear(s, actores, cuenta, hora(2, 8)).recibir(hora(2, 9))
    nuevo = crear(s, actores, cuenta, hora(3, 8)).recibir(hora(3, 9))

    assert emitir(s, cuenta, dia_(2), ahora=ahora_de(dia_(2))) is None
    salida = [
        (n, guia, movimiento)
        for n in (0, 1, 3)
        for guia, movimiento in movimientos_de(s, emitir_dia(s, cuenta, n))
    ]

    esperado = [
        (0, a_tiempo.guia, M.RECIBIDO),
        (0, a_tiempo.guia, M.ENTREGADO),
        (0, tarde.guia, M.RECIBIDO),
        (0, corregida.guia, M.RECIBIDO),
        (0, corregida.guia, M.ENTREGADO),
        (1, tarde.guia, M.ENTREGADO),
        (1, corregida.guia, M.CORRECCION),
        (3, nuevo.guia, M.RECIBIDO),
    ]
    assert sorted(salida) == sorted(esperado)
    assert apagado.guia not in [guia for _, guia, _ in salida]


# --- reconteo (D-17) ----------------------------------------------------------------------------------


def _reconteo_roto(s: Session, *args: Any, **kwargs: Any) -> Any:
    s.execute(text("select 1 / 0"))


def test_si_el_reconteo_falla_el_reporte_sale_y_se_completa_despues(
    sesion_lucg: Session,
    actores: Actores,
    avisos: list[tuple[str, dict[str, Any]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))
    abierto = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))

    with monkeypatch.context() as m:
        m.setattr(diario, "recontar", _reconteo_roto)
        e = emitir_dia(s, cuenta)

    f = fila(s, e.reporte_id)
    assert (e.nuevo, f["reconteo"], f["reconteo_en"]) == (True, None, None)
    assert len(informados(s, e.reporte_id)) == 1
    ((mensaje, argumentos),) = sin_el_de_anteayer(avisos)
    assert mensaje == "reportes: reconteo fallido (DataError)"
    assert argumentos["tags"] == {"reporte_id": str(e.reporte_id)}

    # Registrado después de `datos_hasta`, con hecho anterior al cierre: el reintento no lo ve.
    abierto.intento(T.INTENTO_EXITOSO, hora(1, 9), hecho=hora(0, 20))
    recontar_pendiente(s, e.reporte_id)

    despues = fila(s, e.reporte_id)
    assert despues["reconteo"] == {"estado": "COINCIDE", "diferencias": []}
    assert despues["reconteo_en"] is not None

    monkeypatch.setattr(diario, "recontar", _reconteo_roto)
    recontar_pendiente(s, e.reporte_id)  # ya estaba: no vuelve a contar

    assert dict(fila(s, e.reporte_id)) == dict(despues)
    assert len(sin_el_de_anteayer(avisos)) == 1


def test_sin_reconteo_da_los_de_mas_de_diez_minutos(
    sesion_lucg: Session, avisos: list[tuple[str, dict[str, Any]]], monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sesion_lucg
    completo = emitir_dia(s, cuenta_de(s, (INICIO, None, True)))
    with monkeypatch.context() as m:
        m.setattr(diario, "recontar", _reconteo_roto)
        roto = emitir_dia(s, cuenta_de(s, (INICIO, None, True)))
    propios = {completo.reporte_id, roto.reporte_id}

    def vistos(minutos: int) -> set[uuid.UUID]:
        return propios & set(sin_reconteo(s, ahora=ahora_de(DIA) + timedelta(minutes=minutos)))

    assert vistos(10) == set()
    assert vistos(11) == {roto.reporte_id}


def test_envio_no_derivable_el_reporte_sale_y_avisa_sin_guias(
    sesion_lucg: Session, avisos: list[tuple[str, dict[str, Any]]]
) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))
    # `sembrar_envio` registra el ENVIO_CREADO como CONECTOR: la matriz no lo admite.
    roto = sembrar_envio(s, cuenta, [], estado=E.RECIBIDO_BODEGA)

    e = emitir_dia(s, cuenta)

    reconteo = fila(s, e.reporte_id)["reconteo"]
    assert reconteo["estado"] == "CON_DIFERENCIAS"
    assert [(d["envio_id"], d["situacion"]) for d in reconteo["diferencias"]] == [(str(roto), "NO_DERIVABLE")]
    ((mensaje, argumentos),) = sin_el_de_anteayer(avisos)
    assert mensaje == "reportes: historias que no se pueden leer"
    assert argumentos["tags"] == {"cuenta_id": str(cuenta), "tipos": "TransicionInvalida", "envios": "1"}
    guia = reconteo["diferencias"][0]["guia_lucg"]
    assert guia not in f"{mensaje}{argumentos}"


# --- día sin reporte ----------------------------------------------------------------------------------


def test_avisa_si_falta_el_reporte_de_anteayer(
    sesion_lucg: Session, avisos: list[tuple[str, dict[str, Any]]]
) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))

    emitir_dia(s, cuenta, 1)

    ((mensaje, argumentos),) = avisos
    assert mensaje == "reportes: cuenta activa sin el reporte del día anterior"
    assert argumentos["tags"] == {"cuenta_id": str(cuenta), "dia": DIA.isoformat()}

    avisos.clear()
    emitir_dia(s, cuenta, 1)  # repetir no vuelve a avisar
    emitir_dia(s, cuenta, 2)  # ayer ya está
    assert avisos == []


def test_no_avisa_al_recuperar_un_dia_viejo_ni_el_primero_del_tramo(
    sesion_lucg: Session, avisos: list[tuple[str, dict[str, Any]]]
) -> None:
    s = sesion_lucg
    emitir_dia(s, cuenta_de(s, *APAGADO), ahora=hora(3, 7))  # DIA sale dos días tarde
    emitir_dia(s, cuenta_de(s, (DIA, None, True)))

    assert avisos == []


# --- el correo (plan 13) ------------------------------------------------------------------------------

_CORREOS = text(
    "select estado, codigo_error, destinatarios, cuenta_id from app.notificaciones"
    " where reporte_diario_id = :r"
)


@pytest.mark.parametrize("con_correos", [True, False], ids=["con_destinatarios", "sin_destinatarios"])
def test_emitir_crea_la_notificacion_del_reporte(
    sesion_lucg: Session, actores: Actores, con_correos: bool
) -> None:
    s = sesion_lucg
    cuenta = cuenta_de(s, (INICIO, None, True))
    if con_correos:
        s.execute(
            text("update app.cuentas set correos_notificacion = array['a@x.test'] where id = :c"),
            {"c": cuenta},
        )
    entregado(s, actores, cuenta)

    e = emitir_dia(s, cuenta)
    emitir_dia(s, cuenta)  # repetir no crea otra

    (n,) = s.execute(_CORREOS, {"r": e.reporte_id}).all()
    esperado = ("PENDIENTE", None, ["a@x.test"]) if con_correos else ("FALLIDA", "SIN_DESTINATARIOS", [])
    assert (n.estado, n.codigo_error, n.destinatarios) == esperado
    assert n.cuenta_id == cuenta


def test_un_dia_sin_contenido_no_crea_notificacion(sesion_lucg: Session) -> None:
    cuenta = cuenta_de(sesion_lucg, (INICIO, None, True))

    e = emitir_dia(sesion_lucg, cuenta)

    assert e.con_contenido is False
    assert sesion_lucg.execute(_CORREOS, {"r": e.reporte_id}).all() == []
