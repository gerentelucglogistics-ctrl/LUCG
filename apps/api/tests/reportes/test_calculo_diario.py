"""Contenido del reporte diario calculado desde la base (R52, R54; D-01..D-04, D-08, D-09 de 4.2, ADR-036).

Todo corre en la transacción de `sesion_lucg` y se revierte. Los envíos se arman por la matriz con
`registrar_en`, con días de 2040; el reporte de `DIA` se calcula con el reloj de las 07:00 del día siguiente.
"""

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.reportes import calculo_diario
from app.modules.reportes.calculo_diario import CalculoDiario, calcular_diario
from app.modules.reportes.contenido import CodigoMovimiento, FilaPendiente
from tests.envios.conftest import (
    UBICACION,
    Actores,
    datos_envio,
    de_usuario,
    hoja_de,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    registrar_salida_prueba,
    sembrar_envio,
    zona_de_catalogo,
)
from tests.fabricas import crear_cuenta
from tests.reportes.conftest import DIA, ahora_de, contratos_en_tramos, registrar_en

T = TipoEvento
E = EstadoOperativo
M = CodigoMovimiento

TELEFONO = "3000000000"


def hora(dias: int, h: int = 12, minuto: int = 0) -> datetime:
    """Hora de Bogotá del día `DIA + dias`."""
    return datetime.combine(DIA + timedelta(days=dias), time(h, minuto), BOGOTA)


CIERRE = hora(1, 0) - timedelta(microseconds=1)


@dataclass
class Envio:
    """Un envío armado por la matriz: cada evento con su hora de registro y, si difiere, la del hecho."""

    s: Session
    actores: Actores
    id: uuid.UUID
    guia: str
    eventos: dict[TipoEvento, uuid.UUID]

    def registrar(
        self,
        tipo: TipoEvento,
        registrado: datetime,
        hecho: datetime | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> uuid.UUID:
        extra: dict[str, Any] = {"ubicacion_id": UBICACION} if tipo is T.RECEPCION_ESCANEO else {}
        ev = de_usuario(self.actores, tipo, envio_id=self.id, payload=dict(payload or {}), **extra)
        r = registrar_en(self.s, ev, hecho_en=hecho or registrado, registrado_en=registrado)
        self.eventos[tipo] = r.evento_id
        return r.evento_id

    def recibir(self, cuando: datetime) -> "Envio":
        self.registrar(T.RECEPCION_ESCANEO, cuando)
        return self

    def a_ruta(self, cuando: datetime) -> "Envio":
        hoja = hoja_de(self.s, self.actores["repartidor"])
        zona = zona_de_catalogo(self.s)
        tipos = (T.CLASIFICADO, T.ASIGNADO, T.CUSTODIA_REPARTIDOR, T.RUTA_INICIADA)
        for minutos, tipo in enumerate(tipos):
            if tipo is T.RUTA_INICIADA:
                registrar_salida_prueba(self.s, hoja)
            payload = payload_bodega(tipo, zona) | payload_rutas(tipo, hoja)
            self.registrar(tipo, cuando + timedelta(minutes=minutos), payload=payload)
        return self

    def intento(
        self,
        tipo: TipoEvento,
        registrado: datetime,
        hecho: datetime | None = None,
        **payload: Any,
    ) -> uuid.UUID:
        hoja = hoja_de(self.s, self.actores["repartidor"])
        return self.registrar(tipo, registrado, hecho, payload_rutas(tipo, hoja) | payload)

    def corregir(
        self, destino: EstadoOperativo, registrado: datetime, motivo: str = "prueba", **kw: Any
    ) -> uuid.UUID:
        payload = {"estado_destino": destino.value, "motivo": motivo}
        return self.registrar(T.CORRECCION, registrado, payload=payload, **kw)


def crear(
    s: Session,
    actores: Actores,
    cuenta: uuid.UUID,
    creado: datetime,
    destinatario: Mapping[str, Any] | None = None,
) -> Envio:
    guia = f"REF{uuid.uuid4().hex[:10].upper()}"
    r = registrar_en(
        s,
        de_usuario(actores, T.ENVIO_CREADO),
        hecho_en=creado,
        registrado_en=creado,
        envio_nuevo=datos_envio(cuenta, guia, destinatario=dict(destinatario or {})),
    )
    guia_lucg = s.execute(
        text("select guia_lucg from app.envios where id = :e"), {"e": r.envio_id}
    ).scalar_one()
    return Envio(s, actores, r.envio_id, guia_lucg, {T.ENVIO_CREADO: r.evento_id})


def calcular(s: Session, cuenta: uuid.UUID, dias: int = 0) -> CalculoDiario:
    dia = DIA + timedelta(days=dias)
    return calcular_diario(s, cuenta, dia, ahora=ahora_de(dia), telefono=TELEFONO)


def informar(s: Session, cuenta: uuid.UUID, calculo: CalculoDiario) -> None:
    """Lo que hará la emisión: el reporte y sus eventos informados."""
    reporte = s.execute(
        text(
            "insert into app.reportes_diarios (cuenta_id, dia, contenido, huella, totales, con_contenido,"
            " datos_hasta, datos_incompletos) values (:c, :d, cast('{}' as jsonb), repeat('a', 64),"
            " cast('{}' as jsonb), true, :h, false) returning id"
        ),
        {"c": cuenta, "d": calculo.contenido.dia, "h": calculo.contenido.datos_hasta},
    ).scalar_one()
    for evento in calculo.eventos_informados:
        s.execute(
            text(
                "insert into app.reporte_diario_eventos (evento_id, reporte_id, cuenta_id)"
                " values (:e, :r, :c)"
            ),
            {"e": evento, "r": reporte, "c": cuenta},
        )


def movimientos(c: CalculoDiario) -> list[tuple[str, CodigoMovimiento]]:
    return [(f.guia_lucg, f.movimiento) for f in c.contenido.movimientos]


def pendiente(c: CalculoDiario, envio: Envio) -> FilaPendiente:
    (fila,) = [f for f in c.contenido.pendientes if f.envio_id == envio.id]
    return fila


# --- pendientes --------------------------------------------------------------------------------------


def test_cuenta_directo_lista_todo_lo_sin_terminar(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    anunciado = crear(s, actores, cuenta, hora(0, 8))
    recibido = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))

    c = calcular(s, cuenta)

    assert pendiente(c, anunciado).estado is E.GUIA_CREADA
    assert pendiente(c, anunciado).recibido_en is None
    fila = pendiente(c, recibido)
    assert (fila.estado, fila.recibido_en, fila.bultos) == (E.RECIBIDO_BODEGA, hora(0, 9), 1)
    assert fila.referencia is not None and fila.referencia.startswith("REF")
    assert movimientos(c) == [(recibido.guia, M.RECIBIDO)]
    assert c.eventos_informados == (recibido.eventos[T.RECEPCION_ESCANEO],)
    t = c.contenido.totales
    assert (t.recibidos, t.entregados, t.pendientes, t.vencidos) == (1, 0, 2, 0)
    assert c.contenido.aviso_datos is None  # cuenta sin conector
    assert (c.contenido.emitido_en, c.contenido.datos_hasta) == (ahora_de(DIA), ahora_de(DIA))
    assert c.contenido.telefono == TELEFONO and c.errores == ()


def test_entrega_de_las_6_30_de_hoy_sigue_pendiente_ayer(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))
    entrega = envio.intento(T.INTENTO_EXITOSO, hora(1, 6, 30))

    c = calcular(s, cuenta)

    assert pendiente(c, envio).estado is E.EN_RUTA
    assert c.contenido.totales.entregados == 0 and entrega not in c.eventos_informados
    informar(s, cuenta, c)
    siguiente = calcular(s, cuenta, 1)
    assert movimientos(siguiente) == [(envio.guia, M.ENTREGADO)]
    assert siguiente.contenido.pendientes == []


def test_lo_registrado_despues_de_la_foto_no_cuenta(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))
    envio.intento(T.INTENTO_EXITOSO, hora(1, 10), hecho=hora(0, 16))

    lunes = calcular(s, cuenta)
    assert lunes.contenido.totales.entregados == 0
    informar(s, cuenta, lunes)

    (fila,) = calcular(s, cuenta, 1).contenido.movimientos
    assert (fila.movimiento, fila.hecho_en, fila.registrada_despues) == (M.ENTREGADO, hora(0, 16), True)


def test_hecho_al_cierre_cuenta_y_no_queda_pendiente(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))
    envio.intento(T.INTENTO_EXITOSO, hora(1, 6), hecho=CIERRE)

    c = calcular(s, cuenta)

    assert (c.contenido.totales.entregados, c.contenido.totales.pendientes) == (1, 0)


def test_vencido_se_mide_al_cierre_y_orden_de_pendientes(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s, tipo="DIRECTO")
    reglas = {"plazo_dias": 1, "plazo_corte": "horas"}
    contratos_en_tramos(s, cuenta, [(DIA.replace(year=2020), None, True)], reglas=[reglas])
    sin_plazo = crear(s, actores, cuenta, hora(-3, 8))
    a_tiempo = crear(s, actores, cuenta, hora(0, 2)).recibir(hora(0, 3))  # límite: DIA+1 a las 03:00
    vencido = crear(s, actores, cuenta, hora(-3, 2)).recibir(hora(-3, 3))  # límite: DIA-2 a las 03:00

    c = calcular(s, cuenta)

    assert [f.envio_id for f in c.contenido.pendientes] == [vencido.id, a_tiempo.id, sin_plazo.id]
    fila = pendiente(c, a_tiempo)
    assert fila.fecha_limite == hora(1, 3) and CIERRE < fila.fecha_limite < ahora_de(DIA)
    assert (fila.vencido, fila.dias_retraso) == (False, None)
    fila = pendiente(c, vencido)
    assert (fila.vencido, fila.dias_retraso) == (True, 3)
    fila = pendiente(c, sin_plazo)
    assert (fila.fecha_limite, fila.vencido, fila.dias_retraso) == (None, False, None)
    assert c.contenido.totales.vencidos == 1


def test_causa_intentos_y_fecha_acordada_ignoran_lo_posterior_al_cierre(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))
    envio.intento(T.INTENTO_FALLIDO, hora(0, 11), causa="AUSENTE")
    acordada = DIA + timedelta(days=1)
    envio.intento(T.REPROGRAMADO, hora(0, 12), fecha_acordada=acordada.isoformat())
    envio.intento(T.RUTA_INICIADA, hora(1, 5))
    envio.intento(T.INTENTO_FALLIDO, hora(1, 6), causa="RECHAZADO")

    c = calcular(s, cuenta)

    fila = pendiente(c, envio)
    assert (fila.ultima_causa, fila.intentos, fila.fecha_acordada, fila.con_novedad) == (
        "Destinatario ausente",
        1,
        acordada,
        True,
    )
    novedad, reprogramado = [f for f in c.contenido.movimientos if f.movimiento is not M.RECIBIDO]
    assert (novedad.movimiento, novedad.causa, novedad.intento, novedad.fecha_acordada) == (
        M.NOVEDAD,
        "Destinatario ausente",
        1,
        acordada,
    )
    assert (reprogramado.movimiento, reprogramado.causa, reprogramado.fecha_acordada) == (
        M.REPROGRAMADO,
        None,
        acordada,
    )
    assert c.contenido.totales.con_novedad == 1


# --- informados y correcciones ------------------------------------------------------------------------


def test_evento_ya_informado_no_se_repite(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))
    primero = calcular(s, cuenta)
    assert primero.contenido.totales.recibidos == 1
    informar(s, cuenta, primero)

    segundo = calcular(s, cuenta, 1)

    assert segundo.contenido.movimientos == [] and segundo.eventos_informados == ()
    assert segundo.contenido.totales.pendientes == 1


def test_correccion_despues_de_emitir_sale_como_correccion(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))
    envio.intento(T.INTENTO_EXITOSO, hora(0, 15))
    ayer = calcular(s, cuenta)
    informar(s, cuenta, ayer)
    envio.corregir(E.EN_RUTA, hora(1, 10), hecho=hora(0, 18))

    hoy = calcular(s, cuenta, 1)

    (fila,) = hoy.contenido.movimientos
    assert (fila.movimiento, fila.causa) == (M.CORRECCION, "Se corrigió: Entregado")
    assert fila.registrada_despues
    assert (hoy.contenido.correcciones, hoy.contenido.registrados_despues) == (1, 0)
    assert hoy.contenido.totales.entregados == 0 and hoy.contenido.totales.pendientes == 1


def _confirmar_imile(envio: Envio, cuando: datetime) -> uuid.UUID:
    """El archivo de IMILE confirma la entrega hecha en la app (ADR-032)."""
    ev = nuevo_evento(T.IMILE_ENTREGA, ActorTipo.CONECTOR, envio_id=envio.id)
    return registrar_en(envio.s, ev, hecho_en=cuando, registrado_en=cuando).evento_id


def _leidos(monkeypatch: pytest.MonkeyPatch) -> list[list[uuid.UUID]]:
    """Los envíos cuya historia pide `calcular_diario`, un elemento por lote."""
    lotes: list[list[uuid.UUID]] = []
    real = calculo_diario.leer_historias

    def _leer(s: Session, ids: Any) -> Any:
        lotes.append(list(ids))
        return real(s, ids)

    monkeypatch.setattr(calculo_diario, "leer_historias", _leer)
    return lotes


def test_la_entrega_que_imile_confirma_no_se_vuelve_a_leer(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))
    entrega = envio.intento(T.INTENTO_EXITOSO, hora(0, 15))
    informar(s, cuenta, calcular(s, cuenta))
    confirmacion = _confirmar_imile(envio, hora(1, 10))
    lotes = _leidos(monkeypatch)

    dia_1 = calcular(s, cuenta, 1)
    assert lotes == [[envio.id]]
    assert dia_1.contenido.movimientos == [] and dia_1.contenido.pendientes == []
    assert dia_1.contenido.totales.entregados == 0
    assert dia_1.eventos_informados == (confirmacion,)
    informar(s, cuenta, dia_1)

    lotes.clear()
    calcular(s, cuenta, 2)
    assert lotes == []

    # Una corrección posterior deshace la entrega propia, no la confirmación.
    correccion = envio.corregir(E.EN_RUTA, hora(3, 10))
    dia_3 = calcular(s, cuenta, 3)
    (fila,) = dia_3.contenido.movimientos
    assert (fila.movimiento, fila.causa) == (M.CORRECCION, "Se corrigió: Entregado")
    assert dia_3.eventos_informados == (correccion,) and entrega not in dia_3.eventos_informados


def test_lo_deshecho_antes_de_informarse_no_se_anota(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    """Anotarlo sin su corrección daría una «Corrección» falsa al día siguiente (ADR-036 §3)."""
    s, cuenta = sesion_lucg, cuenta_con_reporte
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))
    entrega = envio.intento(T.INTENTO_EXITOSO, hora(0, 15))
    confirmacion = _confirmar_imile(envio, hora(0, 16))
    correccion = envio.corregir(E.EN_RUTA, hora(0, 17))

    c = calcular(s, cuenta)
    assert movimientos(c) == [(envio.guia, M.RECIBIDO)]
    assert confirmacion in c.eventos_informados
    assert not {entrega, correccion} & set(c.eventos_informados)
    informar(s, cuenta, c)

    assert calcular(s, cuenta, 1).contenido.movimientos == []


# --- aviso de datos -----------------------------------------------------------------------------------


def _importacion(s: Session, cuenta: uuid.UUID, estado: str, terminado: datetime | None) -> None:
    s.execute(
        text(
            "insert into app.importaciones (cuenta_id, tipo, sha256, ruta_storage, origen, estado,"
            " terminado_en) values (:c, 'ENTREGAS', repeat('a', 64), 'prueba', 'CLI', :e, :t)"
        ),
        {"c": cuenta, "e": estado, "t": terminado},
    )


def _cuenta_imile(s: Session) -> uuid.UUID:
    cuenta = crear_cuenta(s, f"IMILE reporte {uuid.uuid4().hex[:8]}")
    contratos_en_tramos(s, cuenta, [(DIA.replace(year=2020), None, True)])
    return cuenta


@pytest.mark.parametrize(
    ("archivos", "hay_aviso", "ultimo"),
    [
        ([], True, None),
        ([("COMPLETADA", hora(0, 18))], True, hora(0, 18)),
        ([("COMPLETADA", CIERRE)], True, CIERRE),
        ([("COMPLETADA", hora(1, 6)), ("PROCESANDO", None)], True, hora(1, 6)),
        ([("COMPLETADA", hora(1, 6)), ("PENDIENTE", None)], True, hora(1, 6)),
        ([("COMPLETADA_CON_ERRORES", hora(1, 6))], False, None),
    ],
    ids=["sin_archivo", "antes_del_cierre", "al_cierre", "procesando", "pendiente", "posterior"],
)
def test_aviso_de_datos_de_imile(
    sesion_lucg: Session,
    archivos: list[tuple[str, datetime | None]],
    hay_aviso: bool,
    ultimo: datetime | None,
) -> None:
    cuenta = _cuenta_imile(sesion_lucg)
    for estado, terminado in archivos:
        _importacion(sesion_lucg, cuenta, estado, terminado)

    aviso = calcular(sesion_lucg, cuenta).contenido.aviso_datos

    assert (aviso is not None) is hay_aviso
    if aviso is not None:
        assert aviso.ultimo_archivo_en == ultimo


# --- historias que no derivan, datos personales y aislamiento -----------------------------------------


def test_historia_que_no_deriva_no_detiene_el_reporte(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    sano = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))
    # `sembrar_envio` registra el ENVIO_CREADO como CONECTOR: la matriz no lo admite.
    roto = sembrar_envio(s, cuenta, [], estado=E.RECIBIDO_BODEGA)

    c = calcular(s, cuenta)

    assert [f.envio_id for f in c.contenido.no_derivables] == [roto]
    assert c.errores == ("TransicionInvalida",)
    assert [f.envio_id for f in c.contenido.pendientes] == [sano.id]
    assert c.eventos_informados == (sano.eventos[T.RECEPCION_ESCANEO],)


def test_ningun_dato_personal_ni_texto_libre(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    s.execute(
        text("update app.repartidores set nombre = 'CENTINELA repartidor' where usuario_id = :u"),
        {"u": actores["repartidor"]},
    )
    destinatario = {"nombre": "CENTINELA destinatario", "telefono": "CENTINELA tel"}
    envio = crear(s, actores, cuenta, hora(0, 8), destinatario).recibir(hora(0, 9)).a_ruta(hora(0, 10))
    envio.intento(T.INTENTO_FALLIDO, hora(0, 11), causa="CENTINELA causa", observacion="CENTINELA obs")
    envio.intento(T.INTENTO_EXITOSO, hora(0, 13), receptor={"nombre": "CENTINELA receptor"})
    primero = calcular(s, cuenta)
    informar(s, cuenta, primero)
    envio.corregir(E.EN_RUTA, hora(1, 10), motivo="CENTINELA motivo")
    otro = crear(s, actores, cuenta, hora(1, 11))

    for c in (primero, calcular(s, cuenta, 1)):
        volcado = json.dumps(c.contenido.model_dump(mode="json"), ensure_ascii=False)
        assert c.contenido.movimientos
        for prohibido in ("CENTINELA", "multa", "monto"):
            assert prohibido not in volcado
    assert otro.guia in volcado


def test_cada_cuenta_solo_ve_sus_envios(
    sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    ajena = crear_cuenta(s, tipo="DIRECTO")
    contratos_en_tramos(s, ajena, [(DIA.replace(year=2020), None, True)])
    propio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))
    de_otra = crear(s, actores, ajena, hora(0, 8)).recibir(hora(0, 9))

    for cuenta_id, envio, fuera in ((cuenta, propio, de_otra), (ajena, de_otra, propio)):
        c = calcular(s, cuenta_id)
        assert c.contenido.cuenta.id == cuenta_id
        volcado = json.dumps(c.contenido.model_dump(mode="json"))
        assert str(envio.id) in volcado and str(fuera.id) not in volcado


def test_las_sentencias_solo_crecen_por_lote(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte

    def sentencias() -> int:
        vistas: list[str] = []

        def contar(*args: Any) -> None:
            vistas.append(args[2])

        conexion = s.connection()
        event.listen(conexion, "before_cursor_execute", contar)
        try:
            calcular(s, cuenta)
        finally:
            event.remove(conexion, "before_cursor_execute", contar)
        return len(vistas)

    crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))
    con_uno = sentencias()
    for _ in range(5):
        crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))

    assert sentencias() == con_uno
    monkeypatch.setattr(calculo_diario, "LOTE_HISTORIAS", 2)
    # Seis envíos en tres lotes: dos sentencias por lote, historias e informados.
    assert sentencias() == con_uno + 2 * 2


def test_por_lotes_da_lo_mismo(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s, cuenta = sesion_lucg, cuenta_con_reporte
    for n in range(5):
        envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9)).a_ruta(hora(0, 10))
        if n % 2:
            envio.intento(T.INTENTO_EXITOSO, hora(0, 15))
            _confirmar_imile(envio, hora(0, 16))
    sembrar_envio(s, cuenta, [], estado=E.RECIBIDO_BODEGA)  # no deriva
    entero = calcular(s, cuenta)
    lotes = _leidos(monkeypatch)
    monkeypatch.setattr(calculo_diario, "LOTE_HISTORIAS", 2)

    por_lotes = calcular(s, cuenta)

    assert [len(lote) for lote in lotes] == [2, 2, 2]
    assert por_lotes.contenido == entero.contenido and por_lotes.errores == entero.errores
    assert set(por_lotes.eventos_informados) == set(entero.eventos_informados)
    assert len(por_lotes.contenido.pendientes) == 3 and len(por_lotes.contenido.no_derivables) == 1


def test_sin_tramo_activo_no_se_calcula(sesion_lucg: Session) -> None:
    with pytest.raises(ValueError, match="tramo"):
        calcular(sesion_lucg, crear_cuenta(sesion_lucg, tipo="DIRECTO"))


def test_la_llegada_de_imile_es_la_recepcion(sesion_lucg: Session) -> None:
    """Cuenta IMILE: la llegada del conector es el «Recibido en bodega»."""
    s = sesion_lucg
    cuenta = _cuenta_imile(s)
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    r = registrar_en(
        s,
        nuevo_evento(T.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
        hecho_en=hora(0, 8),
        registrado_en=hora(0, 8),
        envio_nuevo=datos_envio(cuenta, guia),
    )

    c = calcular(s, cuenta)

    assert [(f.envio_id, f.movimiento) for f in c.contenido.movimientos] == [(r.envio_id, M.RECIBIDO)]
    assert c.contenido.movimientos[0].referencia == guia
