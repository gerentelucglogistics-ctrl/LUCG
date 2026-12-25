"""Reconteo independiente del reporte diario (D-17 de 4.2, ADR-036 §7).

Cada historia se arma por la matriz, como en `test_calculo_diario.py`, y se compara envío por envío lo que
dice el reporte con lo que cuenta el SQL de `reconteo`. Además se afirma en qué totales cae cada envío, así
una coincidencia de dos listas vacías no pasa por buena.
"""

import ast
import inspect
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.reportes import reconteo
from app.modules.reportes.activacion import inicio_del_tramo
from app.modules.reportes.calculo_diario import CalculoDiario
from app.modules.reportes.contenido import (
    CodigoMovimiento,
    ContenidoDiario,
    FilaMovimiento,
    FilaPendiente,
)
from app.modules.reportes.reconteo import Diferencia, Situacion, Total, comparar, recontar
from tests.envios.conftest import (
    UBICACION,
    Actores,
    EventoSembrado,
    datos_envio,
    de_usuario,
    hoja_de,
    nuevo_evento,
    payload_rutas,
    sembrar_envio,
)
from tests.fabricas import crear_cuenta
from tests.reportes.conftest import DIA, contratos_en_tramos, registrar_en
from tests.reportes.test_calculo_diario import CIERRE, Envio, calcular, crear, hora, informar

T = TipoEvento
E = EstadoOperativo

RECIBIDOS, ENTREGADOS, CON_NOVEDAD, DEVUELTOS, PENDIENTES = (
    Total.RECIBIDOS,
    Total.ENTREGADOS,
    Total.CON_NOVEDAD,
    Total.DEVUELTOS,
    Total.PENDIENTES,
)

_DE_MOVIMIENTO = {
    CodigoMovimiento.RECIBIDO: RECIBIDOS,
    CodigoMovimiento.ENTREGADO: ENTREGADOS,
    CodigoMovimiento.NOVEDAD: CON_NOVEDAD,
    CodigoMovimiento.DEVUELTO: DEVUELTOS,
}


# --- ayudantes ----------------------------------------------------------------------------------------


def del_reporte(contenido: ContenidoDiario) -> dict[Total, set[uuid.UUID]]:
    salida: dict[Total, set[uuid.UUID]] = {t: set() for t in Total}
    for f in contenido.movimientos:
        if total := _DE_MOVIMIENTO.get(f.movimiento):
            salida[total].add(f.envio_id)
    salida[PENDIENTES] = {f.envio_id for f in contenido.pendientes}
    return salida


def contar(s: Session, cuenta: uuid.UUID, c: CalculoDiario, dias: int = 0) -> reconteo.Conteo:
    dia = DIA + timedelta(days=dias)
    inicio = inicio_del_tramo(s, cuenta, dia)
    assert inicio is not None
    return recontar(
        s,
        cuenta,
        inicio_tramo=inicio,
        cierre=CIERRE + timedelta(days=dias),
        datos_hasta=c.contenido.datos_hasta,
        dia=dia,
    )


def coincide(s: Session, cuenta: uuid.UUID, dias: int = 0) -> CalculoDiario:
    """Calcula el reporte y exige que el reconteo dé, total por total, los mismos envíos."""
    c = calcular(s, cuenta, dias)
    assert {t: set(ids) for t, ids in contar(s, cuenta, c, dias).items()} == del_reporte(c.contenido)
    return c


def totales_de(c: CalculoDiario, envio: Envio) -> set[Total]:
    return {t for t, ids in del_reporte(c.contenido).items() if envio.id in ids}


def crear_bultos(s: Session, actores: Actores, cuenta: uuid.UUID, n: int) -> tuple[Envio, list[uuid.UUID]]:
    guia = f"REF{uuid.uuid4().hex[:10].upper()}"
    r = registrar_en(
        s,
        de_usuario(actores, T.ENVIO_CREADO),
        hecho_en=hora(0, 7),
        registrado_en=hora(0, 7),
        envio_nuevo=datos_envio(cuenta, guia, bultos=[f"{guia}-{i}" for i in range(n)]),
    )
    bultos = [
        b
        for (b,) in s.execute(
            text("select id from app.bultos where envio_id = :e order by codigo"), {"e": r.envio_id}
        )
    ]
    return Envio(s, actores, r.envio_id, guia, {}), bultos


def en_bulto(envio: Envio, tipo: TipoEvento, cuando: datetime, bulto: uuid.UUID, **payload: object) -> None:
    hoja = hoja_de(envio.s, envio.actores["repartidor"])
    ev = de_usuario(
        envio.actores,
        tipo,
        envio_id=envio.id,
        bulto_id=bulto,
        payload=payload_rutas(tipo, hoja) | payload,
    )
    registrar_en(envio.s, ev, hecho_en=cuando, registrado_en=cuando)


def del_conector(envio: Envio, tipo: TipoEvento, cuando: datetime) -> None:
    ev = nuevo_evento(tipo, ActorTipo.CONECTOR, envio_id=envio.id, ubicacion_id=UBICACION)
    registrar_en(envio.s, ev, hecho_en=cuando, registrado_en=cuando)


def devolver(envio: Envio, cuando: datetime, recibo: datetime | None = None) -> None:
    envio.registrar(T.LOTE_DEVOLUCION, cuando)
    fecha = (recibo or cuando).date().isoformat()
    envio.registrar(T.DEVUELTO, cuando + timedelta(minutes=1), payload={"fecha_recibo": fecha})


def en_ruta(s: Session, actores: Actores, cuenta: uuid.UUID) -> Envio:
    return crear(s, actores, cuenta, hora(0, 7)).recibir(hora(0, 8)).a_ruta(hora(0, 9))


# --- las historias del reporte ------------------------------------------------------------------------

Historia = Callable[[Session, Actores, uuid.UUID], Envio]


def _entrega(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio = en_ruta(s, a, c)
    envio.intento(T.INTENTO_EXITOSO, hora(0, 11))
    return envio


def _parcial(tipo: TipoEvento) -> Historia:
    def historia(s: Session, a: Actores, c: uuid.UUID) -> Envio:
        envio, (uno, _) = crear_bultos(s, a, c, 2)
        envio.recibir(hora(0, 8)).a_ruta(hora(0, 9))
        en_bulto(envio, tipo, hora(0, 11), uno)
        return envio

    return historia


def _por_bultos(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio, (uno, dos) = crear_bultos(s, a, c, 2)
    envio.recibir(hora(0, 8)).a_ruta(hora(0, 9))
    en_bulto(envio, T.INTENTO_EXITOSO, hora(0, 11), uno)
    en_bulto(envio, T.INTENTO_EXITOSO, hora(0, 12), dos)
    return envio


def _mixta(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio, (uno, _) = crear_bultos(s, a, c, 2)
    envio.recibir(hora(0, 8)).a_ruta(hora(0, 9))
    en_bulto(envio, T.INTENTO_EXITOSO, hora(0, 11), uno)
    ev = de_usuario(a, T.RETORNO_BODEGA, envio_id=envio.id, ubicacion_id=UBICACION)
    registrar_en(s, ev, hecho_en=hora(0, 12), registrado_en=hora(0, 12))
    devolver(envio, hora(0, 13))
    return envio


def _entregado_y_siniestrado(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio, (uno, _) = crear_bultos(s, a, c, 2)
    envio.recibir(hora(0, 8)).a_ruta(hora(0, 9))
    en_bulto(envio, T.SINIESTRO, hora(0, 10, 30), uno, valor_cobrado="1000", soporte="SOP-1")
    # Sin `bulto_id`: solo lo admite el bulto que sigue en ruta.
    envio.intento(T.INTENTO_EXITOSO, hora(0, 11))
    return envio


def _propia_confirmada(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio = _entrega(s, a, c)
    del_conector(envio, T.IMILE_ENTREGA, hora(0, 18))
    return envio


def _conflicto_aplicado(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio = en_ruta(s, a, c)
    envio.intento(T.INTENTO_FALLIDO, hora(0, 11), causa="AUSENTE")
    payload = {"estado_destino": E.ENTREGADO.value, "motivo": "bandeja", "conflicto_id": str(uuid.uuid4())}
    envio.registrar(T.CORRECCION, hora(0, 13), payload=payload)
    return envio


def _entrega_corregida(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio = _entrega(s, a, c)
    envio.corregir(E.EN_RUTA, hora(0, 12))
    return envio


def _entrega_corregida_y_repetida(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio = _entrega(s, a, c)
    # La corrección devuelve también la custodia: si no, la app no deja entregar de nuevo.
    custodia = {"tipo": "REPARTIDOR", "id": str(a["repartidor"])}
    payload = {"estado_destino": E.EN_RUTA.value, "motivo": "prueba", "custodia": custodia}
    envio.registrar(T.CORRECCION, hora(0, 12), payload=payload)
    envio.intento(T.INTENTO_EXITOSO, hora(0, 13))
    return envio


def _recepcion_deshecha(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio = crear(s, a, c, hora(0, 7)).recibir(hora(0, 8))
    envio.corregir(E.GUIA_CREADA, hora(0, 9))
    return envio


def _recepcion_cerrada_y_deshecha(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio = crear(s, a, c, hora(0, 7)).recibir(hora(0, 8))
    envio.registrar(T.RECEPCION_CERRADA, hora(0, 8, 30))
    envio.corregir(E.GUIA_CREADA, hora(0, 9))
    return envio


def _danado(*correcciones: EstadoOperativo) -> Historia:
    """Recibido y marcado dañado en el mismo acto; después, una corrección por destino."""

    def historia(s: Session, a: Actores, c: uuid.UUID) -> Envio:
        envio = crear(s, a, c, hora(0, 7)).recibir(hora(0, 8))
        envio.registrar(T.DIFERENCIA_RECEPCION, hora(0, 8, 1), payload={"causa": "EMPAQUE_DANADO"})
        for i, destino in enumerate(correcciones):
            envio.corregir(destino, hora(0, 9 + i))
        return envio

    return historia


def _fallidos(*correccion: EstadoOperativo, veces: int = 1) -> Historia:
    def historia(s: Session, a: Actores, c: uuid.UUID) -> Envio:
        envio = en_ruta(s, a, c)
        for i in range(veces):
            envio.intento(T.INTENTO_FALLIDO, hora(0, 11 + i), causa="AUSENTE")
        for destino in correccion:
            envio.corregir(destino, hora(0, 15))
        return envio

    return historia


def _reprogramado_y_corregido(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio = _fallidos()(s, a, c)
    envio.intento(T.REPROGRAMADO, hora(0, 12), fecha_acordada=(DIA + timedelta(days=1)).isoformat())
    envio.corregir(E.CON_NOVEDAD, hora(0, 15))  # deshace la reprogramación, no la novedad
    return envio


def _devolucion(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio = crear(s, a, c, hora(0, 7)).recibir(hora(0, 8))
    devolver(envio, hora(0, 10))
    return envio


def _devolucion_deshecha(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio = _devolucion(s, a, c)
    envio.corregir(E.EN_DEVOLUCION, hora(0, 12))
    return envio


def _anulado(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    envio = crear(s, a, c, hora(0, 7))
    envio.registrar(T.ANULADO, hora(0, 8))
    return envio


def _llegada_tardia_corregida(s: Session, a: Actores, c: uuid.UUID) -> Envio:
    """La entrega de IMILE llega antes que la llegada; corregir la entrega no deshace la recepción."""
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    r = registrar_en(
        s,
        nuevo_evento(T.IMILE_ENTREGA, ActorTipo.CONECTOR),
        hecho_en=hora(0, 9),
        registrado_en=hora(0, 9),
        envio_nuevo=datos_envio(c, guia),
    )
    envio = Envio(s, a, r.envio_id, guia, {})
    del_conector(envio, T.IMILE_LLEGADA, hora(0, 10))
    envio.corregir(E.EN_RUTA, hora(0, 11))
    return envio


@pytest.mark.parametrize(
    ("historia", "totales"),
    [
        (_entrega, {RECIBIDOS, ENTREGADOS}),
        (_parcial(T.INTENTO_EXITOSO), {RECIBIDOS, PENDIENTES}),
        (_parcial(T.INTENTO_PARCIAL), {RECIBIDOS, PENDIENTES}),
        (_por_bultos, {RECIBIDOS, ENTREGADOS}),
        (_mixta, {RECIBIDOS, DEVUELTOS}),
        (_entregado_y_siniestrado, {RECIBIDOS}),
        (_propia_confirmada, {RECIBIDOS, ENTREGADOS}),
        (_conflicto_aplicado, {RECIBIDOS, CON_NOVEDAD, ENTREGADOS}),
        (_entrega_corregida, {RECIBIDOS, PENDIENTES}),
        (_entrega_corregida_y_repetida, {RECIBIDOS, ENTREGADOS}),
        (_recepcion_deshecha, {PENDIENTES}),
        (_recepcion_cerrada_y_deshecha, {PENDIENTES}),
        (_danado(), {RECIBIDOS, PENDIENTES}),
        (_danado(E.GUIA_CREADA), {PENDIENTES}),
        (_danado(E.RECIBIDO_BODEGA), {RECIBIDOS, PENDIENTES}),
        (_danado(E.RECIBIDO_BODEGA, E.GUIA_CREADA), {PENDIENTES}),
        (_fallidos(), {RECIBIDOS, CON_NOVEDAD, PENDIENTES}),
        (_fallidos(E.EN_RUTA), {RECIBIDOS, PENDIENTES}),
        (_fallidos(E.EN_RUTA, veces=2), {RECIBIDOS, PENDIENTES}),
        (_fallidos(E.CON_NOVEDAD), {RECIBIDOS, CON_NOVEDAD, PENDIENTES}),
        (_reprogramado_y_corregido, {RECIBIDOS, CON_NOVEDAD, PENDIENTES}),
        (_devolucion, {RECIBIDOS, DEVUELTOS}),
        (_devolucion_deshecha, {RECIBIDOS, PENDIENTES}),
        (_anulado, set()),
        (_llegada_tardia_corregida, {RECIBIDOS, PENDIENTES}),
    ],
    ids=[
        "entrega",
        "parcial",
        "intento_parcial",
        "por_bultos",
        "mixta",
        "entregado_y_siniestrado",
        "propia_confirmada",
        "conflicto_aplicado",
        "corregida",
        "corregida_y_repetida",
        "recepcion_deshecha",
        "recepcion_cerrada_y_deshecha",
        "danado",
        "danado_y_deshecho",
        "danado_sin_el_dano",
        "danado_sin_el_dano_y_deshecho",
        "novedad",
        "novedad_deshecha",
        "dos_novedades_deshechas",
        "correccion_que_no_mueve",
        "reprogramado_corregido",
        "devolucion",
        "devolucion_deshecha",
        "anulado",
        "llegada_tardia_corregida",
    ],
)
def test_mismos_envios_que_el_reporte(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    historia: Historia,
    totales: set[Total],
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = historia(s, actores, cuenta)

    c = coincide(s, cuenta)

    assert c.errores == ()
    assert totales_de(c, envio) == totales
    assert comparar(c.contenido, contar(s, cuenta, c)).estado == "COINCIDE"


# --- lo que no cuenta ---------------------------------------------------------------------------------


def test_registrado_despues_de_la_foto_no_cuenta(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    """Falla si se quita `hora_servidor <= datos_hasta`: la entrega es del día, pero llegó a las 10:00."""
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = en_ruta(s, actores, cuenta)
    envio.intento(T.INTENTO_EXITOSO, hora(1, 10), hecho=hora(0, 16))

    c = coincide(s, cuenta)

    assert totales_de(c, envio) == {RECIBIDOS, PENDIENTES}


def test_el_hecho_posterior_al_cierre_no_cuenta(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = en_ruta(s, actores, cuenta)
    envio.intento(T.INTENTO_EXITOSO, hora(1, 6))
    sin_eventos_al_cierre = crear(s, actores, cuenta, hora(1, 5))

    c = coincide(s, cuenta)

    assert totales_de(c, envio) == {RECIBIDOS, PENDIENTES}
    assert totales_de(c, sin_eventos_al_cierre) == set()


def test_lo_registrado_antes_del_tramo_no_es_nuevo(sesion_lucg: Session, actores: Actores) -> None:
    """Falla si se quita `hora_servidor >= inicio_tramo`: la recepción es anterior al encendido."""
    s = sesion_lucg
    cuenta = crear_cuenta(s, tipo="DIRECTO")
    contratos_en_tramos(
        s, cuenta, [(DIA.replace(year=2020), DIA - timedelta(days=1), False), (DIA, None, True)]
    )
    envio = crear(s, actores, cuenta, hora(-1, 8)).recibir(hora(-1, 9))

    c = coincide(s, cuenta)

    assert totales_de(c, envio) == {PENDIENTES}


def test_informado_por_otro_dia_no_cuenta_pero_sigue_pendiente(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))
    lunes = coincide(s, cuenta)
    informar(s, cuenta, lunes)

    # El mismo día, ya emitido, sigue contando lo suyo; el siguiente, no.
    assert contar(s, cuenta, lunes)[RECIBIDOS] == {envio.id}
    martes = coincide(s, cuenta, 1)
    assert totales_de(martes, envio) == {PENDIENTES}


def test_corregir_a_entregado_lo_ya_entregado_no_lo_cuenta_otra_vez(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = _entrega(s, actores, cuenta)
    informar(s, cuenta, coincide(s, cuenta))
    envio.corregir(E.ENTREGADO, hora(1, 10))

    martes = coincide(s, cuenta, 1)

    assert totales_de(martes, envio) == set()


def test_el_recibo_de_ayer_registrado_hoy_es_de_ayer(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))
    devolver(envio, hora(1, 6), recibo=hora(0))

    c = coincide(s, cuenta)

    assert totales_de(c, envio) == {RECIBIDOS, DEVUELTOS}


def test_un_conflicto_del_conector_no_cuenta(sesion_lucg: Session, actores: Actores) -> None:
    """El reingreso de IMILE sobre lo ya recibido queda en conflicto: no es otra recepción."""
    s = sesion_lucg
    cuenta = crear_cuenta(s, f"IMILE reconteo {uuid.uuid4().hex[:8]}")
    contratos_en_tramos(s, cuenta, [(DIA.replace(year=2020), None, True)])
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))
    informar(s, cuenta, coincide(s, cuenta))
    del_conector(envio, T.IMILE_LLEGADA, hora(1, 10))

    martes = coincide(s, cuenta, 1)

    assert totales_de(martes, envio) == {PENDIENTES}


# --- correcciones alrededor de la emisión (plan 06) ---------------------------------------------------


def test_correccion_con_hecho_posterior_al_cierre(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = _entrega(s, actores, cuenta)
    envio.corregir(E.EN_RUTA, hora(1, 6))

    c = coincide(s, cuenta)

    assert totales_de(c, envio) == {RECIBIDOS, ENTREGADOS}


def test_correccion_con_hecho_de_ayer_antes_de_emitir(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = _entrega(s, actores, cuenta)
    envio.corregir(E.EN_RUTA, hora(1, 6), hecho=hora(0, 18))

    c = coincide(s, cuenta)

    assert totales_de(c, envio) == {RECIBIDOS, PENDIENTES}


def test_correccion_registrada_despues_de_emitir_no_cambia_el_reconteo_de_ayer(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = _entrega(s, actores, cuenta)
    ayer = coincide(s, cuenta)
    informar(s, cuenta, ayer)
    envio.corregir(E.EN_RUTA, hora(1, 10), hecho=hora(0, 18))

    conteo = contar(s, cuenta, ayer)

    assert {t: set(ids) for t, ids in conteo.items()} == del_reporte(ayer.contenido)
    assert conteo[ENTREGADOS] == {envio.id}
    hoy = coincide(s, cuenta, 1)
    assert totales_de(hoy, envio) == {PENDIENTES}


def test_recepcion_con_dano_deshecha_despues_de_informar(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = _danado()(s, actores, cuenta)
    informar(s, cuenta, coincide(s, cuenta))
    envio.corregir(E.GUIA_CREADA, hora(1, 10))

    hoy = coincide(s, cuenta, 1)

    (fila,) = hoy.contenido.movimientos
    assert (fila.movimiento, fila.causa) == (CodigoMovimiento.CORRECCION, "Se corrigió: Recibido en bodega")
    assert totales_de(hoy, envio) == {PENDIENTES}
    assert comparar(hoy.contenido, contar(s, cuenta, hoy, 1)).estado == "COINCIDE"


# --- comparación y diferencias ------------------------------------------------------------------------


@dataclass
class Dia:
    """Un día con envíos en los cinco totales, su reporte y su reconteo."""

    contenido: ContenidoDiario
    conteo: reconteo.Conteo
    envios: dict[Total, Envio]


@pytest.fixture
def un_dia(sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID) -> Dia:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    entregado = _entrega(s, actores, cuenta)
    con_novedad = _fallidos()(s, actores, cuenta)
    devuelto = _devolucion(s, actores, cuenta)
    c = coincide(s, cuenta)
    envios = {
        RECIBIDOS: entregado,
        ENTREGADOS: entregado,
        CON_NOVEDAD: con_novedad,
        DEVUELTOS: devuelto,
        PENDIENTES: con_novedad,
    }
    return Dia(c.contenido, contar(s, cuenta, c), envios)


def _es_de(total: Total, envio_id: uuid.UUID, fila: FilaMovimiento | FilaPendiente) -> bool:
    if isinstance(fila, FilaPendiente):
        return total is PENDIENTES and fila.envio_id == envio_id
    return _DE_MOVIMIENTO.get(fila.movimiento) is total and fila.envio_id == envio_id


def quitar(c: ContenidoDiario, total: Total, envio_id: uuid.UUID) -> ContenidoDiario:
    return c.model_copy(
        update={
            "movimientos": [f for f in c.movimientos if not _es_de(total, envio_id, f)],
            "pendientes": [f for f in c.pendientes if not _es_de(total, envio_id, f)],
        }
    )


def agregar(c: ContenidoDiario, total: Total, envio_id: uuid.UUID, guia: str) -> ContenidoDiario:
    """Una fila de `total` que no salió de los eventos."""
    suyo = {"envio_id": envio_id, "guia_lucg": guia}
    if total is PENDIENTES:
        return c.model_copy(update={"pendientes": [*c.pendientes, c.pendientes[0].model_copy(update=suyo)]})
    codigo = next(m for m, t in _DE_MOVIMIENTO.items() if t is total)
    fila = c.movimientos[0].model_copy(update=suyo | {"movimiento": codigo})
    return c.model_copy(update={"movimientos": [*c.movimientos, fila]})


def test_conjuntos_iguales_coinciden(un_dia: Dia) -> None:
    resultado = comparar(un_dia.contenido, un_dia.conteo)

    assert (resultado.estado, resultado.diferencias) == ("COINCIDE", [])


@pytest.mark.parametrize("total", list(Total))
def test_un_envio_que_falta_en_el_reporte_se_detecta(un_dia: Dia, total: Total) -> None:
    envio = un_dia.envios[total]

    resultado = comparar(quitar(un_dia.contenido, total, envio.id), un_dia.conteo)

    assert resultado.estado == "CON_DIFERENCIAS"
    assert resultado.diferencias == [
        Diferencia(envio_id=envio.id, guia_lucg=envio.guia, total=total, situacion=Situacion.SOLO_RECONTEO)
    ]


@pytest.mark.parametrize("total", list(Total))
def test_un_envio_de_mas_en_el_reporte_se_detecta(un_dia: Dia, total: Total) -> None:
    otro = uuid.uuid4()

    resultado = comparar(agregar(un_dia.contenido, total, otro, "LUCG-AJENA"), un_dia.conteo)

    assert resultado.estado == "CON_DIFERENCIAS"
    assert resultado.diferencias == [
        Diferencia(envio_id=otro, guia_lucg="LUCG-AJENA", total=total, situacion=Situacion.SOLO_REPORTE)
    ]


def test_la_misma_cifra_con_otro_envio_son_dos_diferencias(un_dia: Dia) -> None:
    envio, otro = un_dia.envios[ENTREGADOS], uuid.uuid4()
    alterado = agregar(quitar(un_dia.contenido, ENTREGADOS, envio.id), ENTREGADOS, otro, "LUCG-AJENA")
    assert len(del_reporte(alterado)[ENTREGADOS]) == len(un_dia.conteo[ENTREGADOS])

    diferencias = comparar(alterado, un_dia.conteo).diferencias

    assert {(d.envio_id, d.total, d.situacion) for d in diferencias} == {
        (envio.id, ENTREGADOS, Situacion.SOLO_RECONTEO),
        (otro, ENTREGADOS, Situacion.SOLO_REPORTE),
    }


def test_las_cifras_no_se_comparan(un_dia: Dia) -> None:
    totales = un_dia.contenido.totales.model_copy(update={"entregados": 99})

    resultado = comparar(un_dia.contenido.model_copy(update={"totales": totales}), un_dia.conteo)

    assert resultado.estado == "COINCIDE"


def test_las_diferencias_van_ordenadas_con_guia_y_sin_datos_personales(un_dia: Dia) -> None:
    vacio = un_dia.contenido.model_copy(update={"movimientos": [], "pendientes": []})

    diferencias = comparar(vacio, un_dia.conteo).diferencias

    orden = [(d.guia_lucg, list(Total).index(d.total)) for d in diferencias if d.total]
    assert orden == sorted(orden) and len(orden) == sum(len(ids) for ids in un_dia.conteo.values())
    assert {d.guia_lucg for d in diferencias} == {e.guia for e in un_dia.envios.values()}
    assert set(diferencias[0].model_dump()) == {"envio_id", "guia_lucg", "total", "situacion"}


def test_un_envio_no_derivable_es_una_sola_diferencia(
    sesion_lucg: Session, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    # `sembrar_envio` registra el ENVIO_CREADO como CONECTOR: la matriz no lo admite.
    llegada = [EventoSembrado(T.RECEPCION_ESCANEO, hora(0, 9))]
    roto = sembrar_envio(s, cuenta, llegada, estado=E.RECIBIDO_BODEGA)
    c = calcular(s, cuenta)
    conteo = contar(s, cuenta, c)
    assert roto in conteo[RECIBIDOS] and roto in conteo[PENDIENTES]

    resultado = comparar(c.contenido, conteo)

    (diferencia,) = resultado.diferencias
    assert resultado.estado == "CON_DIFERENCIAS"
    assert (diferencia.envio_id, diferencia.total, diferencia.situacion) == (
        roto,
        None,
        Situacion.NO_DERIVABLE,
    )
    assert diferencia.guia_lucg == c.contenido.no_derivables[0].guia_lucg


# --- aislamiento e independencia ----------------------------------------------------------------------


def test_cada_cuenta_cuenta_solo_lo_suyo(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    ajena = crear_cuenta(s, tipo="DIRECTO")
    contratos_en_tramos(s, ajena, [(DIA.replace(year=2020), None, True)])
    propio = _entrega(s, actores, cuenta)
    de_otra = _entrega(s, actores, ajena)

    for cuenta_id, envio, fuera in ((cuenta, propio, de_otra), (ajena, de_otra, propio)):
        c = coincide(s, cuenta_id)
        contados = set().union(*contar(s, cuenta_id, c).values())
        assert envio.id in contados and fuera.id not in contados


#: La vía del reporte: el reconteo no la importa (D-17).
_PROHIBIDOS = frozenset({"derivacion", "pasos", "seguimiento", "movimientos", "calculo_diario"})
_PROYECCION = re.compile(r"\bestado(_operativo)?\b", re.IGNORECASE)


def _importados(fuente: str) -> set[str]:
    """Cada tramo de cada módulo y nombre importado, en cualquier nivel del archivo."""
    partes: set[str] = set()
    for nodo in ast.walk(ast.parse(fuente)):
        if isinstance(nodo, ast.Import | ast.ImportFrom):
            modulo = [nodo.module or ""] if isinstance(nodo, ast.ImportFrom) else []
            for nombre in [*modulo, *(a.name for a in nodo.names)]:
                partes.update(nombre.split("."))
    return partes


def _cadenas(fuente: str) -> list[str]:
    """Las cadenas del código (también los trozos de f-string), sin los docstrings."""
    arbol = ast.parse(fuente)
    docstrings = {
        id(n.value) for n in ast.walk(arbol) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
    }
    return [
        n.value
        for n in ast.walk(arbol)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
    ]


def _faltas(fuente: str) -> set[str]:
    faltas = _importados(fuente) & _PROHIBIDOS
    return faltas | {m.group() for c in _cadenas(fuente) for m in _PROYECCION.finditer(c)}


def test_el_reconteo_no_usa_la_via_del_reporte() -> None:
    assert _faltas(inspect.getsource(reconteo)) == set()


@pytest.mark.parametrize(
    "fuente",
    [
        "from app.modules.envios.derivacion import aplicar_envio",
        "from app.modules.envios import pasos",
        "import app.modules.envios.seguimiento as s",
        "from .movimientos import movimientos_nuevos",
        "def f():\n    from app.modules.reportes import calculo_diario",
        'X = text("select estado_operativo from app.envios")',
        'X = f"select b.estado from app.bultos b {1}"',
    ],
)
def test_la_guardiana_ve_cada_forma_prohibida(fuente: str) -> None:
    assert _faltas(fuente)


def test_la_guardiana_no_ve_lo_permitido() -> None:
    fuente = '"""El estado sale de los eventos."""\nX = "payload ->> \'estado_destino\'"'
    assert _faltas(fuente) == set()
