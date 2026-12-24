"""Lector de «por devolver» (fase 4.1, ADR-035 §1 y §3): estados devolvibles, decisión que rige, lote del
envío y acciones. Todo corre en la transacción de `sesion_lucg` y se revierte."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.devolucion import (
    ADMITE_DEVOLVER,
    LoteDelEnvio,
    acciones_devolucion,
    lotes_de,
    por_devolver,
    por_devolver_de,
)
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    UBICACION,
    Actores,
    bultos_detalle,
    de_usuario,
    envio_dos_bultos,
    llevar_a_ruta,
)
from tests.fabricas import crear_cuenta
from tests.fabricas_devoluciones import cancelar_por_devolver, sembrar_lote, sembrar_por_devolver

E = EstadoOperativo


def _corregir(
    s: Session, actores: Actores, envio: uuid.UUID, estado: E, bulto: uuid.UUID | None = None
) -> None:
    payload = {
        "motivo": "Preparación de la prueba",
        "estado_destino": estado.value,
        "custodia": {"tipo": "BODEGA", "id": str(UBICACION)},
    }
    ev = de_usuario(actores, TipoEvento.CORRECCION, envio_id=envio, bulto_id=bulto, payload=payload)
    registrar_evento(s, ev)


def test_estados_devolvibles_de_la_matriz() -> None:
    """D-02, D-14: los cinco orígenes de LOTE_DEVOLUCION."""
    assert ADMITE_DEVOLVER == {
        "RECIBIDO_BODEGA",
        "CON_DIFERENCIA_RECEPCION",
        "DISPONIBLE_ASIGNACION",
        "BLOQUEADO_BODEGA",
        "DEVUELTO_BODEGA",
    }


def test_por_devolver_y_cancelada(sesion_lucg: Session, actores: Actores) -> None:
    """D-01, D-06: rige desde la decisión hasta que se cancela; otro envío no se afecta."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio, _ = envio_dos_bultos(s, cuenta)
    otro, _ = envio_dos_bultos(s, cuenta)
    assert por_devolver(s, envio) is False
    decision = sembrar_por_devolver(s, envio, actores["coordinador"])
    assert por_devolver(s, envio) is True
    assert por_devolver_de(s, [envio, otro]) == frozenset({envio})
    cancelar_por_devolver(s, decision, actores["coordinador"])
    assert por_devolver(s, envio) is False


def test_por_devolver_exige_un_bulto_devolvible(sesion_lucg: Session, actores: Actores) -> None:
    """D-02: con un bulto en ruta y otro en bodega rige; si todos salieron por otra vía, no."""
    s = sesion_lucg
    envio, (uno, dos) = envio_dos_bultos(s, crear_cuenta(s))
    sembrar_por_devolver(s, envio, actores["coordinador"])
    _corregir(s, actores, envio, E.ENTREGADO, uno)
    assert por_devolver(s, envio) is True
    _corregir(s, actores, envio, E.ENTREGADO, dos)
    assert por_devolver(s, envio) is False


def test_por_devolver_no_rige_con_el_envio_en_ruta(sesion_lucg: Session, actores: Actores) -> None:
    """D-02: la decisión sigue vigente en la tabla, pero ningún bulto se puede devolver desde EN_RUTA."""
    s = sesion_lucg
    envio, _ = envio_dos_bultos(s, crear_cuenta(s))
    llevar_a_ruta(s, actores, envio)
    sembrar_por_devolver(s, envio, actores["coordinador"])
    assert por_devolver(s, envio) is False


def test_por_devolver_de_sin_envios(sesion_lucg: Session) -> None:
    assert por_devolver_de(sesion_lucg, []) == frozenset()
    assert lotes_de(sesion_lucg, []) == {}


@pytest.mark.parametrize("estado", ["CERRADO", "LISTO_PARA_RECOGER", "CON_SALIDA"])
def test_en_lote_no_esta_por_devolver(sesion_lucg: Session, estado: str) -> None:
    """D-08: al cerrar el lote la decisión queda EN_LOTE y el lote es el del envío, aunque quede un bulto
    devolvible sin leer."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio, (uno, _) = envio_dos_bultos(s, cuenta)
    lote = sembrar_lote(s, cuenta, [uno], estado)
    assert por_devolver(s, envio) is False
    assert [b["estado"] for b in bultos_detalle(s, envio)] == ["EN_DEVOLUCION", "RECIBIDO_BODEGA"]
    numero = s.execute(
        text("select numero from app.lotes_devolucion where id = :l"), {"l": lote}
    ).scalar_one()
    assert lotes_de(s, [envio]) == {envio: LoteDelEnvio(lote, numero)}


@pytest.mark.parametrize("estado", ["ABIERTO", "ANULADO"])
def test_lote_abierto_o_anulado_no_es_del_envio(sesion_lucg: Session, estado: str) -> None:
    """D-08: con el lote abierto o anulado el envío sigue por devolver y sin lote."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio, bultos = envio_dos_bultos(s, cuenta)
    sembrar_lote(s, cuenta, bultos, estado)
    assert por_devolver(s, envio) is True
    assert lotes_de(s, [envio]) == {}


def test_lotes_de_da_el_mas_reciente(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio, (uno, dos) = envio_dos_bultos(s, cuenta)
    otro, bultos = envio_dos_bultos(s, cuenta)
    primero = sembrar_lote(s, cuenta, [uno, *bultos], "CERRADO")
    segundo = sembrar_lote(s, cuenta, [dos], "CERRADO")
    lotes = lotes_de(s, [envio, otro])
    assert (lotes[envio].id, lotes[otro].id) == (segundo, primero)
    assert lotes[envio].numero > lotes[otro].numero


@pytest.mark.parametrize(
    ("estados", "marcado", "acciones"),
    [
        (["ENTREGADO", "DEVUELTO_BODEGA"], False, ["DEVOLVER"]),
        (["ENTREGADO", "DEVUELTO_BODEGA"], True, ["CANCELAR"]),
        (["EN_RUTA", "EN_DEVOLUCION"], False, []),
        ([], False, []),
    ],
)
def test_acciones(estados: list[str], marcado: bool, acciones: list[str]) -> None:
    assert acciones_devolucion(estados, marcado) == acciones
