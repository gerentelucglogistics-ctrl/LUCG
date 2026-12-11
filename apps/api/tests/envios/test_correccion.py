"""CORRECCION en registrar_evento: rol, payload, corrige_evento_id y auditoría (D-09, D-10; R14).

Todo corre en la transacción externa de `sesion_lucg` (contexto interno coordinador) y se revierte al final.
"""

import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import (
    CorreccionInvalida,
    CorreccionSinPermiso,
    PayloadInvalido,
    ZonaInvalida,
)
from app.modules.envios.esquemas import EventoRegistrado
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    PAYLOAD_SINIESTRO,
    UBICACION,
    Actores,
    actor_para,
    bultos_detalle,
    bultos_guardados,
    comparar_con_derivacion,
    datos_envio,
    de_usuario,
    envio_dos_bultos,
    nuevo_evento,
)
from tests.fabricas import crear_actor, crear_cuenta, fijar_contexto
from tests.fabricas_bodega import crear_zona

CONECTOR, USUARIO = ActorTipo.CONECTOR, ActorTipo.USUARIO
MOTIVO = "Entrega registrada por error"


def _entregado(s: Session) -> tuple[uuid.UUID, EventoRegistrado]:
    """Envío ENTREGADO vía IMILE_LLEGADA + IMILE_ENTREGA; devuelve el envío y el registro de la entrega."""
    cuenta, guia = crear_cuenta(s), f"GUIA{uuid.uuid4().hex[:10].upper()}"
    llegada = registrar_evento(
        s,
        nuevo_evento(TipoEvento.IMILE_LLEGADA, CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(cuenta, guia, bultos=[guia, f"{guia}-2"]),
    )
    entrega = registrar_evento(s, nuevo_evento(TipoEvento.IMILE_ENTREGA, CONECTOR, envio_id=llegada.envio_id))
    assert entrega.estado_operativo is EstadoOperativo.ENTREGADO
    return llegada.envio_id, entrega


def _correccion(
    envio_id: uuid.UUID, actor_id: uuid.UUID | None, payload: dict[str, Any] | None = None, **kw: Any
) -> Any:
    return nuevo_evento(
        TipoEvento.CORRECCION,
        USUARIO,
        envio_id=envio_id,
        actor_id=actor_id,
        payload=payload if payload is not None else {"estado_destino": "RECIBIDO_BODEGA", "motivo": MOTIVO},
        **kw,
    )


def _envio(s: Session, envio_id: uuid.UUID) -> Any:
    return s.execute(text("select * from app.envios where id = :id"), {"id": envio_id}).mappings().one()


def _auditoria(s: Session, envio_id: uuid.UUID) -> list[Any]:
    return list(
        s.execute(
            text("select * from app.auditoria where objeto = 'envios' and objeto_id = :id order by id"),
            {"id": envio_id},
        ).mappings()
    )


def _conteo(s: Session, envio_id: uuid.UUID) -> tuple[int, int]:
    """(eventos, filas de auditoría) del envío; leído con contexto interno."""
    eventos = s.execute(
        text("select count(*) from app.eventos where envio_id = :id"), {"id": envio_id}
    ).scalar_one()
    return int(eventos), len(_auditoria(s, envio_id))


# --- terminal y payload (D-09) ---------------------------------------------------------------------


def test_correccion_terminal_sale_de_entregado(sesion_lucg: Session, coordinador: uuid.UUID) -> None:
    envio_id, _ = _entregado(sesion_lucg)
    ev = _correccion(envio_id, coordinador)
    r = registrar_evento(sesion_lucg, ev)
    assert r.estado_operativo is EstadoOperativo.RECIBIDO_BODEGA and not r.duplicado
    assert _envio(sesion_lucg, envio_id)["estado_operativo"] == "RECIBIDO_BODEGA"
    assert [b[0] for b in bultos_guardados(sesion_lucg, envio_id)] == ["RECIBIDO_BODEGA"] * 2
    payload = sesion_lucg.execute(
        text("select payload from app.eventos where id = :id"), {"id": ev.id}
    ).scalar_one()
    assert payload == {"estado_destino": "RECIBIDO_BODEGA", "motivo": MOTIVO}


def test_correccion_custodia_fija_envio_ybultos_guardados(
    sesion_lucg: Session, coordinador: uuid.UUID
) -> None:
    envio_id, _ = _entregado(sesion_lucg)
    bodega = UBICACION
    payload = {
        "estado_destino": "RECIBIDO_BODEGA",
        "motivo": MOTIVO,
        "custodia": {"tipo": "BODEGA", "id": str(bodega)},
    }
    registrar_evento(sesion_lucg, _correccion(envio_id, coordinador, payload))
    envio = _envio(sesion_lucg, envio_id)
    assert (envio["custodia_tipo"], envio["custodia_id"]) == ("BODEGA", bodega)
    assert bultos_guardados(sesion_lucg, envio_id) == [("RECIBIDO_BODEGA", "BODEGA", bodega)] * 2


@pytest.mark.parametrize(
    "payload",
    [
        {"estado_destino": "RECIBIDO_BODEGA"},
        {"estado_destino": "RECIBIDO_BODEGA", "motivo": "   "},
        {"estado_destino": "NO_EXISTE", "motivo": MOTIVO},
        # Sin estado_destino ya no es inválida: no cambia estado ni custodia (A8, ADR-023).
    ],
)
def test_correccion_payload_invalido_no_inserta(
    sesion_lucg: Session, coordinador: uuid.UUID, payload: dict[str, Any]
) -> None:
    envio_id, _ = _entregado(sesion_lucg)
    antes = _conteo(sesion_lucg, envio_id)
    with pytest.raises(CorreccionInvalida):
        registrar_evento(sesion_lucg, _correccion(envio_id, coordinador, payload))
    assert _conteo(sesion_lucg, envio_id) == antes
    assert _envio(sesion_lucg, envio_id)["estado_operativo"] == "ENTREGADO"


# --- corrige_evento_id (D-09; T-01.1-25) -----------------------------------------------------------


def _corrige_guardado(s: Session, evento_id: uuid.UUID) -> Any:
    return s.execute(
        text("select corrige_evento_id from app.eventos where id = :id"), {"id": evento_id}
    ).scalar_one()


def test_correccion_corrige_evento_id_en_columna(sesion_lucg: Session, coordinador: uuid.UUID) -> None:
    envio_id, entrega = _entregado(sesion_lucg)
    ev = _correccion(envio_id, coordinador, corrige_evento_id=entrega.evento_id)
    registrar_evento(sesion_lucg, ev)
    assert _corrige_guardado(sesion_lucg, ev.id) == entrega.evento_id


def test_correccion_corrige_evento_id_en_payload_va_a_la_columna(
    sesion_lucg: Session, coordinador: uuid.UUID
) -> None:
    envio_id, entrega = _entregado(sesion_lucg)
    payload = {
        "estado_destino": "RECIBIDO_BODEGA",
        "motivo": MOTIVO,
        "corrige_evento_id": str(entrega.evento_id),
    }
    ev = _correccion(envio_id, coordinador, payload)
    registrar_evento(sesion_lucg, ev)
    assert _corrige_guardado(sesion_lucg, ev.id) == entrega.evento_id
    # Reenviar lo mismo (sin la columna, solo en el payload) sigue siendo un duplicado.
    assert registrar_evento(sesion_lucg, ev).duplicado


def test_correccion_corrige_evento_id_columna_y_payload_distintos(
    sesion_lucg: Session, coordinador: uuid.UUID
) -> None:
    envio_id, entrega = _entregado(sesion_lucg)
    payload = {"estado_destino": "RECIBIDO_BODEGA", "motivo": MOTIVO, "corrige_evento_id": str(uuid.uuid4())}
    antes = _conteo(sesion_lucg, envio_id)
    with pytest.raises(CorreccionInvalida):
        registrar_evento(
            sesion_lucg, _correccion(envio_id, coordinador, payload, corrige_evento_id=entrega.evento_id)
        )
    assert _conteo(sesion_lucg, envio_id) == antes


def test_correccion_corrige_evento_id_de_otro_envio_o_inexistente(
    sesion_lucg: Session, coordinador: uuid.UUID
) -> None:
    envio_id, _ = _entregado(sesion_lucg)
    _, otra_entrega = _entregado(sesion_lucg)
    antes = _conteo(sesion_lucg, envio_id)
    for corrige in (otra_entrega.evento_id, uuid.uuid4()):
        with pytest.raises(CorreccionInvalida):
            registrar_evento(sesion_lucg, _correccion(envio_id, coordinador, corrige_evento_id=corrige))
    assert _conteo(sesion_lucg, envio_id) == antes
    assert _envio(sesion_lucg, envio_id)["estado_operativo"] == "ENTREGADO"


def test_correccion_corrige_evento_id_mal_formado_en_payload(
    sesion_lucg: Session, coordinador: uuid.UUID
) -> None:
    envio_id, _ = _entregado(sesion_lucg)
    payload = {"estado_destino": "RECIBIDO_BODEGA", "motivo": MOTIVO, "corrige_evento_id": "no-uuid"}
    with pytest.raises(CorreccionInvalida):
        registrar_evento(sesion_lucg, _correccion(envio_id, coordinador, payload))


# --- auditoría (D-09; T-01.1-24) -------------------------------------------------------------------


def test_correccion_auditoria_en_la_misma_transaccion(sesion_lucg: Session, coordinador: uuid.UUID) -> None:
    envio_id, _ = _entregado(sesion_lucg)
    actor = coordinador
    ev = _correccion(envio_id, actor, {"estado_destino": "RECIBIDO_BODEGA", "motivo": f"  {MOTIVO} "})
    registrar_evento(sesion_lucg, ev)
    filas = _auditoria(sesion_lucg, envio_id)
    assert len(filas) == 1
    a = filas[0]
    assert (a["accion"], a["objeto"], a["objeto_id"], a["actor_id"], a["motivo"]) == (
        "CORRECCION",
        "envios",
        envio_id,
        actor,
        MOTIVO,
    )
    assert a["valor_anterior"] == {
        "estado": "ENTREGADO",
        "custodia_tipo": "DESTINATARIO",
        "custodia_id": None,
        "estado_recaudo": "NO_APLICA",
        "estado_facturacion": "FACTURABLE",
        "marcas": [],
        "zona_id": None,
    }
    assert a["valor_nuevo"] == {
        **a["valor_anterior"],
        "estado": "RECIBIDO_BODEGA",
        "evento_id": str(ev.id),
        "corrige_evento_id": None,
    }


def test_correccion_idempotente_sin_segunda_auditoria(sesion_lucg: Session, coordinador: uuid.UUID) -> None:
    envio_id, _ = _entregado(sesion_lucg)
    ev = _correccion(envio_id, coordinador)
    registrar_evento(sesion_lucg, ev)
    r = registrar_evento(sesion_lucg, ev)
    assert r.duplicado and r.estado_operativo is EstadoOperativo.RECIBIDO_BODEGA
    assert _conteo(sesion_lucg, envio_id)[1] == 1


# --- rol (D-10; T-01.1-23) -------------------------------------------------------------------------


def test_correccion_rol_coordinador_y_superadministrador_pasan(
    sesion_lucg: Session, actores: Actores
) -> None:
    for rol, roles in (
        ("coordinador", ["coordinador"]),
        ("superadministrador", ["bodega", "superadministrador"]),
    ):
        envio_id, _ = _entregado(sesion_lucg)
        fijar_contexto(sesion_lucg, "lucg", None, roles)
        r = registrar_evento(sesion_lucg, _correccion(envio_id, actores[rol]))
        assert r.estado_operativo is EstadoOperativo.RECIBIDO_BODEGA
        fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])


@pytest.mark.parametrize("rol", ["bodega", "repartidor", "administrador", "operador", "consulta"])
def test_correccion_rol_sin_permiso_no_inserta(sesion_lucg: Session, rol: str) -> None:
    """D-06 de 2.2: cuenta el rol del actor (app.usuario_sesion), no el del contexto (aquí coordinador)."""
    envio_id, _ = _entregado(sesion_lucg)
    cuenta = _envio(sesion_lucg, envio_id)["cuenta_id"]
    actor = crear_actor(sesion_lucg, rol, cuenta_id=cuenta)
    antes = _conteo(sesion_lucg, envio_id)
    with pytest.raises(CorreccionSinPermiso):
        registrar_evento(sesion_lucg, _correccion(envio_id, actor))
    assert _conteo(sesion_lucg, envio_id) == antes
    assert _envio(sesion_lucg, envio_id)["estado_operativo"] == "ENTREGADO"


def test_correccion_reenviada_sin_rol_es_403_no_duplicado(
    sesion_lucg: Session, coordinador: uuid.UUID
) -> None:
    """El permiso se exige antes de la idempotencia: reenviar la corrección a nombre de un actor sin
    permiso no la da por registrada."""
    envio_id, _ = _entregado(sesion_lucg)
    ev = _correccion(envio_id, coordinador)
    registrar_evento(sesion_lucg, ev)
    otro = ev.model_copy(update={"actor_id": crear_actor(sesion_lucg, "repartidor")})
    with pytest.raises(CorreccionSinPermiso):
        registrar_evento(sesion_lucg, otro)


# --- actor y evento corregido (code-review ola 5) --------------------------------------------------


def test_correccion_sin_actor_id_no_inserta(sesion_lucg: Session) -> None:
    """La auditoría exige actor: una CORRECCION sin actor_id es inválida y no deja rastro."""
    envio_id, _ = _entregado(sesion_lucg)
    antes = _conteo(sesion_lucg, envio_id)
    with pytest.raises(CorreccionInvalida):
        registrar_evento(sesion_lucg, _correccion(envio_id, None))
    assert _conteo(sesion_lucg, envio_id) == antes
    assert _envio(sesion_lucg, envio_id)["estado_operativo"] == "ENTREGADO"


@pytest.mark.parametrize("en_payload", [False, True])
def test_corrige_evento_id_fuera_de_correccion_se_rechaza(
    sesion_lucg: Session, actores: Actores, en_payload: bool
) -> None:
    """Solo una CORRECCION apunta a otro evento; en cualquier otro tipo es PAYLOAD_INVALIDO."""
    envio_id, _ = _entregado(sesion_lucg)
    _, otra_entrega = _entregado(sesion_lucg)
    corrige = otra_entrega.evento_id
    kw: dict[str, Any] = (
        {"payload": {**PAYLOAD_SINIESTRO, "corrige_evento_id": str(corrige)}}
        if en_payload
        else {"payload": PAYLOAD_SINIESTRO, "corrige_evento_id": corrige}
    )
    actor = actor_para(actores, TipoEvento.SINIESTRO)
    antes = _conteo(sesion_lucg, envio_id)
    with pytest.raises(PayloadInvalido):
        registrar_evento(
            sesion_lucg, nuevo_evento(TipoEvento.SINIESTRO, USUARIO, envio_id=envio_id, actor_id=actor, **kw)
        )
    assert _conteo(sesion_lucg, envio_id) == antes


def test_correccion_auditoria_enlaza_el_evento(sesion_lucg: Session, coordinador: uuid.UUID) -> None:
    envio_id, entrega = _entregado(sesion_lucg)
    ev = _correccion(envio_id, coordinador, corrige_evento_id=entrega.evento_id)
    registrar_evento(sesion_lucg, ev)
    nuevo = _auditoria(sesion_lucg, envio_id)[0]["valor_nuevo"]
    assert (nuevo["evento_id"], nuevo["corrige_evento_id"]) == (str(ev.id), str(entrega.evento_id))
    assert "bulto_id" not in nuevo  # corrección del envío


# --- CORRECCION por bulto (D-04 de 2.2, ADR-023) ----------------------------------------------------


def _estados(s: Session, envio_id: uuid.UUID) -> list[str]:
    return [b["estado"] for b in bultos_detalle(s, envio_id)]


def test_correccion_por_bulto_cambia_solo_ese_bulto_y_audita(
    sesion_lucg: Session, coordinador: uuid.UUID
) -> None:
    envio_id, _ = _entregado(sesion_lucg)
    b1 = bultos_detalle(sesion_lucg, envio_id)[0]["id"]
    registrar_evento(sesion_lucg, _correccion(envio_id, coordinador, bulto_id=b1))
    assert _estados(sesion_lucg, envio_id) == ["RECIBIDO_BODEGA", "ENTREGADO"]
    comparar_con_derivacion(sesion_lucg, envio_id)
    [a] = _auditoria(sesion_lucg, envio_id)
    assert a["valor_nuevo"]["bulto_id"] == str(b1)
    assert a["valor_nuevo"]["estado"] == _envio(sesion_lucg, envio_id)["estado_operativo"]
    assert a["valor_anterior"]["estado"] == "ENTREGADO"


def test_correccion_por_bulto_sin_motivo_no_inserta(sesion_lucg: Session, coordinador: uuid.UUID) -> None:
    envio_id, _ = _entregado(sesion_lucg)
    b1 = bultos_detalle(sesion_lucg, envio_id)[0]["id"]
    antes = (_conteo(sesion_lucg, envio_id), bultos_detalle(sesion_lucg, envio_id))
    sin_motivo = _correccion(envio_id, coordinador, {"estado_destino": "RECIBIDO_BODEGA"}, bulto_id=b1)
    with pytest.raises(CorreccionInvalida):
        registrar_evento(sesion_lucg, sin_motivo)
    assert (_conteo(sesion_lucg, envio_id), bultos_detalle(sesion_lucg, envio_id)) == antes


def test_correccion_por_bulto_sin_estado_destino_no_cambia_nada(
    sesion_lucg: Session, coordinador: uuid.UUID
) -> None:
    """A8: solo motivo (con o sin bulto_id) no mueve estado ni custodia; queda la auditoría."""
    envio_id, _ = _entregado(sesion_lucg)
    b1 = bultos_detalle(sesion_lucg, envio_id)[0]["id"]
    registrar_evento(sesion_lucg, _correccion(envio_id, coordinador, bulto_id=b1))

    def foto() -> tuple[Any, ...]:
        return _envio(sesion_lucg, envio_id)["estado_operativo"], bultos_detalle(sesion_lucg, envio_id)

    antes = foto()
    for kw in ({"bulto_id": b1}, {}):
        registrar_evento(sesion_lucg, _correccion(envio_id, coordinador, {"motivo": MOTIVO}, **kw))
        assert foto() == antes
    assert _conteo(sesion_lucg, envio_id)[1] == 3
    comparar_con_derivacion(sesion_lucg, envio_id)


# --- CORRECCION de zona (D-06 de 2.5, ADR-028 §2) --------------------------------------------------


def _clasificado(s: Session, actores: Actores, zona: uuid.UUID) -> uuid.UUID:
    """Envío de dos bultos clasificado (DISPONIBLE_ASIGNACION) en la zona."""
    envio_id, _ = envio_dos_bultos(s, crear_cuenta(s))
    ev = de_usuario(actores, TipoEvento.CLASIFICADO, envio_id=envio_id, payload={"zona_id": str(zona)})
    registrar_evento(s, ev)
    return envio_id


def test_correccion_de_zona_cambia_solo_la_zona_y_audita(
    sesion_lucg: Session, actores: Actores, coordinador: uuid.UUID, zona_activa: uuid.UUID
) -> None:
    envio_id = _clasificado(sesion_lucg, actores, zona_activa)
    otra = crear_zona(sesion_lucg)
    antes = (_envio(sesion_lucg, envio_id)["estado_operativo"], bultos_detalle(sesion_lucg, envio_id))
    ev = _correccion(envio_id, coordinador, {"motivo": MOTIVO, "zona_id": str(otra)})
    registrar_evento(sesion_lucg, ev)
    envio = _envio(sesion_lucg, envio_id)
    assert envio["zona_id"] == otra
    assert (envio["estado_operativo"], bultos_detalle(sesion_lucg, envio_id)) == antes
    (a,) = _auditoria(sesion_lucg, envio_id)
    assert a["valor_anterior"]["zona_id"] == str(zona_activa)
    assert a["valor_nuevo"]["zona_id"] == str(otra)
    assert {
        k: v for k, v in a["valor_nuevo"].items() if k not in ("zona_id", "evento_id", "corrige_evento_id")
    } == {k: v for k, v in a["valor_anterior"].items() if k != "zona_id"}
    comparar_con_derivacion(sesion_lucg, envio_id)


def test_correccion_de_zona_por_bodega_es_403(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    envio_id = _clasificado(sesion_lucg, actores, zona_activa)
    antes = _conteo(sesion_lucg, envio_id)
    ev = _correccion(envio_id, actores["bodega"], {"motivo": MOTIVO, "zona_id": str(crear_zona(sesion_lucg))})
    with pytest.raises(CorreccionSinPermiso):
        registrar_evento(sesion_lucg, ev)
    assert _conteo(sesion_lucg, envio_id) == antes
    assert _envio(sesion_lucg, envio_id)["zona_id"] == zona_activa


@pytest.mark.parametrize("zona", ["inactiva", "inexistente"])
def test_correccion_de_zona_no_activa_es_zona_invalida(
    sesion_lucg: Session, actores: Actores, coordinador: uuid.UUID, zona_activa: uuid.UUID, zona: str
) -> None:
    envio_id = _clasificado(sesion_lucg, actores, zona_activa)
    if zona == "inactiva":
        valor = crear_zona(sesion_lucg)
        sesion_lucg.execute(text("update app.zonas set activo = false where id = :z"), {"z": valor})
    else:
        valor = uuid.uuid4()
    antes = _conteo(sesion_lucg, envio_id)
    with pytest.raises(ZonaInvalida) as info:
        registrar_evento(
            sesion_lucg, _correccion(envio_id, coordinador, {"motivo": MOTIVO, "zona_id": str(valor)})
        )
    assert str(valor) not in info.value.detalle
    assert _conteo(sesion_lucg, envio_id) == antes
    assert _envio(sesion_lucg, envio_id)["zona_id"] == zona_activa


def test_correccion_con_estado_y_zona_fija_las_dos(
    sesion_lucg: Session, coordinador: uuid.UUID, zona_activa: uuid.UUID
) -> None:
    envio_id, _ = _entregado(sesion_lucg)
    payload = {"motivo": MOTIVO, "estado_destino": "DISPONIBLE_ASIGNACION", "zona_id": str(zona_activa)}
    registrar_evento(sesion_lucg, _correccion(envio_id, coordinador, payload))
    envio = _envio(sesion_lucg, envio_id)
    assert (envio["estado_operativo"], envio["zona_id"]) == ("DISPONIBLE_ASIGNACION", zona_activa)
    comparar_con_derivacion(sesion_lucg, envio_id)
