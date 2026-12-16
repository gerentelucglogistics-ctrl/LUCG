"""Paridad del mapa de lecturas con el resolvedor (fase 3.2, plan 05; D-12, D-16, Pitfall 10; T-3.2-19).

El oráculo es `identificar_bulto(s, codigo, admite=_ADMITE, elegir_por_guia=False)`, lo mismo que responde
`recibir` en línea. Para cada bulto de la hoja se arman, aparte del servicio, todos los códigos con que se
puede leer (código del bulto, etiqueta LUCG canónica si la cuenta no tiene conector y el bulto tiene posición,
guía LUCG y referencias externas del envío) y se exige: si el oráculo da un bulto de esta hoja, la lectura es
BULTO con ese bulto; si da LEER_CODIGO_BULTO o AGOTADO, LEER_CODIGO_BULTO; si da AMBIGUO, AMBIGUO; si da un
bulto ajeno o NO_ENCONTRADO, el código no aparece. Y ninguna lectura sobra.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.cuentas.servicio import PREDICADO_CONECTOR
from app.modules.envios.resolver import Terminal, identificar_bulto
from app.modules.envios.servicio import registrar_evento
from app.modules.etiquetas.codigo import codigo_etiqueta, normalizar_lectura
from app.modules.hojas_ruta.descarga import instantanea
from app.modules.hojas_ruta.esquemas import RecepcionIn
from app.modules.hojas_ruta.repartidor import _ADMITE, recibir
from tests.envios.conftest import Actores, crear_actores, datos_envio, de_usuario
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.hojas_ruta.ayudas_ruta import (
    T,
    asignar,
    bultos_de,
    contexto_coordinador,
    disponible,
    guia,
    imile_clasificado,
    repartidor,
)
from tests.recepcion.conftest import crear_cuenta_relacion

AHORA = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)
Esperado = dict[str, tuple[str, uuid.UUID | None]]

# Todos los códigos con que se lee cada bulto de la hoja, armados sin pasar por el servicio.
_CODIGOS = text(
    f"""
    select b.id, b.codigo, e.guia_lucg, rb.posicion, ({PREDICADO_CONECTOR}) as conector,
      coalesce((select array_agg(r.valor) from app.referencias_externas r where r.envio_id = e.id), '{{}}')
        as referencias
    from app.bultos b
    join app.envios e on e.id = b.envio_id
    join app.cuentas c on c.id = e.cuenta_id
    left join app.relacion_bultos rb on rb.bulto_id = b.id
    where b.hoja_ruta_id = :h
    """  # noqa: S608
)


def _codigos_de_hoja(s: Session, hoja: uuid.UUID) -> tuple[set[str], set[uuid.UUID]]:
    codigos: set[str] = set()
    bultos: set[uuid.UUID] = set()
    for f in s.execute(_CODIGOS, {"h": hoja, "conector": "IMILE"}):
        bultos.add(uuid.UUID(str(f.id)))
        codigos |= {f.codigo, f.guia_lucg, *f.referencias}
        if f.posicion is not None and not f.conector:
            codigos.add(codigo_etiqueta(f.guia_lucg, int(f.posicion)))
    return {c for c in codigos if normalizar_lectura(c) == c}, bultos


def _oraculo(s: Session, hoja: uuid.UUID) -> Esperado:
    codigos, bultos = _codigos_de_hoja(s, hoja)
    esperado: Esperado = {}
    for codigo in codigos:
        r = identificar_bulto(s, codigo, admite=_ADMITE, elegir_por_guia=False)
        if not isinstance(r, Terminal):
            if r.bulto_id in bultos:
                esperado[codigo] = ("BULTO", r.bulto_id)
        elif r.resultado in ("LEER_CODIGO_BULTO", "AGOTADO"):
            esperado[codigo] = ("LEER_CODIGO_BULTO", None)
        elif r.resultado == "AMBIGUO":
            esperado[codigo] = ("AMBIGUO", None)
    return esperado


def _comprobar(s: Session, principal: Principal, hoja: uuid.UUID) -> Esperado:
    """El mapa de la instantánea es exactamente el del oráculo (bajo el mismo contexto RLS)."""
    ruta = instantanea(s, principal)
    obtenido: Esperado = {lec.codigo: (lec.resultado, lec.bulto_id) for lec in ruta.lecturas}
    assert len(obtenido) == len(ruta.lecturas)  # sin códigos repetidos
    assert all(normalizar_lectura(c) == c for c in obtenido)
    esperado = _oraculo(s, hoja)  # mismo contexto: `instantanea` ya fijó el del repartidor
    assert obtenido == esperado
    return obtenido


# --- escenarios ------------------------------------------------------------------------------------------

Escenario = Callable[[Session, Actores, uuid.UUID, uuid.UUID, uuid.UUID], Esperado]


def _imile(s: Session, op: Actores, directo: uuid.UUID, imile: uuid.UUID, hoja: uuid.UUID) -> Esperado:
    """IMILE por su guía (el código del bulto, D-02 de 2.5), de uno y de dos bultos; nunca etiqueta LUCG."""
    uno = f"IMI{uuid.uuid4().hex[:8].upper()}"
    dos = [f"IMI{uuid.uuid4().hex[:8].upper()}", f"IMI{uuid.uuid4().hex[:8].upper()}-2"]
    e1 = imile_clasificado(s, imile, op, [uno])
    e2 = imile_clasificado(s, imile, op, dos)
    asignar(s, op, e1, bultos_de(s, e1), hoja)
    asignar(s, op, e2, bultos_de(s, e2), hoja)
    b1, b2 = bultos_de(s, e1), bultos_de(s, e2)
    return {
        uno: ("BULTO", b1[0]),
        guia(s, e1): ("BULTO", b1[0]),
        dos[0]: ("BULTO", b2[0]),
        guia(s, e2): ("LEER_CODIGO_BULTO", None),
        codigo_etiqueta(guia(s, e2), 1): ("AUSENTE", None),
    }


def _etiqueta(s: Session, op: Actores, directo: uuid.UUID, imile: uuid.UUID, hoja: uuid.UUID) -> Esperado:
    """Etiqueta LUCG de cada bulto sin código propio; uno ya EN_PODER del repartidor sigue siendo BULTO."""
    e = disponible(s, directo, op, n=3, codigo_propio=False)
    asignar(s, op, e.envio_id, e.bultos, hoja)
    g = guia(s, e.envio_id)
    return {
        codigo_etiqueta(g, 1): ("BULTO", e.bultos[0]),
        codigo_etiqueta(g, 3): ("BULTO", e.bultos[2]),
        g: ("LEER_CODIGO_BULTO", None),
        e.codigos[1]: ("BULTO", e.bultos[1]),
    }


def _rotulo_repetido(
    s: Session, op: Actores, directo: uuid.UUID, imile: uuid.UUID, hoja: uuid.UUID
) -> Esperado:
    """El rótulo de un bulto de la hoja repetido en otro envío vigente de la cuenta: AMBIGUO (ADR-026)."""
    e = disponible(s, directo, op, n=2)
    asignar(s, op, e.envio_id, e.bultos, hoja)
    contexto_coordinador(s)
    ref = f"REF{uuid.uuid4().hex[:10].upper()}"
    registrar_evento(
        s, de_usuario(op, T.ENVIO_CREADO), envio_nuevo=datos_envio(directo, ref, bultos=[e.codigos[0]])
    )
    return {e.codigos[0]: ("AMBIGUO", None), e.codigos[1]: ("BULTO", e.bultos[1])}


def _guia_varios_bultos(
    s: Session, op: Actores, directo: uuid.UUID, imile: uuid.UUID, hoja: uuid.UUID
) -> Esperado:
    """La guía (y la referencia) de un envío de varios bultos con código propio pide el rótulo; de un bulto,
    lo da."""
    varios = disponible(s, directo, op, n=2)
    uno = disponible(s, directo, op)
    asignar(s, op, varios.envio_id, varios.bultos, hoja)
    asignar(s, op, uno.envio_id, uno.bultos, hoja)
    return {
        guia(s, varios.envio_id): ("LEER_CODIGO_BULTO", None),
        guia(s, uno.envio_id): ("BULTO", uno.bultos[0]),
    }


def _referencia_varios_envios(
    s: Session, op: Actores, directo: uuid.UUID, imile: uuid.UUID, hoja: uuid.UUID
) -> Esperado:
    """La referencia del envío de la hoja también es de un envío vigente de otra cuenta: AMBIGUO. Y una
    referencia que es el rótulo de un bulto ajeno señala ese bulto: no entra (T-3.2-20)."""
    e = disponible(s, directo, op)
    asignar(s, op, e.envio_id, e.bultos, hoja)
    ref = s.execute(
        text("select valor from app.referencias_externas where envio_id = :e"), {"e": e.envio_id}
    ).scalar_one()
    otra = crear_cuenta_relacion(s, "DIRECTO")
    contexto_coordinador(s)
    registrar_evento(
        s,
        de_usuario(op, T.ENVIO_CREADO),
        envio_nuevo=datos_envio(otra, ref, bultos=[f"OTRO{uuid.uuid4().hex[:8].upper()}"]),
    )

    # Un segundo envío de la hoja cuya referencia es el código de un bulto de otro envío (nivel bulto gana).
    f = disponible(s, directo, op)
    asignar(s, op, f.envio_id, f.bultos, hoja)
    ref_f = s.execute(
        text("select valor from app.referencias_externas where envio_id = :e"), {"e": f.envio_id}
    ).scalar_one()
    registrar_evento(
        s,
        de_usuario(op, T.ENVIO_CREADO),
        envio_nuevo=datos_envio(otra, f"X{uuid.uuid4().hex[:10].upper()}", bultos=[ref_f]),
    )
    return {ref: ("AMBIGUO", None), ref_f: ("AUSENTE", None), e.codigos[0]: ("BULTO", e.bultos[0])}


ESCENARIOS: dict[str, Escenario] = {
    "imile": _imile,
    "etiqueta": _etiqueta,
    "rotulo_repetido": _rotulo_repetido,
    "guia_varios_bultos": _guia_varios_bultos,
    "referencia_varios_envios": _referencia_varios_envios,
}


@pytest.mark.parametrize("escenario", list(ESCENARIOS), ids=list(ESCENARIOS))
def test_lecturas_iguales_a_identificar_bulto(
    sesion_lucg: Session, actores: ActoresRutas, cuenta_imile: uuid.UUID, escenario: str
) -> None:
    s = sesion_lucg
    op = crear_actores(s)
    directo = crear_cuenta_relacion(s, "DIRECTO")
    hoja = crear_hoja(s, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a)
    clave = ESCENARIOS[escenario](s, op, directo, cuenta_imile, hoja)
    rep = repartidor(actores.repartidor_a.usuario_id)
    if escenario == "etiqueta":  # uno ya recibido sigue en el mapa
        recibir(s, rep, RecepcionIn(codigo=next(iter(clave)), hora_dispositivo=AHORA), str(uuid.uuid4()))

    obtenido = _comprobar(s, rep, hoja)
    for codigo, (resultado, bulto) in clave.items():
        if resultado == "AUSENTE":
            assert codigo not in obtenido, codigo
        else:
            assert obtenido.get(codigo) == (resultado, bulto), codigo
    # Confirmación explícita del oráculo en los códigos clave (elegir_por_guia=False, como `recibir`).
    for codigo, (resultado, _) in clave.items():
        r = identificar_bulto(s, codigo, admite=_ADMITE, elegir_por_guia=False)
        if resultado in ("AMBIGUO", "LEER_CODIGO_BULTO"):
            assert isinstance(r, Terminal) and r.resultado == resultado
