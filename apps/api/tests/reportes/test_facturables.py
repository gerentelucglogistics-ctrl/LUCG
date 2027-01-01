"""Borrador de la lista de facturables de una cuenta y un mes (D-10..D-13, D-15 de 4.2, ADR-036; D-13, D-15 y
D-20 de 5.1, ADR-040 §11).

Los hechos se registran con `registrar_en` en 2040; la preparación (llegada, ruta, lote) va con la hora real,
que es anterior.
"""

import json
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.recepcion.contenido import huella
from app.modules.reportes.contenido_facturables import CodigoRevision, ContenidoConValores, texto_kilos
from app.modules.reportes.facturables import calcular_lista, meses, panorama
from app.modules.reportes.meses import MES_VALIDO
from tests.envios.conftest import (
    PAYLOAD_SINIESTRO,
    UBICACION,
    Actores,
    bultos_detalle,
    datos_envio,
    de_usuario,
    hoja_de,
    llevar_a_ruta,
    nuevo_evento,
    payload_rutas,
)
from tests.fabricas import crear_cuenta
from tests.fabricas_devoluciones import sembrar_lote
from tests.recepcion.conftest import REGLAS_RELACION
from tests.reportes.conftest import contratos_en_tramos, registrar_en, tarifa_hoy

T = TipoEvento
E = EstadoOperativo
NOV, DIC, ENE = "2040-11", "2040-12", "2041-01"
#: Datos personales y texto libre que no pueden salir en la lista (ADR-024).
CENTINELAS = ("Zoraida Quintanamarca", "3009998877", "Calle Centinela 123", "Motivo centinela de Zoraida")


def _en(mes: int, dia: int, hora: int = 10, minuto: int = 0, anio: int = 2040) -> datetime:
    return datetime(anio, mes, dia, hora, minuto, tzinfo=BOGOTA)


def _llegada(
    s: Session, cuenta: uuid.UUID, bultos: int = 1, **datos: Any
) -> tuple[uuid.UUID, list[uuid.UUID]]:
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    r = registrar_evento(
        s,
        nuevo_evento(T.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(
            cuenta,
            guia,
            bultos=[f"{guia}-{i}" for i in range(bultos)],
            **{
                "municipio_codigo": "05045",
                "direccion": CENTINELAS[2],
                "destinatario": {"nombre": CENTINELAS[0], "telefono": CENTINELAS[1]},
                **datos,
            },
        ),
    )
    return r.envio_id, [b["id"] for b in bultos_detalle(s, r.envio_id)]


def _entrega_imile(s: Session, envio: uuid.UUID, hecho: datetime, registrado: datetime | None = None) -> None:
    ev = nuevo_evento(T.IMILE_ENTREGA, ActorTipo.CONECTOR, envio_id=envio)
    registrar_en(s, ev, hecho_en=hecho, registrado_en=registrado or hecho)


def _entregado(
    s: Session, cuenta: uuid.UUID, hecho: datetime, registrado: datetime | None = None, **datos: Any
) -> uuid.UUID:
    envio, _ = _llegada(s, cuenta, **datos)
    _entrega_imile(s, envio, hecho, registrado)
    return envio


def _corregir(
    s: Session,
    actores: Actores,
    envio: uuid.UUID,
    destino: E,
    cuando: datetime,
    bulto: uuid.UUID | None = None,
) -> None:
    ev = de_usuario(
        actores,
        T.CORRECCION,
        envio_id=envio,
        bulto_id=bulto,
        payload={"estado_destino": destino.value, "motivo": CENTINELAS[3]},
    )
    registrar_en(s, ev, hecho_en=cuando, registrado_en=cuando)


def _entrega_propia(
    s: Session,
    actores: Actores,
    envio: uuid.UUID,
    hecho: datetime,
    registrado: datetime,
    bulto: uuid.UUID | None = None,
) -> None:
    llevar_a_ruta(s, actores, envio, bulto)
    payload = payload_rutas(T.INTENTO_EXITOSO, hoja_de(s, actores["repartidor"]))
    ev = nuevo_evento(
        T.INTENTO_EXITOSO,
        ActorTipo.USUARIO,
        actor_id=actores["repartidor"],
        envio_id=envio,
        bulto_id=bulto,
        payload=payload,
    )
    registrar_en(s, ev, hecho_en=hecho, registrado_en=registrado)


def _recibir_devolucion(
    s: Session, actores: Actores, envio: uuid.UUID, bulto: uuid.UUID, recibo: datetime, registrado: datetime
) -> None:
    ev = de_usuario(
        actores,
        T.DEVUELTO,
        envio_id=envio,
        bulto_id=bulto,
        payload={"fecha_recibo": recibo.date().isoformat()},
    )
    registrar_en(s, ev, hecho_en=recibo, registrado_en=registrado)


def _devuelto(s: Session, actores: Actores, cuenta: uuid.UUID, recibo: datetime) -> uuid.UUID:
    envio, bultos = _llegada(s, cuenta)
    sembrar_lote(s, cuenta, bultos, "CON_SALIDA", actor=actores["coordinador"])
    _recibir_devolucion(s, actores, envio, bultos[0], recibo, recibo)
    return envio


def _evento_crudo(s: Session, envio: uuid.UUID, cuando: datetime, hecho: datetime | None = None) -> uuid.UUID:
    """Una CORRECCION del conector, sin pasar por el servicio: la historia deja de derivar."""
    evento = uuid.uuid4()
    s.execute(
        text(
            "insert into app.eventos (id, envio_id, cuenta_id, tipo, hora_servidor, hora_dispositivo,"
            " actor_tipo, payload) select :id, e.id, e.cuenta_id, 'CORRECCION', :h, :d, 'CONECTOR', '{}'"
            " from app.envios e where e.id = :e"
        ),
        {"id": evento, "e": envio, "h": cuando, "d": hecho or cuando},
    )
    return evento


def _confirmar(
    s: Session, actores: Actores, cuenta: uuid.UUID, periodo: str, en: datetime
) -> ContenidoConValores:
    """Congela el borrador con el valor de cada renglón, como la confirmación."""
    lista = calcular_lista(s, cuenta, periodo)
    contenido = lista.model_dump(mode="json")
    lista_id = s.execute(
        text(
            "insert into app.listas_facturables (cuenta_id, periodo, evento_facturable, contenido, huella,"
            " confirmada_por, confirmada_en) values (:c, :p, :ef, cast(:j as jsonb), :h, :u, :en)"
            " returning id"
        ),
        {
            "c": cuenta,
            "p": periodo,
            "ef": lista.evento_facturable.value,
            "j": json.dumps(contenido),
            "h": huella(contenido),
            "u": actores["coordinador"],
            "en": en,
        },
    ).scalar_one()
    renglones: list[tuple[str, Any]] = [("FACTURABLE", f) for f in lista.facturables]
    renglones += [("DEVUELTO", f) for f in lista.devueltos]
    for clase, fila in renglones:
        s.execute(
            text(
                "insert into app.lista_facturable_envios"
                " (lista_id, cuenta_id, envio_id, clase, hecho_en, valor) values (:l, :c, :e, :k, :h, :v)"
            ),
            {"l": lista_id, "c": cuenta, "e": fila.envio_id, "k": clase, "h": fila.hecho_en, "v": fila.valor},
        )
    return lista


def _ids(filas: Any) -> list[uuid.UUID]:
    return [f.envio_id for f in filas]


@pytest.fixture
def cuenta(sesion_lucg: Session) -> uuid.UUID:
    return crear_cuenta(sesion_lucg)


# --- una fila por envío (D-13) ----------------------------------------------------------------------------


def test_tres_bultos_entregados_son_una_fila(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    s = sesion_lucg
    envio, _ = _llegada(s, cuenta, bultos=3)
    _entrega_imile(s, envio, _en(11, 5))

    lista = calcular_lista(s, cuenta, NOV)

    (fila,) = lista.facturables
    assert (fila.envio_id, fila.bultos_totales, fila.bultos_entregados, fila.intentos) == (envio, 3, 3, 0)
    assert (fila.hecho_en, fila.de_periodo_anterior, fila.municipio) == (_en(11, 5), False, "APARTADÓ")
    assert fila.guia_lucg.startswith("LUCG") and fila.referencia is not None
    assert lista.evento_facturable is E.ENTREGADO
    t = lista.totales
    assert (t.envios, t.bultos_totales, t.bultos_entregados) == (1, 3, 3)
    assert [(m.municipio, m.envios, m.bultos_entregados) for m in lista.por_municipio] == [("APARTADÓ", 1, 3)]


def test_entregado_y_devuelto_factura_con_la_fecha_del_recibo(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio, (b1, b2) = _llegada(s, cuenta, bultos=2)
    sembrar_lote(s, cuenta, [b2], "CON_SALIDA", actor=actores["coordinador"])
    _entrega_propia(s, actores, envio, _en(11, 5), _en(11, 5), bulto=b1)
    _recibir_devolucion(s, actores, envio, b2, _en(12, 3), _en(12, 4))

    assert calcular_lista(s, cuenta, NOV).facturables == []
    lista = calcular_lista(s, cuenta, DIC)

    (fila,) = lista.facturables
    assert (fila.bultos_totales, fila.bultos_entregados) == (2, 1)
    assert fila.hecho_en.astimezone(BOGOTA).date() == _en(12, 3).date()
    assert lista.devueltos == []


def test_la_entrega_propia_manda_sobre_la_que_reporta_imile_despues(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio, _ = _llegada(s, cuenta)
    propia = _en(11, 30, 23, 50)
    _entrega_propia(s, actores, envio, propia, _en(11, 30, 23, 55))
    _entrega_imile(s, envio, _en(12, 1))

    (fila,) = calcular_lista(s, cuenta, NOV).facturables
    assert fila.hecho_en == propia
    assert calcular_lista(s, cuenta, DIC).facturables == []


# --- por revisar (D-11) -----------------------------------------------------------------------------------


def test_una_entrega_deshecha_va_a_por_revisar_hasta_que_se_vuelve_a_entregar(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio = _entregado(s, cuenta, _en(11, 5))
    _corregir(s, actores, envio, E.RECIBIDO_BODEGA, _en(11, 6))

    lista = calcular_lista(s, cuenta, NOV)

    assert (lista.facturables, lista.totales.envios, lista.totales.por_revisar) == ([], 0, 1)
    (fila,) = lista.por_revisar
    assert (fila.envio_id, fila.motivo, fila.estado_corregido) == (
        envio,
        CodigoRevision.HECHO_CORREGIDO,
        E.ENTREGADO,
    )
    assert (fila.hecho_en, fila.corregido_en, fila.periodo_listado) == (_en(11, 5), _en(11, 6), None)

    _corregir(s, actores, envio, E.ENTREGADO, _en(11, 8))
    lista = calcular_lista(s, cuenta, NOV)

    assert [(f.envio_id, f.hecho_en) for f in lista.facturables] == [(envio, _en(11, 8))]
    assert lista.por_revisar == []


# --- devueltos (D-12) -------------------------------------------------------------------------------------


def test_un_devuelto_completo_solo_sale_en_devueltos(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio = _devuelto(s, actores, cuenta, _en(11, 9))
    motivo = s.execute(
        text("select nombre from app.motivos_devolucion where codigo = 'SOLICITADO_POR_CUENTA'")
    ).scalar_one()

    lista = calcular_lista(s, cuenta, NOV)

    assert (lista.facturables, lista.por_revisar, lista.por_municipio) == ([], [], [])
    (fila,) = lista.devueltos
    assert (fila.envio_id, fila.motivo, fila.intentos, fila.bultos) == (envio, motivo, 0, 1)
    assert (fila.municipio, fila.de_periodo_anterior) == ("APARTADÓ", False)
    assert fila.hecho_en.astimezone(BOGOTA).date() == _en(11, 9).date()
    assert lista.totales.devueltos == 1


def test_un_contrato_viejo_que_factura_devoluciones_no_suma_el_devuelto(
    sesion_lucg: Session, actores: Actores
) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    reglas = {**REGLAS_RELACION, "evento_facturable": "DEVUELTO_REMITENTE"}
    contratos_en_tramos(s, cuenta, [(_en(1, 1, anio=2020).date(), None, False)], reglas=[reglas])
    envio = _devuelto(s, actores, cuenta, _en(11, 9))
    facturacion = s.execute(
        text("select estado_facturacion::text from app.envios where id = :e"), {"e": envio}
    ).scalar_one()
    assert facturacion == "FACTURABLE"

    lista = calcular_lista(s, cuenta, NOV)

    assert (lista.facturables, lista.por_revisar, _ids(lista.devueltos)) == ([], [], [envio])


# --- meses confirmados (D-15) -----------------------------------------------------------------------------


def test_lo_que_llega_tarde_entra_al_mes_siguiente_con_su_fecha(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    primero = _entregado(s, cuenta, _en(11, 5))
    assert _ids(_confirmar(s, actores, cuenta, NOV, _en(12, 2)).facturables) == [primero]

    tarde = _entregado(s, cuenta, _en(11, 28), _en(12, 3))
    lista = calcular_lista(s, cuenta, DIC)

    (fila,) = lista.facturables
    assert (fila.envio_id, fila.hecho_en, fila.de_periodo_anterior) == (tarde, _en(11, 28), True)
    assert lista.totales.de_periodo_anterior == 1
    assert calcular_lista(s, cuenta, NOV).facturables == []


def test_un_confirmado_que_se_deshace_se_avisa_una_sola_vez(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio = _entregado(s, cuenta, _en(11, 5))
    _confirmar(s, actores, cuenta, NOV, _en(12, 2))
    _corregir(s, actores, envio, E.RECIBIDO_BODEGA, _en(12, 3))

    lista = calcular_lista(s, cuenta, DIC)

    assert lista.facturables == []
    (fila,) = lista.por_revisar
    assert (fila.envio_id, fila.motivo, fila.periodo_listado) == (
        envio,
        CodigoRevision.CORREGIDO_TRAS_CONFIRMAR,
        NOV,
    )
    assert (fila.hecho_en, fila.corregido_en) == (_en(11, 5), _en(12, 3))
    assert list(panorama(s, cuenta).corregidos) == [fila]

    _confirmar(s, actores, cuenta, DIC, _en(1, 2, anio=2041))

    assert calcular_lista(s, cuenta, ENE).por_revisar == []
    # La lista de noviembre lo sigue avisando.
    assert list(panorama(s, cuenta).corregidos) == [fila]


def test_una_correccion_registrada_mientras_se_confirmaba_tambien_se_avisa(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    """Su hora es anterior a la confirmación, pero su transacción terminó después: la lista no la vio."""
    s = sesion_lucg
    envio = _entregado(s, cuenta, _en(11, 5))
    _confirmar(s, actores, cuenta, NOV, _en(12, 2))
    _corregir(s, actores, envio, E.RECIBIDO_BODEGA, _en(12, 1))

    (fila,) = panorama(s, cuenta).corregidos
    assert (fila.envio_id, fila.motivo, fila.corregido_en) == (
        envio,
        CodigoRevision.CORREGIDO_TRAS_CONFIRMAR,
        _en(12, 1),
    )


def test_un_confirmado_que_se_vuelve_a_entregar_no_sale_de_nuevo(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio = _entregado(s, cuenta, _en(11, 5))
    _confirmar(s, actores, cuenta, NOV, _en(12, 2))
    _corregir(s, actores, envio, E.RECIBIDO_BODEGA, _en(12, 3))
    _corregir(s, actores, envio, E.ENTREGADO, _en(12, 4))

    p = panorama(s, cuenta)
    assert (dict(p.facturables), dict(p.por_revisar), p.corregidos) == ({}, {}, ())


# --- historia que no deriva -------------------------------------------------------------------------------


def test_una_historia_que_no_deriva_se_avisa_hasta_que_tenga_otro_evento(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio = _entregado(s, cuenta, _en(11, 5))
    ultimo = _evento_crudo(s, envio, _en(11, 6))

    lista = calcular_lista(s, cuenta, NOV)

    assert lista.facturables == []
    (fila,) = lista.por_revisar
    assert (fila.envio_id, fila.motivo, fila.hecho_en, fila.evento_id) == (
        envio,
        CodigoRevision.HISTORIA_NO_LEGIBLE,
        None,
        ultimo,
    )

    _confirmar(s, actores, cuenta, NOV, _en(12, 2))
    assert calcular_lista(s, cuenta, DIC).por_revisar == []

    otro = _evento_crudo(s, envio, _en(12, 5))
    assert [f.evento_id for f in calcular_lista(s, cuenta, DIC).por_revisar] == [otro]


# --- fechas que no son creíbles ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "hecho",
    [_en(11, 5, anio=2002), _en(1, 1, anio=1900), _en(12, 1, 0, 10), _en(11, 5, anio=2140)],
    ids=["antes_de_2020", "excel_1900", "mes_posterior_al_registro", "despues_de_2099"],
)
def test_una_entrega_con_fecha_no_creible_va_a_por_revisar_del_mes_en_que_se_registro(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID, hecho: datetime
) -> None:
    s = sesion_lucg
    envio = _entregado(s, cuenta, hecho, _en(11, 30, 23, 59))

    p = panorama(s, cuenta)
    lista = calcular_lista(s, cuenta, NOV)

    assert (dict(p.facturables), dict(p.devueltos), list(p.por_revisar)) == ({}, {}, [NOV])
    (fila,) = lista.por_revisar
    assert (fila.envio_id, fila.motivo, fila.hecho_en, fila.corregido_en) == (
        envio,
        CodigoRevision.FECHA_NO_CREIBLE,
        hecho,
        None,
    )
    assert (lista.totales.envios, lista.totales.por_revisar) == (0, 1)
    assert meses(s, cuenta, ahora=_en(12, 2)).periodo_inicial == DIC

    _entregado(s, cuenta, _en(11, 6))
    _confirmar(s, actores, cuenta, NOV, _en(12, 2))
    assert dict(panorama(s, cuenta).por_revisar) == {}


def test_una_fecha_no_creible_registrada_en_un_mes_confirmado_va_al_siguiente(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    _entregado(s, cuenta, _en(11, 5))
    _confirmar(s, actores, cuenta, NOV, _en(12, 2))
    envio = _entregado(s, cuenta, _en(11, 5, anio=2002), _en(11, 28))

    assert _ids(calcular_lista(s, cuenta, DIC).por_revisar) == [envio]


def test_el_ultimo_instante_del_mes_en_que_se_registro_es_creible(
    sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio = _entregado(s, cuenta, _en(11, 30, 23, 59), _en(11, 30, 23, 50))

    assert _ids(calcular_lista(s, cuenta, NOV).facturables) == [envio]


def test_un_devuelto_con_fecha_no_creible_no_va_a_devueltos(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio, bultos = _llegada(s, cuenta)
    sembrar_lote(s, cuenta, bultos, "CON_SALIDA", actor=actores["coordinador"])
    _recibir_devolucion(s, actores, envio, bultos[0], _en(11, 9, anio=2002), _en(11, 9))

    lista = calcular_lista(s, cuenta, NOV)

    assert lista.devueltos == []
    assert [(f.envio_id, f.motivo) for f in lista.por_revisar] == [(envio, CodigoRevision.FECHA_NO_CREIBLE)]


def test_ningun_motivo_de_revision_da_un_mes_invalido(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    vieja = _en(11, 5, anio=2002)
    deshecho = _entregado(s, cuenta, vieja, _en(11, 6))
    _corregir(s, actores, deshecho, E.RECIBIDO_BODEGA, _en(12, 3))
    roto = _entregado(s, cuenta, vieja, _en(11, 6))
    _evento_crudo(s, roto, _en(11, 7), hecho=vieja)

    r = meses(s, cuenta, ahora=_en(12, 5))

    assert [m.periodo for m in r.meses] == [NOV, DIC]
    assert all(MES_VALIDO.match(m.periodo) for m in r.meses)
    assert {(f.envio_id, f.motivo) for f in calcular_lista(s, cuenta, NOV).por_revisar} == {
        (deshecho, CodigoRevision.HECHO_CORREGIDO),
        (roto, CodigoRevision.HISTORIA_NO_LEGIBLE),
    }


# --- meses ------------------------------------------------------------------------------------------------


def test_periodo_inicial_es_el_mas_antiguo_con_facturables(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    ahora = _en(1, 1, 1, anio=2041)
    assert meses(s, cuenta, ahora=ahora).periodo_inicial == ENE

    _devuelto(s, actores, cuenta, _en(10, 9))
    _entregado(s, cuenta, _en(11, 5))
    _entregado(s, cuenta, _en(12, 5))
    _entregado(s, cuenta, _en(12, 6))

    r = meses(s, cuenta, ahora=ahora)
    assert r.periodo_inicial == NOV
    assert [(m.periodo, m.estado, m.facturables) for m in r.meses] == [
        ("2040-10", "BORRADOR", 0),
        (NOV, "BORRADOR", 1),
        (DIC, "BORRADOR", 2),
        (ENE, "BORRADOR", 0),
    ]

    _confirmar(s, actores, cuenta, NOV, _en(12, 2))
    r = meses(s, cuenta, ahora=ahora)
    assert r.periodo_inicial == DIC
    assert [(m.periodo, m.estado, m.facturables) for m in r.meses] == [
        (NOV, "CONFIRMADA", 1),
        (DIC, "BORRADOR", 2),
        (ENE, "BORRADOR", 0),
    ]


# --- valores (D-13, D-15 y D-20 de 5.1) -------------------------------------------------------------------


def _valores(filas: Any) -> dict[uuid.UUID, tuple[int | None, bool]]:
    return {f.envio_id: (f.valor, f.sin_tarifa) for f in filas}


def _totales(lista: ContenidoConValores) -> tuple[int | None, int | None, int | None]:
    t = lista.totales
    return t.total_entregas, t.total_devoluciones, t.total


def test_el_total_suma_los_que_tienen_valor_y_cuenta_los_que_no(
    sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    sin_tarifa = _entregado(s, cuenta, _en(11, 4))
    lista = calcular_lista(s, cuenta, NOV)
    assert _totales(lista) == (None, None, None)  # nadie tiene valor: nulo, no 0
    assert lista.por_municipio[0].valor_entregas is None

    tarifa_hoy(s, cuenta, base=8000, bulto_adicional=1500)
    uno = _entregado(s, cuenta, _en(11, 5))
    dos = _entregado(s, cuenta, _en(11, 6), bultos=2, municipio_codigo="05837")
    lista = calcular_lista(s, cuenta, NOV)

    assert lista.version == 2
    assert _valores(lista.facturables) == {sin_tarifa: (None, True), uno: (8000, False), dos: (9500, False)}
    assert _totales(lista) == (17500, None, 17500)
    assert (lista.totales.sin_tarifa, lista.totales.sin_peso) == (1, 0)
    assert {m.municipio: m.valor_entregas for m in lista.por_municipio} == {"APARTADÓ": 8000, "TURBO": 9500}


def test_cada_fila_lleva_sus_sumandos_y_el_peso_normalizado(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000, kilos_incluidos=5, kilo_adicional=700, bulto_adicional=1500)
    pesado = _entregado(s, cuenta, _en(11, 5), bultos=3, peso_kg=Decimal("7.200"))
    sin_peso = _entregado(s, cuenta, _en(11, 6))

    lista = calcular_lista(s, cuenta, NOV)

    con, sin = lista.facturables
    assert (con.envio_id, sin.envio_id) == (pesado, sin_peso)
    assert (con.peso_kg, con.kilos_adicionales, con.bultos_adicionales) == ("7.2", 3, 2)
    assert (con.base, con.valor_kilos, con.valor_bultos, con.valor) == (8000, 2100, 3000, 13100)
    assert (sin.peso_kg, sin.valor, sin.sin_peso, sin.sin_tarifa) == (None, 8000, True, False)
    assert (con.sin_peso, lista.totales.sin_peso, lista.totales.sin_tarifa) == (False, 1, 0)


@pytest.mark.parametrize(
    ("kilos", "texto"), [("7.200", "7.2"), ("7.2", "7.2"), ("10.000", "10"), ("0.050", "0.05"), (None, None)]
)
def test_los_kilos_no_dependen_de_como_se_escriban(kilos: str | None, texto: str | None) -> None:
    assert texto_kilos(None if kilos is None else Decimal(kilos)) == texto


def test_la_devolucion_suma_solo_si_su_tarifa_la_cobra(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    cobra, no_cobra = crear_cuenta(s), crear_cuenta(s)
    tarifa_hoy(s, cobra, base=8000, bulto_adicional=1500, devolucion=4000)
    tarifa_hoy(s, no_cobra, base=8000)
    for cuenta in (cobra, no_cobra):
        _entregado(s, cuenta, _en(11, 5))
        _devuelto(s, actores, cuenta, _en(11, 9))
    _entregado(s, cobra, _en(11, 6), bultos=2)

    lista = calcular_lista(s, cobra, NOV)
    assert [(f.valor, f.sin_tarifa) for f in lista.devueltos] == [(4000, False)]
    assert _totales(lista) == (17500, 4000, 21500)
    assert (lista.totales.envios, lista.totales.devueltos_cobrados) == (2, 1)
    assert sum(m.valor_entregas or 0 for m in lista.por_municipio) == lista.totales.total_entregas

    lista = calcular_lista(s, no_cobra, NOV)
    assert [(f.valor, f.sin_tarifa) for f in lista.devueltos] == [(None, False)]
    assert _totales(lista) == (8000, None, 8000)
    assert (lista.totales.devueltos, lista.totales.devueltos_cobrados, lista.totales.sin_tarifa) == (1, 0, 0)


def test_un_devuelto_sin_tarifa_cuenta_en_sin_tarifa(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio = _devuelto(s, actores, cuenta, _en(11, 9))

    lista = calcular_lista(s, cuenta, NOV)

    assert _valores(lista.devueltos) == {envio: (None, True)}
    assert (lista.totales.sin_tarifa, lista.totales.total) == (1, None)


def test_con_entrega_parcial_se_cobra_el_precio_completo_y_ninguna_devolucion(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000, bulto_adicional=1500, devolucion=4000)
    envio, (b1, b2) = _llegada(s, cuenta, bultos=2)
    sembrar_lote(s, cuenta, [b2], "CON_SALIDA", actor=actores["coordinador"])
    _entrega_propia(s, actores, envio, _en(11, 5), _en(11, 5), bulto=b1)
    _recibir_devolucion(s, actores, envio, b2, _en(11, 8), _en(11, 8))

    lista = calcular_lista(s, cuenta, NOV)

    assert _valores(lista.facturables) == {envio: (9500, False)}
    assert (lista.devueltos, _totales(lista)) == ([], (9500, None, 9500))


def test_entregado_devuelto_y_siniestrado_no_cobra_la_devolucion(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    """D-20: con algo entregado nunca se cobra la devolución. Sale en devueltos, sin valor."""
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000, devolucion=4000)
    envio, (b1, b2, b3) = _llegada(s, cuenta, bultos=3)
    sembrar_lote(s, cuenta, [b2], "CON_SALIDA", actor=actores["coordinador"])
    _entrega_propia(s, actores, envio, _en(11, 5), _en(11, 5), bulto=b1)
    perdido = de_usuario(actores, T.SINIESTRO, envio_id=envio, bulto_id=b3, payload=PAYLOAD_SINIESTRO)
    registrar_en(s, perdido, hecho_en=_en(11, 6), registrado_en=_en(11, 6))
    _recibir_devolucion(s, actores, envio, b2, _en(11, 8), _en(11, 8))

    lista = calcular_lista(s, cuenta, NOV)

    assert _valores(lista.devueltos) == {envio: (None, False)}
    assert (lista.facturables, _totales(lista)) == ([], (None, None, None))


@pytest.mark.parametrize("entrega", [8000, None], ids=["con_tarifa", "sin_tarifa"])
def test_cobrado_como_entrega_y_luego_devuelto_va_en_devueltos_sin_valor(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID, entrega: int | None
) -> None:
    s = sesion_lucg
    if entrega:
        tarifa_hoy(s, cuenta, base=entrega, devolucion=4000)
    envio, (bulto,) = _llegada(s, cuenta)
    _entrega_imile(s, envio, _en(11, 5))
    assert _totales(_confirmar(s, actores, cuenta, NOV, _en(12, 2))) == (entrega, None, entrega)
    _corregir(s, actores, envio, E.RECIBIDO_BODEGA, _en(12, 3))
    sembrar_lote(s, cuenta, [bulto], "CON_SALIDA", actor=actores["coordinador"])
    _recibir_devolucion(s, actores, envio, bulto, _en(12, 9), _en(12, 9))

    lista = calcular_lista(s, cuenta, DIC)

    assert _valores(lista.devueltos) == {envio: (None, False)}
    assert (lista.facturables, _totales(lista), lista.totales.sin_tarifa) == ([], (None, None, None), 0)


def test_cobrado_como_devolucion_y_luego_entregado_va_a_por_revisar_y_no_suma(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000, devolucion=4000)
    envio = _devuelto(s, actores, cuenta, _en(11, 9))
    _confirmar(s, actores, cuenta, NOV, _en(12, 2))
    _corregir(s, actores, envio, E.ENTREGADO, _en(12, 5))

    lista = calcular_lista(s, cuenta, DIC)

    assert (lista.facturables, lista.devueltos, lista.totales.total) == ([], [], None)
    (fila,) = lista.por_revisar
    assert (fila.envio_id, fila.motivo, fila.periodo_listado, fila.hecho_en) == (
        envio,
        CodigoRevision.YA_COBRADO_EN_OTRA_LISTA,
        NOV,
        _en(12, 5),
    )
    # Avisado en una lista confirmada, no se repite.
    _confirmar(s, actores, cuenta, DIC, _en(1, 2, anio=2041))
    p = panorama(s, cuenta)
    assert (dict(p.facturables), dict(p.por_revisar)) == ({}, {})


def test_una_devolucion_listada_sin_valor_no_impide_cobrar_la_entrega(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000)
    envio = _devuelto(s, actores, cuenta, _en(11, 9))
    _confirmar(s, actores, cuenta, NOV, _en(12, 2))
    _corregir(s, actores, envio, E.ENTREGADO, _en(12, 5))

    lista = calcular_lista(s, cuenta, DIC)

    assert (_valores(lista.facturables), lista.por_revisar) == ({envio: (8000, False)}, [])


def test_un_precio_que_cambia_cambia_la_huella(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000)
    envio = _entregado(s, cuenta, _en(11, 5))
    antes = huella(calcular_lista(s, cuenta, NOV).model_dump(mode="json"))

    s.execute(
        text("update app.precios_envio set total = 8001, base = 8001 where envio_id = :e"), {"e": envio}
    )

    assert huella(calcular_lista(s, cuenta, NOV).model_dump(mode="json")) != antes


# --- sin datos personales ---------------------------------------------------------------------------------


def test_sin_datos_personales_y_huella_estable(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    _entregado(s, cuenta, _en(11, 5))
    deshecho = _entregado(s, cuenta, _en(11, 6))
    _corregir(s, actores, deshecho, E.RECIBIDO_BODEGA, _en(11, 7))
    _devuelto(s, actores, cuenta, _en(11, 9))

    una = calcular_lista(s, cuenta, NOV).model_dump(mode="json")
    otra = calcular_lista(s, cuenta, NOV).model_dump(mode="json")

    assert huella(una) == huella(otra)
    assert (len(una["facturables"]), len(una["por_revisar"]), len(una["devueltos"])) == (1, 1, 1)
    crudo = json.dumps(una, ensure_ascii=False).lower()
    for prohibido in (*CENTINELAS, "flete", "recaudo"):
        assert prohibido.lower() not in crudo
