"""registrar_evento contra Postgres local con RLS y el trigger de D-02 activos (D-01, D-03..D-07, D-11, D-12).

Todo corre en la transacción externa de `sesion_lucg` (contexto interno coordinador) y se revierte al final:
nunca se borran eventos.
"""

import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.modules.envios.derivacion import EventoAplicable, Proyeccion, derivar_estado
from app.modules.envios.errores import (
    EnvioNoEncontrado,
    EventoIdReutilizado,
    EventoPorBultoNoSoportado,
    PayloadInvalido,
    ReglasContratoInvalidas,
    TransicionInvalida,
)
from app.modules.envios.esquemas import DatosEnvioNuevo, EventoNuevo, EventoRegistrado
from app.modules.envios.estados import (
    MARCA_CONFLICTO,
    MARCA_SIN_LLEGADA,
    ActorTipo,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import crear_contrato, crear_cuenta, datos_envio, fijar_contexto, nuevo_evento

LLEGADA, ENTREGA = TipoEvento.IMILE_LLEGADA, TipoEvento.IMILE_ENTREGA
CONECTOR, USUARIO = ActorTipo.CONECTOR, ActorTipo.USUARIO


def _guia() -> str:
    return f"GUIA{uuid.uuid4().hex[:10].upper()}"


def _llegada(
    s: Session, cuenta: uuid.UUID, guia: str, *, datos: DatosEnvioNuevo | None = None, **kw: Any
) -> tuple[EventoNuevo, EventoRegistrado]:
    ev = nuevo_evento(LLEGADA, CONECTOR, **kw)
    return ev, registrar_evento(s, ev, envio_nuevo=datos or datos_envio(cuenta, guia))


def _envio(s: Session, envio_id: uuid.UUID) -> Any:
    return s.execute(text("select * from app.envios where id = :id"), {"id": envio_id}).mappings().one()


def _bultos(s: Session, envio_id: uuid.UUID) -> list[Any]:
    return list(
        s.execute(
            text("select * from app.bultos where envio_id = :id order by codigo"), {"id": envio_id}
        ).mappings()
    )


def _conteo_eventos(s: Session, envio_id: uuid.UUID) -> int:
    return int(
        s.execute(
            text("select count(*) from app.eventos where envio_id = :id"), {"id": envio_id}
        ).scalar_one()
    )


def _conteo_guia(s: Session, cuenta: uuid.UUID, guia: str) -> dict[str, int]:
    """Envíos, bultos, referencias y eventos que existan para una guía de la cuenta."""
    sql = {
        "referencias": "select count(*) from app.referencias_externas where cuenta_id = :c and valor = :g",
        "bultos": "select count(*) from app.bultos where cuenta_id = :c and codigo = :g",
        "envios": (
            "select count(*) from app.envios e where e.cuenta_id = :c and exists"
            " (select 1 from app.bultos b where b.envio_id = e.id and b.codigo = :g)"
        ),
        "eventos": (
            "select count(*) from app.eventos v join app.referencias_externas r on r.envio_id = v.envio_id"
            " where r.cuenta_id = :c and r.valor = :g"
        ),
    }
    return {k: int(s.execute(text(q), {"c": cuenta, "g": guia}).scalar_one()) for k, q in sql.items()}


def _proyeccion(fila: Any) -> tuple[Any, ...]:
    return (
        fila["estado_operativo"],
        fila["custodia_tipo"],
        fila["custodia_id"],
        fila["estado_recaudo"],
        fila["estado_facturacion"],
        sorted(fila["marcas"]),
    )


def _evento_guardado(s: Session, evento_id: uuid.UUID) -> Any:
    return (
        s.execute(
            text("select *, coordenadas[0] as cx, coordenadas[1] as cy from app.eventos where id = :id"),
            {"id": evento_id},
        )
        .mappings()
        .one()
    )


# --- creación (D-07) -------------------------------------------------------------------------------


def test_creacion_llegada_crea_envio_bulto_referencia_y_evento(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ubicacion = uuid.uuid4()
    ev, r = _llegada(sesion_lucg, cuenta, guia, ubicacion_id=ubicacion)

    assert r.duplicado is False and r.conflicto is None
    assert r.estado_operativo is EstadoOperativo.RECIBIDO_BODEGA
    envio = _envio(sesion_lucg, r.envio_id)
    assert envio["cuenta_id"] == cuenta
    assert envio["estado_operativo"] == "RECIBIDO_BODEGA"
    assert envio["custodia_tipo"] == "BODEGA" and envio["custodia_id"] == ubicacion
    assert re.fullmatch(r"LUCG\d{9}", envio["guia_lucg"])
    bultos = _bultos(sesion_lucg, r.envio_id)
    assert [(b["codigo"], b["estado"], b["custodia_tipo"]) for b in bultos] == [
        (guia, "RECIBIDO_BODEGA", "BODEGA")
    ]
    refs = sesion_lucg.execute(
        text("select tipo, valor from app.referencias_externas where envio_id = :id"), {"id": r.envio_id}
    ).all()
    assert [tuple(x) for x in refs] == [("guia_aliado", guia)]
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1
    assert _evento_guardado(sesion_lucg, ev.id)["envio_id"] == r.envio_id


def test_creacion_existente_reutiliza_el_envio(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    _, primero = _llegada(sesion_lucg, cuenta, guia)
    segundo = registrar_evento(
        sesion_lucg, nuevo_evento(ENTREGA, CONECTOR), envio_nuevo=datos_envio(cuenta, guia)
    )
    assert segundo.envio_id == primero.envio_id
    assert segundo.estado_operativo is EstadoOperativo.ENTREGADO
    assert _conteo_guia(sesion_lucg, cuenta, guia) == {
        "referencias": 1,
        "bultos": 1,
        "envios": 1,
        "eventos": 2,
    }


def test_creacion_con_envio_id_distinto_de_la_referencia_es_payload_invalido(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    _, r = _llegada(sesion_lucg, cuenta, guia)
    ev = nuevo_evento(ENTREGA, CONECTOR, envio_id=uuid.uuid4())
    with pytest.raises(PayloadInvalido):
        registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, guia))
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1


# --- fecha_limite y facturación (A6, D-15) -------------------------------------------------------


def test_fecha_limite_desde_contrato_vigente(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 2, "plazo_corte": "fin_de_dia"})
    martes_10 = datetime(2026, 12, 1, 10, 0, tzinfo=BOGOTA)
    _, r = _llegada(sesion_lucg, cuenta, _guia(), hora_dispositivo=martes_10)
    assert _envio(sesion_lucg, r.envio_id)["fecha_limite"] == datetime(2026, 12, 4, 4, 59, tzinfo=UTC)


def test_fecha_limite_nula_sin_contrato_y_facturable_por_defecto(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    envio = _envio(sesion_lucg, r.envio_id)
    assert envio["fecha_limite"] is None
    assert envio["estado_facturacion"] == "NO_FACTURABLE"
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    assert _envio(sesion_lucg, r.envio_id)["estado_facturacion"] == "FACTURABLE"  # «ENTREGADO» por defecto


def test_fecha_limite_sin_hora_dispositivo_usa_hora_servidor(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 1, "plazo_corte": "horas"})
    _, r = _llegada(sesion_lucg, cuenta, _guia(), hora_dispositivo=None)
    envio = _envio(sesion_lucg, r.envio_id)
    assert (envio["fecha_limite"] - r.hora_servidor).total_seconds() == 24 * 3600


def test_facturable_por_contrato_en_llegada(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {"evento_facturable": "RECIBIDO_BODEGA"})
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    envio = _envio(sesion_lucg, r.envio_id)
    assert envio["estado_facturacion"] == "FACTURABLE"
    assert envio["fecha_limite"] is None  # sin plazo_dias en las reglas


@pytest.mark.parametrize(
    "reglas",
    [{"plazo_dias": "dos"}, {"plazo_dias": 2, "plazo_habiles": "si"}, {"evento_facturable": 5}],
)
def test_reglas_contrato_invalidas_son_error_de_dominio(sesion_lucg: Session, reglas: dict[str, Any]) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    crear_contrato(sesion_lucg, cuenta, reglas)
    with pytest.raises(ReglasContratoInvalidas) as e:
        _llegada(sesion_lucg, cuenta, guia)
    assert e.value.codigo == "REGLAS_CONTRATO_INVALIDAS"
    assert _conteo_guia(sesion_lucg, cuenta, guia) == {
        "referencias": 0,
        "bultos": 0,
        "envios": 0,
        "eventos": 0,
    }


# --- entrega, custodia y conflictos (D-06, D-12) ----------------------------------------------------


def test_sin_llegada_entrega_crea_entregado_marcado(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    r = registrar_evento(
        sesion_lucg, nuevo_evento(ENTREGA, CONECTOR), envio_nuevo=datos_envio(cuenta, _guia())
    )
    assert r.estado_operativo is EstadoOperativo.ENTREGADO
    assert MARCA_SIN_LLEGADA in r.marcas
    envio = _envio(sesion_lucg, r.envio_id)
    assert MARCA_SIN_LLEGADA in envio["marcas"]
    assert envio["estado_facturacion"] == "FACTURABLE"
    assert envio["fecha_limite"] is None


def test_custodia_entrega_mueve_envio_y_todos_los_bultos(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    datos = datos_envio(cuenta, guia, bultos=[guia, f"{guia}-2"])
    _, r = _llegada(sesion_lucg, cuenta, guia, datos=datos)
    assert [b["estado"] for b in _bultos(sesion_lucg, r.envio_id)] == ["RECIBIDO_BODEGA"] * 2

    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    envio = _envio(sesion_lucg, r.envio_id)
    assert (envio["estado_operativo"], envio["custodia_tipo"]) == ("ENTREGADO", "DESTINATARIO")
    assert [
        (b["estado"], b["custodia_tipo"], b["custodia_id"]) for b in _bultos(sesion_lucg, r.envio_id)
    ] == [("ENTREGADO", "DESTINATARIO", None)] * 2


def test_conflicto_conector_marca_sin_cambiar_estado(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    _, r = _llegada(sesion_lucg, cuenta, guia)
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    ev = nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id, payload={"fila": 7})
    c = registrar_evento(sesion_lucg, ev)

    assert c.conflicto and c.duplicado is False
    assert c.estado_operativo is EstadoOperativo.ENTREGADO
    assert MARCA_CONFLICTO in c.marcas
    envio = _envio(sesion_lucg, r.envio_id)
    assert envio["estado_operativo"] == "ENTREGADO" and MARCA_CONFLICTO in envio["marcas"]
    guardado = _evento_guardado(sesion_lucg, ev.id)
    assert guardado["payload"]["fila"] == 7
    assert guardado["payload"]["_servidor"]["conflicto"] == c.conflicto
    assert guardado["payload"]["_servidor"]["estado_actual"] == "ENTREGADO"
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 3


# --- transiciones inválidas (D-05) -----------------------------------------------------------------


def test_invalida_no_inserta(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    antes = _proyeccion(_envio(sesion_lucg, r.envio_id))
    with pytest.raises(TransicionInvalida) as e:
        registrar_evento(sesion_lucg, nuevo_evento(TipoEvento.INTENTO_EXITOSO, USUARIO, envio_id=r.envio_id))
    assert e.value.status == 409
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1
    assert _proyeccion(_envio(sesion_lucg, r.envio_id)) == antes


def test_invalida_no_inserta_nuevo(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    with pytest.raises(TransicionInvalida):
        registrar_evento(
            sesion_lucg,
            nuevo_evento(TipoEvento.INTENTO_EXITOSO, USUARIO),
            envio_nuevo=datos_envio(cuenta, guia),
        )
    assert _conteo_guia(sesion_lucg, cuenta, guia) == {
        "referencias": 0,
        "bultos": 0,
        "envios": 0,
        "eventos": 0,
    }


# --- idempotencia (D-11) ---------------------------------------------------------------------------


def test_idempotencia_mismo_contenido_es_duplicado(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia, coordenadas=(7.88, -76.63), payload={"scan": "x"})
    otra = registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, guia))
    assert otra.duplicado is True
    assert (otra.evento_id, otra.envio_id, otra.hora_servidor) == (ev.id, r.envio_id, r.hora_servidor)
    assert otra.estado_operativo is EstadoOperativo.RECIBIDO_BODEGA
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1


def test_idempotencia_conflicto_reenviado_es_duplicado(sesion_lucg: Session) -> None:
    """Pitfall 4: el `_servidor` agregado al payload no rompe la comparación."""
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    ev = nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id, payload={"fila": 3})
    primero = registrar_evento(sesion_lucg, ev)
    otra = registrar_evento(sesion_lucg, ev)
    assert otra.duplicado is True
    assert otra.conflicto == primero.conflicto and otra.conflicto
    assert otra.hora_servidor == primero.hora_servidor
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 3


@pytest.mark.parametrize(
    "cambio",
    [{"payload": {"scan": "otro"}}, {"tipo": TipoEvento.IMILE_ENTREGA}, {"dispositivo_id": "otro"}],
)
def test_idempotencia_distinto_contenido_es_id_reutilizado(
    sesion_lucg: Session, cambio: dict[str, Any]
) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia, payload={"scan": "x"}, dispositivo_id="d1")
    antes = _proyeccion(_envio(sesion_lucg, r.envio_id))
    with pytest.raises(EventoIdReutilizado) as e:
        registrar_evento(sesion_lucg, ev.model_copy(update=cambio), envio_nuevo=datos_envio(cuenta, guia))
    assert (e.value.codigo, e.value.status) == ("EVENTO_ID_REUTILIZADO", 422)
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1
    assert _proyeccion(_envio(sesion_lucg, r.envio_id)) == antes


def test_idempotencia_antes_de_validar(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia)
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    otra = registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, guia))  # ya está ENTREGADO
    assert otra.duplicado is True
    assert otra.estado_operativo is EstadoOperativo.ENTREGADO


def test_idempot_sin_crear_con_otra_guia(sesion_lucg: Session) -> None:
    cuenta, guia, otra_guia = crear_cuenta(sesion_lucg), _guia(), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia)
    otra = registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, otra_guia))
    assert otra.duplicado is True and otra.envio_id == r.envio_id
    assert _conteo_guia(sesion_lucg, cuenta, otra_guia) == {
        "referencias": 0,
        "bultos": 0,
        "envios": 0,
        "eventos": 0,
    }


def test_idempot_reenvio_conector_sin_envio_id(sesion_lucg: Session) -> None:
    """El conector reenvía sin envio_id: se compara contra el envio_id del evento guardado."""
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia)
    assert ev.envio_id is None
    otra = registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, guia))
    assert otra.duplicado is True and otra.envio_id == r.envio_id
    # Con el envio_id explícito y correcto también es el mismo evento.
    explicito = registrar_evento(sesion_lucg, ev.model_copy(update={"envio_id": r.envio_id}))
    assert explicito.duplicado is True
    # Con otro envio_id ya no es el mismo contenido.
    with pytest.raises(EventoIdReutilizado):
        registrar_evento(sesion_lucg, ev.model_copy(update={"envio_id": uuid.uuid4()}))


# --- orden y proyección (D-02, D-03) ---------------------------------------------------------------


def _eventos_aplicables(s: Session, envio_id: uuid.UUID) -> list[EventoAplicable]:
    filas = s.execute(
        text(
            "select id, tipo, actor_tipo, hora_servidor, actor_id, ubicacion_id, payload from app.eventos"
            " where envio_id = :id order by hora_servidor, id"
        ),
        {"id": envio_id},
    ).mappings()
    return [
        EventoAplicable(
            id=f["id"],
            tipo=TipoEvento(f["tipo"]),
            actor_tipo=ActorTipo(f["actor_tipo"]),
            hora_servidor=f["hora_servidor"],
            actor_id=f["actor_id"],
            ubicacion_id=f["ubicacion_id"],
            payload=f["payload"],
        )
        for f in filas
    ]


def test_hora_servidor_creciente_en_una_transaccion_y_derivacion_coincide(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    # Horas del dispositivo al revés: no deben influir en el orden (D-03).
    _, r1 = _llegada(sesion_lucg, cuenta, _guia(), hora_dispositivo=datetime(2026, 12, 2, tzinfo=UTC))
    r2 = registrar_evento(
        sesion_lucg,
        nuevo_evento(
            ENTREGA, CONECTOR, envio_id=r1.envio_id, hora_dispositivo=datetime(2026, 12, 1, tzinfo=UTC)
        ),
    )
    r3 = registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r1.envio_id))
    assert r1.hora_servidor < r2.hora_servidor < r3.hora_servidor

    envio = _envio(sesion_lucg, r1.envio_id)
    derivada = derivar_estado(
        _eventos_aplicables(sesion_lucg, r1.envio_id), monto_recaudo=envio["monto_recaudo"]
    )
    guardada = Proyeccion(
        EstadoOperativo(envio["estado_operativo"]),
        TipoCustodia(envio["custodia_tipo"]),
        envio["custodia_id"],
        EstadoRecaudo(envio["estado_recaudo"]),
        EstadoFacturacion(envio["estado_facturacion"]),
        frozenset(envio["marcas"]),
    )
    assert derivada == guardada


def test_hora_update_directo_tras_registrar_es_rechazado(sesion_lucg: Session) -> None:
    """registrar_evento limpia app.evento_en_curso: otro UPDATE de la proyección en la transacción falla."""
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    assert sesion_lucg.execute(text("select current_setting('app.evento_en_curso', true)")).scalar_one() == ""
    with pytest.raises(DBAPIError, match="solo cambia con registrar_evento"), sesion_lucg.begin_nested():
        sesion_lucg.execute(
            text("update app.envios set estado_operativo = 'ANULADO' where id = :id"), {"id": r.envio_id}
        )
    with pytest.raises(DBAPIError, match="solo cambia con registrar_evento"), sesion_lucg.begin_nested():
        sesion_lucg.execute(
            text("update app.bultos set estado = 'ANULADO' where envio_id = :id"), {"id": r.envio_id}
        )
    assert _envio(sesion_lucg, r.envio_id)["estado_operativo"] == "RECIBIDO_BODEGA"


# --- campos (R11) ----------------------------------------------------------------------------------


def test_campos_r11_se_guardan(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    actor, ubicacion = uuid.uuid4(), uuid.uuid4()
    hora = datetime(2026, 12, 1, 9, 30, 15, 123456, tzinfo=BOGOTA)
    ev, r = _llegada(
        sesion_lucg,
        cuenta,
        _guia(),
        actor_id=actor,
        hora_dispositivo=hora,
        ubicacion_id=ubicacion,
        coordenadas=(7.8833, -76.6333),
        dispositivo_id="importador-1",
        payload={"scan_time": "2026-12-01 09:30", "ñandú": [1, 2.5, None]},
    )
    g = _evento_guardado(sesion_lucg, ev.id)
    assert (g["envio_id"], g["cuenta_id"], g["tipo"], g["actor_tipo"]) == (
        r.envio_id,
        cuenta,
        "IMILE_LLEGADA",
        "CONECTOR",
    )
    assert g["actor_id"] == actor and g["ubicacion_id"] == ubicacion
    assert g["hora_dispositivo"] == hora
    assert g["hora_servidor"] == r.hora_servidor
    assert (g["cx"], g["cy"]) == (7.8833, -76.6333)
    assert g["dispositivo_id"] == "importador-1"
    assert g["payload"] == {"scan_time": "2026-12-01 09:30", "ñandú": [1, 2.5, None]}
    assert g["bulto_id"] is None and g["corrige_evento_id"] is None


def test_payload_con_clave_reservada_se_rechaza() -> None:
    with pytest.raises(ValueError, match="_servidor"):
        nuevo_evento(LLEGADA, CONECTOR, payload={"_servidor": {}})


# --- errores de entrada y RLS ----------------------------------------------------------------------


def test_bulto_id_no_soportado(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    with pytest.raises(EventoPorBultoNoSoportado) as e:
        registrar_evento(
            sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id, bulto_id=uuid.uuid4())
        )
    assert (e.value.codigo, e.value.status) == ("EVENTO_POR_BULTO_NO_SOPORTADO", 422)
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1


def test_envio_inexistente(sesion_lucg: Session) -> None:
    with pytest.raises(EnvioNoEncontrado) as e:
        registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=uuid.uuid4()))
    assert e.value.status == 404


def test_envio_inexistente_sin_envio_id_ni_envio_nuevo(sesion_lucg: Session) -> None:
    with pytest.raises(PayloadInvalido):
        registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR))


def test_envio_inexistente_de_otra_cuenta_por_rls(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    fijar_contexto(sesion_lucg, "cuenta", crear_cuenta(sesion_lucg), [])
    with pytest.raises(EnvioNoEncontrado):
        registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1


# --- recaudo (D-15) --------------------------------------------------------------------------------


def test_recaudo_pendiente_y_cobrado_sin_tocar_estado(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    datos = datos_envio(cuenta, guia, monto_recaudo=Decimal("45000"))
    _, r = _llegada(sesion_lucg, cuenta, guia, datos=datos)
    assert _envio(sesion_lucg, r.envio_id)["estado_recaudo"] == "PENDIENTE"

    c = registrar_evento(sesion_lucg, nuevo_evento(TipoEvento.RECAUDO_COBRADO, USUARIO, envio_id=r.envio_id))
    envio = _envio(sesion_lucg, r.envio_id)
    assert envio["estado_recaudo"] == "COBRADO"
    assert c.estado_operativo is EstadoOperativo.RECIBIDO_BODEGA
    assert envio["estado_operativo"] == "RECIBIDO_BODEGA"


def test_recaudo_sin_monto_rechaza_cobro(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    assert _envio(sesion_lucg, r.envio_id)["estado_recaudo"] == "NO_APLICA"
    with pytest.raises(TransicionInvalida):
        registrar_evento(sesion_lucg, nuevo_evento(TipoEvento.RECAUDO_COBRADO, USUARIO, envio_id=r.envio_id))
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1
