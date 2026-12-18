"""Payloads de bodega e invariante de zona en registrar_evento (fase 2.5; ADR-028 §1, §3; D-01, D-05, D-16,
D-17).

Las valida `_validar_bodega` en el servicio (no la derivación), después de la matriz y antes del custodio. Un
rechazo no deja evento ni cambia la proyección. Todo corre en la transacción de `sesion_lucg` y se revierte.
"""

import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.envios.errores import (
    DiferenciaSinConfirmar,
    MotivoInvalido,
    PayloadInvalido,
    ZonaDistinta,
    ZonaInvalida,
    ZonaRequerida,
)
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    OBSERVACION,
    UBICACION,
    Actores,
    bultos_detalle,
    comparar_con_derivacion,
    de_usuario,
    envio_dos_bultos,
    nuevo_evento,
)
from tests.fabricas import crear_cuenta
from tests.fabricas_bodega import crear_zona

E = EstadoOperativo
T = TipoEvento
MOTIVO = "Preparación de la prueba de bodega"


# --- ayudas --------------------------------------------------------------------------------------------


def _envio(s: Session) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """Envío de dos bultos en RECIBIDO_BODEGA (custodia BODEGA principal), sin zona."""
    return envio_dos_bultos(s, crear_cuenta(s))


def _zona_inactiva(s: Session) -> uuid.UUID:
    zona = crear_zona(s)
    s.execute(text("update app.zonas set activo = false where id = :z"), {"z": zona})
    return zona


def _motivo_inactivo(s: Session) -> str:
    codigo = f"INACTIVO_{uuid.uuid4().hex[:8].upper()}"
    s.execute(
        text("insert into app.motivos_bloqueo (codigo, nombre, activo) values (:c, 'Inactivo', false)"),
        {"c": codigo},
    )
    return codigo


def _zona_guardada(s: Session, envio_id: uuid.UUID) -> uuid.UUID | None:
    zona: uuid.UUID | None = s.execute(
        text("select zona_id from app.envios where id = :e"), {"e": envio_id}
    ).scalar_one()
    return zona


def _foto(s: Session, envio_id: uuid.UUID) -> tuple[Any, ...]:
    """Eventos del envío, fila del envío y de sus bultos: un rechazo no cambia nada."""
    return tuple(
        s.execute(
            text(
                "select (select count(*) from app.eventos where envio_id = :e),"
                " (select to_jsonb(e)::text from app.envios e where e.id = :e),"
                " (select jsonb_agg(to_jsonb(b) order by b.codigo, b.id)::text from app.bultos b"
                " where b.envio_id = :e)"
            ),
            {"e": envio_id},
        ).one()
    )


def _rechaza(
    s: Session, actores: Actores, error: type[ErrorDominio], tipo: T, envio_id: uuid.UUID, **kw: Any
) -> ErrorDominio:
    antes = _foto(s, envio_id)
    with pytest.raises(error) as info:
        registrar_evento(s, de_usuario(actores, tipo, envio_id=envio_id, **kw))
    assert _foto(s, envio_id) == antes, "el rechazo cambió algo"
    return info.value


def _registra(s: Session, actores: Actores, tipo: T, envio_id: uuid.UUID, **kw: Any) -> uuid.UUID:
    ev = de_usuario(actores, tipo, envio_id=envio_id, **kw)
    registrar_evento(s, ev)
    comparar_con_derivacion(s, envio_id)
    return ev.id


def _corregir(
    s: Session, actores: Actores, envio_id: uuid.UUID, estado: E, bulto_id: uuid.UUID | None = None
) -> None:
    """CORRECCION del coordinador al estado con custodia BODEGA principal y SIN zona (preparación)."""
    payload = {
        "motivo": MOTIVO,
        "estado_destino": estado.value,
        "custodia": {"tipo": "BODEGA", "id": str(UBICACION)},
    }
    _registra(s, actores, T.CORRECCION, envio_id, bulto_id=bulto_id, payload=payload)


def _estados(s: Session, envio_id: uuid.UUID) -> list[str]:
    return [b["estado"] for b in bultos_detalle(s, envio_id)]


def _bloqueado(s: Session, actores: Actores) -> uuid.UUID:
    """Envío retenido desde RECIBIDO_BODEGA: los dos bultos en BLOQUEADO_BODEGA y sin zona."""
    envio_id, _ = _envio(s)
    _registra(s, actores, T.BLOQUEADO, envio_id, payload={"motivo": "OTRO", "observacion": OBSERVACION})
    assert _estados(s, envio_id) == ["BLOQUEADO_BODEGA"] * 2
    return envio_id


# --- CLASIFICADO (D-01, D-05) --------------------------------------------------------------------------


@pytest.mark.parametrize("zona", [None, "inexistente", "inactiva", "no-es-uuid", 7])
def test_clasificado_sin_zona_valida_es_zona_invalida(
    sesion_lucg: Session, actores: Actores, zona: Any
) -> None:
    envio_id, _ = _envio(sesion_lucg)
    valor = {"inexistente": str(uuid.uuid4()), "inactiva": str(_zona_inactiva(sesion_lucg))}.get(zona, zona)
    payload = {} if valor is None else {"zona_id": valor}
    err = _rechaza(sesion_lucg, actores, ZonaInvalida, T.CLASIFICADO, envio_id, payload=payload)
    assert (err.codigo, err.status) == ("ZONA_INVALIDA", 422)
    if isinstance(valor, str):
        assert valor not in err.detalle


def test_clasificado_fija_la_zona_y_el_segundo_bulto_con_la_misma(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    envio_id, bultos = _envio(sesion_lucg)
    payload = {"zona_id": str(zona_activa)}
    _registra(sesion_lucg, actores, T.CLASIFICADO, envio_id, bulto_id=bultos[0], payload=payload)
    assert _zona_guardada(sesion_lucg, envio_id) == zona_activa
    assert _estados(sesion_lucg, envio_id) == ["DISPONIBLE_ASIGNACION", "RECIBIDO_BODEGA"]
    _registra(sesion_lucg, actores, T.CLASIFICADO, envio_id, bulto_id=bultos[1], payload=payload)
    assert _estados(sesion_lucg, envio_id) == ["DISPONIBLE_ASIGNACION"] * 2
    assert _zona_guardada(sesion_lucg, envio_id) == zona_activa


def test_clasificado_con_otra_zona_es_zona_distinta(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    envio_id, bultos = _envio(sesion_lucg)
    _registra(
        sesion_lucg,
        actores,
        T.CLASIFICADO,
        envio_id,
        bulto_id=bultos[0],
        payload={"zona_id": str(zona_activa)},
    )
    otra = crear_zona(sesion_lucg)
    err = _rechaza(
        sesion_lucg, actores, ZonaDistinta, T.CLASIFICADO, envio_id, bulto_id=bultos[1],
        payload={"zona_id": str(otra)},
    )  # fmt: skip
    assert (err.codigo, err.status) == ("ZONA_DISTINTA", 409)
    assert str(otra) not in err.detalle and str(zona_activa) not in err.detalle
    assert _zona_guardada(sesion_lucg, envio_id) == zona_activa


@pytest.mark.parametrize("confirma", [None, False, "true", 1])
def test_clasificado_con_diferencia_sin_confirmar(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID, confirma: Any
) -> None:
    envio_id, bultos = _envio(sesion_lucg)
    _corregir(sesion_lucg, actores, envio_id, E.CON_DIFERENCIA_RECEPCION, bultos[0])
    payload: dict[str, Any] = {"zona_id": str(zona_activa)}
    if confirma is not None:
        payload["confirma_diferencia"] = confirma
    err = _rechaza(sesion_lucg, actores, DiferenciaSinConfirmar, T.CLASIFICADO, envio_id, payload=payload)
    assert (err.codigo, err.status) == ("DIFERENCIA_SIN_CONFIRMAR", 409)


def test_clasificado_con_diferencia_confirmada_guarda_la_confirmacion(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    envio_id, bultos = _envio(sesion_lucg)
    _corregir(sesion_lucg, actores, envio_id, E.CON_DIFERENCIA_RECEPCION, bultos[0])
    payload = {"zona_id": str(zona_activa), "confirma_diferencia": True}
    evento = _registra(sesion_lucg, actores, T.CLASIFICADO, envio_id, bulto_id=bultos[0], payload=payload)
    guardado = sesion_lucg.execute(
        text("select payload from app.eventos where id = :i"), {"i": evento}
    ).scalar_one()
    assert guardado["confirma_diferencia"] is True
    assert _estados(sesion_lucg, envio_id)[0] == "DISPONIBLE_ASIGNACION"


def test_clasificado_sin_diferencia_no_exige_confirmacion(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    """El otro bulto (RECIBIDO_BODEGA) se clasifica sin confirmación aunque su hermano tenga diferencia."""
    envio_id, bultos = _envio(sesion_lucg)
    _corregir(sesion_lucg, actores, envio_id, E.CON_DIFERENCIA_RECEPCION, bultos[0])
    payload = {"zona_id": str(zona_activa)}
    _registra(sesion_lucg, actores, T.CLASIFICADO, envio_id, bulto_id=bultos[1], payload=payload)
    assert _estados(sesion_lucg, envio_id) == ["CON_DIFERENCIA_RECEPCION", "DISPONIBLE_ASIGNACION"]


# --- BLOQUEADO (D-16) ----------------------------------------------------------------------------------


@pytest.mark.parametrize("motivo", [None, "NO_EXISTE_MOTIVO", "inactivo", 3])
def test_bloqueado_sin_motivo_activo_es_motivo_invalido(
    sesion_lucg: Session, actores: Actores, motivo: Any
) -> None:
    envio_id, _ = _envio(sesion_lucg)
    valor = _motivo_inactivo(sesion_lucg) if motivo == "inactivo" else motivo
    payload = {"observacion": OBSERVACION} | ({} if valor is None else {"motivo": valor})
    err = _rechaza(sesion_lucg, actores, MotivoInvalido, T.BLOQUEADO, envio_id, payload=payload)
    assert (err.codigo, err.status) == ("MOTIVO_INVALIDO", 422)
    if isinstance(valor, str):
        assert valor not in err.detalle


@pytest.mark.parametrize("observacion", [None, "", "   ", 5])
def test_bloqueado_otro_exige_observacion(sesion_lucg: Session, actores: Actores, observacion: Any) -> None:
    envio_id, _ = _envio(sesion_lucg)
    payload = {"motivo": "OTRO"} | ({} if observacion is None else {"observacion": observacion})
    err = _rechaza(sesion_lucg, actores, PayloadInvalido, T.BLOQUEADO, envio_id, payload=payload)
    assert err.codigo == "PAYLOAD_INVALIDO"


def test_bloqueado_con_motivo_del_catalogo_sin_observacion(sesion_lucg: Session, actores: Actores) -> None:
    envio_id, _ = _envio(sesion_lucg)
    _registra(sesion_lucg, actores, T.BLOQUEADO, envio_id, payload={"motivo": "RETENIDO_POR_CUENTA"})
    assert _estados(sesion_lucg, envio_id) == ["BLOQUEADO_BODEGA"] * 2
    assert _zona_guardada(sesion_lucg, envio_id) is None


# --- DESBLOQUEADO (D-16, D-17) -------------------------------------------------------------------------


@pytest.mark.parametrize("observacion", [None, "  ", 9])
def test_desbloqueado_exige_observacion(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID, observacion: Any
) -> None:
    envio_id = _bloqueado(sesion_lucg, actores)
    payload: dict[str, Any] = {"zona_id": str(zona_activa)}
    if observacion is not None:
        payload["observacion"] = observacion
    err = _rechaza(sesion_lucg, actores, PayloadInvalido, T.DESBLOQUEADO, envio_id, payload=payload)
    assert err.codigo == "PAYLOAD_INVALIDO"


def test_desbloqueado_sin_zona_de_envio_sin_zona_es_zona_requerida(
    sesion_lucg: Session, actores: Actores
) -> None:
    envio_id = _bloqueado(sesion_lucg, actores)
    err = _rechaza(
        sesion_lucg, actores, ZonaRequerida, T.DESBLOQUEADO, envio_id, payload={"observacion": OBSERVACION}
    )
    assert (err.codigo, err.status) == ("ZONA_REQUERIDA", 422)


def test_desbloqueado_con_zona_libera_y_fija_la_zona(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    envio_id = _bloqueado(sesion_lucg, actores)
    payload = {"observacion": OBSERVACION, "zona_id": str(zona_activa)}
    _registra(sesion_lucg, actores, T.DESBLOQUEADO, envio_id, payload=payload)
    assert _estados(sesion_lucg, envio_id) == ["DISPONIBLE_ASIGNACION"] * 2
    assert _zona_guardada(sesion_lucg, envio_id) == zona_activa


def test_desbloqueado_de_envio_con_zona_la_conserva_sin_zona_id(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    envio_id, _ = _envio(sesion_lucg)
    _registra(sesion_lucg, actores, T.CLASIFICADO, envio_id, payload={"zona_id": str(zona_activa)})
    _registra(sesion_lucg, actores, T.BLOQUEADO, envio_id, payload={"motivo": "DATOS_INCOMPLETOS"})
    _registra(sesion_lucg, actores, T.DESBLOQUEADO, envio_id, payload={"observacion": OBSERVACION})
    assert _estados(sesion_lucg, envio_id) == ["DISPONIBLE_ASIGNACION"] * 2
    assert _zona_guardada(sesion_lucg, envio_id) == zona_activa


def test_desbloqueado_con_otra_zona_es_zona_distinta(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    envio_id, _ = _envio(sesion_lucg)
    _registra(sesion_lucg, actores, T.CLASIFICADO, envio_id, payload={"zona_id": str(zona_activa)})
    _registra(sesion_lucg, actores, T.BLOQUEADO, envio_id, payload={"motivo": "DATOS_INCOMPLETOS"})
    payload = {"observacion": OBSERVACION, "zona_id": str(crear_zona(sesion_lucg))}
    err = _rechaza(sesion_lucg, actores, ZonaDistinta, T.DESBLOQUEADO, envio_id, payload=payload)
    assert err.status == 409


@pytest.mark.parametrize("zona", ["inexistente", "inactiva", "no-es-uuid"])
def test_desbloqueado_con_zona_no_activa_es_zona_invalida(
    sesion_lucg: Session, actores: Actores, zona: str
) -> None:
    envio_id = _bloqueado(sesion_lucg, actores)
    valor = {"inexistente": str(uuid.uuid4()), "inactiva": str(_zona_inactiva(sesion_lucg))}.get(zona, zona)
    payload = {"observacion": OBSERVACION, "zona_id": valor}
    err = _rechaza(sesion_lucg, actores, ZonaInvalida, T.DESBLOQUEADO, envio_id, payload=payload)
    assert valor not in err.detalle


# --- invariante ZONA_REQUERIDA en otros caminos a DISPONIBLE_ASIGNACION (D-17, H3) ----------------------


@pytest.mark.parametrize(
    ("origen", "tipo", "payload"),
    [
        (E.ASIGNADO, T.DESASIGNADO, {}),
        (E.DEVUELTO_BODEGA, T.NOVEDAD_DECISION, {"decision": "REINTENTAR"}),  # D-15 de 3.4
    ],
)
def test_otro_evento_a_disponible_sin_zona_es_zona_requerida(
    sesion_lucg: Session, actores: Actores, origen: E, tipo: T, payload: dict[str, Any]
) -> None:
    envio_id, _ = _envio(sesion_lucg)
    _corregir(sesion_lucg, actores, envio_id, origen)  # CORRECCION sin zona: no se revalida (D-09 de 1.1)
    _rechaza(sesion_lucg, actores, ZonaRequerida, tipo, envio_id, payload=payload)


def test_correccion_a_disponible_sin_zona_no_se_revalida(sesion_lucg: Session, actores: Actores) -> None:
    envio_id, _ = _envio(sesion_lucg)
    _corregir(sesion_lucg, actores, envio_id, E.DISPONIBLE_ASIGNACION)
    assert _estados(sesion_lucg, envio_id) == ["DISPONIBLE_ASIGNACION"] * 2
    assert _zona_guardada(sesion_lucg, envio_id) is None


def test_bodega_se_valida_antes_que_el_custodio(sesion_lucg: Session, actores: Actores) -> None:
    """Orden permiso → idempotencia → matriz → bodega → custodio: con bodega inexistente y zona mala, ZONA."""
    envio_id, _ = _envio(sesion_lucg)
    ev = nuevo_evento(
        T.CLASIFICADO,
        ActorTipo.USUARIO,
        actor_id=actores["bodega"],
        envio_id=envio_id,
        ubicacion_id=uuid.uuid4(),
        payload={},
    )
    with pytest.raises(ZonaInvalida):
        registrar_evento(sesion_lucg, ev)


def test_matriz_antes_que_bodega(sesion_lucg: Session, actores: Actores) -> None:
    """Un DESBLOQUEADO sin payload desde RECIBIDO_BODEGA es transición inválida, no payload inválido."""
    from app.modules.envios.errores import TransicionInvalida

    envio_id, _ = _envio(sesion_lucg)
    _rechaza(sesion_lucg, actores, TransicionInvalida, T.DESBLOQUEADO, envio_id, payload={})
