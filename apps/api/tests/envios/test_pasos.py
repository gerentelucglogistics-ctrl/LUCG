"""Pasos de la historia de un envío: hecho facturable y estado al cierre (R52; D-10, D-11 de 4.2).

Puras, sin base. `historia` arma eventos con la hora de registro (`dia`, `hora`, en Bogotá) y la hora del
hecho (`hecho`; sin ella, la de registro). Las historias de `HISTORIAS` son las filas de la tabla del
Patrón 2 de RESEARCH y sirven también para la propiedad contra `derivar_envio`.
"""

import itertools
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest

from app.modules.envios.derivacion import EventoAplicable, derivar_envio
from app.modules.envios.estados import ActorTipo, EstadoFacturacion, EstadoOperativo, TipoEvento
from app.modules.envios.pasos import (
    EventoHistoria,
    Historia,
    HistoriaNoDerivable,
    Paso,
    estado_al_cierre,
    hecho_facturable,
    pasos,
)
from app.modules.envios.plazos import BOGOTA

E = EstadoOperativo
T = TipoEvento
A = ActorTipo

BULTO_A = uuid.UUID(int=1)
BULTO_B = uuid.UUID(int=2)
REPARTIDOR = uuid.UUID(int=101)
_orden = itertools.count(1)


def en(dia: int, hora: int = 12, minuto: int = 0) -> datetime:
    """Hora de Bogotá de diciembre de 2026, en UTC como sale de la base."""
    return datetime(2026, 12, dia, hora, minuto, tzinfo=BOGOTA).astimezone(UTC)


def h(
    tipo: TipoEvento,
    dia: int,
    actor: ActorTipo = A.USUARIO,
    *,
    hora: int = 12,
    hecho: datetime | None = None,
    bulto: uuid.UUID | None = None,
    payload: dict[str, Any] | None = None,
) -> EventoHistoria:
    registrado = en(dia, hora)
    evento = EventoAplicable(
        id=uuid.UUID(int=next(_orden)),
        tipo=tipo,
        actor_tipo=actor,
        hora_servidor=registrado,
        actor_id=REPARTIDOR,
        payload=payload or {},
        bulto_id=bulto,
    )
    return EventoHistoria(evento, hecho or registrado)


def corr(
    destino: EstadoOperativo,
    dia: int,
    *,
    hecho: datetime | None = None,
    bulto: uuid.UUID | None = None,
    **extra: Any,
) -> EventoHistoria:
    payload = {"estado_destino": destino.value, "motivo": "prueba", **extra}
    return h(T.CORRECCION, dia, hecho=hecho, bulto=bulto, payload=payload)


def llegada(dia: int = 1) -> EventoHistoria:
    return h(T.IMILE_LLEGADA, dia, A.CONECTOR)


def imile_entrega(dia: int, **kw: Any) -> EventoHistoria:
    return h(T.IMILE_ENTREGA, dia, A.CONECTOR, **kw)


def a_ruta(dia: int, bulto: uuid.UUID | None = None) -> list[EventoHistoria]:
    tipos = (T.CLASIFICADO, T.ASIGNADO, T.CUSTODIA_REPARTIDOR, T.RUTA_INICIADA)
    return [h(t, dia, bulto=bulto) for t in tipos]


def devolucion(dia: int, *, recibo: datetime, bulto: uuid.UUID) -> list[EventoHistoria]:
    return [h(T.LOTE_DEVOLUCION, dia, bulto=bulto), h(T.DEVUELTO, dia + 2, hecho=recibo, bulto=bulto)]


def historia(*eventos: EventoHistoria, bultos: int = 1) -> Historia:
    codigos = [(BULTO_A, "GUIA-1"), (BULTO_B, "GUIA-1-2")][:bultos]
    return Historia(uuid.uuid4(), uuid.uuid4(), None, tuple(codigos), eventos)


def siempre(estado: EstadoOperativo) -> Callable[[date], str]:
    return lambda _dia: estado.value


def recorrer(hist: Historia, facturable: EstadoOperativo = E.ENTREGADO) -> tuple[Paso, ...]:
    return pasos(hist, siempre(facturable))


# --- tabla del Patrón 2 ----------------------------------------------------------------------------

ENTREGA_IMILE = historia(llegada(), imile_entrega(3, hecho=en(2, 17)))
PROPIA_Y_CONFIRMADA = historia(
    llegada(), *a_ruta(2), h(T.INTENTO_EXITOSO, 3, hecho=en(2, 23, 50)), imile_entrega(4)
)
VARIOS_BULTOS = historia(
    llegada(),
    *a_ruta(2),
    h(T.INTENTO_EXITOSO, 3, bulto=BULTO_A),
    h(T.INTENTO_EXITOSO, 5, bulto=BULTO_B),
    bultos=2,
)
ENTREGADO_Y_DEVUELTO = historia(
    llegada(),
    *a_ruta(2, BULTO_A),
    h(T.INTENTO_EXITOSO, 3, bulto=BULTO_A),
    *devolucion(4, recibo=en(5, 23), bulto=BULTO_B),
    bultos=2,
)
CONFLICTO_APLICADO = historia(
    llegada(), *a_ruta(2), corr(E.ENTREGADO, 4, hecho=en(2, 16), conflicto_id=str(uuid.uuid4()))
)
DESHECHA_Y_OTRA_VEZ = historia(
    llegada(), imile_entrega(2), corr(E.EN_RUTA, 3), h(T.INTENTO_EXITOSO, 4, hora=15)
)
DESHECHA_SIN_OTRA = historia(llegada(), imile_entrega(2), corr(E.EN_RUTA, 3))
CON_CONFLICTO = historia(llegada(), imile_entrega(2), imile_entrega(3))

HISTORIAS = {
    "entrega_imile": ENTREGA_IMILE,
    "propia_y_confirmada": PROPIA_Y_CONFIRMADA,
    "varios_bultos": VARIOS_BULTOS,
    "entregado_y_devuelto": ENTREGADO_Y_DEVUELTO,
    "conflicto_aplicado": CONFLICTO_APLICADO,
    "deshecha_y_otra_vez": DESHECHA_Y_OTRA_VEZ,
    "deshecha_sin_otra": DESHECHA_SIN_OTRA,
    "con_conflicto": CON_CONFLICTO,
}


def _hecho(hist: Historia, facturable: EstadoOperativo = E.ENTREGADO) -> tuple[TipoEvento, datetime]:
    r = hecho_facturable(recorrer(hist, facturable))
    assert r.paso is not None and r.deshecho is None and r.correccion is None
    return r.paso.evento.tipo, r.paso.hecho_en


def test_hecho_entrega_de_imile() -> None:
    assert _hecho(ENTREGA_IMILE) == (T.IMILE_ENTREGA, en(2, 17))


def test_hecho_entrega_propia_confirmada_despues_por_imile() -> None:
    assert _hecho(PROPIA_Y_CONFIRMADA) == (T.INTENTO_EXITOSO, en(2, 23, 50))


def test_hecho_varios_bultos_es_el_del_ultimo() -> None:
    assert _hecho(VARIOS_BULTOS) == (T.INTENTO_EXITOSO, en(5))


def test_hecho_bulto_entregado_y_otro_devuelto_es_el_recibo() -> None:
    assert _hecho(ENTREGADO_Y_DEVUELTO) == (T.DEVUELTO, en(5, 23))


def test_hecho_conflicto_aplicado_por_correccion() -> None:
    assert _hecho(CONFLICTO_APLICADO) == (T.CORRECCION, en(2, 16))


def test_hecho_deshecha_y_registrada_otra_vez_vale_la_ultima() -> None:
    assert _hecho(DESHECHA_Y_OTRA_VEZ) == (T.INTENTO_EXITOSO, en(4, 15))


def test_hecho_deshecha_sin_otra_queda_sin_fecha() -> None:
    ps = recorrer(DESHECHA_SIN_OTRA)
    r = hecho_facturable(ps)
    assert r.paso is None
    assert r.deshecho == ps[1] and r.correccion == ps[2]
    assert ps[-1].despues.estado is E.EN_RUTA
    assert ps[-1].despues.estado_facturacion is EstadoFacturacion.FACTURABLE  # D-11: sigue pegajoso


def test_hecho_evento_en_conflicto_nunca() -> None:
    ps = recorrer(CON_CONFLICTO)
    assert ps[-1].conflicto
    assert _hecho(CON_CONFLICTO) == (T.IMILE_ENTREGA, en(2))


def test_sin_llegar_al_facturable_no_hay_hecho() -> None:
    r = hecho_facturable(recorrer(historia(llegada())))
    assert (r.paso, r.deshecho, r.correccion) == (None, None, None)


# --- evento facturable intermedio y contrato que cambia --------------------------------------------


@pytest.mark.parametrize(
    "despues",
    [
        [h(T.CLASIFICADO, 2)],
        [h(T.CLASIFICADO, 2), corr(E.BLOQUEADO_BODEGA, 3)],
    ],
    ids=["avanza", "correccion_desde_otro_estado"],
)
def test_facturable_intermedio_no_se_deshace(despues: list[EventoHistoria]) -> None:
    hist = historia(llegada(), *despues)
    assert _hecho(hist, E.RECIBIDO_BODEGA) == (T.IMILE_LLEGADA, en(1))


def test_facturable_intermedio_lo_deshace_la_correccion_desde_su_estado() -> None:
    hist = historia(llegada(), corr(E.GUIA_CREADA, 2))
    r = hecho_facturable(recorrer(hist, E.RECIBIDO_BODEGA))
    assert r.paso is None and r.deshecho is not None and r.correccion is not None


def test_cada_evento_usa_el_contrato_del_dia_de_su_registro() -> None:
    def segun_dia(dia: date) -> str:
        return (E.RECIBIDO_BODEGA if dia <= date(2026, 12, 2) else E.ENTREGADO).value

    # A las 23:30 del 2 en Bogotá ya es 3 en UTC.
    hist = historia(llegada(1), h(T.CLASIFICADO, 2, hora=23), imile_entrega(3, hecho=en(1)))
    ps = pasos(hist, segun_dia)
    assert [p.evento_facturable for p in ps] == ["RECIBIDO_BODEGA", "RECIBIDO_BODEGA", "ENTREGADO"]
    r = hecho_facturable(ps)
    assert r.paso == ps[-1]


def test_recien_facturable_sin_cambiar_de_estado_es_hecho() -> None:
    """El contrato cambia y el envío ya estaba en el estado facturable: lo factura el evento siguiente."""

    def segun_dia(dia: date) -> str:
        return (E.ENTREGADO if dia <= date(2026, 12, 1) else E.RECIBIDO_BODEGA).value

    # Clasificar uno de los dos bultos no mueve el estado agregado.
    ps = pasos(historia(llegada(1), h(T.CLASIFICADO, 2, bulto=BULTO_A), bultos=2), segun_dia)
    assert [p.despues.estado for p in ps] == [E.RECIBIDO_BODEGA, E.RECIBIDO_BODEGA]
    assert hecho_facturable(ps).paso == ps[-1]


def test_pasos_ordena_por_registro() -> None:
    hist = historia(imile_entrega(3), llegada(1))
    assert [p.evento.tipo for p in recorrer(hist)] == [T.IMILE_LLEGADA, T.IMILE_ENTREGA]


@pytest.mark.parametrize("hist", HISTORIAS.values(), ids=HISTORIAS.keys())
def test_el_ultimo_paso_es_igual_a_derivar_envio(hist: Historia) -> None:
    esperado = derivar_envio(hist.bultos, [e.evento for e in hist.eventos], monto_recaudo=hist.monto_recaudo)
    assert recorrer(hist)[-1].despues == esperado


# --- estado al cierre ------------------------------------------------------------------------------


def _al_cierre(hist: Historia, dia: int) -> EstadoOperativo | None:
    r = estado_al_cierre(recorrer(hist), en(dia, 23, 59))
    return None if r is None else r.estado


def test_al_cierre_con_un_hecho_posterior_devuelve_el_anterior() -> None:
    hist = historia(llegada(1), imile_entrega(3))
    assert (_al_cierre(hist, 2), _al_cierre(hist, 3)) == (E.RECIBIDO_BODEGA, E.ENTREGADO)


def test_al_cierre_antes_del_primer_hecho_no_hay_estado() -> None:
    assert estado_al_cierre(recorrer(historia(llegada(3))), en(2, 23, 59)) is None
    assert estado_al_cierre((), en(2)) is None


def test_al_cierre_incluye_el_hecho_a_la_hora_exacta() -> None:
    r = estado_al_cierre(recorrer(historia(llegada(1), imile_entrega(2))), en(2))
    assert r is not None and r.estado is E.ENTREGADO


def test_al_cierre_cuenta_el_hecho_del_lunes_registrado_el_martes() -> None:
    # 7 de diciembre de 2026 es lunes.
    hist = historia(llegada(1), imile_entrega(8, hecho=en(7, 18)))
    assert _al_cierre(hist, 7) is E.ENTREGADO


def test_al_cierre_ignora_la_correccion_con_hecho_posterior() -> None:
    hist = historia(
        llegada(1),
        corr(E.BLOQUEADO_BODEGA, 5, bulto=BULTO_A),
        h(T.CLASIFICADO, 6, hecho=en(2), bulto=BULTO_B),
        bultos=2,
    )
    r = estado_al_cierre(recorrer(hist), en(3, 23, 59))
    assert r is not None
    assert [b.estado for b in r.bultos] == [E.RECIBIDO_BODEGA, E.DISPONIBLE_ASIGNACION]
    assert r.estado is E.RECIBIDO_BODEGA


def test_al_cierre_cuenta_la_correccion_con_hecho_anterior_registrada_despues() -> None:
    assert _al_cierre(CONFLICTO_APLICADO, 2) is E.ENTREGADO


# --- errores ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hist", "tipo"),
    [
        (historia(h(T.CLASIFICADO, 1)), "TransicionInvalida"),
        (historia(llegada(), h(T.CORRECCION, 2, payload={"motivo": ""})), "CorreccionInvalida"),
        (historia(bultos=0), "ValueError"),
    ],
)
def test_secuencia_invalida_solo_dice_el_tipo_del_error(hist: Historia, tipo: str) -> None:
    with pytest.raises(HistoriaNoDerivable) as exc:
        recorrer(hist)
    assert (str(exc.value), exc.value.tipo) == (tipo, tipo)
    assert exc.value.__cause__ is None and exc.value.__suppress_context__
