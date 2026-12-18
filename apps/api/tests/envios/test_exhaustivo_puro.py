"""Toda transición contra el documento, en la función pura (D-16, D-19 nivel 1; R12, R13, R14; T-2.2-14).

El oráculo se construye **solo** leyendo `docs/dominio/transiciones.md` (parser copiado de
`test_estados_vs_doc.py`, no importado): nunca de la matriz de `estados.py`, para que la prueba no sea
tautológica. Se recorre cada origen (22 = (nuevo) + 21 estados), cada tipo de evento (sin CORRECCION, que
tiene su propia prueba) y cada actor (3), por unidad (`aplicar`) y por envío de dos bultos en el mismo origen
(`aplicar_envio`, regla A1).
"""

import itertools
import re
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal

import pytest

from app.modules.envios.derivacion import (
    EstadoBulto,
    EventoAplicable,
    Proyeccion,
    ProyeccionEnvio,
    aplicar,
    aplicar_envio,
)
from app.modules.envios.errores import TransicionInvalida
from app.modules.envios.estados import (
    EN_INVENTARIO,
    POR_RECIBIR,
    ActorTipo,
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

RAIZ = Path(__file__).resolve().parents[4]
TRANSICIONES = RAIZ / "docs" / "dominio" / "transiciones.md"
CAB_MATRIZ = ["desde", "evento", "actor", "hacia", "custodia", "hito", "condición"]
CAB_EVENTOS = ["evento", "actor", "efecto", "hito"]

ACTOR = uuid.UUID(int=101)
UBICACION = uuid.UUID(int=201)
ID_PREVIO = uuid.UUID(int=99)
HORA = datetime(2026, 12, 8, 13, 0, tzinfo=UTC)

# Lo único que el documento no dice y la prueba necesita (no es un oráculo de transiciones). Los orígenes de
# RECEPCION_CERRADA ya los nombra su efecto en el documento (D-11 de 2.3).
# - Cada RECAUDO_* exige el estado de recaudo anterior (D-15 de 0.2): el origen se prepara con ese estado.
_RECAUDO_PREVIO = {
    T.RECAUDO_COBRADO: EstadoRecaudo.PENDIENTE,
    T.RECAUDO_LEGALIZADO: EstadoRecaudo.COBRADO,
    T.RECAUDO_GIRADO: EstadoRecaudo.LEGALIZADO,
}
# Zona fija de los payloads de bodega: la derivación no consulta el catálogo (las exhaustivas DB la cambian
# por una zona activa real con `payload_de`).
ZONA_PRUEBA = str(uuid.UUID(int=301))
# Hoja, vehículo, ficha y custodio anterior fijos de los payloads de rutas (ADR-029 §3); `HOJA_PREVIA` es la
# hoja vigente de partida de los orígenes en hoja, para ver que CUSTODIA_REPARTIDOR la conserva.
HOJA_PRUEBA = str(uuid.UUID(int=401))
VEHICULO_PRUEBA = str(uuid.UUID(int=402))
REPARTIDOR_PRUEBA = str(uuid.UUID(int=403))
ENTREGA_PRUEBA = str(uuid.UUID(int=404))
HOJA_PREVIA = uuid.UUID(int=405)
# Payloads mínimos válidos por tipo (columna «condición»): ENVIO_CREADO cubre sus dos destinos. Los de bodega
# son los que exige el servicio (ADR-028): CLASIFICADO con zona, BLOQUEADO con motivo (OTRO pide observación)
# y DESBLOQUEADO con observación (y zona, por si el envío aún no tiene).
_PAYLOADS: dict[TipoEvento, list[dict[str, Any]]] = {
    T.ENVIO_CREADO: [{"incluye_recogida": False}, {"incluye_recogida": True}],
    T.SINIESTRO: [{"valor_cobrado": "50000", "soporte": "correo de la cuenta"}],
    T.NOVEDAD_DECISION: [{"decision": "reasignar"}],
    T.CLASIFICADO: [{"zona_id": ZONA_PRUEBA}],
    T.BLOQUEADO: [{"motivo": "OTRO", "observacion": "prueba exhaustiva"}],
    T.DESBLOQUEADO: [{"observacion": "prueba exhaustiva", "zona_id": ZONA_PRUEBA}],
    # Eventos de rutas con hoja (ADR-029 §3): la derivación no consulta hojas (las exhaustivas DB las cambian
    # por hojas reales con `payloads_db`).
    T.ASIGNADO: [
        {"hoja_ruta_id": HOJA_PRUEBA, "vehiculo_id": VEHICULO_PRUEBA, "repartidor_id": REPARTIDOR_PRUEBA}
    ],
    T.DESASIGNADO: [{"hoja_ruta_id": HOJA_PRUEBA}],
    T.CUSTODIA_REPARTIDOR: [{"hoja_ruta_id": HOJA_PRUEBA, "vehiculo_id": VEHICULO_PRUEBA}],
    T.TRANSFERENCIA: [
        {"hoja_ruta_id": HOJA_PRUEBA, "vehiculo_id": VEHICULO_PRUEBA, "entrega_repartidor_id": ENTREGA_PRUEBA}
    ],
}
#: Orígenes H5 sin hoja, ADR-029 §3: el acta de recogida y la transferencia troncal no van en una hoja.
ORIGENES_SIN_HOJA: frozenset[tuple[EstadoOperativo, TipoEvento]] = frozenset(
    {(E.PENDIENTE_RECOGIDA, T.CUSTODIA_REPARTIDOR), (E.GUIA_CREADA, T.TRANSFERENCIA)}
)
#: Orígenes que en la operación ya están en una hoja (ADR-029 §2): sus bultos parten con `HOJA_PREVIA`. Los
#: de calle (3.3, 3.4) también, para ver qué eventos la conservan y cuáles la limpian (D-10 de 3.4).
ORIGENES_EN_HOJA = frozenset(
    {
        E.ASIGNADO,
        E.EN_PODER_REPARTIDOR,
        E.EN_RUTA,
        E.CON_NOVEDAD,
        E.REPROGRAMADO,
        E.ENTREGADO_PARCIAL,
        E.FALTANTE,
    }
)


def payloads_por_origen(origen: EstadoOperativo | None, tipo: TipoEvento) -> list[dict[str, Any]]:
    """Payloads mínimos del tipo desde el origen: sin hoja en los orígenes H5 (ADR-029 §3)."""
    if origen is not None and (origen, tipo) in ORIGENES_SIN_HOJA:
        return [{}]
    return _PAYLOADS.get(tipo, [{}])


# --- Parser (copia de test_estados_vs_doc.py; no se importa) ---------------------------------------------


def celdas(linea: str) -> list[str]:
    return [c.strip() for c in linea.strip().strip("|").split("|")]


def tablas(texto: str) -> list[tuple[list[str], list[list[str]]]]:
    res: list[tuple[list[str], list[list[str]]]] = []
    lineas = texto.split("\n")
    i = 0
    while i < len(lineas):
        linea = lineas[i]
        if linea.startswith("|") and i + 1 < len(lineas) and re.match(r"^\|[\s:|-]+\|?\s*$", lineas[i + 1]):
            cab = celdas(linea)
            filas = []
            i += 2
            while i < len(lineas) and lineas[i].startswith("|"):
                filas.append(celdas(lineas[i]))
                i += 1
            res.append((cab, filas))
            continue
        i += 1
    return res


@cache
def _texto() -> str:
    return TRANSICIONES.read_text(encoding="utf-8")


def _filas(cabecera: list[str]) -> list[list[str]]:
    return [f for cab, fs in tablas(_texto()) if cab == cabecera for f in fs]


@cache
def _terminales() -> frozenset[EstadoOperativo]:
    """Los cinco terminales de la línea R14 del documento."""
    m = re.search(r"Regla R14: un estado terminal \(([^)]*)\)", _texto())
    assert m, "transiciones.md perdió la línea de la regla R14"
    return frozenset(E(x.strip()) for x in m.group(1).split(","))


def _origenes(desde: str) -> frozenset[EstadoOperativo | None]:
    if desde == "(nuevo)":
        return frozenset({None})
    if desde == "* no terminal":
        return frozenset(e for e in E if e not in _terminales())
    if desde == "*":
        return frozenset(E)
    return frozenset({E(desde)})


# --- Oráculo ---------------------------------------------------------------------------------------------

Destino = tuple[EstadoOperativo, str]  # (hacia, custodia literal del documento)


@dataclass(frozen=True)
class Esperado:
    tipo: Literal["VALIDA", "SIN_CAMBIO", "CONFLICTO", "INVALIDA"]
    destinos: frozenset[Destino] = frozenset()
    mueve_custodia: bool = False  # SIN_CAMBIO que cambia custodia (TRANSFERENCIA entre repartidores)


@cache
def _matriz_doc() -> dict[tuple[EstadoOperativo | None, str, str], frozenset[Destino]]:
    res: dict[tuple[EstadoOperativo | None, str, str], frozenset[Destino]] = {}
    for desde, evento, actor, hacia, custodia, *_ in _filas(CAB_MATRIZ):
        if hacia == "(corregido)":
            continue  # CORRECCION: test_correccion_desde_todo_estado
        for origen in _origenes(desde):
            clave = (origen, evento, actor)
            res[clave] = res.get(clave, frozenset()) | {(E(hacia), custodia)}
    return res


@cache
def _sin_cambio_doc() -> dict[tuple[str, str], tuple[frozenset[EstadoOperativo], bool]]:
    """(evento, actor) → (orígenes permitidos, mueve custodia). Orígenes: los estados que nombra el efecto, si
    nombra alguno; si no, cualquier envío existente."""
    res: dict[tuple[str, str], tuple[frozenset[EstadoOperativo], bool]] = {}
    for evento, actor, efecto, _hito in _filas(CAB_EVENTOS):
        nombrados = frozenset(e for e in E if re.search(rf"\b{e.value}\b", efecto))
        res[(evento, actor)] = (nombrados or frozenset(E), "cambia custodia" in efecto)
    return res


def esperado(origen: EstadoOperativo | None, tipo: TipoEvento, actor: ActorTipo) -> Esperado:
    destinos = _matriz_doc().get((origen, tipo.value, actor.value))
    if destinos:
        return Esperado("VALIDA", destinos)
    sin_cambio = _sin_cambio_doc().get((tipo.value, actor.value))
    if sin_cambio is not None and origen is not None and origen in sin_cambio[0]:
        return Esperado("SIN_CAMBIO", mueve_custodia=sin_cambio[1])
    if actor is A.CONECTOR and origen is not None:
        return Esperado("CONFLICTO")
    return Esperado("INVALIDA")


# --- Casos -----------------------------------------------------------------------------------------------

ORIGENES: tuple[EstadoOperativo | None, ...] = (None, *E)
TIPOS = tuple(t for t in T if t is not T.CORRECCION)
CASOS = list(itertools.product(ORIGENES, TIPOS, A))


def _id(origen: EstadoOperativo | None) -> str:
    return origen.value if origen else "nuevo"


def ev(tipo: TipoEvento, actor: ActorTipo, payload: dict[str, Any]) -> EventoAplicable:
    return EventoAplicable(
        uuid.uuid4(), tipo, actor, HORA, actor_id=ACTOR, ubicacion_id=UBICACION, payload=payload
    )


def proy(origen: EstadoOperativo | None, tipo: TipoEvento) -> Proyeccion:
    recaudo = _RECAUDO_PREVIO.get(tipo, EstadoRecaudo.NO_APLICA)
    return Proyeccion(origen, C.ALIADO, ID_PREVIO, recaudo, EstadoFacturacion.NO_FACTURABLE, frozenset())


def envio(origen: EstadoOperativo | None, tipo: TipoEvento) -> ProyeccionEnvio:
    p = proy(origen, tipo)
    hoja = HOJA_PREVIA if origen in ORIGENES_EN_HOJA else None
    bultos = tuple(
        EstadoBulto(uuid.UUID(int=301 + i), f"B-{i + 1}", origen, C.ALIADO, ID_PREVIO, hoja) for i in range(2)
    )
    return ProyeccionEnvio(bultos, p.estado_recaudo, p.estado_facturacion, p.marcas)


def _custodia_esperada(custodia: str) -> tuple[TipoCustodia, uuid.UUID | None]:
    """D-12: REPARTIDOR = actor, BODEGA = ubicación, otra = sin id; «(igual)» conserva la del origen."""
    if custodia == "(igual)":
        return C.ALIADO, ID_PREVIO
    tipo = C(custodia)
    return tipo, {C.REPARTIDOR: ACTOR, C.BODEGA: UBICACION}.get(tipo)


def _verificar_unidad(origen: EstadoOperativo | None, tipo: TipoEvento, actor: ActorTipo) -> None:
    caso = f"{_id(origen)} · {tipo.value} · {actor.value}"
    o = esperado(origen, tipo, actor)
    p = proy(origen, tipo)
    payloads = payloads_por_origen(origen, tipo)
    if o.tipo == "INVALIDA":
        for payload in payloads:
            with pytest.raises(TransicionInvalida):
                aplicar(p, ev(tipo, actor, payload))
                pytest.fail(f"{caso}: debía ser inválida")
        return
    resultados = [aplicar(p, ev(tipo, actor, payload)) for payload in payloads]
    if o.tipo == "VALIDA":
        custodias = dict(o.destinos)
        for r in resultados:
            assert r.conflicto is None, caso
            assert r.proyeccion.estado in custodias, f"{caso}: llegó a {r.proyeccion.estado}"
            custodia = _custodia_esperada(custodias[r.proyeccion.estado])
            assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == custodia, caso
        assert {r.proyeccion.estado for r in resultados} == set(custodias), f"{caso}: faltan destinos"
        return
    for r in resultados:
        assert r.proyeccion.estado is origen, caso
        if o.tipo == "SIN_CAMBIO":
            assert r.conflicto is None, caso
            custodia = (C.REPARTIDOR, ACTOR) if o.mueve_custodia else (C.ALIADO, ID_PREVIO)
            assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == custodia, caso
            assert r.proyeccion.marcas == frozenset(), caso
        else:  # CONFLICTO
            assert isinstance(r.conflicto, str), caso
            assert r.proyeccion == replace(p, marcas=frozenset({"CONFLICTO_CONECTOR"})), caso


def _verificar_envio(origen: EstadoOperativo | None, tipo: TipoEvento, actor: ActorTipo) -> None:
    """A1: un envío de dos bultos en el mismo origen termina como una unidad, bulto a bulto y agregado."""
    caso = f"envío {_id(origen)} · {tipo.value} · {actor.value}"
    p = envio(origen, tipo)
    for payload in payloads_por_origen(origen, tipo):
        e = ev(tipo, actor, payload)
        try:
            unidad = aplicar(proy(origen, tipo), e)
        except TransicionInvalida:
            with pytest.raises(TransicionInvalida):
                aplicar_envio(p, e)
                pytest.fail(f"{caso}: debía ser inválida")
            continue
        r = aplicar_envio(p, e)
        u = unidad.proyeccion
        for b in r.proyeccion.bultos:
            assert (b.estado, b.custodia_tipo, b.custodia_id) == (u.estado, u.custodia_tipo, u.custodia_id), (
                caso
            )
        assert r.proyeccion.como_proyeccion() == u, caso
        assert (r.conflicto is None) == (unidad.conflicto is None), caso
        if unidad.conflicto is None:
            hoja = _hoja_esperada(origen, tipo, payload, u.estado)
            assert all(b.hoja_ruta_id == hoja for b in r.proyeccion.bultos), f"{caso}: hoja vigente"


def _hoja_esperada(
    origen: EstadoOperativo | None, tipo: TipoEvento, payload: dict[str, Any], hacia: EstadoOperativo | None
) -> uuid.UUID | None:
    """Hoja vigente tras el evento (ADR-029 §2): ASIGNADO y TRANSFERENCIA la fijan con la del payload
    (nula sin hoja, orígenes H5), DESASIGNADO, RETORNO_BODEGA (D-10 de 3.4) y la llegada a inventario o por
    recibir la limpian, el resto (también CUSTODIA_REPARTIDOR y FALTANTE) la conserva."""
    if tipo in (T.ASIGNADO, T.TRANSFERENCIA):
        return uuid.UUID(payload["hoja_ruta_id"]) if "hoja_ruta_id" in payload else None
    if tipo in (T.DESASIGNADO, T.RETORNO_BODEGA) or hacia in EN_INVENTARIO or hacia in POR_RECIBIR:
        return None
    return HOJA_PREVIA if origen in ORIGENES_EN_HOJA else None


@pytest.mark.parametrize("origen", ORIGENES, ids=_id)
def test_toda_transicion(origen: EstadoOperativo | None) -> None:
    recorridos = 0
    for tipo, actor in itertools.product(TIPOS, A):
        _verificar_unidad(origen, tipo, actor)
        _verificar_envio(origen, tipo, actor)
        recorridos += 1
    assert recorridos == len(TIPOS) * len(A)


def test_numero_de_casos() -> None:
    """La prueba exhaustiva no puede quedar vacía: 22 orígenes por (tipos - 1) por 3 actores."""
    assert len(ORIGENES) == 22
    assert len(CASOS) >= 22 * (len(T) - 1) * 3
    tipos = {o.tipo for o in itertools.starmap(esperado, CASOS)}
    assert tipos == {"VALIDA", "SIN_CAMBIO", "CONFLICTO", "INVALIDA"}


def test_terminales_del_documento() -> None:
    assert _terminales() == {
        E.ENTREGADO,
        E.DEVUELTO_REMITENTE,
        E.ENTREGADO_TRANSPORTADOR_TERCERO,
        E.SINIESTRADO,
        E.ANULADO,
    }


@pytest.mark.parametrize("origen", list(E), ids=_id)
def test_correccion_desde_todo_estado(origen: EstadoOperativo) -> None:
    """Fila `* · CORRECCION · USUARIO · (corregido)`: de todo estado al destino indicado; solo USUARIO."""
    p = proy(origen, T.CORRECCION)
    for destino in E:
        payload = {"estado_destino": destino.value, "motivo": "prueba exhaustiva"}
        r = aplicar(p, ev(T.CORRECCION, A.USUARIO, payload))
        assert r.proyeccion.estado is destino
        assert (r.proyeccion.custodia_tipo, r.proyeccion.custodia_id) == (C.ALIADO, ID_PREVIO)  # «(igual)»
    for actor in (A.CONECTOR, A.SISTEMA):
        with pytest.raises(TransicionInvalida):
            aplicar(p, ev(T.CORRECCION, actor, {"estado_destino": "EN_RUTA", "motivo": "m"}))


def test_correccion_sobre_envio_nuevo_es_invalida() -> None:
    with pytest.raises(TransicionInvalida):
        aplicar(
            proy(None, T.CORRECCION),
            ev(T.CORRECCION, A.USUARIO, {"estado_destino": "EN_RUTA", "motivo": "m"}),
        )


HITOS_FUTUROS = [f for f in _filas(CAB_MATRIZ) if f[5] in {"H3", "H4", "H5"}]


@pytest.mark.parametrize("fila", HITOS_FUTUROS, ids=lambda f: f"{f[0]}-{f[1]}-{f[3]}")
def test_filas_de_hitos_futuros_activas(fila: list[str]) -> None:
    """D-16: ningún interruptor por hito; las filas de H3-H5 se aplican igual que las de H1."""
    desde, evento, actor, hacia, *_ = fila
    tipo, act = T(evento), A(actor)
    for origen in _origenes(desde):
        assert esperado(origen, tipo, act).tipo == "VALIDA"
        alcanzados = {
            aplicar(proy(origen, tipo), ev(tipo, act, pl)).proyeccion.estado
            for pl in payloads_por_origen(origen, tipo)
        }
        assert E(hacia) in alcanzados


def test_hay_filas_de_hitos_futuros() -> None:
    assert {f[5] for f in HITOS_FUTUROS} == {"H3", "H4", "H5"}


def test_recepcion_de_2_3() -> None:
    """D-11: RECEPCION_CERRADA sin cambio también con bultos por recibir; D-03: IMILE_LLEGADA sobre
    GUIA_CREADA sigue en conflicto (defensa)."""
    for origen in (E.GUIA_CREADA, E.RECIBIDO_BODEGA, E.CON_DIFERENCIA_RECEPCION):
        assert esperado(origen, T.RECEPCION_CERRADA, A.USUARIO).tipo == "SIN_CAMBIO"
    for origen in (E.PENDIENTE_RECOGIDA, E.EN_TRANSITO_A_LUCG, E.DISPONIBLE_ASIGNACION):
        assert esperado(origen, T.RECEPCION_CERRADA, A.USUARIO).tipo == "INVALIDA"
    assert esperado(E.GUIA_CREADA, T.IMILE_LLEGADA, A.CONECTOR).tipo == "CONFLICTO"
    r = aplicar(proy(E.GUIA_CREADA, T.IMILE_LLEGADA), ev(T.IMILE_LLEGADA, A.CONECTOR, {}))
    assert r.proyeccion.estado is E.GUIA_CREADA and r.conflicto is not None


# --- Entrega propia confirmada por IMILE (D-21 de 3.3, ADR-032) ------------------------------------------
# Literal a propósito (no la constante de `estados.py`): el oráculo no se construye con el código probado.
_PROPIA = "entregado_por_lucg"
_UNIVERSO_MARCAS: tuple[frozenset[str], ...] = (
    frozenset(),
    frozenset({"sin_llegada_registrada"}),
    frozenset({"CONFLICTO_CONECTOR"}),
    frozenset({"fuera_cobertura"}),
)


def _resultado(p: Proyeccion, e: EventoAplicable) -> Any:
    try:
        return aplicar(p, e)
    except TransicionInvalida:
        return TransicionInvalida


def _confirma(origen: EstadoOperativo | None, tipo: TipoEvento, actor: ActorTipo) -> bool:
    return origen is E.ENTREGADO and tipo is T.IMILE_ENTREGA and actor is A.CONECTOR


@pytest.mark.parametrize("origen", ORIGENES, ids=_id)
def test_imile_entrega_propia_solo_cambia_el_caso_de_borde(origen: EstadoOperativo | None) -> None:
    """Para todo estado, evento, actor y marca del universo, la marca `entregado_por_lucg` solo cambia el
    resultado en ENTREGADO · IMILE_ENTREGA · CONECTOR: allí confirma sin conflicto ni cambio."""
    activados = 0
    for tipo, actor, otras in itertools.product(TIPOS, A, _UNIVERSO_MARCAS):
        caso = f"{_id(origen)} · {tipo.value} · {actor.value} · {sorted(otras)}"
        for payload in payloads_por_origen(origen, tipo):
            sin = replace(proy(origen, tipo), marcas=otras)
            con = replace(sin, marcas=otras | {_PROPIA})
            e = ev(tipo, actor, payload)
            r_sin, r_con = _resultado(sin, e), _resultado(con, e)
            if _confirma(origen, tipo, actor):
                activados += 1
                assert r_con.conflicto is None and r_con.proyeccion == con, caso
                assert r_con.completa_llegada is False, caso
                continue
            if r_sin is TransicionInvalida:
                assert r_con is TransicionInvalida, caso
                continue
            assert r_con.conflicto == r_sin.conflicto, caso
            assert r_con.completa_llegada == r_sin.completa_llegada, caso
            esperada = replace(r_sin.proyeccion, marcas=r_sin.proyeccion.marcas | {_PROPIA})
            assert r_con.proyeccion == esperada, caso
    assert activados == (len(_UNIVERSO_MARCAS) if origen is E.ENTREGADO else 0)


@pytest.mark.parametrize("origen", ORIGENES, ids=_id)
def test_imile_marca_propia_solo_por_intento_exitoso_de_usuario(origen: EstadoOperativo | None) -> None:
    """La marca solo la agrega un INTENTO_EXITOSO de USUARIO admitido por la matriz, con cualquier payload."""
    for tipo, actor in itertools.product(TIPOS, A):
        caso = f"{_id(origen)} · {tipo.value} · {actor.value}"
        for payload in payloads_por_origen(origen, tipo):
            r = _resultado(proy(origen, tipo), ev(tipo, actor, {**payload, _PROPIA: True}))
            if r is TransicionInvalida:
                continue
            marca = _PROPIA in r.proyeccion.marcas
            assert marca == (tipo is T.INTENTO_EXITOSO and actor is A.USUARIO and r.conflicto is None), caso
            if marca:
                assert esperado(origen, tipo, actor).tipo == "VALIDA", caso


def test_imile_envio_con_entrega_propia_confirma_bulto_a_bulto() -> None:
    """A1: dos bultos ENTREGADO con la marca; la IMILE_ENTREGA del envío no los cambia ni marca conflicto."""
    p = replace(envio(E.ENTREGADO, T.IMILE_ENTREGA), marcas=frozenset({_PROPIA}))
    r = aplicar_envio(p, ev(T.IMILE_ENTREGA, A.CONECTOR, {}))
    assert r.conflicto is None
    assert r.proyeccion == p
