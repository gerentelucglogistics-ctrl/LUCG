"""Pantalla del repartidor (fase 3.1, R40, R34; D-01..D-04; ADR-029 §3).

Servicio directo (`mi_hoja`, `recibir`, `transferir`) con los repartidores A y B reales de `actores`. La hoja
se resuelve siempre por el usuario de la sesión (`repartidores.usuario_id`), nunca por un id del cliente. La
recepción registra CUSTODIA_REPARTIDOR en la misma llamada con el repartidor como actor; la transferencia la
registra quien recibe. Leer un bulto ajeno no escribe nada y no existe el rechazo (D-04, PR-11). Los envíos
se crean con las fábricas de bodega (eventos reales, nunca INSERT de eventos).
"""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.etiquetas.codigo import codigo_etiqueta
from app.modules.hojas_ruta.comun import NAMESPACE_RUTAS, hoja_sin_candado
from app.modules.hojas_ruta.esquemas import RecepcionIn, RecepcionOut, TransferenciaIn
from app.modules.hojas_ruta.repartidor import mi_hoja, recibir, transferir
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.envios.conftest import Actores, crear_actores, de_usuario
from tests.fabricas import CONTEXTO_COORDINADOR
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos, crear_rotulo_repetido
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.recepcion.conftest import crear_cuenta_relacion

E = EstadoOperativo
T = TipoEvento
AHORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)
#: Datos del destinatario que ninguna salida del driver lleva (T-3.1-47).
_DESTINATARIO = ("destinatario", "telefono", "direccion")


# --- fixtures y ayudas ----------------------------------------------------------------------------------


@pytest.fixture
def operacion(sesion_lucg: Session) -> Actores:
    """Actores de los envíos (bodega, repartidor, coordinador, superadministrador): los de las fábricas."""
    return crear_actores(sesion_lucg)


@pytest.fixture
def cuenta_directo(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta DIRECTO (sin conector) ACTIVA con contrato vigente."""
    return crear_cuenta_relacion(sesion_lucg, "DIRECTO")


def _repartidor(usuario: uuid.UUID) -> Principal:
    return Principal(user_id=str(usuario), org_tipo="lucg", org_id=None, roles=["repartidor"])


@pytest.fixture
def rep_a(actores: ActoresRutas) -> Principal:
    return _repartidor(actores.repartidor_a.usuario_id)


@pytest.fixture
def rep_b(actores: ActoresRutas) -> Principal:
    return _repartidor(actores.repartidor_b.usuario_id)


@pytest.fixture
def hoja_a(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:
    """Hoja ABIERTA de hoy del repartidor A con su vehículo por defecto."""
    return crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a
    )


@pytest.fixture
def hoja_b(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:
    """Hoja ABIERTA de hoy del repartidor B."""
    return crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_b.repartidor_id, vehiculo_id=actores.vehiculo_b
    )


def _contexto_coordinador(s: Session) -> None:
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)


def _disponible(s: Session, cuenta: uuid.UUID, operacion: Actores, *, n: int = 1, **kw: Any) -> EnvioBultos:
    _contexto_coordinador(s)
    return crear_envio_bultos(s, cuenta, n=n, estado=E.DISPONIBLE_ASIGNACION, actores=operacion, **kw)


def _asignar(s: Session, operacion: Actores, e: EnvioBultos, hoja_id: uuid.UUID, *bultos: int) -> None:
    """ASIGNADO por `registrar_evento` (preparación) de los bultos (índices) del envío a la hoja."""
    _contexto_coordinador(s)
    h = hoja_sin_candado(s, hoja_id)
    payload = {
        "hoja_ruta_id": str(h.id),
        "vehiculo_id": str(h.vehiculo_id),
        "repartidor_id": str(h.repartidor_id),
    }
    for i in bultos or range(len(e.bultos)):
        ev = de_usuario(operacion, T.ASIGNADO, envio_id=e.envio_id, bulto_id=e.bultos[i], payload=payload)
        registrar_evento(s, ev)


def _guia(s: Session, envio_id: uuid.UUID) -> str:
    guia: str = s.execute(
        text("select guia_lucg from app.envios where id = :e"), {"e": envio_id}
    ).scalar_one()
    return guia


def _clave() -> str:
    return str(uuid.uuid4())


def _leer(codigo: str) -> RecepcionIn:
    return RecepcionIn(codigo=codigo, hora_dispositivo=AHORA)


def _bulto(s: Session, bulto_id: uuid.UUID) -> dict[str, Any]:
    fila = s.execute(
        text(
            "select estado::text as estado, custodia_tipo::text as custodia_tipo, custodia_id, hoja_ruta_id"
            " from app.bultos where id = :b"
        ),
        {"b": bulto_id},
    ).mappings()
    return dict(fila.one())


def _eventos(s: Session, envio_id: uuid.UUID) -> int:
    return int(
        s.execute(text("select count(*) from app.eventos where envio_id = :e"), {"e": envio_id}).scalar_one()
    )


def _ultimo(s: Session, bulto_id: uuid.UUID, tipo: str) -> dict[str, Any]:
    fila = s.execute(
        text(
            "select id, actor_id, ubicacion_id, payload from app.eventos where bulto_id = :b and tipo = :t"
            " order by hora_servidor desc, id desc limit 1"
        ),
        {"b": bulto_id, "t": tipo},
    ).mappings()
    return dict(fila.one())


def _sin_destinatario(r: RecepcionOut) -> None:
    assert not set(RecepcionOut.model_fields) & set(_DESTINATARIO)
    assert not any(k in r.model_dump() for k in _DESTINATARIO)


# --- mi hoja (D-01) ---------------------------------------------------------------------------------------


def test_mi_hoja_sin_hoja_hoy_es_nula(sesion_lucg: Session, rep_a: Principal) -> None:
    r = mi_hoja(sesion_lucg, rep_a)
    assert r.fecha == hoy_bogota() and r.hoja is None


def test_mi_hoja_con_bultos_por_recibir(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    actores: ActoresRutas,
    rep_a: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=3)
    _asignar(s, operacion, e, hoja_a)
    r = mi_hoja(s, rep_a)
    assert r.hoja is not None and r.hoja.id == hoja_a and r.hoja.estado == "ABIERTA"
    assert r.hoja.fecha == hoy_bogota() and r.hoja.numero >= 1
    assert r.hoja.vehiculo_placa == hoja_sin_candado(s, hoja_a).vehiculo_placa
    assert [b.bulto_id for b in r.hoja.por_recibir] == e.bultos and r.hoja.recibidos == []
    assert [b.posicion for b in r.hoja.por_recibir] == ["1 de 3", "2 de 3", "3 de 3"]
    assert all(b.municipio and b.guia and b.codigo_mostrado for b in r.hoja.por_recibir)
    assert not any(k in r.model_dump_json() for k in _DESTINATARIO)


def test_mi_hoja_b_no_ve_la_de_a(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_b: Principal,
    hoja_a: uuid.UUID,
) -> None:
    e = _disponible(sesion_lucg, cuenta_directo, operacion)
    _asignar(sesion_lucg, operacion, e, hoja_a)
    assert mi_hoja(sesion_lucg, rep_b).hoja is None


def test_mi_hoja_cerrada_no_cuenta(sesion_lucg: Session, actores: ActoresRutas, rep_a: Principal) -> None:
    crear_hoja(
        sesion_lucg,
        repartidor_id=actores.repartidor_a.repartidor_id,
        vehiculo_id=actores.vehiculo_a,
        estado="CERRADA",
    )
    assert mi_hoja(sesion_lucg, rep_a).hoja is None


# --- recibir bulto por bulto en una llamada (D-02, D-04) ------------------------------------------------


def test_recibir_bulto_asignado_registra_custodia_del_repartidor(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    actores: ActoresRutas,
    rep_a: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=3)
    _asignar(s, operacion, e, hoja_a)
    clave = _clave()
    r = recibir(s, rep_a, _leer(e.codigos[1]), clave)
    assert r.resultado == "RECIBIDO" and r.bulto_id == e.bultos[1] and r.envio_id == e.envio_id
    assert r.evento_id == uuid.uuid5(NAMESPACE_RUTAS, f"recepciones:{clave}:{e.bultos[1]}")
    assert r.posicion == "2 de 3" and r.estado_bulto is E.EN_PODER_REPARTIDOR
    assert (r.recibidos, r.total) == (1, 3) and r.municipio and r.guia_lucg
    _sin_destinatario(r)

    b = _bulto(s, e.bultos[1])
    usuario_a = actores.repartidor_a.usuario_id
    assert b == {
        "estado": "EN_PODER_REPARTIDOR",
        "custodia_tipo": "REPARTIDOR",
        "custodia_id": usuario_a,
        "hoja_ruta_id": hoja_a,
    }
    ev = _ultimo(s, e.bultos[1], "CUSTODIA_REPARTIDOR")
    h = hoja_sin_candado(s, hoja_a)
    assert ev["actor_id"] == usuario_a and ev["ubicacion_id"] is None
    assert ev["payload"] == {"hoja_ruta_id": str(hoja_a), "vehiculo_id": str(h.vehiculo_id)}
    # Lo no escaneado sigue ASIGNADO en bodega.
    assert _bulto(s, e.bultos[0])["estado"] == "ASIGNADO"
    assert _bulto(s, e.bultos[0])["custodia_tipo"] == "BODEGA"

    hoja = mi_hoja(s, rep_a).hoja
    assert hoja is not None
    assert [x.bulto_id for x in hoja.recibidos] == [e.bultos[1]]
    assert [x.bulto_id for x in hoja.por_recibir] == [e.bultos[0], e.bultos[2]]


def test_recibir_otra_clave_ya_recibido_sin_evento(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _asignar(s, operacion, e, hoja_a)
    assert recibir(s, rep_a, _leer(e.codigos[0]), _clave()).resultado == "RECIBIDO"
    antes = _eventos(s, e.envio_id)
    r = recibir(s, rep_a, _leer(e.codigos[0]), _clave())
    assert r.resultado == "YA_RECIBIDO" and r.evento_id is None and r.bulto_id == e.bultos[0]
    assert _eventos(s, e.envio_id) == antes


def test_recibir_misma_clave_misma_respuesta(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _asignar(s, operacion, e, hoja_a)
    clave = _clave()
    primero = recibir(s, rep_a, _leer(e.codigos[0]), clave)
    antes = _eventos(s, e.envio_id)
    segundo = recibir(s, rep_a, _leer(e.codigos[0]), clave)
    assert primero == segundo and segundo.resultado == "RECIBIDO"
    assert _eventos(s, e.envio_id) == antes


def test_recibir_guia_de_varios_bultos_pide_el_codigo_del_bulto(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    # Sin código propio: la consola elegiría por la guía; el repartidor certifica caja por caja.
    e = _disponible(s, cuenta_directo, operacion, n=2, codigo_propio=False)
    _asignar(s, operacion, e, hoja_a)
    antes = _eventos(s, e.envio_id)
    r = recibir(s, rep_a, _leer(_guia(s, e.envio_id)), _clave())
    assert r.resultado == "LEER_CODIGO_BULTO" and r.bulto_id is None
    assert _eventos(s, e.envio_id) == antes


def test_recibir_guia_de_un_bulto_lo_recibe(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _asignar(s, operacion, e, hoja_a)
    r = recibir(s, rep_a, _leer(_guia(s, e.envio_id)), _clave())
    assert r.resultado == "RECIBIDO" and r.bulto_id == e.bultos[0] and r.posicion == "1 de 1"


def test_recibir_etiqueta_lucg_da_el_bulto_de_esa_posicion(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=3, codigo_propio=False)
    _asignar(s, operacion, e, hoja_a)
    r = recibir(s, rep_a, _leer(codigo_etiqueta(_guia(s, e.envio_id), 2)), _clave())
    assert r.resultado == "RECIBIDO" and r.bulto_id == e.bultos[1] and r.posicion == "2 de 3"


def test_recibir_bulto_de_la_hoja_de_b_no_en_tu_hoja(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _asignar(s, operacion, e, hoja_b)
    antes = _eventos(s, e.envio_id)
    r = recibir(s, rep_a, _leer(e.codigos[0]), _clave())
    assert r.resultado == "NO_EN_TU_HOJA" and r.evento_id is None and r.estado_bulto is E.ASIGNADO
    assert _eventos(s, e.envio_id) == antes
    assert _bulto(s, e.bultos[0])["hoja_ruta_id"] == hoja_b


def test_recibir_bulto_disponible_no_en_tu_hoja(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    antes = _eventos(s, e.envio_id)
    r = recibir(s, rep_a, _leer(e.codigos[0]), _clave())
    assert r.resultado == "NO_EN_TU_HOJA" and r.estado_bulto is E.DISPONIBLE_ASIGNACION
    assert _eventos(s, e.envio_id) == antes


def test_recibir_codigo_inexistente_no_encontrado(
    sesion_lucg: Session, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    r = recibir(sesion_lucg, rep_a, _leer(f"NOEXISTE{uuid.uuid4().hex[:8]}"), _clave())
    assert r.resultado == "NO_ENCONTRADO" and r.bulto_id is None


def test_recibir_rotulo_repetido_ambiguo_sin_candidatos_ajenos(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    hoja_a: uuid.UUID,
) -> None:
    _contexto_coordinador(sesion_lucg)
    codigo, _ = crear_rotulo_repetido(sesion_lucg, cuenta_directo, actores=operacion)
    r = recibir(sesion_lucg, rep_a, _leer(codigo), _clave())
    assert r.resultado == "AMBIGUO" and r.bulto_id is None and r.candidatos == []


def test_recibir_sin_hoja_hoy(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, rep_a: Principal
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    r = recibir(s, rep_a, _leer(e.codigos[0]), _clave())
    assert r.resultado == "SIN_HOJA" and r.bulto_id is None


def test_recibir_bulto_en_poder_de_b_transferible_sin_escribir(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    actores: ActoresRutas,
    rep_a: Principal,
    rep_b: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _asignar(s, operacion, e, hoja_b)
    assert recibir(s, rep_b, _leer(e.codigos[0]), _clave()).resultado == "RECIBIDO"
    antes = _eventos(s, e.envio_id)
    clave = _clave()
    r = recibir(s, rep_a, _leer(e.codigos[0]), clave)
    nombre_b = s.execute(
        text("select nombre from app.repartidores where id = :r"), {"r": actores.repartidor_b.repartidor_id}
    ).scalar_one()
    assert r.resultado == "TRANSFERIBLE" and r.bulto_id == e.bultos[0]
    assert r.entrega_repartidor_nombre == nombre_b and r.evento_id is None
    assert _eventos(s, e.envio_id) == antes
    # WR-05: app.idempotencia no guarda el nombre; el reenvío lo vuelve a leer.
    guardado = s.execute(
        text("select respuesta::text from app.idempotencia where clave = :c"),
        {"c": f"hojas_ruta.recepciones:{clave}"},
    ).scalar_one()
    assert nombre_b not in guardado
    assert recibir(s, rep_a, _leer(e.codigos[0]), clave) == r
    assert _bulto(s, e.bultos[0])["custodia_id"] == actores.repartidor_b.usuario_id


def test_recibir_con_hoja_en_curso_recarga(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    actores: ActoresRutas,
    rep_a: Principal,
) -> None:
    s = sesion_lucg
    hoja = crear_hoja(
        s, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a, estado="EN_CURSO"
    )
    e = _disponible(s, cuenta_directo, operacion)
    _asignar(s, operacion, e, hoja)
    r = recibir(s, rep_a, _leer(e.codigos[0]), _clave())
    assert r.resultado == "RECIBIDO" and _bulto(s, e.bultos[0])["hoja_ruta_id"] == hoja


# --- transferencia escaneada por quien recibe (D-03, Pitfalls 5 y 6) ------------------------------------


def _transfer(bulto_id: uuid.UUID) -> TransferenciaIn:
    return TransferenciaIn(bulto_id=bulto_id, hora_dispositivo=AHORA)


def _en_poder_de_a(
    s: Session, operacion: Actores, cuenta: uuid.UUID, rep_a: Principal, hoja_a: uuid.UUID
) -> EnvioBultos:
    """Envío de un bulto ASIGNADO a la hoja de A y recibido por A (EN_PODER_REPARTIDOR, custodia de A)."""
    e = _disponible(s, cuenta, operacion)
    _asignar(s, operacion, e, hoja_a)
    assert recibir(s, rep_a, _leer(e.codigos[0]), _clave()).resultado == "RECIBIDO"
    return e


def _eventos_de_actor(s: Session, envio_id: uuid.UUID, actor: uuid.UUID) -> int:
    return int(
        s.execute(
            text("select count(*) from app.eventos where envio_id = :e and actor_id = :a"),
            {"e": envio_id, "a": actor},
        ).scalar_one()
    )


def _error(exc: pytest.ExceptionInfo[ErrorDominio]) -> tuple[str, int]:
    return exc.value.codigo, exc.value.status


def test_transfer_registra_transferencia_con_actor_quien_recibe(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    actores: ActoresRutas,
    rep_a: Principal,
    rep_b: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _en_poder_de_a(s, operacion, cuenta_directo, rep_a, hoja_a)
    usuario_a, usuario_b = actores.repartidor_a.usuario_id, actores.repartidor_b.usuario_id
    de_a = _eventos_de_actor(s, e.envio_id, usuario_a)
    clave = _clave()
    r = transferir(s, rep_b, _transfer(e.bultos[0]), clave)
    assert r.evento_id == uuid.uuid5(NAMESPACE_RUTAS, f"transferencias:{clave}:{e.bultos[0]}")
    assert (r.bulto_id, r.envio_id, r.hoja_ruta_id) == (e.bultos[0], e.envio_id, hoja_b)
    assert r.estado_bulto is E.EN_PODER_REPARTIDOR

    ev = _ultimo(s, e.bultos[0], "TRANSFERENCIA")
    h = hoja_sin_candado(s, hoja_b)
    assert ev["actor_id"] == usuario_b and ev["ubicacion_id"] is None
    assert ev["payload"] == {
        "hoja_ruta_id": str(hoja_b),
        "vehiculo_id": str(h.vehiculo_id),
        "entrega_repartidor_id": str(usuario_a),  # usuarios.id, nunca repartidores.id (Pitfall 12)
    }
    assert "custodia_id" not in ev["payload"]
    assert _bulto(s, e.bultos[0]) == {
        "estado": "EN_PODER_REPARTIDOR",
        "custodia_tipo": "REPARTIDOR",
        "custodia_id": usuario_b,
        "hoja_ruta_id": hoja_b,
    }
    assert _eventos_de_actor(s, e.envio_id, usuario_a) == de_a  # quien entrega no registra nada
    hoja_de_b = mi_hoja(s, rep_b).hoja
    assert hoja_de_b is not None and [x.bulto_id for x in hoja_de_b.recibidos] == [e.bultos[0]]
    hoja_de_a = mi_hoja(s, rep_a).hoja
    assert hoja_de_a is not None and hoja_de_a.recibidos == []


def test_transfer_misma_clave_misma_respuesta_sin_evento(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    rep_b: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _en_poder_de_a(s, operacion, cuenta_directo, rep_a, hoja_a)
    clave = _clave()
    primero = transferir(s, rep_b, _transfer(e.bultos[0]), clave)
    antes = _eventos(s, e.envio_id)
    assert transferir(s, rep_b, _transfer(e.bultos[0]), clave) == primero
    assert _eventos(s, e.envio_id) == antes
    # Ya es de B: otra clave ya no es transferible (es propio).
    with pytest.raises(ErrorDominio) as exc:
        transferir(s, rep_b, _transfer(e.bultos[0]), _clave())
    assert _error(exc) == ("NO_TRANSFERIBLE", 409)


@pytest.mark.parametrize("estado", [E.DISPONIBLE_ASIGNACION, E.GUIA_CREADA])
def test_transfer_bulto_en_bodega_o_sin_recibir_409(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_b: Principal,
    hoja_b: uuid.UUID,
    estado: EstadoOperativo,
) -> None:
    s = sesion_lucg
    _contexto_coordinador(s)
    e = crear_envio_bultos(s, cuenta_directo, n=1, estado=estado, actores=operacion)
    antes = _eventos(s, e.envio_id)
    with pytest.raises(ErrorDominio) as exc:
        transferir(s, rep_b, _transfer(e.bultos[0]), _clave())
    assert _error(exc) == ("NO_TRANSFERIBLE", 409)
    assert _eventos(s, e.envio_id) == antes
    assert _bulto(s, e.bultos[0])["estado"] == estado.value  # GUIA_CREADA no pasa a EN_TRANSITO_A_LUCG


def test_transfer_bulto_asignado_409(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_b: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _asignar(s, operacion, e, hoja_a)
    with pytest.raises(ErrorDominio) as exc:
        transferir(s, rep_b, _transfer(e.bultos[0]), _clave())
    assert _error(exc) == ("NO_TRANSFERIBLE", 409)
    assert _bulto(s, e.bultos[0])["estado"] == "ASIGNADO"


def test_transfer_bulto_propio_409(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    hoja_a: uuid.UUID,
) -> None:
    e = _en_poder_de_a(sesion_lucg, operacion, cuenta_directo, rep_a, hoja_a)
    with pytest.raises(ErrorDominio) as exc:
        transferir(sesion_lucg, rep_a, _transfer(e.bultos[0]), _clave())
    assert _error(exc) == ("NO_TRANSFERIBLE", 409)


def test_transfer_sin_hoja_hoy_409(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    rep_b: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _en_poder_de_a(s, operacion, cuenta_directo, rep_a, hoja_a)
    antes = _eventos(s, e.envio_id)
    with pytest.raises(ErrorDominio) as exc:
        transferir(s, rep_b, _transfer(e.bultos[0]), _clave())
    assert _error(exc) == ("SIN_HOJA_HOY", 409)
    assert _eventos(s, e.envio_id) == antes


def test_transfer_con_hoja_cerrada_409(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    actores: ActoresRutas,
    rep_a: Principal,
    rep_b: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    crear_hoja(
        s, repartidor_id=actores.repartidor_b.repartidor_id, vehiculo_id=actores.vehiculo_b, estado="CERRADA"
    )
    e = _en_poder_de_a(s, operacion, cuenta_directo, rep_a, hoja_a)
    with pytest.raises(ErrorDominio) as exc:
        transferir(s, rep_b, _transfer(e.bultos[0]), _clave())
    assert _error(exc) == ("SIN_HOJA_HOY", 409)


def test_transfer_bulto_inexistente_404(sesion_lucg: Session, rep_b: Principal, hoja_b: uuid.UUID) -> None:
    with pytest.raises(ErrorDominio) as exc:
        transferir(sesion_lucg, rep_b, _transfer(uuid.uuid4()), _clave())
    assert _error(exc) == ("BULTO_NO_ENCONTRADO", 404)


def test_transfer_con_hoja_en_curso_de_quien_recibe(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    actores: ActoresRutas,
    rep_a: Principal,
    rep_b: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    hoja = crear_hoja(
        s, repartidor_id=actores.repartidor_b.repartidor_id, vehiculo_id=actores.vehiculo_b, estado="EN_CURSO"
    )
    e = _en_poder_de_a(s, operacion, cuenta_directo, rep_a, hoja_a)
    r = transferir(s, rep_b, _transfer(e.bultos[0]), _clave())
    assert r.hoja_ruta_id == hoja and _bulto(s, e.bultos[0])["hoja_ruta_id"] == hoja
