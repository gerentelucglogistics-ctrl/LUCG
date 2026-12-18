"""Derivación pura del estado del envío (D-01, D-03, D-05, D-09, D-12, D-15; R12, R13, R14).

Pruebas unitarias sin base de datos: `aplicar` es la única función de transición y `derivar_estado` su fold.
"""

import itertools
import uuid
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.core.errors import ErrorDominio
from app.modules.envios.derivacion import (
    Aplicacion,
    EstadoBulto,
    EventoAplicable,
    Proyeccion,
    ProyeccionEnvio,
    aplicar,
    aplicar_envio,
    derivar_envio,
    derivar_estado,
    es_entrega_de_conflicto,
    inicial,
    inicial_envio,
    leer_correccion,
)
from app.modules.envios.errores import (
    BultoNoEncontrado,
    CorreccionInvalida,
    CorreccionSinPermiso,
    CustodioInvalido,
    EnvioNoEncontrado,
    EventoIdReutilizado,
    EventoSinPermiso,
    PayloadInvalido,
    TransicionInvalida,
)
from app.modules.envios.estados import (
    EVENTOS_SIN_CAMBIO,
    IGUAL,
    MARCA_CONFLICTO,
    MARCA_ENTREGA_PROPIA,
    MARCA_FUERA_COBERTURA,
    MARCA_SIN_LLEGADA,
    MATRIZ,
    NO_TERMINALES,
    TERMINALES,
    ActorTipo,
    Clave,
    Destino,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)

E = EstadoOperativo
T = TipoEvento
A = ActorTipo
C = TipoCustodia
R = EstadoRecaudo
F = EstadoFacturacion

BASE = datetime(2026, 12, 1, 13, 0, tzinfo=UTC)
_reloj = itertools.count()
ID_PREVIO = uuid.UUID(int=99)
REPARTIDOR_1 = uuid.UUID(int=101)
REPARTIDOR_2 = uuid.UUID(int=102)
UBICACION = uuid.UUID(int=201)


def ev(
    tipo: TipoEvento,
    actor: ActorTipo = A.USUARIO,
    *,
    hora: datetime | None = None,
    payload: Mapping[str, Any] | None = None,
    actor_id: uuid.UUID | None = None,
    ubicacion_id: uuid.UUID | None = None,
    id: uuid.UUID | None = None,
    bulto_id: uuid.UUID | None = None,
) -> EventoAplicable:
    """Evento con hora_servidor creciente salvo que se indique otra."""
    return EventoAplicable(
        id=id or uuid.uuid4(),
        tipo=tipo,
        actor_tipo=actor,
        hora_servidor=hora or BASE + timedelta(seconds=next(_reloj)),
        actor_id=actor_id,
        ubicacion_id=ubicacion_id,
        payload=payload or {},
        bulto_id=bulto_id,
    )


def proy(
    estado: EstadoOperativo | None,
    custodia: TipoCustodia = C.ALIADO,
    custodia_id: uuid.UUID | None = ID_PREVIO,
    recaudo: EstadoRecaudo = R.NO_APLICA,
    facturacion: EstadoFacturacion = F.NO_FACTURABLE,
    marcas: frozenset[str] = frozenset(),
) -> Proyeccion:
    return Proyeccion(estado, custodia, custodia_id, recaudo, facturacion, marcas)


def corr(estado_destino: str, motivo: str = "error de digitación", **extra: Any) -> EventoAplicable:
    return ev(T.CORRECCION, payload={"estado_destino": estado_destino, "motivo": motivo, **extra})


def _id(clave: Clave, d: Destino) -> str:
    origen = clave[0].value if clave[0] else "nuevo"
    return f"{origen}-{clave[1].value}-{clave[2].value}-{d.hacia.value}"


CASOS_MATRIZ = [(clave, d) for clave, destinos in MATRIZ.items() for d in destinos]


# --- Proyección inicial


def test_inicial_sin_recaudo() -> None:
    assert inicial(None) == Proyeccion(None, C.REMITENTE, None, R.NO_APLICA, F.NO_FACTURABLE, frozenset())


def test_inicial_con_monto_queda_pendiente() -> None:
    assert inicial(Decimal("50000")).estado_recaudo is R.PENDIENTE


def test_inicial_con_monto_cero_no_aplica() -> None:
    assert inicial(Decimal("0")).estado_recaudo is R.NO_APLICA


# --- Matriz (R12, R13)


@pytest.mark.parametrize(("clave", "destino"), CASOS_MATRIZ, ids=[_id(c, d) for c, d in CASOS_MATRIZ])
def test_cada_fila_de_la_matriz(clave: Clave, destino: Destino) -> None:
    desde, tipo, actor = clave
    payload = {"incluye_recogida": destino.hacia is E.PENDIENTE_RECOGIDA}
    e = ev(tipo, actor, payload=payload, actor_id=REPARTIDOR_1, ubicacion_id=UBICACION)
    r = aplicar(proy(desde), e)
    assert isinstance(r, Aplicacion)
    assert r.conflicto is None
    assert r.proyeccion.estado is destino.hacia
    if destino.custodia is IGUAL:
        assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (C.ALIADO, ID_PREVIO)
    else:
        assert r.proyeccion.custodia_tipo is destino.custodia
        esperado = {C.REPARTIDOR: REPARTIDOR_1, C.BODEGA: UBICACION}.get(destino.custodia)
        assert r.proyeccion.custodia_id == esperado


def test_envio_creado_con_recogida() -> None:
    r = aplicar(inicial(None), ev(T.ENVIO_CREADO, payload={"incluye_recogida": True}))
    assert r.proyeccion.estado is E.PENDIENTE_RECOGIDA
    assert r.proyeccion.custodia_tipo is C.REMITENTE


@pytest.mark.parametrize("payload", [{}, {"incluye_recogida": False}])
def test_envio_creado_sin_recogida(payload: dict[str, Any]) -> None:
    assert aplicar(inicial(None), ev(T.ENVIO_CREADO, payload=payload)).proyeccion.estado is E.GUIA_CREADA


def test_imile_llegada_crea_en_bodega() -> None:
    r = aplicar(inicial(None), ev(T.IMILE_LLEGADA, A.CONECTOR))
    assert (r.proyeccion.estado, r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (
        E.RECIBIDO_BODEGA,
        C.BODEGA,
        None,
    )
    assert r.proyeccion.marcas == frozenset()
    assert r.conflicto is None


def test_imile_entrega_sin_llegada_crea_entregado_con_marca() -> None:
    r = aplicar(inicial(None), ev(T.IMILE_ENTREGA, A.CONECTOR))
    assert r.proyeccion.estado is E.ENTREGADO
    assert r.proyeccion.custodia_tipo is C.DESTINATARIO
    assert r.proyeccion.marcas == frozenset({MARCA_SIN_LLEGADA})
    assert r.proyeccion.estado_facturacion is F.FACTURABLE
    assert r.conflicto is None


def test_imile_entrega_tras_llegada_sin_marca() -> None:
    p = aplicar(inicial(None), ev(T.IMILE_LLEGADA, A.CONECTOR)).proyeccion
    r = aplicar(p, ev(T.IMILE_ENTREGA, A.CONECTOR))
    assert r.proyeccion.estado is E.ENTREGADO
    assert MARCA_SIN_LLEGADA not in r.proyeccion.marcas


# --- Llegada tardía (D-09 de 1.2) y llegada sobre GUIA_CREADA (D-10 de 1.2)


def test_llegada_tardia_completa_la_entrega_sin_conflicto() -> None:
    p = aplicar(inicial(None), ev(T.IMILE_ENTREGA, A.CONECTOR)).proyeccion
    r = aplicar(p, ev(T.IMILE_LLEGADA, A.CONECTOR))
    assert r.proyeccion.estado is E.ENTREGADO
    assert (r.proyeccion.custodia_tipo, r.proyeccion.estado_facturacion) == (C.DESTINATARIO, F.FACTURABLE)
    assert r.proyeccion.marcas == frozenset()
    assert r.conflicto is None
    assert r.completa_llegada is True


def test_llegada_tardia_conserva_otras_marcas() -> None:
    p = proy(E.ENTREGADO, marcas=frozenset({MARCA_SIN_LLEGADA, "otra"}))
    r = aplicar(p, ev(T.IMILE_LLEGADA, A.CONECTOR))
    assert r.proyeccion.marcas == frozenset({"otra"})
    assert r.completa_llegada is True


def test_llegada_tardia_sin_marca_sigue_en_conflicto() -> None:
    p = proy(E.ENTREGADO)
    r = aplicar(p, ev(T.IMILE_LLEGADA, A.CONECTOR))
    assert r.proyeccion == replace(p, marcas=frozenset({MARCA_CONFLICTO}))
    assert r.conflicto is not None
    assert r.completa_llegada is False


@pytest.mark.parametrize("actor", [A.USUARIO, A.SISTEMA])
def test_llegada_tardia_solo_del_conector(actor: ActorTipo) -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(proy(E.ENTREGADO, marcas=frozenset({MARCA_SIN_LLEGADA})), ev(T.IMILE_LLEGADA, actor))


def test_llegada_tardia_no_esta_en_la_matriz() -> None:
    assert (E.ENTREGADO, T.IMILE_LLEGADA, A.CONECTOR) not in MATRIZ


def test_llegada_sobre_guia_creada_sigue_en_conflicto() -> None:
    p = proy(E.GUIA_CREADA, C.REMITENTE, None)
    r = aplicar(p, ev(T.IMILE_LLEGADA, A.CONECTOR, payload={"fuera_cobertura": True}))
    assert r.proyeccion == replace(p, marcas=frozenset({MARCA_CONFLICTO}))
    assert r.conflicto is not None
    assert r.completa_llegada is False


def test_llegada_que_crea_el_envio_completa_llegada() -> None:
    assert aplicar(inicial(None), ev(T.IMILE_LLEGADA, A.CONECTOR)).completa_llegada is True


@pytest.mark.parametrize(
    ("previa", "e"),
    [
        (None, ev(T.IMILE_ENTREGA, A.CONECTOR)),
        (None, ev(T.ENVIO_CREADO)),
        (E.RECIBIDO_BODEGA, ev(T.CLASIFICADO)),
        (E.RECIBIDO_BODEGA, ev(T.IMILE_ENTREGA, A.CONECTOR)),
        (E.RECIBIDO_BODEGA, ev(T.IMILE_LLEGADA, A.CONECTOR)),
        (E.ENTREGADO, corr("EN_RUTA")),
    ],
)
def test_completa_llegada_solo_en_llegadas(previa: EstadoOperativo | None, e: EventoAplicable) -> None:
    p = inicial(None) if previa is None else proy(previa)
    assert aplicar(p, e).completa_llegada is False


# --- Marca fuera_cobertura derivada del payload del conector (D-08 de 1.2)


def test_cobertura_marca_si_el_conector_la_indica() -> None:
    r = aplicar(inicial(None), ev(T.IMILE_LLEGADA, A.CONECTOR, payload={"fuera_cobertura": True}))
    assert r.proyeccion.marcas == frozenset({MARCA_FUERA_COBERTURA})


@pytest.mark.parametrize("payload", [{}, {"fuera_cobertura": False}, {"fuera_cobertura": "true"}])
def test_cobertura_sin_indicador_estricto_no_marca(payload: dict[str, Any]) -> None:
    r = aplicar(inicial(None), ev(T.IMILE_LLEGADA, A.CONECTOR, payload=payload))
    assert MARCA_FUERA_COBERTURA not in r.proyeccion.marcas


def test_cobertura_solo_del_conector() -> None:
    r = aplicar(proy(E.RECIBIDO_BODEGA), ev(T.CLASIFICADO, payload={"fuera_cobertura": True}))
    assert MARCA_FUERA_COBERTURA not in r.proyeccion.marcas


def test_cobertura_no_en_conflicto() -> None:
    p = proy(E.RECIBIDO_BODEGA)
    r = aplicar(p, ev(T.IMILE_LLEGADA, A.CONECTOR, payload={"fuera_cobertura": True}))
    assert r.proyeccion.marcas == frozenset({MARCA_CONFLICTO})


def test_cobertura_con_entrega_que_crea() -> None:
    r = aplicar(inicial(None), ev(T.IMILE_ENTREGA, A.CONECTOR, payload={"fuera_cobertura": True}))
    assert r.proyeccion.marcas == frozenset({MARCA_SIN_LLEGADA, MARCA_FUERA_COBERTURA})


def test_cobertura_en_llegada_tardia() -> None:
    p = proy(E.ENTREGADO, marcas=frozenset({MARCA_SIN_LLEGADA}))
    r = aplicar(p, ev(T.IMILE_LLEGADA, A.CONECTOR, payload={"fuera_cobertura": True}))
    assert r.proyeccion.marcas == frozenset({MARCA_FUERA_COBERTURA})
    assert r.conflicto is None


def test_cobertura_se_conserva_tras_otros_eventos() -> None:
    p = aplicar(inicial(None), ev(T.IMILE_LLEGADA, A.CONECTOR, payload={"fuera_cobertura": True})).proyeccion
    r = aplicar(p, ev(T.CLASIFICADO))
    assert MARCA_FUERA_COBERTURA in r.proyeccion.marcas


@pytest.mark.parametrize("desde", sorted(NO_TERMINALES))
def test_siniestro_desde_no_terminal(desde: EstadoOperativo) -> None:
    r = aplicar(proy(desde), ev(T.SINIESTRO))
    assert (r.proyeccion.estado, r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (
        E.SINIESTRADO,
        C.NINGUNA,
        None,
    )


# --- Custodia id (A5)


@pytest.mark.parametrize("tipo", [T.CUSTODIA_REPARTIDOR, T.TRANSFERENCIA])
def test_custodia_repartidor_deriva_el_payload_guardado_distinto_del_actor(tipo: TipoEvento) -> None:
    """WR-02: la derivación es total sobre lo guardado. Un evento anterior a 2.2 con un custodia_id distinto
    del actor deriva ese custodio, como se proyectó entonces; D-12 lo exige el servicio a los eventos nuevos
    (tests/envios/test_custodia.py::test_custodia_para_otro_usuario)."""
    e = ev(tipo, payload={"custodia_id": str(REPARTIDOR_2)}, actor_id=REPARTIDOR_1)
    r = aplicar(proy(E.ASIGNADO if tipo is T.CUSTODIA_REPARTIDOR else E.EN_PODER_REPARTIDOR), e)
    assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (C.REPARTIDOR, REPARTIDOR_2)


def test_custodia_repartidor_acepta_payload_igual_al_actor() -> None:
    e = ev(T.CUSTODIA_REPARTIDOR, payload={"custodia_id": str(REPARTIDOR_1)}, actor_id=REPARTIDOR_1)
    assert aplicar(proy(E.ASIGNADO), e).proyeccion.custodia_id == REPARTIDOR_1


def test_custodia_repartidor_usa_actor_sin_payload() -> None:
    r = aplicar(proy(E.ASIGNADO), ev(T.CUSTODIA_REPARTIDOR, actor_id=REPARTIDOR_1))
    assert r.proyeccion.custodia_id == REPARTIDOR_1


def test_custodia_bodega_usa_ubicacion() -> None:
    r = aplicar(proy(E.EN_RUTA), ev(T.RETORNO_BODEGA, actor_id=REPARTIDOR_1, ubicacion_id=UBICACION))
    assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (C.BODEGA, UBICACION)


def test_custodia_destinatario_sin_id() -> None:
    r = aplicar(proy(E.EN_RUTA), ev(T.INTENTO_EXITOSO, actor_id=REPARTIDOR_1, ubicacion_id=UBICACION))
    assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (C.DESTINATARIO, None)


def test_custodia_troncal_sin_id() -> None:
    r = aplicar(proy(E.GUIA_CREADA), ev(T.TRANSFERENCIA, actor_id=REPARTIDOR_1))
    assert (r.proyeccion.estado, r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (
        E.EN_TRANSITO_A_LUCG,
        C.VEHICULO_TRONCAL,
        None,
    )


# --- Conflictos del conector (D-12)

CONFLICTOS = [
    (E.ENTREGADO, T.IMILE_ENTREGA),
    (E.SINIESTRADO, T.IMILE_ENTREGA),
    (E.RECIBIDO_BODEGA, T.IMILE_LLEGADA),
    (E.GUIA_CREADA, T.IMILE_LLEGADA),  # D-10 de 1.2: conflicto hasta la fase 2.3
]


@pytest.mark.parametrize(("desde", "tipo"), CONFLICTOS)
def test_conflicto_conector_no_cambia_y_marca(desde: EstadoOperativo, tipo: TipoEvento) -> None:
    p = proy(desde, marcas=frozenset({MARCA_SIN_LLEGADA}))
    r = aplicar(p, ev(tipo, A.CONECTOR))
    assert r.proyeccion == proy(desde, marcas=frozenset({MARCA_SIN_LLEGADA, MARCA_CONFLICTO}))
    assert isinstance(r.conflicto, str)
    assert tipo.value in r.conflicto and desde.value in r.conflicto


def test_conflicto_repetido_no_duplica_marca() -> None:
    p = proy(E.ENTREGADO)
    una = aplicar(p, ev(T.IMILE_ENTREGA, A.CONECTOR)).proyeccion
    dos = aplicar(una, ev(T.IMILE_ENTREGA, A.CONECTOR))
    assert dos.proyeccion == una
    assert dos.proyeccion.marcas == frozenset({MARCA_CONFLICTO})
    assert dos.conflicto is not None


# --- Transiciones inválidas (D-05, R14)


def _assert_transicion_invalida(exc: pytest.ExceptionInfo[ErrorDominio]) -> None:
    assert isinstance(exc.value, TransicionInvalida)
    assert exc.value.codigo == "TRANSICION_INVALIDA"
    assert exc.value.status == 409


def test_intento_exitoso_desde_bodega_es_invalido() -> None:
    with pytest.raises(ErrorDominio) as exc:
        aplicar(proy(E.RECIBIDO_BODEGA), ev(T.INTENTO_EXITOSO))
    _assert_transicion_invalida(exc)
    assert "RECIBIDO_BODEGA" in exc.value.detalle and "INTENTO_EXITOSO" in exc.value.detalle


def test_clasificado_sobre_terminal_es_invalido() -> None:
    with pytest.raises(ErrorDominio) as exc:
        aplicar(proy(E.ENTREGADO), ev(T.CLASIFICADO))
    _assert_transicion_invalida(exc)


def test_sistema_no_permitido_es_invalido() -> None:
    with pytest.raises(ErrorDominio) as exc:
        aplicar(proy(E.RECIBIDO_BODEGA), ev(T.CLASIFICADO, A.SISTEMA))
    _assert_transicion_invalida(exc)


def test_cargo_generado_por_usuario_es_invalido() -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(proy(E.SINIESTRADO), ev(T.CARGO_GENERADO, A.USUARIO))


CASOS_TERMINALES = [
    (t, tipo)
    for t in sorted(TERMINALES)
    for tipo in TipoEvento
    if tipo is not T.CORRECCION and (tipo, A.USUARIO) not in EVENTOS_SIN_CAMBIO
]


@pytest.mark.parametrize(("terminal", "tipo"), CASOS_TERMINALES)
def test_terminal_solo_sale_por_correccion(terminal: EstadoOperativo, tipo: TipoEvento) -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(proy(terminal), ev(tipo, payload={"incluye_recogida": True}))


def test_evento_usuario_sobre_nuevo_es_invalido() -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(inicial(None), ev(T.CLASIFICADO))


# --- CORRECCION (D-09, R14)


def test_correccion_sale_de_terminal_sin_revalidar() -> None:
    p = proy(E.ENTREGADO, C.DESTINATARIO, None, marcas=frozenset({MARCA_SIN_LLEGADA}))
    r = aplicar(p, corr("EN_RUTA"))
    assert r.proyeccion.estado is E.EN_RUTA
    assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (C.DESTINATARIO, None)
    assert r.proyeccion.marcas == p.marcas
    assert r.conflicto is None


def test_correccion_fija_custodia_del_payload() -> None:
    e = corr("EN_RUTA", custodia={"tipo": "REPARTIDOR", "id": str(REPARTIDOR_2)})
    r = aplicar(proy(E.ENTREGADO, C.DESTINATARIO, None), e)
    assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (C.REPARTIDOR, REPARTIDOR_2)


@pytest.mark.parametrize(
    "payload",
    [
        {"estado_destino": "EN_RUTA"},
        {"estado_destino": "EN_RUTA", "motivo": ""},
        {"estado_destino": "EN_RUTA", "motivo": "   "},
        {"estado_destino": "VOLANDO", "motivo": "estado inventado"},
        {"estado_destino": "EN_RUTA", "motivo": "x", "custodia": {"tipo": "NAVE"}},
        {"estado_destino": "EN_RUTA", "motivo": "x", "custodia": {"tipo": "REPARTIDOR", "id": "no-uuid"}},
        {"estado_destino": "EN_RUTA", "motivo": "x", "custodia": "REPARTIDOR"},
        {"estado_destino": "EN_RUTA", "motivo": "x", "corrige_evento_id": "no-uuid"},
    ],
)
def test_correccion_mal_formada(payload: dict[str, Any]) -> None:
    with pytest.raises(ErrorDominio) as exc:
        aplicar(proy(E.ENTREGADO), ev(T.CORRECCION, payload=payload))
    assert isinstance(exc.value, CorreccionInvalida)
    assert (exc.value.codigo, exc.value.status) == ("CORRECCION_INVALIDA", 422)


def test_leer_correccion_completa() -> None:
    corrige = uuid.uuid4()
    c = leer_correccion(
        {
            "estado_destino": "DISPONIBLE_ASIGNACION",
            "motivo": "  se escaneó la guía equivocada ",
            "custodia": {"tipo": "BODEGA", "id": str(UBICACION)},
            "corrige_evento_id": str(corrige),
        }
    )
    assert c.estado_destino is E.DISPONIBLE_ASIGNACION
    assert (c.custodia_tipo, c.custodia_id) == (C.BODEGA, UBICACION)
    assert c.motivo == "se escaneó la guía equivocada"
    assert c.corrige_evento_id == corrige


def test_leer_correccion_minima() -> None:
    c = leer_correccion({"estado_destino": "EN_RUTA", "motivo": "m"})
    assert (c.custodia_tipo, c.custodia_id, c.corrige_evento_id) == (None, None, None)


def test_correccion_sobre_envio_inexistente_es_invalida() -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(inicial(None), corr("GUIA_CREADA"))


@pytest.mark.parametrize("actor", [A.CONECTOR, A.SISTEMA])
def test_correccion_solo_por_usuario(actor: ActorTipo) -> None:
    e = ev(T.CORRECCION, actor, payload={"estado_destino": "EN_RUTA", "motivo": "m"})
    with pytest.raises(TransicionInvalida):
        aplicar(proy(E.ENTREGADO), e)


# --- Eventos sin cambio de estado y recaudo (D-15)


def test_recaudo_no_aplica_rechaza_cobro() -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(proy(E.EN_RUTA), ev(T.RECAUDO_COBRADO))


def test_recaudo_secuencia_completa() -> None:
    p = proy(E.ENTREGADO, recaudo=R.PENDIENTE)
    for tipo, esperado in [
        (T.RECAUDO_COBRADO, R.COBRADO),
        (T.RECAUDO_LEGALIZADO, R.LEGALIZADO),
        (T.RECAUDO_GIRADO, R.GIRADO),
    ]:
        r = aplicar(p, ev(tipo))
        assert r.proyeccion.estado_recaudo is esperado
        assert r.proyeccion.estado is E.ENTREGADO
        assert r.proyeccion.custodia_tipo is p.custodia_tipo
        p = r.proyeccion


def test_recaudo_no_salta_pasos() -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(proy(E.ENTREGADO, recaudo=R.PENDIENTE), ev(T.RECAUDO_GIRADO))


def test_recaudo_no_se_repite() -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(proy(E.ENTREGADO, recaudo=R.COBRADO), ev(T.RECAUDO_COBRADO))


def test_cargo_generado_sobre_siniestrado_no_cambia() -> None:
    p = proy(E.SINIESTRADO, C.NINGUNA, None)
    r = aplicar(p, ev(T.CARGO_GENERADO, A.SISTEMA))
    assert r == Aplicacion(p, None)


def test_transferencia_entre_repartidores() -> None:
    p = proy(E.EN_PODER_REPARTIDOR, C.REPARTIDOR, REPARTIDOR_1)
    e = ev(T.TRANSFERENCIA, payload={"custodia_id": str(REPARTIDOR_2)}, actor_id=REPARTIDOR_2)
    r = aplicar(p, e)
    assert r.proyeccion.estado is E.EN_PODER_REPARTIDOR
    assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (C.REPARTIDOR, REPARTIDOR_2)


def test_transferencia_en_ruta_es_invalida() -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(proy(E.EN_RUTA, C.REPARTIDOR, REPARTIDOR_1), ev(T.TRANSFERENCIA))


def test_recepcion_cerrada_en_bodega_no_cambia() -> None:
    p = proy(E.RECIBIDO_BODEGA, C.BODEGA, UBICACION)
    assert aplicar(p, ev(T.RECEPCION_CERRADA)) == Aplicacion(p, None)


def test_recepcion_cerrada_en_ruta_es_invalida() -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(proy(E.EN_RUTA), ev(T.RECEPCION_CERRADA))


# --- Facturación (D-15)


def test_facturable_al_recibir_si_el_contrato_lo_dice() -> None:
    r = aplicar(inicial(None), ev(T.IMILE_LLEGADA, A.CONECTOR), evento_facturable="RECIBIDO_BODEGA")
    assert r.proyeccion.estado_facturacion is F.FACTURABLE


def test_facturable_por_defecto_al_entregar() -> None:
    p = aplicar(inicial(None), ev(T.IMILE_LLEGADA, A.CONECTOR)).proyeccion
    assert p.estado_facturacion is F.NO_FACTURABLE
    p = aplicar(p, ev(T.IMILE_ENTREGA, A.CONECTOR)).proyeccion
    assert p.estado_facturacion is F.FACTURABLE


def test_correccion_hacia_entregado_factura() -> None:
    r = aplicar(proy(E.EN_RUTA), corr("ENTREGADO"))
    assert r.proyeccion.estado_facturacion is F.FACTURABLE


def test_facturable_es_pegajoso() -> None:
    r = aplicar(proy(E.ENTREGADO, facturacion=F.FACTURABLE), corr("EN_RUTA"))
    assert r.proyeccion.estado_facturacion is F.FACTURABLE


def test_prefacturado_no_retrocede() -> None:
    r = aplicar(proy(E.EN_RUTA, facturacion=F.PREFACTURADO), ev(T.INTENTO_EXITOSO))
    assert r.proyeccion.estado_facturacion is F.PREFACTURADO


# --- derivar_estado (D-01, D-03)


def _ciclo_imile() -> list[EventoAplicable]:
    return [
        ev(T.IMILE_LLEGADA, A.CONECTOR),
        ev(T.IMILE_ENTREGA, A.CONECTOR),
        ev(T.RECAUDO_COBRADO),
        ev(T.IMILE_ENTREGA, A.CONECTOR),
    ]


def test_derivar_sin_eventos_es_inicial() -> None:
    assert derivar_estado([], monto_recaudo=Decimal("1000")) == inicial(Decimal("1000"))


def test_derivar_es_el_fold_de_aplicar() -> None:
    eventos = _ciclo_imile()
    p = inicial(Decimal("1000"))
    for e in eventos:
        p = aplicar(p, e).proyeccion
    assert derivar_estado(eventos, monto_recaudo=Decimal("1000")) == p
    assert p == Proyeccion(
        E.ENTREGADO, C.DESTINATARIO, None, R.COBRADO, F.FACTURABLE, frozenset({MARCA_CONFLICTO})
    )


def test_derivar_ordena_por_hora_servidor() -> None:
    eventos = _ciclo_imile()
    desordenados = [eventos[2], eventos[0], eventos[3], eventos[1]]
    assert derivar_estado(desordenados, monto_recaudo=Decimal("1000")) == derivar_estado(
        eventos, monto_recaudo=Decimal("1000")
    )


def test_derivar_desempata_por_id() -> None:
    hora = BASE + timedelta(days=1)
    llegada = ev(T.IMILE_LLEGADA, A.CONECTOR, hora=BASE)
    a_ruta = {"estado_destino": "EN_RUTA", "motivo": "x"}
    correccion_primero = [
        llegada,
        ev(T.IMILE_ENTREGA, A.CONECTOR, hora=hora, id=uuid.UUID(int=2)),
        ev(T.CORRECCION, payload=a_ruta, hora=hora, id=uuid.UUID(int=1)),
    ]
    entrega_primero = [
        llegada,
        ev(T.IMILE_ENTREGA, A.CONECTOR, hora=hora, id=uuid.UUID(int=1)),
        ev(T.CORRECCION, payload=a_ruta, hora=hora, id=uuid.UUID(int=2)),
    ]
    assert derivar_estado(correccion_primero, monto_recaudo=None).estado is E.ENTREGADO
    assert derivar_estado(entrega_primero, monto_recaudo=None).estado is E.EN_RUTA


def test_derivar_llegada_y_entrega_en_cualquier_orden() -> None:
    """D-09 de 1.2: importar entregas antes que llegadas termina igual que en el orden natural."""
    hora = BASE + timedelta(days=1)
    llegada_primero = [
        ev(T.IMILE_ENTREGA, A.CONECTOR, hora=hora, id=uuid.UUID(int=2)),
        ev(T.IMILE_LLEGADA, A.CONECTOR, hora=hora, id=uuid.UUID(int=1)),
    ]
    entrega_primero = [
        ev(T.IMILE_ENTREGA, A.CONECTOR, hora=hora, id=uuid.UUID(int=1)),
        ev(T.IMILE_LLEGADA, A.CONECTOR, hora=hora, id=uuid.UUID(int=2)),
    ]
    a = derivar_estado(llegada_primero, monto_recaudo=None)
    b = derivar_estado(entrega_primero, monto_recaudo=None)
    assert (a.estado, a.marcas) == (b.estado, b.marcas) == (E.ENTREGADO, frozenset())


def test_derivar_no_tolera_usuario_tras_terminal() -> None:
    eventos = [ev(T.IMILE_ENTREGA, A.CONECTOR), ev(T.CLASIFICADO)]
    with pytest.raises(TransicionInvalida):
        derivar_estado(eventos, monto_recaudo=None)


def test_derivar_conector_tras_terminal_solo_marca() -> None:
    eventos = [ev(T.IMILE_LLEGADA, A.CONECTOR), ev(T.SINIESTRO), ev(T.IMILE_ENTREGA, A.CONECTOR)]
    p = derivar_estado(eventos, monto_recaudo=None)
    assert (p.estado, p.custodia_tipo, p.marcas) == (E.SINIESTRADO, C.NINGUNA, frozenset({MARCA_CONFLICTO}))


def test_derivar_respeta_evento_facturable() -> None:
    eventos = [ev(T.IMILE_LLEGADA, A.CONECTOR)]
    assert derivar_estado(eventos, monto_recaudo=None).estado_facturacion is F.NO_FACTURABLE
    p = derivar_estado(eventos, monto_recaudo=None, evento_facturable="RECIBIDO_BODEGA")
    assert p.estado_facturacion is F.FACTURABLE


# --- Errores del módulo


def test_errores_tipados() -> None:
    eid = uuid.uuid4()
    casos: list[tuple[ErrorDominio, str, int]] = [
        (TransicionInvalida(None, T.CLASIFICADO, A.USUARIO), "TRANSICION_INVALIDA", 409),
        (EventoIdReutilizado(eid), "EVENTO_ID_REUTILIZADO", 422),
        (EnvioNoEncontrado(eid), "ENVIO_NO_ENCONTRADO", 404),
        (CorreccionSinPermiso(), "CORRECCION_SIN_PERMISO", 403),
        (CorreccionInvalida("falta motivo"), "CORRECCION_INVALIDA", 422),
        (EventoSinPermiso(T.CLASIFICADO), "EVENTO_SIN_PERMISO", 403),
        (CustodioInvalido("el repartidor debe ser el actor"), "CUSTODIO_INVALIDO", 422),
        (BultoNoEncontrado(), "BULTO_NO_ENCONTRADO", 422),
    ]
    for err, codigo, status in casos:
        assert isinstance(err, ErrorDominio)
        assert (err.codigo, err.status) == (codigo, status)
        assert err.detalle
    assert "(nuevo)" in casos[0][0].detalle
    assert str(eid) in casos[1][0].detalle


def test_conector_sin_fila_sobre_envio_nuevo_es_invalido() -> None:
    """Sin envío no hay proyección que marcar: no se devuelve un estado None con la marca de conflicto."""
    with pytest.raises(TransicionInvalida):
        aplicar(inicial(None), ev(T.RECAUDO_COBRADO, A.CONECTOR))


def test_custodia_id_mal_formado_es_payload_invalido() -> None:
    p = proy(EstadoOperativo.EN_PODER_REPARTIDOR)
    with pytest.raises(PayloadInvalido):
        aplicar(p, ev(T.TRANSFERENCIA, A.USUARIO, payload={"custodia_id": "abc"}))


# --- CORRECCION sin estado_destino (Pitfall 3, A8)


def test_correccion_sin_destino_no_cambia() -> None:
    p = proy(E.ENTREGADO, C.DESTINATARIO, None)
    r = aplicar(p, ev(T.CORRECCION, payload={"motivo": "reverso de cargo"}), evento_facturable="ENTREGADO")
    assert r == Aplicacion(p, None)


def test_correccion_sin_destino_con_custodia_solo_mueve_custodia() -> None:
    e = ev(T.CORRECCION, payload={"motivo": "m", "custodia": {"tipo": "BODEGA", "id": str(UBICACION)}})
    r = aplicar(proy(E.DEVUELTO_BODEGA), e)
    assert (r.proyeccion.estado, r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (
        E.DEVUELTO_BODEGA,
        C.BODEGA,
        UBICACION,
    )


def test_leer_correccion_sin_destino() -> None:
    assert leer_correccion({"motivo": "reverso"}).estado_destino is None


@pytest.mark.parametrize("actor", [A.CONECTOR, A.SISTEMA])
def test_correccion_sin_destino_sigue_siendo_de_usuario(actor: ActorTipo) -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(proy(E.ENTREGADO), ev(T.CORRECCION, actor, payload={"motivo": "m"}))


# --- Envío por bultos (D-01..D-05, ADR-023)

B1 = uuid.UUID(int=301)
B2 = uuid.UUID(int=302)
B_AJENO = uuid.UUID(int=399)


def envio(
    *estados: EstadoOperativo | None,
    custodia: TipoCustodia = C.BODEGA,
    custodia_id: uuid.UUID | None = UBICACION,
    recaudo: EstadoRecaudo = R.NO_APLICA,
) -> ProyeccionEnvio:
    """Envío con un bulto por estado: códigos B-1, B-2… e ids B1, B2…"""
    bultos = tuple(
        EstadoBulto(uuid.UUID(int=301 + i), f"B-{i + 1}", e, custodia, custodia_id)
        for i, e in enumerate(estados)
    )
    return ProyeccionEnvio(bultos, recaudo, F.NO_FACTURABLE, frozenset())


def _estados(p: ProyeccionEnvio) -> list[EstadoOperativo | None]:
    return [b.estado for b in p.bultos]


def test_inicial_envio_ordena_por_codigo_e_id() -> None:
    p = inicial_envio([(B2, "B-2"), (B1, "B-1")], Decimal("1000"))
    assert [b.id for b in p.bultos] == [B1, B2]
    assert p.estado is None and p.estado_recaudo is R.PENDIENTE
    assert p.como_proyeccion() == inicial(Decimal("1000"))


def test_inicial_envio_sin_bultos_falla() -> None:
    with pytest.raises(ValueError):
        inicial_envio([], None)


def test_evento_sin_bulto_aplica_a_todos() -> None:
    r = aplicar_envio(envio(E.RECIBIDO_BODEGA, E.RECIBIDO_BODEGA), ev(T.CLASIFICADO))
    assert _estados(r.proyeccion) == [E.DISPONIBLE_ASIGNACION, E.DISPONIBLE_ASIGNACION]
    assert r.afectados == (B1, B2)
    assert r.proyeccion.estado is E.DISPONIBLE_ASIGNACION
    assert r.conflicto is None


def test_evento_dirigido_completa_la_recepcion() -> None:
    p = envio(E.RECIBIDO_BODEGA, E.GUIA_CREADA)
    assert p.estado is E.CON_DIFERENCIA_RECEPCION
    e = ev(T.RECEPCION_ESCANEO, actor_id=REPARTIDOR_1, ubicacion_id=UBICACION, bulto_id=B2)
    r = aplicar_envio(p, e)
    assert _estados(r.proyeccion) == [E.RECIBIDO_BODEGA, E.RECIBIDO_BODEGA]
    assert r.afectados == (B2,)
    assert dict(r.previos) == {B2: p.bultos[1]}
    assert r.proyeccion.estado is E.RECIBIDO_BODEGA


def test_evento_sin_bulto_solo_donde_es_valido() -> None:
    """D-03: el bulto que no admite el evento queda igual; el envío queda ENTREGADO_PARCIAL (A2)."""
    p = envio(E.EN_RUTA, E.DISPONIBLE_ASIGNACION)
    r = aplicar_envio(p, ev(T.INTENTO_EXITOSO))
    assert _estados(r.proyeccion) == [E.ENTREGADO, E.DISPONIBLE_ASIGNACION]
    assert r.proyeccion.bultos[1] == p.bultos[1]
    assert r.afectados == (B1,)
    assert r.proyeccion.estado is E.ENTREGADO_PARCIAL
    assert r.proyeccion.estado_facturacion is F.NO_FACTURABLE  # se factura por el agregado


def test_ningun_bulto_admite_el_evento() -> None:
    with pytest.raises(TransicionInvalida) as exc:
        aplicar_envio(envio(E.ENTREGADO, E.ENTREGADO), ev(T.INTENTO_EXITOSO))
    assert exc.value.desde is E.ENTREGADO


def test_ninguno_admite_informa_el_estado_agregado() -> None:
    with pytest.raises(TransicionInvalida) as exc:
        aplicar_envio(envio(E.ENTREGADO, E.SINIESTRADO), ev(T.CLASIFICADO))
    assert exc.value.desde is E.SINIESTRADO


def test_evento_dirigido_invalido_se_rechaza() -> None:
    with pytest.raises(TransicionInvalida):
        aplicar_envio(envio(E.EN_RUTA, E.DISPONIBLE_ASIGNACION), ev(T.INTENTO_EXITOSO, bulto_id=B2))


def test_conector_sin_conflicto_si_un_bulto_lo_admite() -> None:
    """Pitfall 2: el bulto ya entregado no marca conflicto si el otro admite la entrega."""
    r = aplicar_envio(envio(E.ENTREGADO, E.EN_RUTA), ev(T.IMILE_ENTREGA, A.CONECTOR))
    assert _estados(r.proyeccion) == [E.ENTREGADO, E.ENTREGADO]
    assert MARCA_CONFLICTO not in r.proyeccion.marcas
    assert r.conflicto is None
    assert r.afectados == (B2,)


def test_conector_en_conflicto_si_ningun_bulto_lo_admite() -> None:
    p = envio(E.ENTREGADO, E.ENTREGADO)
    r = aplicar_envio(p, ev(T.IMILE_ENTREGA, A.CONECTOR))
    assert r.proyeccion.bultos == p.bultos
    assert r.proyeccion.marcas == frozenset({MARCA_CONFLICTO})
    assert r.conflicto is not None and "ENTREGADO" in r.conflicto
    assert r.afectados == ()


def test_siniestro_por_bulto_y_por_agregacion() -> None:
    """D-04: el envío queda SINIESTRADO solo cuando todos sus bultos lo están."""
    p = envio(E.EN_RUTA, E.EN_RUTA)
    uno = aplicar_envio(p, ev(T.SINIESTRO, bulto_id=B1)).proyeccion
    assert _estados(uno) == [E.SINIESTRADO, E.EN_RUTA]
    assert uno.estado is E.EN_RUTA
    dos = aplicar_envio(uno, ev(T.SINIESTRO, bulto_id=B2)).proyeccion
    assert dos.estado is E.SINIESTRADO
    assert (dos.custodia_tipo, dos.custodia_id) == (C.NINGUNA, None)


def test_correccion_dirigida_solo_cambia_su_bulto() -> None:
    p = envio(E.ENTREGADO, E.ENTREGADO)
    e = ev(T.CORRECCION, payload={"estado_destino": "EN_RUTA", "motivo": "m"}, bulto_id=B2)
    r = aplicar_envio(p, e)
    assert _estados(r.proyeccion) == [E.ENTREGADO, E.EN_RUTA]
    assert r.proyeccion.estado is E.ENTREGADO_PARCIAL


def test_correccion_sin_destino_no_aplana_los_bultos() -> None:
    """Pitfall 3: el reverso de cargo sin bulto_id no lleva todos los bultos al estado agregado."""
    p = envio(E.ENTREGADO, E.EN_RUTA)
    r = aplicar_envio(p, ev(T.CORRECCION, payload={"motivo": "reverso de cargo"}))
    assert r.proyeccion == p
    assert r.afectados == (B1, B2)
    assert dict(r.previos) == {b.id: b for b in r.proyeccion.bultos}


@pytest.mark.parametrize(("tipo", "actor"), [(T.RECAUDO_COBRADO, A.USUARIO), (T.CARGO_GENERADO, A.SISTEMA)])
def test_eventos_del_envio_no_admiten_bulto(tipo: TipoEvento, actor: ActorTipo) -> None:
    with pytest.raises(PayloadInvalido):
        aplicar_envio(envio(E.ENTREGADO, E.EN_RUTA, recaudo=R.PENDIENTE), ev(tipo, actor, bulto_id=B1))


def test_recaudo_del_envio_no_toca_bultos() -> None:
    p = envio(E.ENTREGADO, E.EN_RUTA, recaudo=R.PENDIENTE)
    r = aplicar_envio(p, ev(T.RECAUDO_COBRADO))
    assert r.proyeccion == replace(p, estado_recaudo=R.COBRADO)
    assert r.afectados == ()


def test_cargo_del_envio_no_toca_bultos() -> None:
    p = envio(E.SINIESTRADO, E.SINIESTRADO, custodia=C.NINGUNA, custodia_id=None)
    assert aplicar_envio(p, ev(T.CARGO_GENERADO, A.SISTEMA)).proyeccion == p


def test_bulto_ajeno_no_se_encuentra() -> None:
    with pytest.raises(BultoNoEncontrado):
        aplicar_envio(envio(E.RECIBIDO_BODEGA, E.RECIBIDO_BODEGA), ev(T.CLASIFICADO, bulto_id=B_AJENO))


def test_bulto_en_el_primer_evento_es_invalido() -> None:
    p = inicial_envio([(B1, "B-1"), (B2, "B-2")], None)
    with pytest.raises(PayloadInvalido):
        aplicar_envio(p, ev(T.ENVIO_CREADO, bulto_id=B1))


def test_primer_evento_crea_todos_los_bultos() -> None:
    p = inicial_envio([(B1, "B-1"), (B2, "B-2")], None)
    r = aplicar_envio(p, ev(T.IMILE_LLEGADA, A.CONECTOR, ubicacion_id=UBICACION))
    assert _estados(r.proyeccion) == [E.RECIBIDO_BODEGA, E.RECIBIDO_BODEGA]
    assert r.completa_llegada is True
    assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (C.BODEGA, UBICACION)


def test_custodia_del_envio_es_la_del_representante() -> None:
    p = envio(E.EN_PODER_REPARTIDOR, E.ASIGNADO)
    r = aplicar_envio(p, ev(T.CUSTODIA_REPARTIDOR, actor_id=REPARTIDOR_1, bulto_id=B2))
    assert (r.proyeccion.bultos[1].custodia_tipo, r.proyeccion.bultos[1].custodia_id) == (
        C.REPARTIDOR,
        REPARTIDOR_1,
    )
    assert r.proyeccion.estado is E.EN_PODER_REPARTIDOR
    assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (C.BODEGA, UBICACION)  # B-1 representa


def test_custodia_repartidor_por_envio_deriva_el_custodio_guardado() -> None:
    """WR-02: por envío también es total; D-12 lo exige el servicio (test_custodia.py)."""
    e = ev(T.CUSTODIA_REPARTIDOR, payload={"custodia_id": str(REPARTIDOR_2)}, actor_id=REPARTIDOR_1)
    r = aplicar_envio(envio(E.ASIGNADO, E.ASIGNADO), e)
    assert {(b.custodia_tipo, b.custodia_id) for b in r.proyeccion.bultos} == {(C.REPARTIDOR, REPARTIDOR_2)}


def test_facturacion_por_el_agregado() -> None:
    r = aplicar_envio(envio(E.EN_RUTA, E.ENTREGADO), ev(T.INTENTO_EXITOSO))
    assert r.proyeccion.estado is E.ENTREGADO
    assert r.proyeccion.estado_facturacion is F.FACTURABLE


# --- Recepción de 2.3: cierre con bultos por recibir (D-11) y primera recepción (D-14)


def _recepcion(bulto_id: uuid.UUID | None = None) -> EventoAplicable:
    return ev(T.RECEPCION_ESCANEO, actor_id=REPARTIDOR_1, ubicacion_id=UBICACION, bulto_id=bulto_id)


def test_recepcion_cerrada_con_bultos_por_recibir_no_cambia() -> None:
    p = envio(E.GUIA_CREADA, custodia=C.ALIADO, custodia_id=None)
    r = aplicar_envio(p, ev(T.RECEPCION_CERRADA))
    assert r.proyeccion == p and r.conflicto is None
    assert r.afectados == (B1,) and r.completa_llegada is False


def test_recepcion_cerrada_con_faltantes_solo_admite_estados_de_recepcion() -> None:
    """Un envío parcial (A3) se cierra; los bultos no escaneados siguen GUIA_CREADA (D-10)."""
    p = envio(E.RECIBIDO_BODEGA, E.GUIA_CREADA)
    r = aplicar_envio(p, ev(T.RECEPCION_CERRADA))
    assert r.proyeccion == p and r.proyeccion.estado is E.CON_DIFERENCIA_RECEPCION
    assert r.afectados == (B1, B2)


def test_primera_recepcion_completa_la_llegada_y_las_siguientes_no() -> None:
    b3 = uuid.UUID(int=303)
    p = envio(E.GUIA_CREADA, E.GUIA_CREADA, E.GUIA_CREADA, custodia=C.ALIADO, custodia_id=None)
    completas = []
    for bulto in (B1, B2, b3):
        r = aplicar_envio(p, _recepcion(bulto))
        completas.append(r.completa_llegada)
        p = r.proyeccion
    assert completas == [True, False, False]
    assert p.estado is E.RECIBIDO_BODEGA


def test_recepcion_sin_bulto_de_un_envio_por_recibir_completa_la_llegada() -> None:
    p = envio(E.PENDIENTE_RECOGIDA, E.EN_TRANSITO_A_LUCG, custodia=C.REMITENTE, custodia_id=None)
    assert aplicar_envio(p, _recepcion()).completa_llegada is True


def test_recepcion_con_un_bulto_ya_recibido_no_completa_la_llegada() -> None:
    """Un bulto ya salió de por recibir (p. ej. por una CORRECCION): el plazo ya se fijó."""
    p = envio(E.RECIBIDO_BODEGA, E.GUIA_CREADA)
    assert aplicar_envio(p, _recepcion(B2)).completa_llegada is False


def test_recepcion_rechazada_no_completa_nada() -> None:
    with pytest.raises(TransicionInvalida):
        aplicar_envio(envio(E.RECIBIDO_BODEGA), _recepcion())


def test_llegada_imile_que_crea_el_envio_sigue_completando_la_llegada() -> None:
    p = inicial_envio([(B1, "B-1"), (B2, "B-2")], None)
    r = aplicar_envio(p, ev(T.IMILE_LLEGADA, A.CONECTOR, ubicacion_id=UBICACION))
    assert r.completa_llegada is True and r.proyeccion.estado is E.RECIBIDO_BODEGA


def test_llegada_imile_sobre_guia_creada_sigue_en_conflicto() -> None:
    """D-03 de 2.3: defensa; la importación de relaciones rechaza cuentas con conector IMILE."""
    p = envio(E.GUIA_CREADA, custodia=C.ALIADO, custodia_id=None)
    r = aplicar_envio(p, ev(T.IMILE_LLEGADA, A.CONECTOR, ubicacion_id=UBICACION))
    assert r.conflicto is not None and r.completa_llegada is False
    assert _estados(r.proyeccion) == [E.GUIA_CREADA] and MARCA_CONFLICTO in r.proyeccion.marcas


def test_derivar_envio_es_el_fold_de_aplicar_envio() -> None:
    bultos = [(B1, "B-1"), (B2, "B-2")]
    eventos = [
        ev(T.IMILE_LLEGADA, A.CONECTOR, ubicacion_id=UBICACION),
        ev(T.CLASIFICADO),
        ev(T.SINIESTRO, bulto_id=B1),
    ]
    p = inicial_envio(bultos, None)
    for e in eventos:
        p = aplicar_envio(p, e).proyeccion
    assert derivar_envio(bultos, list(reversed(eventos)), monto_recaudo=None) == p
    assert _estados(p) == [E.SINIESTRADO, E.DISPONIBLE_ASIGNACION]


# --- Regresión: con un bulto, derivar_envio == derivar_estado (D-05, todo IMILE)

_TIPOS_ACTORES = [(t, a) for t in TipoEvento for a in ActorTipo]
_PAYLOADS = st.sampled_from(
    [
        {},
        {"incluye_recogida": True},
        {"fuera_cobertura": True},
        {"estado_destino": "EN_RUTA", "motivo": "m"},
        {"estado_destino": "ENTREGADO", "motivo": "m", "custodia": {"tipo": "DESTINATARIO"}},
        {"motivo": "reverso de cargo"},
    ]
)
_PASOS = st.lists(st.tuples(st.sampled_from(_TIPOS_ACTORES), _PAYLOADS), min_size=1, max_size=10)
_PRIMEROS = st.sampled_from(
    [(T.IMILE_LLEGADA, A.CONECTOR), (T.IMILE_ENTREGA, A.CONECTOR), (T.ENVIO_CREADO, A.USUARIO)]
)


def _resultado(f: Callable[[], Proyeccion]) -> Proyeccion | tuple[type[ErrorDominio], str]:
    try:
        return f()
    except ErrorDominio as err:
        return (type(err), err.codigo)


@settings(max_examples=300, deadline=None)
@given(
    primero=_PRIMEROS,
    pasos=_PASOS,
    monto=st.sampled_from([None, Decimal("45000")]),
    facturable=st.sampled_from(["ENTREGADO", "RECIBIDO_BODEGA", "EN_RUTA"]),
)
def test_un_bulto_deriva_igual_que_antes(
    primero: tuple[TipoEvento, ActorTipo],
    pasos: list[tuple[tuple[TipoEvento, ActorTipo], dict[str, Any]]],
    monto: Decimal | None,
    facturable: str,
) -> None:
    eventos = [
        ev(t, a, payload=pl, actor_id=REPARTIDOR_1, ubicacion_id=UBICACION)
        for (t, a), pl in [(primero, {}), *pasos]
    ]
    antes = _resultado(lambda: derivar_estado(eventos, monto_recaudo=monto, evento_facturable=facturable))
    ahora = _resultado(
        lambda: derivar_envio(
            [(B1, "B-1")], eventos, monto_recaudo=monto, evento_facturable=facturable
        ).como_proyeccion()
    )
    assert ahora == antes


# --- Zona del envío (D-01, D-06, D-17; ADR-028 §1, §2)

Z1 = uuid.UUID(int=501)
Z2 = uuid.UUID(int=502)


def _con_zona(p: ProyeccionEnvio, zona: uuid.UUID | None) -> ProyeccionEnvio:
    return replace(p, zona_id=zona)


def test_zona_inicial_es_none() -> None:
    assert inicial_envio([(B1, "B-1")], None).zona_id is None


def test_zona_clasificado_con_zona_la_fija() -> None:
    r = aplicar_envio(envio(E.RECIBIDO_BODEGA), ev(T.CLASIFICADO, payload={"zona_id": str(Z1)}))
    assert (_estados(r.proyeccion), r.proyeccion.zona_id) == ([E.DISPONIBLE_ASIGNACION], Z1)


def test_zona_clasificado_sin_zona_no_la_cambia() -> None:
    r = aplicar_envio(envio(E.RECIBIDO_BODEGA), ev(T.CLASIFICADO))
    assert (_estados(r.proyeccion), r.proyeccion.zona_id) == ([E.DISPONIBLE_ASIGNACION], None)
    r2 = aplicar_envio(_con_zona(envio(E.RECIBIDO_BODEGA), Z1), ev(T.CLASIFICADO))
    assert r2.proyeccion.zona_id == Z1


def test_zona_se_conserva_con_eventos_sin_zona() -> None:
    p = _con_zona(envio(E.GUIA_CREADA), Z1)
    r = aplicar_envio(p, ev(T.RECEPCION_ESCANEO, ubicacion_id=UBICACION))
    assert (_estados(r.proyeccion), r.proyeccion.zona_id) == ([E.RECIBIDO_BODEGA], Z1)


def test_zona_ignorada_en_eventos_que_no_la_llevan() -> None:
    """Solo CLASIFICADO, DESBLOQUEADO y CORRECCION llevan zona: un `zona_id` en otro payload no cuenta."""
    p = _con_zona(envio(E.RECIBIDO_BODEGA), Z1)
    r = aplicar_envio(p, ev(T.BLOQUEADO, payload={"zona_id": str(Z2), "motivo": "x"}))
    assert (_estados(r.proyeccion), r.proyeccion.zona_id) == ([E.BLOQUEADO_BODEGA], Z1)


def test_zona_desbloqueado_con_zona_la_fija() -> None:
    r = aplicar_envio(envio(E.BLOQUEADO_BODEGA), ev(T.DESBLOQUEADO, payload={"zona_id": str(Z1)}))
    assert (_estados(r.proyeccion), r.proyeccion.zona_id) == ([E.DISPONIBLE_ASIGNACION], Z1)


def test_zona_clasificado_no_admitido_no_la_cambia() -> None:
    """Un bulto ya disponible no admite el CLASIFICADO: dirigido a él se rechaza; sin bulto, solo cambia el
    que lo admite y la zona se aplica porque hubo al menos un admitido."""
    p = _con_zona(envio(E.DISPONIBLE_ASIGNACION, E.RECIBIDO_BODEGA), Z1)
    with pytest.raises(TransicionInvalida):
        aplicar_envio(p, ev(T.CLASIFICADO, payload={"zona_id": str(Z2)}, bulto_id=B1))
    r = aplicar_envio(p, ev(T.CLASIFICADO, payload={"zona_id": str(Z2)}))
    assert (r.afectados, r.proyeccion.zona_id) == ((B2,), Z2)


def test_zona_conflicto_del_conector_no_la_cambia() -> None:
    """La rama sin admitidos (conflicto del conector) conserva la zona anterior."""
    p = _con_zona(envio(E.EN_RUTA), Z1)
    r = aplicar_envio(p, ev(T.IMILE_LLEGADA, A.CONECTOR, payload={"zona_id": str(Z2)}))
    assert (r.conflicto is not None, r.proyeccion.zona_id) == (True, Z1)


def test_zona_clasificado_mal_formado_se_ignora_en_la_derivacion() -> None:
    """La validación es del servicio: re-derivar un evento guardado nunca falla por la zona (WR-02)."""
    r = aplicar_envio(_con_zona(envio(E.RECIBIDO_BODEGA), Z1), ev(T.CLASIFICADO, payload={"zona_id": "abc"}))
    assert (_estados(r.proyeccion), r.proyeccion.zona_id) == ([E.DISPONIBLE_ASIGNACION], Z1)


def test_zona_correccion_solo_de_zona() -> None:
    """D-06: una CORRECCION con zona y sin destino ni custodia cambia solo la zona."""
    p = _con_zona(envio(E.DISPONIBLE_ASIGNACION, E.DISPONIBLE_ASIGNACION, recaudo=R.PENDIENTE), Z1)
    p = replace(p, marcas=frozenset({MARCA_FUERA_COBERTURA}))
    r = aplicar_envio(p, ev(T.CORRECCION, payload={"motivo": "zona equivocada", "zona_id": str(Z2)}))
    assert r.proyeccion == replace(p, zona_id=Z2)


def test_zona_correccion_con_destino_y_zona() -> None:
    p = _con_zona(envio(E.DISPONIBLE_ASIGNACION), Z1)
    r = aplicar_envio(p, corr("RECIBIDO_BODEGA", zona_id=str(Z2)))
    assert (_estados(r.proyeccion), r.proyeccion.zona_id) == ([E.RECIBIDO_BODEGA], Z2)


def test_zona_correccion_sin_zona_la_conserva() -> None:
    p = _con_zona(envio(E.DISPONIBLE_ASIGNACION), Z1)
    assert aplicar_envio(p, corr("RECIBIDO_BODEGA")).proyeccion.zona_id == Z1


@pytest.mark.parametrize("zona", ["abc-secreto", 7, {"id": "xyz"}])
def test_zona_correccion_mal_formada_sin_valores(zona: Any) -> None:
    with pytest.raises(CorreccionInvalida) as exc:
        leer_correccion({"motivo": "m", "zona_id": zona})
    assert "zona_id" in exc.value.detalle
    assert str(zona) not in exc.value.detalle


def test_zona_leer_correccion() -> None:
    assert leer_correccion({"motivo": "m", "zona_id": str(Z1)}).zona_id == Z1
    assert leer_correccion({"motivo": "m"}).zona_id is None


def test_zona_no_cambia_con_eventos_del_envio() -> None:
    p = _con_zona(envio(E.DISPONIBLE_ASIGNACION, recaudo=R.PENDIENTE), Z1)
    assert aplicar_envio(p, ev(T.RECAUDO_COBRADO)).proyeccion.zona_id == Z1


def test_zona_rederivar_clasificado_sin_zona() -> None:
    """E2E-CUSTODIA-2-2: un CLASIFICADO guardado sin zona se deriva igual que antes, con zona None."""
    eventos = [ev(T.ENVIO_CREADO), ev(T.RECEPCION_ESCANEO, ubicacion_id=UBICACION), ev(T.CLASIFICADO)]
    p = derivar_envio([(B1, "B-1")], eventos, monto_recaudo=None)
    assert (p.estado, p.custodia_tipo, p.zona_id) == (E.DISPONIBLE_ASIGNACION, C.BODEGA, None)


def test_zona_derivar_toma_la_ultima() -> None:
    eventos = [
        ev(T.ENVIO_CREADO),
        ev(T.RECEPCION_ESCANEO, ubicacion_id=UBICACION),
        ev(T.CLASIFICADO, payload={"zona_id": str(Z1)}),
        ev(T.BLOQUEADO, payload={"motivo": "x"}),
        ev(T.DESBLOQUEADO, payload={"zona_id": str(Z2)}),
    ]
    p = derivar_envio([(B1, "B-1")], eventos, monto_recaudo=None)
    assert (p.estado, p.zona_id) == (E.DISPONIBLE_ASIGNACION, Z2)


# --- Hoja vigente del bulto (ADR-029 §2, fase 3.1) ---

H1 = uuid.UUID(int=601)
H2 = uuid.UUID(int=602)


def _hojas(p: ProyeccionEnvio) -> list[uuid.UUID | None]:
    return [b.hoja_ruta_id for b in p.bultos]


def _con_hoja(p: ProyeccionEnvio, hoja: uuid.UUID | None) -> ProyeccionEnvio:
    return replace(p, bultos=tuple(replace(b, hoja_ruta_id=hoja) for b in p.bultos))


def _en_hoja(hoja: uuid.UUID) -> dict[str, Any]:
    return {"hoja_ruta_id": str(hoja)}


def test_hoja_inicial_es_none() -> None:
    assert _hojas(inicial_envio([(B1, "B-1"), (B2, "B-2")], None)) == [None, None]


def test_hoja_asignado_la_fija() -> None:
    r = aplicar_envio(envio(E.DISPONIBLE_ASIGNACION), ev(T.ASIGNADO, payload=_en_hoja(H1)))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.ASIGNADO], [H1])


@pytest.mark.parametrize(
    "payload", [{}, {"hoja_ruta_id": None}, {"hoja_ruta_id": "no-es-uuid"}, {"hoja_ruta_id": 7}]
)
def test_hoja_asignado_sin_hoja_o_mal_formada_queda_none(payload: dict[str, Any]) -> None:
    """Tolerante (WR-02): un ASIGNADO guardado sin hoja o con un valor raro se deriva sin excepción."""
    r = aplicar_envio(envio(E.DISPONIBLE_ASIGNACION), ev(T.ASIGNADO, payload=payload))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.ASIGNADO], [None])


def test_hoja_custodia_repartidor_la_conserva() -> None:
    p = _con_hoja(envio(E.ASIGNADO), H1)
    r = aplicar_envio(p, ev(T.CUSTODIA_REPARTIDOR, actor_id=REPARTIDOR_1))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.EN_PODER_REPARTIDOR], [H1])


def test_hoja_transferencia_la_cambia_y_mueve_la_custodia() -> None:
    p = _con_hoja(envio(E.EN_PODER_REPARTIDOR, custodia=C.REPARTIDOR, custodia_id=REPARTIDOR_1), H1)
    r = aplicar_envio(p, ev(T.TRANSFERENCIA, actor_id=REPARTIDOR_2, payload=_en_hoja(H2)))
    b = r.proyeccion.bultos[0]
    assert (b.estado, b.custodia_tipo, b.custodia_id, b.hoja_ruta_id) == (
        E.EN_PODER_REPARTIDOR,
        C.REPARTIDOR,
        REPARTIDOR_2,
        H2,
    )


def test_hoja_transferencia_troncal_sin_hoja() -> None:
    """TRANSFERENCIA troncal desde GUIA_CREADA (H5): sin hoja en el payload, queda None."""
    r = aplicar_envio(envio(E.GUIA_CREADA), ev(T.TRANSFERENCIA))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.EN_TRANSITO_A_LUCG], [None])


def test_hoja_desasignado_la_limpia() -> None:
    r = aplicar_envio(_con_hoja(envio(E.ASIGNADO), H1), ev(T.DESASIGNADO, payload=_en_hoja(H1)))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.DISPONIBLE_ASIGNACION], [None])


@pytest.mark.parametrize("destino", [E.RECIBIDO_BODEGA, E.GUIA_CREADA])
def test_hoja_correccion_a_inventario_o_por_recibir_la_limpia(destino: EstadoOperativo) -> None:
    r = aplicar_envio(_con_hoja(envio(E.ASIGNADO), H1), corr(destino.value))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([destino], [None])


@pytest.mark.parametrize("destino", [E.ASIGNADO, E.EN_PODER_REPARTIDOR])
def test_hoja_correccion_nunca_la_fija(destino: EstadoOperativo) -> None:
    """ADR-029 §3: «ASIGNADO sin hoja vigente» sale de una CORRECCION, aunque traiga `hoja_ruta_id`."""
    r = aplicar_envio(envio(E.DISPONIBLE_ASIGNACION), corr(destino.value, hoja_ruta_id=str(H1)))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([destino], [None])


def test_hoja_correccion_a_otro_estado_la_conserva() -> None:
    r = aplicar_envio(_con_hoja(envio(E.ASIGNADO), H1), corr(E.EN_PODER_REPARTIDOR.value))
    assert _hojas(r.proyeccion) == [H1]


def test_hoja_terminal_la_conserva() -> None:
    """R34: el bulto entregado conserva la hoja de su etapa (el historial conserva el vehículo)."""
    p = _con_hoja(envio(E.ASIGNADO), H1)
    r = aplicar_envio(p, corr(E.ENTREGADO.value))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.ENTREGADO], [H1])


def test_hoja_recogida_sin_hoja_queda_none() -> None:
    """CUSTODIA_REPARTIDOR desde PENDIENTE_RECOGIDA (recogida, H5) no fija hoja."""
    r = aplicar_envio(envio(E.PENDIENTE_RECOGIDA), ev(T.CUSTODIA_REPARTIDOR, actor_id=REPARTIDOR_1))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.EN_TRANSITO_A_LUCG], [None])


def test_hoja_asignado_dirigido_solo_toca_su_bulto() -> None:
    p = envio(E.DISPONIBLE_ASIGNACION, E.DISPONIBLE_ASIGNACION)
    r = aplicar_envio(p, ev(T.ASIGNADO, payload=_en_hoja(H1), bulto_id=B1))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == (
        [E.ASIGNADO, E.DISPONIBLE_ASIGNACION],
        [H1, None],
    )


def test_hoja_asignado_sin_bulto_la_fija_en_los_admitidos() -> None:
    p = envio(E.DISPONIBLE_ASIGNACION, E.DISPONIBLE_ASIGNACION)
    r = aplicar_envio(p, ev(T.ASIGNADO, payload=_en_hoja(H1)))
    assert _hojas(r.proyeccion) == [H1, H1]


def test_hoja_asignado_sin_bulto_no_toca_los_no_admitidos() -> None:
    p = envio(E.DISPONIBLE_ASIGNACION, E.ASIGNADO)
    p = replace(p, bultos=(p.bultos[0], replace(p.bultos[1], hoja_ruta_id=H2)))
    r = aplicar_envio(p, ev(T.ASIGNADO, payload=_en_hoja(H1)))
    assert (r.afectados, _hojas(r.proyeccion)) == ((B1,), [H1, H2])


def test_hoja_conflicto_del_conector_la_conserva() -> None:
    p = _con_hoja(envio(E.ASIGNADO), H1)
    r = aplicar_envio(p, ev(T.IMILE_LLEGADA, A.CONECTOR))
    assert (r.conflicto is not None, _hojas(r.proyeccion)) == (True, [H1])


def test_hoja_rederivar_asignado_y_custodia_de_2_2_sin_hoja() -> None:
    """Pitfall 2: lo guardado en 2.2 (ASIGNADO y CUSTODIA_REPARTIDOR sin hoja) re-deriva a hoja None."""
    eventos = [
        ev(T.ENVIO_CREADO),
        ev(T.RECEPCION_ESCANEO, ubicacion_id=UBICACION),
        ev(T.CLASIFICADO),
        ev(T.ASIGNADO),
        ev(T.CUSTODIA_REPARTIDOR, actor_id=REPARTIDOR_1),
    ]
    p = derivar_envio([(B1, "B-1")], eventos, monto_recaudo=None)
    assert (p.estado, _hojas(p)) == (E.EN_PODER_REPARTIDOR, [None])


def test_hoja_derivar_toma_la_ultima() -> None:
    eventos = [
        ev(T.ENVIO_CREADO),
        ev(T.RECEPCION_ESCANEO, ubicacion_id=UBICACION),
        ev(T.CLASIFICADO),
        ev(T.ASIGNADO, payload=_en_hoja(H1)),
        ev(T.DESASIGNADO, payload=_en_hoja(H1)),
        ev(T.ASIGNADO, payload=_en_hoja(H2)),
        ev(T.CUSTODIA_REPARTIDOR, actor_id=REPARTIDOR_1),
    ]
    p = derivar_envio([(B1, "B-1")], eventos, monto_recaudo=None)
    assert (p.estado, _hojas(p)) == (E.EN_PODER_REPARTIDOR, [H2])


# --- Hoja vigente al retornar a bodega (D-10 de 3.4, ADR-033 §2, enmienda de ADR-029 §2)


@pytest.mark.parametrize(
    "origen",
    [E.EN_RUTA, E.EN_PODER_REPARTIDOR, E.CON_NOVEDAD, E.REPROGRAMADO, E.ENTREGADO_PARCIAL, E.FALTANTE],
)
def test_hoja_retorno_bodega_la_limpia(origen: EstadoOperativo) -> None:
    p = _con_hoja(envio(origen, custodia=C.REPARTIDOR, custodia_id=REPARTIDOR_1), H1)
    r = aplicar_envio(p, ev(T.RETORNO_BODEGA, ubicacion_id=UBICACION, payload=_en_hoja(H1)))
    (b,) = r.proyeccion.bultos
    assert (b.estado, b.custodia_tipo, b.custodia_id, b.hoja_ruta_id) == (
        E.DEVUELTO_BODEGA,
        C.BODEGA,
        UBICACION,
        None,
    )


def test_hoja_retorno_bodega_sin_hoja_en_el_payload_la_limpia() -> None:
    """Un RETORNO_BODEGA sembrado en 2.2 (sin `hoja_ruta_id`) se deriva igual: sin validar payload (WR-02)."""
    p = _con_hoja(envio(E.EN_RUTA), H1)
    r = aplicar_envio(p, ev(T.RETORNO_BODEGA, ubicacion_id=UBICACION))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.DEVUELTO_BODEGA], [None])


def test_hoja_faltante_la_conserva() -> None:
    r = aplicar_envio(_con_hoja(envio(E.EN_RUTA), H1), ev(T.FALTANTE))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.FALTANTE], [H1])


def test_hoja_novedad_y_reprogramado_la_conservan() -> None:
    r = aplicar_envio(_con_hoja(envio(E.EN_RUTA), H1), ev(T.INTENTO_FALLIDO, actor_id=REPARTIDOR_1))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.CON_NOVEDAD], [H1])
    r = aplicar_envio(r.proyeccion, ev(T.REPROGRAMADO, actor_id=REPARTIDOR_1))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.REPROGRAMADO], [H1])


def test_hoja_decision_tras_retorno_queda_none() -> None:
    p = envio(E.DEVUELTO_BODEGA)
    r = aplicar_envio(p, ev(T.NOVEDAD_DECISION, payload={"decision": "REINTENTAR"}))
    assert (_estados(r.proyeccion), _hojas(r.proyeccion)) == ([E.DISPONIBLE_ASIGNACION], [None])


def _salida_con_retorno() -> list[EventoAplicable]:
    return [
        ev(T.ENVIO_CREADO),
        ev(T.RECEPCION_ESCANEO, ubicacion_id=UBICACION),
        ev(T.CLASIFICADO),
        ev(T.ASIGNADO, payload=_en_hoja(H1)),
        ev(T.CUSTODIA_REPARTIDOR, actor_id=REPARTIDOR_1, payload=_en_hoja(H1)),
        ev(T.RUTA_INICIADA, actor_id=REPARTIDOR_1),
        ev(T.INTENTO_FALLIDO, actor_id=REPARTIDOR_1),
        ev(T.RETORNO_BODEGA, ubicacion_id=UBICACION, payload=_en_hoja(H1)),
    ]


def test_hoja_rederivar_retorno_es_determinista() -> None:
    """T-3.4-06: re-derivar los mismos eventos (en cualquier orden de entrada) da la misma proyección."""
    eventos = _salida_con_retorno()
    p = derivar_envio([(B1, "B-1")], eventos, monto_recaudo=None)
    assert (p.estado, p.custodia_tipo, _hojas(p)) == (E.DEVUELTO_BODEGA, C.BODEGA, [None])
    assert derivar_envio([(B1, "B-1")], list(reversed(eventos)), monto_recaudo=None) == p
    assert derivar_envio([(B1, "B-1")], eventos, monto_recaudo=None) == p


# --- Entrega propia confirmada por IMILE (D-21 de 3.3, ADR-032)


def _entregado_por_lucg(**kw: Any) -> Proyeccion:
    return proy(E.ENTREGADO, C.DESTINATARIO, None, facturacion=F.FACTURABLE, **kw)


def test_imile_intento_exitoso_de_usuario_marca_entrega_propia() -> None:
    r = aplicar(proy(E.EN_RUTA), ev(T.INTENTO_EXITOSO, actor_id=REPARTIDOR_1))
    assert r.proyeccion.estado is E.ENTREGADO
    assert r.proyeccion.marcas == frozenset({MARCA_ENTREGA_PROPIA})
    assert r.conflicto is None


def test_imile_marca_entrega_propia_no_sale_del_payload() -> None:
    """T-3.3-14: la marca la decide `aplicar` por tipo y actor; el payload no la pone ni la quita."""
    payload = {"entregado_por_lucg": True, "marcas": [MARCA_ENTREGA_PROPIA]}
    e = ev(T.IMILE_ENTREGA, A.CONECTOR, payload=payload)
    r = aplicar(proy(E.EN_RUTA), e)
    assert MARCA_ENTREGA_PROPIA not in r.proyeccion.marcas
    assert MARCA_ENTREGA_PROPIA not in aplicar(proy(E.EN_RUTA), ev(T.RETORNO_BODEGA)).proyeccion.marcas


def test_imile_entrega_sobre_entrega_propia_confirma_sin_conflicto() -> None:
    p = _entregado_por_lucg(marcas=frozenset({MARCA_ENTREGA_PROPIA}))
    r = aplicar(p, ev(T.IMILE_ENTREGA, A.CONECTOR, payload={"fuera_cobertura": False}))
    assert r.proyeccion == p
    assert r.conflicto is None
    assert r.completa_llegada is False
    assert MARCA_CONFLICTO not in r.proyeccion.marcas


def test_imile_entrega_confirmada_no_factura_otra_vez() -> None:
    """`_transita` falso: la confirmación no mueve el estado ni la facturación (ni siquiera NO_FACTURABLE)."""
    p = proy(E.ENTREGADO, C.DESTINATARIO, None, marcas=frozenset({MARCA_ENTREGA_PROPIA}))
    r = aplicar_envio(
        ProyeccionEnvio(
            (EstadoBulto(B1, "B-1", E.ENTREGADO, C.DESTINATARIO, None),),
            p.estado_recaudo,
            p.estado_facturacion,
            p.marcas,
        ),
        ev(T.IMILE_ENTREGA, A.CONECTOR),
    )
    assert r.conflicto is None
    assert r.proyeccion.estado_facturacion is F.NO_FACTURABLE
    assert r.proyeccion.marcas == frozenset({MARCA_ENTREGA_PROPIA})


def test_imile_entrega_sobre_entregado_sin_marca_sigue_en_conflicto() -> None:
    p = _entregado_por_lucg()
    r = aplicar(p, ev(T.IMILE_ENTREGA, A.CONECTOR))
    assert r.proyeccion == replace(p, marcas=frozenset({MARCA_CONFLICTO}))
    assert r.conflicto is not None


@pytest.mark.parametrize("actor", [A.USUARIO, A.SISTEMA])
def test_imile_confirmacion_solo_del_conector(actor: ActorTipo) -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(_entregado_por_lucg(marcas=frozenset({MARCA_ENTREGA_PROPIA})), ev(T.IMILE_ENTREGA, actor))


def test_imile_llegada_sobre_entrega_propia_sigue_en_conflicto() -> None:
    p = _entregado_por_lucg(marcas=frozenset({MARCA_ENTREGA_PROPIA}))
    r = aplicar(p, ev(T.IMILE_LLEGADA, A.CONECTOR))
    assert r.conflicto is not None
    assert r.proyeccion.marcas == frozenset({MARCA_ENTREGA_PROPIA, MARCA_CONFLICTO})


def test_imile_entrega_desde_en_ruta_no_marca_entrega_propia() -> None:
    r = aplicar(proy(E.EN_RUTA), ev(T.IMILE_ENTREGA, A.CONECTOR))
    assert r.proyeccion.estado is E.ENTREGADO
    assert r.proyeccion.marcas == frozenset()


def test_imile_confirmacion_no_esta_en_la_matriz() -> None:
    assert (E.ENTREGADO, T.IMILE_ENTREGA, A.CONECTOR) not in MATRIZ


def test_imile_entrega_propia_parcial_y_confirmacion_del_envio() -> None:
    """Dos bultos: la PWA entrega B-1 (A2, ENTREGADO_PARCIAL con la marca); el archivo entrega el envío."""
    p = envio(E.EN_RUTA, E.EN_RUTA)
    uno = aplicar_envio(p, ev(T.INTENTO_EXITOSO, actor_id=REPARTIDOR_1, bulto_id=B1))
    assert _estados(uno.proyeccion) == [E.ENTREGADO, E.EN_RUTA]
    assert uno.proyeccion.estado is E.ENTREGADO_PARCIAL
    assert uno.proyeccion.marcas == frozenset({MARCA_ENTREGA_PROPIA})
    dos = aplicar_envio(uno.proyeccion, ev(T.IMILE_ENTREGA, A.CONECTOR))
    assert dos.conflicto is None
    assert _estados(dos.proyeccion) == [E.ENTREGADO, E.ENTREGADO]
    assert dos.proyeccion.estado_facturacion is F.FACTURABLE
    assert dos.proyeccion.marcas == frozenset({MARCA_ENTREGA_PROPIA})


def test_imile_confirmacion_del_envio_completo_sin_conflicto() -> None:
    p = envio(E.EN_RUTA, E.EN_RUTA)
    entregado = aplicar_envio(p, ev(T.INTENTO_EXITOSO, actor_id=REPARTIDOR_1)).proyeccion
    assert entregado.estado is E.ENTREGADO and entregado.estado_facturacion is F.FACTURABLE
    r = aplicar_envio(entregado, ev(T.IMILE_ENTREGA, A.CONECTOR))
    assert r.conflicto is None
    assert r.proyeccion == entregado


def _entrega_imile_por_lucg() -> list[EventoAplicable]:
    return [
        ev(T.IMILE_LLEGADA, A.CONECTOR, ubicacion_id=UBICACION),
        ev(T.CLASIFICADO),
        ev(T.ASIGNADO),
        ev(T.CUSTODIA_REPARTIDOR, actor_id=REPARTIDOR_1),
        ev(T.RUTA_INICIADA, actor_id=REPARTIDOR_1),
        ev(T.INTENTO_EXITOSO, actor_id=REPARTIDOR_1),
        ev(T.IMILE_ENTREGA, A.CONECTOR),
    ]


def test_imile_rederivar_entrega_propia_confirmada_es_igual_en_vivo() -> None:
    eventos = _entrega_imile_por_lucg()
    bultos = [(B1, "B-1"), (B2, "B-2")]
    en_vivo = inicial_envio(bultos, None)
    for e in eventos:
        r = aplicar_envio(en_vivo, e)
        assert r.conflicto is None
        en_vivo = r.proyeccion
    rederivada = derivar_envio(bultos, list(reversed(eventos)), monto_recaudo=None)
    assert rederivada == en_vivo
    assert en_vivo.estado is E.ENTREGADO
    assert en_vivo.marcas == frozenset({MARCA_ENTREGA_PROPIA})
    assert en_vivo.estado_facturacion is F.FACTURABLE
    unidad = derivar_estado(eventos, monto_recaudo=None)
    assert rederivada.como_proyeccion() == replace(unidad, custodia_id=rederivada.custodia_id)


# --- Entrega aplicada desde la bandeja (ADR-034 §8, enmienda de ADR-032)

CONFLICTO = "6f1d3c1e-0000-4000-8000-000000000001"


def _aplicada(**extra: Any) -> EventoAplicable:
    """CORRECCION del coordinador que aplica la entrega de un conflicto (a ENTREGADO, al destinatario)."""
    payload = {
        "estado_destino": E.ENTREGADO.value,
        "motivo": "Entrega aplicada desde la bandeja",
        "custodia": {"tipo": C.DESTINATARIO.value},
        "conflicto_id": CONFLICTO,
        **extra,
    }
    return ev(T.CORRECCION, payload=payload)


def test_conflicto_correccion_aplicada_marca_entrega_propia() -> None:
    r = aplicar(proy(E.FALTANTE, C.REPARTIDOR, REPARTIDOR_1), _aplicada())
    assert (r.proyeccion.estado, r.proyeccion.custodia_tipo) == (E.ENTREGADO, C.DESTINATARIO)
    assert r.proyeccion.marcas == frozenset({MARCA_ENTREGA_PROPIA})
    assert r.conflicto is None


def test_conflicto_correccion_aplicada_luego_imile_confirma() -> None:
    aplicada = aplicar(proy(E.FALTANTE, C.REPARTIDOR, REPARTIDOR_1), _aplicada()).proyeccion
    r = aplicar(aplicada, ev(T.IMILE_ENTREGA, A.CONECTOR))
    assert r.proyeccion == aplicada
    assert r.conflicto is None
    assert MARCA_CONFLICTO not in r.proyeccion.marcas


def test_conflicto_correccion_a_entregado_sin_conflicto_id_no_marca() -> None:
    r = aplicar(proy(E.FALTANTE), corr(E.ENTREGADO.value))
    assert r.proyeccion.estado is E.ENTREGADO
    assert MARCA_ENTREGA_PROPIA not in r.proyeccion.marcas
    sin_valor = aplicar(proy(E.FALTANTE), corr(E.ENTREGADO.value, conflicto_id=None))
    assert MARCA_ENTREGA_PROPIA not in sin_valor.proyeccion.marcas


def test_conflicto_correccion_a_otro_estado_no_marca() -> None:
    r = aplicar(proy(E.FALTANTE), _aplicada(estado_destino=E.DEVUELTO_BODEGA.value))
    assert r.proyeccion.estado is E.DEVUELTO_BODEGA
    assert MARCA_ENTREGA_PROPIA not in r.proyeccion.marcas
    sin_destino = aplicar(proy(E.FALTANTE), _aplicada(estado_destino=None))
    assert MARCA_ENTREGA_PROPIA not in sin_destino.proyeccion.marcas


def test_conflicto_correccion_aplicada_solo_de_usuario() -> None:
    """La CORRECCION es solo de USUARIO: de otro actor se rechaza antes de mirar la marca."""
    e = replace(_aplicada(), actor_tipo=A.SISTEMA)
    with pytest.raises(TransicionInvalida):
        aplicar(proy(E.FALTANTE), e)


def test_conflicto_es_entrega_de_conflicto() -> None:
    destino = {"estado_destino": E.ENTREGADO.value, "conflicto_id": CONFLICTO}
    assert es_entrega_de_conflicto(T.CORRECCION, destino)
    assert not es_entrega_de_conflicto(T.INTENTO_EXITOSO, destino)
    assert not es_entrega_de_conflicto(T.CORRECCION, {"estado_destino": E.ENTREGADO.value})
    assert not es_entrega_de_conflicto(T.CORRECCION, {**destino, "estado_destino": E.FALTANTE.value})


def test_conflicto_por_bulto_y_rederivar_es_determinista() -> None:
    """Dos bultos: la PWA entrega B-1, la bandeja aplica B-2; IMILE confirma el envío sin conflicto."""
    b2 = uuid.UUID(int=302)
    bultos = [(uuid.UUID(int=301), "B-1"), (b2, "B-2")]
    eventos = [
        ev(T.ENVIO_CREADO),
        ev(T.RECEPCION_ESCANEO, ubicacion_id=UBICACION),
        ev(T.CLASIFICADO),
        ev(T.ASIGNADO),
        ev(T.CUSTODIA_REPARTIDOR, actor_id=REPARTIDOR_1),
        ev(T.RUTA_INICIADA, actor_id=REPARTIDOR_1),
        ev(T.INTENTO_EXITOSO, actor_id=REPARTIDOR_1, bulto_id=uuid.UUID(int=301)),
        ev(T.FALTANTE, bulto_id=b2),
        replace(_aplicada(), bulto_id=b2, hora_servidor=BASE + timedelta(days=1)),
    ]
    p = derivar_envio(bultos, eventos, monto_recaudo=None)
    assert [b.estado for b in p.bultos] == [E.ENTREGADO, E.ENTREGADO]
    assert MARCA_ENTREGA_PROPIA in p.marcas
    assert derivar_envio(bultos, list(reversed(eventos)), monto_recaudo=None) == p
    confirmada = aplicar_envio(p, ev(T.IMILE_ENTREGA, A.CONECTOR, hora=BASE + timedelta(days=2)))
    assert confirmada.conflicto is None
    assert MARCA_CONFLICTO not in confirmada.proyeccion.marcas
