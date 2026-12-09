"""Cargo de liquidación y su reverso por registrar_evento (fase 1.4, D-01, D-05; R14; ADR-016).

Todo corre en la transacción externa de `sesion_lucg` (contexto interno coordinador) y se revierte al final.
"""

import uuid
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.cargos import registrar_cargo_generado, registrar_reverso_cargo
from app.modules.envios.errores import (
    CorreccionInvalida,
    CorreccionSinPermiso,
    EnvioNoEncontrado,
    EventoIdReutilizado,
)
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    Actores,
    bultos_detalle,
    comparar_con_derivacion,
    de_usuario,
    envio_dos_bultos,
    llevar_a_ruta,
    proyeccion_guardada,
)
from tests.envios.test_correccion import _auditoria, _entregado
from tests.fabricas import crear_cuenta, fijar_contexto

MOTIVO = "Tarifa equivocada"


def _payload(entrega_id: uuid.UUID, **kw: Any) -> dict[str, Any]:
    """Payload del cargo según el contrato de cargos.py: solo ids, montos en texto, fechas y periodos."""
    return {
        "concepto": "ENTREGA",
        "repartidor_id": str(uuid.uuid4()),
        "tarifa_id": str(uuid.uuid4()),
        "valor_unitario": "1500.00",
        "cantidad": 1,
        "valor": "1500.00",
        "evento_entrega_id": str(entrega_id),
        "fecha_entrega": "2026-11-20",
        "semana_iso": "2026-W47",
        "periodo": "2026-11",
        "periodo_entrega": "2026-11",
        "version": 1,
        **kw,
    }


def _eventos(s: Session, evento_id: uuid.UUID) -> list[Any]:
    sql = (
        "select tipo::text as tipo, actor_tipo::text as actor_tipo, actor_id, corrige_evento_id, payload"
        " from app.eventos where id = :id"
    )
    return list(s.execute(text(sql), {"id": evento_id}).mappings())


def _con_cargo(s: Session) -> tuple[uuid.UUID, uuid.UUID, dict[str, Any]]:
    envio_id, entrega = _entregado(s)
    cargo_id, payload = uuid.uuid4(), _payload(entrega.evento_id)
    registrar_cargo_generado(s, cargo_id=cargo_id, envio_id=envio_id, payload=payload)
    return envio_id, cargo_id, payload


# --- cargo (D-01) ------------------------------------------------------------------------------------


def test_cargo_generado_no_mueve_el_envio(sesion_lucg: Session) -> None:
    envio_id, entrega = _entregado(sesion_lucg)
    antes = proyeccion_guardada(sesion_lucg, envio_id)
    cargo_id, payload = uuid.uuid4(), _payload(entrega.evento_id)
    r = registrar_cargo_generado(sesion_lucg, cargo_id=cargo_id, envio_id=envio_id, payload=payload)
    assert (r.evento_id, r.envio_id, r.duplicado) == (cargo_id, envio_id, False)
    assert r.estado_operativo is EstadoOperativo.ENTREGADO
    assert proyeccion_guardada(sesion_lucg, envio_id) == antes
    [ev] = _eventos(sesion_lucg, cargo_id)
    assert (ev["tipo"], ev["actor_tipo"], ev["actor_id"]) == ("CARGO_GENERADO", "SISTEMA", None)
    assert ev["payload"] == payload


def test_cargo_reenviado_es_duplicado(sesion_lucg: Session) -> None:
    envio_id, cargo_id, payload = _con_cargo(sesion_lucg)
    r = registrar_cargo_generado(sesion_lucg, cargo_id=cargo_id, envio_id=envio_id, payload=payload)
    assert r.duplicado
    assert len(_eventos(sesion_lucg, cargo_id)) == 1


def test_cargo_id_reutilizado_con_otro_valor(sesion_lucg: Session) -> None:
    envio_id, cargo_id, payload = _con_cargo(sesion_lucg)
    otro = {**payload, "valor": "2000.00", "valor_unitario": "2000.00"}
    with pytest.raises(EventoIdReutilizado):
        registrar_cargo_generado(sesion_lucg, cargo_id=cargo_id, envio_id=envio_id, payload=otro)
    [ev] = _eventos(sesion_lucg, cargo_id)
    assert ev["payload"]["valor"] == "1500.00"


def test_cargo_con_decimal_falla(sesion_lucg: Session) -> None:
    """Los montos viajan como texto decimal: serializar_json rechaza Decimal."""
    envio_id, entrega = _entregado(sesion_lucg)
    cargo_id = uuid.uuid4()
    with pytest.raises(ValueError, match="JSON"):
        registrar_cargo_generado(
            sesion_lucg,
            cargo_id=cargo_id,
            envio_id=envio_id,
            payload=_payload(entrega.evento_id, valor=Decimal("1500.00")),
        )
    assert _eventos(sesion_lucg, cargo_id) == []


# --- reverso (D-05; R14) -----------------------------------------------------------------------------


def test_reverso_cargo_corrige_sin_mover_el_envio(sesion_lucg: Session, coordinador: uuid.UUID) -> None:
    envio_id, cargo_id, payload = _con_cargo(sesion_lucg)
    antes = proyeccion_guardada(sesion_lucg, envio_id)
    actor, reverso_id = coordinador, uuid.uuid4()
    cargo = {**payload, "cantidad": -1, "valor": "-1500.00"}
    r = registrar_reverso_cargo(
        sesion_lucg,
        reverso_id=reverso_id,
        envio_id=envio_id,
        cargo_id=cargo_id,
        actor_id=actor,
        motivo=MOTIVO,
        cargo=cargo,
    )
    assert not r.duplicado and r.estado_operativo is EstadoOperativo.ENTREGADO
    assert proyeccion_guardada(sesion_lucg, envio_id) == antes
    [ev] = _eventos(sesion_lucg, reverso_id)
    assert (ev["tipo"], ev["actor_tipo"], ev["actor_id"], ev["corrige_evento_id"]) == (
        "CORRECCION",
        "USUARIO",
        actor,
        cargo_id,
    )
    assert ev["payload"] == {"motivo": MOTIVO, "cargo": cargo}  # sin estado_destino (Pitfall 3)
    [a] = _auditoria(sesion_lucg, envio_id)
    assert (a["accion"], a["objeto"], a["actor_id"], a["motivo"]) == ("CORRECCION", "envios", actor, MOTIVO)
    assert a["valor_nuevo"]["corrige_evento_id"] == str(cargo_id)
    # Reenviar el mismo reverso es un duplicado sin segunda auditoría.
    otra = registrar_reverso_cargo(
        sesion_lucg,
        reverso_id=reverso_id,
        envio_id=envio_id,
        cargo_id=cargo_id,
        actor_id=actor,
        motivo=MOTIVO,
        cargo=cargo,
    )
    assert otra.duplicado and len(_auditoria(sesion_lucg, envio_id)) == 1


def test_reverso_cargo_no_aplana_bultos_de_entrega_parcial(
    sesion_lucg: Session, actores: Actores, coordinador: uuid.UUID
) -> None:
    """D-04, Pitfall 3: el reverso sobre un envío ENTREGADO_PARCIAL de dos bultos conserva cada bulto."""
    envio_id, (b1, _) = envio_dos_bultos(sesion_lucg, crear_cuenta(sesion_lucg))
    llevar_a_ruta(sesion_lucg, actores, envio_id)
    entrega = registrar_evento(
        sesion_lucg, de_usuario(actores, TipoEvento.INTENTO_EXITOSO, envio_id=envio_id, bulto_id=b1)
    )
    assert entrega.estado_operativo is EstadoOperativo.ENTREGADO_PARCIAL
    cargo_id, payload = uuid.uuid4(), _payload(entrega.evento_id)
    registrar_cargo_generado(sesion_lucg, cargo_id=cargo_id, envio_id=envio_id, payload=payload)
    antes = (proyeccion_guardada(sesion_lucg, envio_id), bultos_detalle(sesion_lucg, envio_id))

    reverso_id = uuid.uuid4()
    r = registrar_reverso_cargo(
        sesion_lucg,
        reverso_id=reverso_id,
        envio_id=envio_id,
        cargo_id=cargo_id,
        actor_id=coordinador,
        motivo=MOTIVO,
        cargo={**payload, "cantidad": -1, "valor": "-1500.00"},
    )
    assert r.estado_operativo is EstadoOperativo.ENTREGADO_PARCIAL
    assert [b["estado"] for b in bultos_detalle(sesion_lucg, envio_id)] == ["ENTREGADO", "EN_RUTA"]
    assert (proyeccion_guardada(sesion_lucg, envio_id), bultos_detalle(sesion_lucg, envio_id)) == antes
    [ev] = _eventos(sesion_lucg, reverso_id)
    assert "estado_destino" not in ev["payload"]
    comparar_con_derivacion(sesion_lucg, envio_id)


def test_reverso_cargo_sin_permiso_desde_el_sistema(sesion_lucg: Session, actores: Actores) -> None:
    """D-06 de 2.2: el contexto de sistema no presta permisos; el repartidor no tiene envios.corregir."""
    envio_id, cargo_id, payload = _con_cargo(sesion_lucg)
    reverso_id = uuid.uuid4()
    fijar_contexto(sesion_lucg, "lucg", None, ["sistema"])
    try:
        with pytest.raises(CorreccionSinPermiso):
            registrar_reverso_cargo(
                sesion_lucg,
                reverso_id=reverso_id,
                envio_id=envio_id,
                cargo_id=cargo_id,
                actor_id=actores["repartidor"],
                motivo=MOTIVO,
                cargo=payload,
            )
    finally:
        fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    assert _eventos(sesion_lucg, reverso_id) == []


def test_reverso_cargo_de_otro_envio_falla(sesion_lucg: Session, coordinador: uuid.UUID) -> None:
    _, cargo_id, payload = _con_cargo(sesion_lucg)
    otro_envio, _ = _entregado(sesion_lucg)
    reverso_id = uuid.uuid4()
    with pytest.raises(CorreccionInvalida):
        registrar_reverso_cargo(
            sesion_lucg,
            reverso_id=reverso_id,
            envio_id=otro_envio,
            cargo_id=cargo_id,
            actor_id=coordinador,
            motivo=MOTIVO,
            cargo=payload,
        )
    assert _eventos(sesion_lucg, reverso_id) == []
    assert _auditoria(sesion_lucg, otro_envio) == []


def test_reverso_cargo_de_envio_inexistente(sesion_lucg: Session, coordinador: uuid.UUID) -> None:
    with pytest.raises(EnvioNoEncontrado):
        registrar_reverso_cargo(
            sesion_lucg,
            reverso_id=uuid.uuid4(),
            envio_id=uuid.uuid4(),
            cargo_id=uuid.uuid4(),
            actor_id=coordinador,
            motivo=MOTIVO,
            cargo={},
        )
