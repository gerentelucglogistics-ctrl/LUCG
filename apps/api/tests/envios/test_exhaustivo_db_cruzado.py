"""Combinaciones cruzadas de actor contra Postgres real (D-16, D-19 nivel 2; T-2.2-34, T-2.2-34b).

Por cada uno de los 22 orígenes (None con `envio_nuevo` + 21 estados):
(a) todo tipo de evento con actor CONECTOR y con actor SISTEMA (incluidos los de USUARIO), sin actor_id y con
    `ubicacion_id = UBICACION`: válido, sin cambio, conflicto del CONECTOR (marca en `_servidor`, bultos sin
    cambio) o TransicionInvalida sin insertar nada, según transiciones.md; nunca pasan por roles.
(b) los tipos solo de CONECTOR o SISTEMA (IMILE_LLEGADA, IMILE_ENTREGA, CARGO_GENERADO) enviados como USUARIO
    por cada uno de los 7 roles → EventoSinPermiso sin insertar (fuera de PERMISO_EVENTO), también el
    superadministrador.

Datos del módulo en `conexion_compartida` (fixture `escenario`) y un SAVEPOINT por caso.
"""

import itertools

import pytest
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from app.modules.envios.errores import EventoSinPermiso, TransicionInvalida
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from tests.envios.exhaustivo_db_comun import (
    ORIGENES,
    ROLES,
    TIPOS_SIN_USUARIO,
    Escenario,
    id_origen,
    preparar_escenario,
    recorrer,
    resultado_esperado,
)

E = EstadoOperativo
T = TipoEvento
SIN_ROL = (ActorTipo.CONECTOR, ActorTipo.SISTEMA)

#: Casos recorridos por origen; `test_numero_de_casos` los suma al final.
RECORRIDOS: dict[EstadoOperativo | None, int] = {}


@pytest.fixture(scope="module")
def escenario(conexion_compartida: Connection) -> Escenario:
    return preparar_escenario(conexion_compartida)


@pytest.mark.parametrize("origen", ORIGENES, ids=id_origen)
def test_actores_cruzados(
    sesion_compartida: Session, escenario: Escenario, origen: EstadoOperativo | None
) -> None:
    sin_rol = ((tipo, actor, None) for tipo, actor in itertools.product(T, SIN_ROL))
    como_usuario = (
        (tipo, ActorTipo.USUARIO, rol) for tipo, rol in itertools.product(TIPOS_SIN_USUARIO, ROLES)
    )
    RECORRIDOS[origen] = recorrer(
        sesion_compartida, escenario, origen, itertools.chain(sin_rol, como_usuario)
    )


def test_numero_de_casos() -> None:
    """22 x |TipoEvento| x 2 + 22 x 3 x 7; corre después de las 22 parametrizadas (orden del archivo)."""
    if len(RECORRIDOS) < len(ORIGENES):
        pytest.skip("solo cuenta cuando corrieron los 22 orígenes")
    assert len(TIPOS_SIN_USUARIO) == 3
    assert sum(RECORRIDOS.values()) == 22 * len(T) * 2 + 22 * 3 * 7


# --- reglas del esperado (sin base) -----------------------------------------------------------------------


def test_reglas_cruzadas() -> None:
    con, sis, usu = ActorTipo.CONECTOR, ActorTipo.SISTEMA, ActorTipo.USUARIO
    for tipo, rol in itertools.product(TIPOS_SIN_USUARIO, ROLES):
        assert resultado_esperado(E.RECIBIDO_BODEGA, tipo, usu, rol).error is EventoSinPermiso
    llegada = resultado_esperado(None, T.IMILE_LLEGADA, con, None).oraculo
    assert llegada is not None and llegada.destinos == {(E.RECIBIDO_BODEGA, "BODEGA")}
    entrega = resultado_esperado(None, T.IMILE_ENTREGA, con, None).oraculo
    assert entrega is not None and entrega.destinos == {(E.ENTREGADO, "DESTINATARIO")}
    assert resultado_esperado(None, T.CLASIFICADO, con, None).error is TransicionInvalida
    conflicto = resultado_esperado(E.RECIBIDO_BODEGA, T.CLASIFICADO, con, None).oraculo
    assert conflicto is not None and conflicto.tipo == "CONFLICTO"
    assert resultado_esperado(E.RECIBIDO_BODEGA, T.CLASIFICADO, sis, None).error is TransicionInvalida
    cargo = resultado_esperado(E.ENTREGADO, T.CARGO_GENERADO, sis, None).oraculo
    assert cargo is not None and cargo.tipo == "SIN_CAMBIO"
    for actor in SIN_ROL:  # la CORRECCION es solo de USUARIO (fila `* · CORRECCION · USUARIO`)
        assert resultado_esperado(E.EN_RUTA, T.CORRECCION, actor, None).error is TransicionInvalida
