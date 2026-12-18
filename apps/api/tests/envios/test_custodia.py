"""Custodio verificado, «el actor es quien recibe», responsable del FALTANTE e idempotencia del conector
(D-11, D-12, D-13, D-15 de 2.2; T-2.2-29..31).

Este módulo redefine `sesion_lucg` sobre la conexión `postgres` de `conexion` (transacción que siempre se
revierte) con `set local role lucg_api` y el contexto de coordinador: así `registrar_evento` corre como en
las demás pruebas y `como_postgres` cambia lo que `lucg_api` no puede (bodegas, fichas, un evento legado).
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.modules.envios.consulta import obtener_envio
from app.modules.envios.errores import (
    CustodioInvalido,
    EventoIdReutilizado,
    EventoSinPermiso,
    HojaDeOtroRepartidor,
    HojaInvalida,
)
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    UBICACION,
    Actores,
    bultos_detalle,
    comparar_con_derivacion,
    datos_envio,
    de_usuario,
    envio_dos_bultos,
    hoja_de,
    llevar_a_ruta,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    registrar_salida_prueba,
    zona_de_catalogo,
)
from tests.fabricas import CONTEXTO_COORDINADOR, crear_actor, crear_cuenta, crear_usuario

_T = TipoEvento
USUARIO, CONECTOR = ActorTipo.USUARIO, ActorTipo.CONECTOR


@pytest.fixture
def sesion_lucg(conexion: Connection) -> Iterator[Session]:
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    s = Session(bind=conexion, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()


def como_postgres(s: Session, sql: str, params: dict[str, Any] | None = None) -> Any:
    """Ejecuta como `postgres` (catálogo de bodegas, fichas, evento legado) y vuelve a `lucg_api`."""
    s.execute(text("reset role"))
    try:
        return s.execute(text(sql), params or {})
    finally:
        s.execute(text("set local role lucg_api"))


def _bodega(s: Session, *, activo: bool) -> uuid.UUID:
    fila = como_postgres(
        s,
        "insert into app.bodegas (codigo, nombre, activo) values (:c, 'Bodega de prueba', :a) returning id",
        {"c": f"B{uuid.uuid4().hex[:8].upper()}", "a": activo},
    ).scalar_one()
    return uuid.UUID(str(fila))


def _ficha(s: Session, usuario: uuid.UUID, *, activo: bool) -> None:
    como_postgres(
        s, "update app.repartidores set activo = :a where usuario_id = :u", {"a": activo, "u": usuario}
    )


def _conteo(s: Session, envio_id: uuid.UUID) -> int:
    return int(
        s.execute(text("select count(*) from app.eventos where envio_id = :e"), {"e": envio_id}).scalar_one()
    )


def _guia_creada(s: Session, actores: Actores) -> uuid.UUID:
    cuenta, guia = crear_cuenta(s), f"GUIA{uuid.uuid4().hex[:10].upper()}"
    r = registrar_evento(s, de_usuario(actores, _T.ENVIO_CREADO), envio_nuevo=datos_envio(cuenta, guia))
    return r.envio_id


def _recibido(s: Session, actores: Actores) -> uuid.UUID:
    envio_id = _guia_creada(s, actores)
    registrar_evento(s, de_usuario(actores, _T.RECEPCION_ESCANEO, envio_id=envio_id, ubicacion_id=UBICACION))
    return envio_id


def _asignado(s: Session, actores: Actores, repartidor: uuid.UUID | None = None) -> uuid.UUID:
    """ASIGNADO a la hoja de hoy del repartidor indicado (por defecto el de `actores`; ADR-029 §3)."""
    envio_id = _recibido(s, actores)
    zona = zona_de_catalogo(s)
    hoja = hoja_de(s, repartidor or actores["repartidor"])
    for tipo in (_T.CLASIFICADO, _T.ASIGNADO):
        payload = payload_bodega(tipo, zona) | payload_rutas(tipo, hoja)
        registrar_evento(s, de_usuario(actores, tipo, envio_id=envio_id, payload=payload))
    return envio_id


def _recibe(s: Session, actor: uuid.UUID, envio_id: uuid.UUID, **extra: str) -> Any:
    """CUSTODIA_REPARTIDOR desde ASIGNADO con la hoja del actor (ADR-029 §3) y las claves `extra`."""
    payload = payload_rutas(_T.CUSTODIA_REPARTIDOR, hoja_de(s, actor)) | extra
    return nuevo_evento(_T.CUSTODIA_REPARTIDOR, USUARIO, actor_id=actor, envio_id=envio_id, payload=payload)


def _transfiere(s: Session, actor: uuid.UUID, envio_id: uuid.UUID, entrega: uuid.UUID, **extra: str) -> Any:
    """TRANSFERENCIA desde EN_PODER_REPARTIDOR con la hoja del actor y el custodio anterior (ADR-029 §3)."""
    payload = payload_rutas(_T.TRANSFERENCIA, hoja_de(s, actor), entrega=entrega) | extra
    return nuevo_evento(_T.TRANSFERENCIA, USUARIO, actor_id=actor, envio_id=envio_id, payload=payload)


def _rechaza_sin_rastro(s: Session, envio_id: uuid.UUID, ev: Any, error: type[Exception]) -> None:
    antes = _conteo(s, envio_id), bultos_detalle(s, envio_id)
    with pytest.raises(error):
        registrar_evento(s, ev)
    assert (_conteo(s, envio_id), bultos_detalle(s, envio_id)) == antes


# --- BODEGA: bodega activa del catálogo (D-11) ------------------------------------------------------


@pytest.mark.parametrize("ubicacion", ["nula", "inexistente", "inactiva"])
def test_recepcion_sin_bodega_valida(sesion_lucg: Session, actores: Actores, ubicacion: str) -> None:
    s = sesion_lucg
    envio_id = _guia_creada(s, actores)
    bodega = {"nula": None, "inexistente": uuid.uuid4(), "inactiva": _bodega(s, activo=False)}[ubicacion]
    ev = de_usuario(actores, _T.RECEPCION_ESCANEO, envio_id=envio_id, ubicacion_id=bodega)
    _rechaza_sin_rastro(s, envio_id, ev, CustodioInvalido)


def test_recepcion_en_bodega_principal(sesion_lucg: Session, actores: Actores) -> None:
    envio_id = _recibido(sesion_lucg, actores)
    [b] = bultos_detalle(sesion_lucg, envio_id)
    assert (b["estado"], b["custodia_tipo"], b["custodia_id"]) == ("RECIBIDO_BODEGA", "BODEGA", UBICACION)


def test_conector_sin_bodega_no_crea(sesion_lucg: Session) -> None:
    """El conector también deja un custodio válido: sin bodega, nada (ni el envío)."""
    cuenta, guia = crear_cuenta(sesion_lucg), "GUIASINBODEGA"
    with pytest.raises(CustodioInvalido):
        registrar_evento(
            sesion_lucg, nuevo_evento(_T.IMILE_LLEGADA, CONECTOR), envio_nuevo=datos_envio(cuenta, guia)
        )
    assert (
        sesion_lucg.execute(
            text("select count(*) from app.envios where cuenta_id = :c"), {"c": cuenta}
        ).scalar_one()
        == 0
    )


def test_fila_igual_no_verifica_custodio(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    """CLASIFICADO es «(igual)»: aunque la bodega que custodia quede inactiva, no se consulta ni falla."""
    envio_id = _recibido(sesion_lucg, actores)
    como_postgres(sesion_lucg, "update app.bodegas set activo = false where id = :b", {"b": UBICACION})
    ev = de_usuario(
        actores, _T.CLASIFICADO, envio_id=envio_id, payload=payload_bodega(_T.CLASIFICADO, zona_activa)
    )
    r = registrar_evento(sesion_lucg, ev)
    assert r.estado_operativo is EstadoOperativo.DISPONIBLE_ASIGNACION


# --- REPARTIDOR: usuario ACTIVO con ficha activa, que es el actor (D-11, D-12) -----------------------


def test_custodia_repartidor_con_ficha_activa(sesion_lucg: Session, actores: Actores) -> None:
    envio_id = _asignado(sesion_lucg, actores)
    repartidor = actores["repartidor"]
    ev = _recibe(sesion_lucg, repartidor, envio_id)
    assert registrar_evento(sesion_lucg, ev).estado_operativo is EstadoOperativo.EN_PODER_REPARTIDOR
    [b] = bultos_detalle(sesion_lucg, envio_id)
    assert (b["custodia_tipo"], b["custodia_id"]) == ("REPARTIDOR", repartidor)


@pytest.mark.parametrize("caso", ["ficha_inactiva", "sin_ficha", "superadministrador"])
def test_custodia_repartidor_sin_ficha_activa(sesion_lucg: Session, actores: Actores, caso: str) -> None:
    """T-2.2-29: con el permiso del tipo pero sin ficha activa no queda como custodio."""
    s = sesion_lucg
    if caso == "ficha_inactiva":
        actor = crear_actor(s, "repartidor", ficha_activa=False)
        envio_id = _asignado(s, actores, actor)  # en su propia hoja: llega al custodio
    else:
        actor = crear_usuario(s, ["repartidor"]) if caso == "sin_ficha" else actores["superadministrador"]
        envio_id = _asignado(s, actores)
    hoja = hoja_de(s, actor if caso == "ficha_inactiva" else actores["repartidor"])
    payload = payload_rutas(_T.CUSTODIA_REPARTIDOR, hoja)
    ev = nuevo_evento(_T.CUSTODIA_REPARTIDOR, USUARIO, actor_id=actor, envio_id=envio_id, payload=payload)
    # ADR-029 §3: rutas va antes que custodio. Sin ficha o superadministrador, el bulto está en la hoja
    # de otro repartidor (HojaDeOtroRepartidor); la ficha inactiva está en su propia hoja y la rechaza el
    # custodio (CustodioInvalido).
    error = CustodioInvalido if caso == "ficha_inactiva" else HojaDeOtroRepartidor
    _rechaza_sin_rastro(s, envio_id, ev, error)


def test_custodia_repartidor_usuario_inactivo(sesion_lucg: Session, actores: Actores) -> None:
    """Un usuario INACTIVO ni siquiera pasa el permiso (D-06): 403 antes de mirar la ficha."""
    actor = crear_actor(sesion_lucg, "repartidor", estado="INACTIVO")
    envio_id = _asignado(sesion_lucg, actores, actor)
    ev = _recibe(sesion_lucg, actor, envio_id)
    _rechaza_sin_rastro(sesion_lucg, envio_id, ev, EventoSinPermiso)


def test_custodia_para_otro_usuario(sesion_lucg: Session, actores: Actores) -> None:
    """D-12: el repartidor solo recibe para sí; el custodia_id del payload no puede ser otro."""
    envio_id = _asignado(sesion_lucg, actores)
    otro = crear_actor(sesion_lucg, "repartidor")
    ev = _recibe(sesion_lucg, actores["repartidor"], envio_id, custodia_id=str(otro))
    _rechaza_sin_rastro(sesion_lucg, envio_id, ev, CustodioInvalido)


def test_transferencia_para_otro_usuario(sesion_lucg: Session, actores: Actores) -> None:
    """D-12 en el servicio (WR-02): la TRANSFERENCIA tampoco acepta un custodia_id distinto del actor.

    ADR-029 §3 (Pitfall 6): rutas va antes que custodio y rechaza todo `custodia_id` en la transferencia
    con HojaInvalida, antes de que el custodio lo compare con el actor."""
    envio_id = _en_poder(sesion_lucg, actores)
    b, otro = crear_actor(sesion_lucg, "repartidor"), crear_actor(sesion_lucg, "repartidor")
    ev = _transfiere(sesion_lucg, b, envio_id, actores["repartidor"], custodia_id=str(otro))
    _rechaza_sin_rastro(sesion_lucg, envio_id, ev, HojaInvalida)
    with pytest.raises(HojaInvalida) as exc:
        registrar_evento(sesion_lucg, ev)
    assert (exc.value.codigo, exc.value.status) == ("HOJA_INVALIDA", 422)
    assert str(otro) not in exc.value.detalle and str(b) not in exc.value.detalle


def test_custodia_con_payload_igual_al_actor(sesion_lucg: Session, actores: Actores) -> None:
    envio_id = _asignado(sesion_lucg, actores)
    repartidor = actores["repartidor"]
    registrar_evento(sesion_lucg, _recibe(sesion_lucg, repartidor, envio_id, custodia_id=str(repartidor)))
    [b] = bultos_detalle(sesion_lucg, envio_id)
    assert (b["custodia_tipo"], b["custodia_id"]) == ("REPARTIDOR", repartidor)


def _asignado_con_su_custodia(s: Session, actores: Actores) -> uuid.UUID:
    """ASIGNADO en la hoja del repartidor y ya bajo su custodia («(igual)»). Antes de la revisión de 3.4 se
    llegaba por REPROGRAMADO · ASIGNADO; desde CR-02 ese ASIGNADO se rechaza (EN_PODER_REPARTIDOR), así que
    la custodia la pone una CORRECCION del coordinador (la hoja vigente se conserva)."""
    envio_id = _asignado(s, actores)
    repartidor = actores["repartidor"]
    payload = {"motivo": "Custodia mal registrada", "custodia": {"tipo": "REPARTIDOR", "id": str(repartidor)}}
    registrar_evento(s, de_usuario(actores, _T.CORRECCION, envio_id=envio_id, payload=payload))
    [b] = bultos_detalle(s, envio_id)
    assert (b["estado"], b["custodia_id"]) == ("ASIGNADO", repartidor)
    return envio_id


@pytest.mark.parametrize("ficha_activa", [True, False])
def test_custodio_sin_cambio_se_verifica(sesion_lucg: Session, actores: Actores, ficha_activa: bool) -> None:
    """La fila ASIGNADO·CUSTODIA_REPARTIDOR fija la custodia: se verifica aunque el custodio sea el mismo."""
    s = sesion_lucg
    envio_id = _asignado_con_su_custodia(s, actores)
    repartidor = actores["repartidor"]
    _ficha(s, repartidor, activo=ficha_activa)
    ev = _recibe(s, repartidor, envio_id)
    if ficha_activa:
        assert registrar_evento(s, ev).estado_operativo is EstadoOperativo.EN_PODER_REPARTIDOR
    else:
        _rechaza_sin_rastro(s, envio_id, ev, CustodioInvalido)


# --- TRANSFERENCIA (D-12) ---------------------------------------------------------------------------


def _en_poder(s: Session, actores: Actores, repartidor: uuid.UUID | None = None) -> uuid.UUID:
    """EN_PODER_REPARTIDOR del repartidor indicado (por defecto el de `actores`), en su hoja (ADR-029 §3)."""
    custodio = repartidor or actores["repartidor"]
    envio_id = _asignado(s, actores, custodio)
    registrar_evento(s, _recibe(s, custodio, envio_id))
    return envio_id


def test_transferencia_entre_repartidores(sesion_lucg: Session, actores: Actores) -> None:
    envio_id = _en_poder(sesion_lucg, actores)
    b = crear_actor(sesion_lucg, "repartidor")
    r = registrar_evento(sesion_lucg, _transfiere(sesion_lucg, b, envio_id, actores["repartidor"]))
    assert r.estado_operativo is EstadoOperativo.EN_PODER_REPARTIDOR
    [bulto] = bultos_detalle(sesion_lucg, envio_id)
    assert (bulto["custodia_tipo"], bulto["custodia_id"]) == ("REPARTIDOR", b)
    comparar_con_derivacion(sesion_lucg, envio_id)


def test_transferencia_a_repartidor_sin_ficha_activa(sesion_lucg: Session, actores: Actores) -> None:
    envio_id = _en_poder(sesion_lucg, actores)
    b = crear_actor(sesion_lucg, "repartidor", ficha_activa=False)
    ev = _transfiere(sesion_lucg, b, envio_id, actores["repartidor"])
    _rechaza_sin_rastro(sesion_lucg, envio_id, ev, CustodioInvalido)


def test_transferencia_a_si_mismo_con_ficha_inactiva(sesion_lucg: Session, actores: Actores) -> None:
    """La TRANSFERENCIA siempre fija la custodia: aunque la terna no cambie, la ficha se verifica."""
    envio_id = _en_poder(sesion_lucg, actores)
    repartidor = actores["repartidor"]
    hoja = hoja_de(sesion_lucg, repartidor)  # la hoja antes de desactivar la ficha
    _ficha(sesion_lucg, repartidor, activo=False)
    payload = payload_rutas(_T.TRANSFERENCIA, hoja, entrega=repartidor)
    ev = nuevo_evento(_T.TRANSFERENCIA, USUARIO, actor_id=repartidor, envio_id=envio_id, payload=payload)
    _rechaza_sin_rastro(sesion_lucg, envio_id, ev, CustodioInvalido)


def test_transferencia_troncal_no_exige_ficha(sesion_lucg: Session, actores: Actores) -> None:
    """GUIA_CREADA·TRANSFERENCIA → VEHICULO_TRONCAL: la custodia no es REPARTIDOR, no hay ficha que mirar."""
    envio_id = _guia_creada(sesion_lucg, actores)
    ev = nuevo_evento(_T.TRANSFERENCIA, USUARIO, actor_id=actores["superadministrador"], envio_id=envio_id)
    assert registrar_evento(sesion_lucg, ev).estado_operativo is EstadoOperativo.EN_TRANSITO_A_LUCG
    [b] = bultos_detalle(sesion_lucg, envio_id)
    assert (b["custodia_tipo"], b["custodia_id"]) == ("VEHICULO_TRONCAL", None)


# --- CORRECCION con custodia ------------------------------------------------------------------------


def test_correccion_con_custodia(sesion_lucg: Session, actores: Actores) -> None:
    envio_id = _recibido(sesion_lucg, actores)

    def correccion(bodega: uuid.UUID) -> Any:
        payload = {"motivo": "Bodega mal registrada", "custodia": {"tipo": "BODEGA", "id": str(bodega)}}
        return de_usuario(actores, _T.CORRECCION, envio_id=envio_id, payload=payload)

    _rechaza_sin_rastro(sesion_lucg, envio_id, correccion(uuid.uuid4()), CustodioInvalido)
    otra = _bodega(sesion_lucg, activo=True)
    registrar_evento(sesion_lucg, correccion(otra))
    [b] = bultos_detalle(sesion_lucg, envio_id)
    assert (b["estado"], b["custodia_tipo"], b["custodia_id"]) == ("RECIBIDO_BODEGA", "BODEGA", otra)


# --- FALTANTE: responsable (D-13) -------------------------------------------------------------------

#: D-11 de 3.4: el FALTANTE de usuario exige una observación.
_FALTANTE = {"observacion": "No volvió al cerrar la ruta"}


def _dos_en_ruta(s: Session, actores: Actores) -> tuple[uuid.UUID, list[uuid.UUID], list[uuid.UUID]]:
    """Envío de dos bultos EN_RUTA, cada uno con un repartidor distinto: (envío, bultos, repartidores)."""
    envio_id, bultos = envio_dos_bultos(s, crear_cuenta(s))
    repartidores = [actores["repartidor"], crear_actor(s, "repartidor")]
    zona = zona_de_catalogo(s)
    for bulto, repartidor in zip(bultos, repartidores, strict=True):
        hoja = hoja_de(s, repartidor)
        for tipo in (_T.CLASIFICADO, _T.ASIGNADO):
            payload = payload_bodega(tipo, zona) | payload_rutas(tipo, hoja)
            ev = de_usuario(actores, tipo, envio_id=envio_id, bulto_id=bulto, payload=payload)
            registrar_evento(s, ev)
        for tipo in (_T.CUSTODIA_REPARTIDOR, _T.RUTA_INICIADA):
            if tipo is _T.RUTA_INICIADA:  # D-02 de 3.3: bodega registra la salida antes de la ruta
                registrar_salida_prueba(s, hoja)
            payload = payload_rutas(tipo, hoja)
            ev = nuevo_evento(
                tipo, USUARIO, actor_id=repartidor, envio_id=envio_id, bulto_id=bulto, payload=payload
            )
            registrar_evento(s, ev)
    return envio_id, bultos, repartidores


def test_faltante_guarda_responsable_por_bulto(sesion_lucg: Session, actores: Actores) -> None:
    s = sesion_lucg
    envio_id, bultos, repartidores = _dos_en_ruta(s, actores)
    ev = de_usuario(actores, _T.FALTANTE, envio_id=envio_id, payload=_FALTANTE)
    assert registrar_evento(s, ev).estado_operativo is EstadoOperativo.FALTANTE
    payload = s.execute(text("select payload from app.eventos where id = :i"), {"i": ev.id}).scalar_one()
    assert payload["_servidor"]["responsables"] == [
        {"bulto_id": str(b), "custodia_tipo": "REPARTIDOR", "custodia_id": str(r)}
        for b, r in zip(bultos, repartidores, strict=True)
    ]
    assert [(b["estado"], b["custodia_tipo"]) for b in bultos_detalle(s, envio_id)] == [
        ("FALTANTE", "NINGUNA")
    ] * 2
    comparar_con_derivacion(s, envio_id)
    vista = obtener_envio(s, envio_id, interno=False)
    [faltante] = [e for e in vista["eventos"] if e["tipo"] == "FALTANTE"]
    assert "_servidor" not in faltante["payload"]


def test_faltante_y_retorno_a_bodega(sesion_lucg: Session, actores: Actores) -> None:
    """D-17 en el servicio: un faltante que aparece vuelve a bodega como DEVUELTO_BODEGA."""
    envio_id = _recibido(sesion_lucg, actores)
    llevar_a_ruta(sesion_lucg, actores, envio_id)
    registrar_evento(sesion_lucg, de_usuario(actores, _T.FALTANTE, envio_id=envio_id, payload=_FALTANTE))
    ev = de_usuario(actores, _T.RETORNO_BODEGA, envio_id=envio_id, ubicacion_id=UBICACION)
    assert registrar_evento(sesion_lucg, ev).estado_operativo is EstadoOperativo.DEVUELTO_BODEGA
    [b] = bultos_detalle(sesion_lucg, envio_id)
    assert (b["custodia_tipo"], b["custodia_id"]) == ("BODEGA", UBICACION)


# --- idempotencia del conector con eventos legados (D-15, Pitfall 5) --------------------------------


def _llegada_legada(s: Session) -> tuple[uuid.UUID, uuid.UUID, datetime, dict[str, Any]]:
    """Envío del conector y, insertada como postgres sin tocar la proyección, una llegada sin bodega (como
    las de antes de 0014). Hora del servidor clock_timestamp() (Pitfall 8)."""
    cuenta, guia = crear_cuenta(s), f"GUIA{uuid.uuid4().hex[:10].upper()}"
    r = registrar_evento(
        s,
        nuevo_evento(_T.IMILE_LLEGADA, CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(cuenta, guia),
    )
    legado, hora, payload = uuid.uuid4(), datetime.now(UTC), {"scan": "legado"}
    como_postgres(
        s,
        "insert into app.eventos (id, envio_id, cuenta_id, tipo, hora_servidor, hora_dispositivo, actor_tipo,"
        " payload) values (:id, :e, :c, 'IMILE_LLEGADA', clock_timestamp(), :h, 'CONECTOR',"
        " cast(:p as jsonb))",
        {"id": legado, "e": r.envio_id, "c": cuenta, "h": hora, "p": '{"scan": "legado"}'},
    )
    return r.envio_id, legado, hora, payload


def test_reimportacion_legada_es_duplicado(sesion_lucg: Session) -> None:
    envio_id, legado, hora, payload = _llegada_legada(sesion_lucg)
    antes = _conteo(sesion_lucg, envio_id)
    ev = nuevo_evento(
        _T.IMILE_LLEGADA,
        CONECTOR,
        id=legado,
        envio_id=envio_id,
        hora_dispositivo=hora,
        ubicacion_id=UBICACION,
        payload=payload,
    )
    assert registrar_evento(sesion_lucg, ev).duplicado is True
    assert _conteo(sesion_lucg, envio_id) == antes
    otra = _bodega(sesion_lucg, activo=True)
    with pytest.raises(EventoIdReutilizado) as e:
        registrar_evento(sesion_lucg, ev.model_copy(update={"ubicacion_id": otra}))
    assert e.value.diferencias == ["ubicacion_id"]
