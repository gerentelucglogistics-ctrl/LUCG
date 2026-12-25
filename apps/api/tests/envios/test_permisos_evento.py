"""Cada tipo de evento de actor USUARIO tiene un permiso (D-06) con el reparto de D-07, D-08 y D-09.

Primero la parte pura (mapa, documento y reparto); después la parte contra Postgres: `registrar_evento` con
un actor real por rol (29 tipos por 7 roles) y los casos de D-06, D-08, D-09 y D-10. Sin permiso → 403 sin
insertar nada (eventos, envío, bultos ni auditoría).
"""

import re
import uuid
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import CONTEXTO_SISTEMA
from app.core.errors import ErrorDominio
from app.core.permisos import EXTERNOS, INTERNOS, PERMISOS, permisos_de
from app.modules.envios.errores import (
    CorreccionInvalida,
    CorreccionSinPermiso,
    EventoSinPermiso,
    HojaDeOtroRepartidor,
    PayloadInvalido,
)
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import (
    EVENTOS_SIN_CAMBIO,
    FILA_CORRECCION,
    FILAS,
    ActorTipo,
    EstadoOperativo,
    TipoEvento,
)
from app.modules.envios.permisos_evento import PERMISO_EVENTO, permiso_de_evento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    PAYLOAD_SINIESTRO,
    UBICACION,
    Actores,
    HojaPrueba,
    bultos_detalle,
    datos_envio,
    de_usuario,
    hoja_de,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    registrar_salida_prueba,
    zona_de_catalogo,
)
from tests.fabricas import crear_actor, crear_cuenta, fijar_contexto, poner_estado_cuenta

RAIZ = Path(__file__).resolve().parents[4]
DOC = RAIZ / "docs" / "dominio" / "permisos.md"
_T = TipoEvento


# Copia de celdas/tablas de tests/test_permisos.py (no se importa entre pruebas).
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


def _permitidos(rol: str) -> frozenset[TipoEvento]:
    suyos = permisos_de([rol])
    return frozenset(t for t, p in PERMISO_EVENTO.items() if p in suyos)


def test_todo_evento_usuario_tiene_permiso() -> None:
    """T-2.2-08: ni faltan tipos de USUARIO ni sobran tipos solo de CONECTOR o SISTEMA."""
    de_usuario = (
        {f.evento for f in FILAS if f.actor == ActorTipo.USUARIO}
        | {t for t, a in EVENTOS_SIN_CAMBIO if a == ActorTipo.USUARIO}
        | {FILA_CORRECCION.evento}
    )
    assert de_usuario == set(PERMISO_EVENTO)


def test_permisos_existen() -> None:
    assert set(PERMISO_EVENTO.values()) <= set(PERMISOS)


def test_evento_permiso_igual_al_documento() -> None:
    encontradas = [t for t in tablas(DOC.read_text(encoding="utf-8")) if t[0] == ["evento", "permiso"]]
    assert len(encontradas) == 1
    filas = encontradas[0][1]
    doc = {TipoEvento(f[0]): f[1] for f in filas}
    assert len(doc) == len(filas), "evento repetido en el documento"
    assert doc == dict(PERMISO_EVENTO)


@pytest.mark.parametrize("rol", ["administrador", "operador"])
def test_externos_solo_crean_y_anulan(rol: str) -> None:
    """D-08, T-2.2-09."""
    assert {PERMISO_EVENTO[t] for t in _permitidos(rol)} <= {"envios.crear", "envios.anular"}
    assert _permitidos(rol) == {_T.ENVIO_CREADO, _T.RELACION_IMPORTADA, _T.ANULADO}


def test_consulta_no_registra() -> None:
    assert _permitidos("consulta") == frozenset()


def test_siniestro_solo_coordinador() -> None:
    """D-09, T-2.2-10."""
    assert PERMISOS[PERMISO_EVENTO[_T.SINIESTRO]] == {"superadministrador", "coordinador"}


_BODEGA = frozenset(
    {
        # Fase 2.4 (D-02, ADR-027): bodega tiene `envios.crear` para crear el envío de un sobrante.
        _T.ENVIO_CREADO,
        _T.RELACION_IMPORTADA,
        _T.RECEPCION_ESCANEO,
        _T.RECEPCION_CERRADA,
        _T.DIFERENCIA_RECEPCION,
        _T.CLASIFICADO,
        _T.BLOQUEADO,
        _T.RETORNO_BODEGA,
        # Fase 3.1 (D-08, ADR-029): bodega asigna y desasigna por escaneo con `envios.asignar`.
        _T.ASIGNADO,
        _T.DESASIGNADO,
        # Fase 3.4 (D-16, ADR-033 §9): bodega registra la decisión automática del retorno; las decisiones de
        # la consola exigen además el permiso de ruta `novedades.decidir` {S, C}.
        _T.NOVEDAD_DECISION,
        # Fase 4.1 (D-07, ADR-035): bodega cierra el lote por la ruta con `devoluciones.armar`; DEVUELTO no.
        _T.LOTE_DEVOLUCION,
    }
)
_REPARTIDOR = frozenset(
    {
        _T.CUSTODIA_REPARTIDOR,
        _T.TRANSFERENCIA,
        _T.RUTA_INICIADA,
        _T.INTENTO_EXITOSO,
        _T.INTENTO_PARCIAL,
        _T.INTENTO_FALLIDO,
        _T.REPROGRAMADO,
        _T.RECAUDO_COBRADO,
    }
)
_COORDINADOR = _BODEGA | {
    _T.ENVIO_CREADO,
    _T.RELACION_IMPORTADA,
    _T.ANULADO,
    _T.DESBLOQUEADO,
    _T.ASIGNADO,
    _T.DESASIGNADO,
    _T.FALTANTE,
    _T.REPROGRAMADO,
    _T.NOVEDAD_DECISION,
    _T.LOTE_DEVOLUCION,
    _T.DEVUELTO,
    _T.ENTREGA_TRANSPORTADOR_TERCERO,
    _T.SINIESTRO,
    _T.CORRECCION,
    _T.RECAUDO_COBRADO,
    _T.RECAUDO_LEGALIZADO,
    _T.RECAUDO_GIRADO,
}


@pytest.mark.parametrize(
    ("rol", "esperados"),
    [("bodega", _BODEGA), ("coordinador", _COORDINADOR), ("repartidor", _REPARTIDOR)],
)
def test_reparto_d07(rol: str, esperados: frozenset[TipoEvento]) -> None:
    assert _permitidos(rol) == esperados


def test_devolver_y_confirmar_son_permisos_distintos() -> None:
    """D-07, D-11, T-4.1-01: bodega cierra el lote y no confirma el recibo."""
    assert permiso_de_evento(_T.LOTE_DEVOLUCION) == "envios.devolver"
    assert permiso_de_evento(_T.DEVUELTO) == "envios.confirmar_devolucion"
    assert _T.DEVUELTO not in _permitidos("bodega")


def test_superadministrador_registra_todo() -> None:
    assert _permitidos("superadministrador") == set(PERMISO_EVENTO)


def test_fisico_es_interno() -> None:
    """T-2.2-09: ningún rol externo registra un evento físico."""
    fisicos = {
        _T.RECEPCION_ESCANEO,
        _T.CUSTODIA_REPARTIDOR,
        _T.TRANSFERENCIA,
        _T.INTENTO_EXITOSO,
        _T.INTENTO_PARCIAL,
        _T.INTENTO_FALLIDO,
        _T.RETORNO_BODEGA,
    }
    for t in fisicos:
        assert PERMISOS[PERMISO_EVENTO[t]].isdisjoint(EXTERNOS), t


def test_eventos_sin_permiso_lanzan_keyerror() -> None:
    assert permiso_de_evento(_T.SINIESTRO) == "envios.siniestro"
    for t in (_T.IMILE_LLEGADA, _T.IMILE_ENTREGA, _T.CARGO_GENERADO):
        with pytest.raises(KeyError):
            permiso_de_evento(t)


# --- contra Postgres: registrar_evento con el actor real (D-06, D-08, D-09, D-10) -------------------

_U = ActorTipo.USUARIO
MOTIVO = "Prueba de permisos"
ROLES = tuple(sorted(INTERNOS | EXTERNOS))

# Caminos de preparación desde GUIA_CREADA (eventos de usuario con el actor de `actor_para`).
_RECIBIDO = (_T.RECEPCION_ESCANEO,)
_DISPONIBLE = (*_RECIBIDO, _T.CLASIFICADO)
_ASIGNADO = (*_DISPONIBLE, _T.ASIGNADO)
_EN_PODER = (*_ASIGNADO, _T.CUSTODIA_REPARTIDOR)
_EN_RUTA = (*_EN_PODER, _T.RUTA_INICIADA)
_CON_NOVEDAD = (*_EN_RUTA, _T.INTENTO_FALLIDO)

#: Origen donde la transición es válida: None = el evento crea el envío; si no, el camino desde GUIA_CREADA.
ORIGEN: dict[TipoEvento, tuple[TipoEvento, ...] | None] = {
    _T.ENVIO_CREADO: None,
    _T.RELACION_IMPORTADA: None,
    _T.RECEPCION_ESCANEO: (),
    _T.RECEPCION_CERRADA: _RECIBIDO,
    _T.DIFERENCIA_RECEPCION: _RECIBIDO,
    _T.CLASIFICADO: _RECIBIDO,
    _T.BLOQUEADO: _RECIBIDO,
    _T.DESBLOQUEADO: (*_RECIBIDO, _T.BLOQUEADO),
    _T.ASIGNADO: _DISPONIBLE,
    _T.DESASIGNADO: _ASIGNADO,
    _T.CUSTODIA_REPARTIDOR: _ASIGNADO,
    _T.RUTA_INICIADA: _EN_PODER,
    _T.INTENTO_EXITOSO: _EN_RUTA,
    _T.INTENTO_PARCIAL: _EN_RUTA,
    _T.INTENTO_FALLIDO: _EN_RUTA,
    _T.NOVEDAD_DECISION: _CON_NOVEDAD,
    _T.REPROGRAMADO: _CON_NOVEDAD,
    _T.TRANSFERENCIA: _EN_PODER,
    _T.RETORNO_BODEGA: _EN_RUTA,
    _T.FALTANTE: _EN_RUTA,
    _T.LOTE_DEVOLUCION: _DISPONIBLE,
    _T.DEVUELTO: (*_DISPONIBLE, _T.LOTE_DEVOLUCION),
    _T.ENTREGA_TRANSPORTADOR_TERCERO: _DISPONIBLE,
    _T.SINIESTRO: _RECIBIDO,
    _T.ANULADO: (),
    _T.RECAUDO_COBRADO: (),
    _T.RECAUDO_LEGALIZADO: (_T.RECAUDO_COBRADO,),
    _T.RECAUDO_GIRADO: (_T.RECAUDO_COBRADO, _T.RECAUDO_LEGALIZADO),
    _T.CORRECCION: (),
}

#: Campos de cada tipo además del envío (bodega donde queda, payload obligatorio).
_CAMPOS: dict[TipoEvento, dict[str, Any]] = {
    _T.RECEPCION_ESCANEO: {"ubicacion_id": UBICACION},
    _T.RETORNO_BODEGA: {"ubicacion_id": UBICACION},
    _T.SINIESTRO: {"payload": PAYLOAD_SINIESTRO},
    _T.CORRECCION: {"payload": {"motivo": MOTIVO}},
    # Fase 3.4: observación del faltante (D-11) y una decisión del catálogo (D-15).
    _T.FALTANTE: {"payload": {"observacion": MOTIVO}},
    _T.NOVEDAD_DECISION: {"payload": {"decision": "REINTENTAR"}},
}


def _campos(s: Session, tipo: TipoEvento, hoja: HojaPrueba, entrega: uuid.UUID) -> dict[str, Any]:
    """`_CAMPOS` del tipo más el payload de bodega (CLASIFICADO, BLOQUEADO, DESBLOQUEADO; ADR-028) y el de
    rutas con `hoja` (ASIGNADO, DESASIGNADO, CUSTODIA_REPARTIDOR y TRANSFERENCIA con `entrega`, el custodio
    anterior; ADR-029 §3)."""
    payload = payload_bodega(tipo, zona_de_catalogo(s)) | payload_rutas(tipo, hoja, entrega=entrega)
    return _CAMPOS.get(tipo, {}) | ({"payload": payload} if payload else {})


#: (tipo, rol) con el permiso del tipo cuyo resultado no es «registra». D-11: el superadministrador tiene
#: envios.custodia_repartidor pero no ficha de repartidor; un evento cuya fila deja custodia REPARTIDOR
#: (el actor) no lo admite. La troncal GUIA_CREADA·TRANSFERENCIA sí (tests/envios/test_custodia.py).
#: ADR-029 §3: rutas va antes que custodio y la hoja del bulto (o la del payload) no es del
#: superadministrador → HojaDeOtroRepartidor en lugar de CustodioInvalido.
#: D-02 de 3.3: RUTA_INICIADA e INTENTO_EXITOSO exigen que la hoja vigente del bulto sea del actor; la del
#: superadministrador no lo es → HojaDeOtroRepartidor. D-01 de 3.4: lo mismo con INTENTO_FALLIDO. El
#: REPROGRAMADO del superadministrador sí registra: reprograma sin custodia, como el coordinador (D-08).
EXCEPCIONES: dict[tuple[TipoEvento, str], type[ErrorDominio]] = {
    (_T.CUSTODIA_REPARTIDOR, "superadministrador"): HojaDeOtroRepartidor,
    (_T.TRANSFERENCIA, "superadministrador"): HojaDeOtroRepartidor,
    (_T.RUTA_INICIADA, "superadministrador"): HojaDeOtroRepartidor,
    (_T.INTENTO_EXITOSO, "superadministrador"): HojaDeOtroRepartidor,
    (_T.INTENTO_FALLIDO, "superadministrador"): HojaDeOtroRepartidor,
}
#: Tipos que el repartidor del caso registra sobre un bulto que él tiene en su hoja (D-02 de 3.3, D-01 y
#: D-08 de 3.4): la preparación se hace con su hoja y él recibe, sale a ruta y marca la novedad.
_DEL_REPARTIDOR = frozenset(
    {_T.CUSTODIA_REPARTIDOR, _T.RUTA_INICIADA, _T.INTENTO_EXITOSO, _T.INTENTO_FALLIDO, _T.REPROGRAMADO}
)
#: Eventos de la preparación que registra el dueño de la hoja (`receptor`), no el actor de `actor_para`.
_DEL_RECEPTOR = (_T.CUSTODIA_REPARTIDOR, _T.RUTA_INICIADA, _T.INTENTO_FALLIDO)


def test_origen_cubre_todo_tipo_de_usuario() -> None:
    assert set(ORIGEN) == set(PERMISO_EVENTO)


def _foto(s: Session, cuenta: uuid.UUID) -> tuple[Any, ...]:
    """Eventos, envíos y bultos de la cuenta y filas de auditoría: lo que un rechazo no debe cambiar."""
    eventos = s.execute(
        text("select count(*) from app.eventos where cuenta_id = :c"), {"c": cuenta}
    ).scalar_one()
    envios = s.execute(
        text(
            "select id, estado_operativo, custodia_tipo, custodia_id, estado_recaudo, estado_facturacion,"
            " marcas from app.envios where cuenta_id = :c order by id"
        ),
        {"c": cuenta},
    ).all()
    bultos = s.execute(
        text(
            "select id, estado, custodia_tipo, custodia_id from app.bultos where cuenta_id = :c order by id"
        ),
        {"c": cuenta},
    ).all()
    auditoria = s.execute(text("select count(*) from app.auditoria")).scalar_one()
    return eventos, [tuple(f) for f in envios], [tuple(f) for f in bultos], auditoria


def _nuevo(cuenta: uuid.UUID, **kw: Any) -> Any:
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    return datos_envio(cuenta, guia, **kw)


def _preparar(
    s: Session,
    actores: Actores,
    cuenta: uuid.UUID,
    camino: tuple[TipoEvento, ...],
    hoja: HojaPrueba | None = None,
    receptor: uuid.UUID | None = None,
) -> uuid.UUID:
    """Envío GUIA_CREADA con recaudo (lo crea el coordinador) llevado por `camino` con actores con permiso.
    Los eventos de rutas van con `hoja` (por defecto la del repartidor de `actores`); CUSTODIA_REPARTIDOR,
    RUTA_INICIADA e INTENTO_FALLIDO los registra `receptor` (por defecto ese repartidor), el dueño de la
    hoja. Antes de RUTA_INICIADA se registra la salida de la hoja (D-02 de 3.3)."""
    r = registrar_evento(
        s,
        de_usuario(actores, _T.ENVIO_CREADO),
        envio_nuevo=_nuevo(cuenta, monto_recaudo=Decimal("1000")),
    )
    repartidor = actores["repartidor"]
    hoja = hoja or hoja_de(s, repartidor)
    for tipo in camino:
        campos = _campos(s, tipo, hoja, repartidor)
        if tipo is _T.RUTA_INICIADA:
            registrar_salida_prueba(s, hoja)
        if tipo in _DEL_RECEPTOR:
            ev = nuevo_evento(tipo, _U, actor_id=receptor or repartidor, envio_id=r.envio_id, **campos)
        else:
            ev = de_usuario(actores, tipo, envio_id=r.envio_id, **campos)
        registrar_evento(s, ev)
    return r.envio_id


def _esperado(tipo: TipoEvento, rol: str) -> type[ErrorDominio] | None:
    if PERMISO_EVENTO[tipo] not in permisos_de([rol]):
        return CorreccionSinPermiso if tipo is _T.CORRECCION else EventoSinPermiso
    return EXCEPCIONES.get((tipo, rol))


@pytest.mark.parametrize("rol", ROLES)
@pytest.mark.parametrize("tipo", list(PERMISO_EVENTO), ids=lambda t: t.value)
def test_permiso_por_tipo_y_rol(sesion_lucg: Session, actores: Actores, tipo: TipoEvento, rol: str) -> None:
    """D-06 (T-2.2-27): con el permiso del tipo registra; sin él, 403 y nada cambia."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    camino = ORIGEN[tipo]
    actor = crear_actor(s, rol, cuenta_id=cuenta)
    # Hoja del propio repartidor del caso (ADR-029 §3); los demás roles mandan la del de `actores`.
    hoja = hoja_de(s, actor if rol == "repartidor" else actores["repartidor"])
    # El ASIGNADO previo va a la hoja de quien recibe: el repartidor del caso si el evento es suyo sobre un
    # bulto que él tiene (recibir, salir a ruta, entregar; D-02 de 3.3).
    suyo = rol == "repartidor" and tipo in _DEL_REPARTIDOR
    previa, receptor = (hoja, actor) if suyo or tipo is _T.CUSTODIA_REPARTIDOR else (None, None)
    envio_id = None if camino is None else _preparar(s, actores, cuenta, camino, previa, receptor)
    if tipo is _T.RUTA_INICIADA:  # D-02 de 3.3: bodega registra la salida de la hoja del bulto
        registrar_salida_prueba(s, previa or hoja_de(s, actores["repartidor"]))
    # D-05 de 3.3: INTENTO_PARCIAL de usuario va por bulto (sin bulto_id es PAYLOAD_INVALIDO).
    bulto = bultos_detalle(s, envio_id)[0]["id"] if tipo is _T.INTENTO_PARCIAL and envio_id else None
    ev = nuevo_evento(
        tipo,
        _U,
        actor_id=actor,
        envio_id=envio_id,
        bulto_id=bulto,
        **_campos(s, tipo, hoja, actores["repartidor"]),
    )
    nuevo = _nuevo(cuenta) if camino is None else None
    antes = _foto(s, cuenta)
    error = _esperado(tipo, rol)
    if error is None:
        registrar_evento(s, ev, envio_nuevo=nuevo)
        assert _foto(s, cuenta)[0] == antes[0] + 1
        return
    with pytest.raises(error):
        registrar_evento(s, ev, envio_nuevo=nuevo)
    assert _foto(s, cuenta) == antes


# --- D-06: actor, sesión e idempotencia -------------------------------------------------------------


def _recibido(s: Session, actores: Actores) -> tuple[uuid.UUID, uuid.UUID]:
    cuenta = crear_cuenta(s)
    return cuenta, _preparar(s, actores, cuenta, _RECIBIDO)


@pytest.mark.parametrize(
    "actor",
    [
        lambda s: uuid.uuid4(),  # no existe
        lambda s: crear_actor(s, "coordinador", estado="INACTIVO"),
    ],
    ids=["inexistente", "inactivo"],
)
def test_actor_inexistente_o_inactivo_no_registra(
    sesion_lucg: Session, actores: Actores, actor: Callable[[Session], uuid.UUID]
) -> None:
    cuenta, envio_id = _recibido(sesion_lucg, actores)
    antes = _foto(sesion_lucg, cuenta)
    for tipo, error in ((_T.CLASIFICADO, EventoSinPermiso), (_T.CORRECCION, CorreccionSinPermiso)):
        payload = {"motivo": MOTIVO}
        ev = nuevo_evento(tipo, _U, actor_id=actor(sesion_lucg), envio_id=envio_id, payload=payload)
        with pytest.raises(error):
            registrar_evento(sesion_lucg, ev)
    assert _foto(sesion_lucg, cuenta) == antes


def test_evento_de_usuario_sin_actor_no_registra(sesion_lucg: Session, actores: Actores) -> None:
    cuenta, envio_id = _recibido(sesion_lucg, actores)
    antes = _foto(sesion_lucg, cuenta)
    with pytest.raises(PayloadInvalido):
        registrar_evento(sesion_lucg, nuevo_evento(_T.CLASIFICADO, _U, envio_id=envio_id))
    with pytest.raises(CorreccionInvalida):
        registrar_evento(
            sesion_lucg, nuevo_evento(_T.CORRECCION, _U, envio_id=envio_id, payload={"motivo": MOTIVO})
        )
    assert _foto(sesion_lucg, cuenta) == antes


def test_sesion_con_otro_usuario_no_registra_a_nombre_ajeno(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    """T-2.2-26: con usuario en la sesión, el actor debe ser ese usuario."""
    cuenta, envio_id = _recibido(sesion_lucg, actores)
    antes = _foto(sesion_lucg, cuenta)
    bodega = actores["bodega"]
    payload = payload_bodega(_T.CLASIFICADO, zona_activa)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"], actores["coordinador"])
    try:
        with pytest.raises(EventoSinPermiso):
            registrar_evento(
                sesion_lucg, de_usuario(actores, _T.CLASIFICADO, envio_id=envio_id, payload=payload)
            )
        assert _foto(sesion_lucg, cuenta) == antes
        fijar_contexto(sesion_lucg, "lucg", None, ["bodega"], bodega)
        ev = de_usuario(actores, _T.CLASIFICADO, envio_id=envio_id, payload=payload)
        r = registrar_evento(sesion_lucg, ev)
        assert r.estado_operativo is EstadoOperativo.DISPONIBLE_ASIGNACION
    finally:
        fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])


def test_bodega_asigna_y_desasigna(sesion_lucg: Session, actores: Actores) -> None:
    """Fase 3.1 (D-08, ADR-029, T-3.1-01): el operador de bodega registra ASIGNADO y DESASIGNADO; el
    repartidor no asigna (D-04)."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio_id = _preparar(s, actores, cuenta, _DISPONIBLE)
    hoja = hoja_de(s, actores["repartidor"])
    asignado = payload_rutas(_T.ASIGNADO, hoja)
    antes = _foto(s, cuenta)
    with pytest.raises(EventoSinPermiso):
        registrar_evento(
            s,
            nuevo_evento(
                _T.ASIGNADO, _U, actor_id=actores["repartidor"], envio_id=envio_id, payload=asignado
            ),
        )
    assert _foto(s, cuenta) == antes
    bodega = actores["bodega"]
    r = registrar_evento(
        s, nuevo_evento(_T.ASIGNADO, _U, actor_id=bodega, envio_id=envio_id, payload=asignado)
    )
    assert r.estado_operativo is EstadoOperativo.ASIGNADO
    desasignado = payload_rutas(_T.DESASIGNADO, hoja)
    r = registrar_evento(
        s, nuevo_evento(_T.DESASIGNADO, _U, actor_id=bodega, envio_id=envio_id, payload=desasignado)
    )
    assert r.estado_operativo is EstadoOperativo.DISPONIBLE_ASIGNACION


def test_bodega_decide_novedad_y_repartidor_no(sesion_lucg: Session, actores: Actores) -> None:
    """Fase 3.4 (D-16, ADR-033 §9, T-3.4-01): el operador de bodega registra NOVEDAD_DECISION (reintentar
    automático al escanear el retorno) sobre un bulto DEVUELTO_BODEGA; el repartidor no decide novedades
    (EVENTO_SIN_PERMISO) y el rechazo no deja rastro."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio_id = _preparar(s, actores, cuenta, (*_EN_RUTA, _T.RETORNO_BODEGA))
    decision = {"decision": "REINTENTAR", "automatica": True}
    antes = _foto(s, cuenta)
    with pytest.raises(EventoSinPermiso) as exc:
        registrar_evento(
            s,
            nuevo_evento(
                _T.NOVEDAD_DECISION, _U, actor_id=actores["repartidor"], envio_id=envio_id, payload=decision
            ),
        )
    assert exc.value.codigo == "EVENTO_SIN_PERMISO"
    assert _foto(s, cuenta) == antes
    r = registrar_evento(
        s,
        nuevo_evento(
            _T.NOVEDAD_DECISION, _U, actor_id=actores["bodega"], envio_id=envio_id, payload=decision
        ),
    )
    assert r.estado_operativo is EstadoOperativo.DISPONIBLE_ASIGNACION


def test_reenvio_a_nombre_de_actor_sin_permiso_es_403(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    """T-2.2-33: el permiso va antes de la idempotencia; no hay «duplicado» para quien no puede."""
    _, envio_id = _recibido(sesion_lucg, actores)
    ev = de_usuario(
        actores, _T.CLASIFICADO, envio_id=envio_id, payload=payload_bodega(_T.CLASIFICADO, zona_activa)
    )
    registrar_evento(sesion_lucg, ev)
    otro = ev.model_copy(update={"actor_id": actores["repartidor"]})
    with pytest.raises(EventoSinPermiso):
        registrar_evento(sesion_lucg, otro)
    assert registrar_evento(sesion_lucg, ev).duplicado


# --- D-08: externos solo sobre su cuenta ------------------------------------------------------------


@pytest.mark.parametrize("rol", ["administrador", "operador"])
def test_externo_no_actua_sobre_otra_cuenta(sesion_lucg: Session, actores: Actores, rol: str) -> None:
    """T-2.2-28: la cuenta del actor debe ser la del envío (contexto interno: la RLS no lo impediría)."""
    s = sesion_lucg
    propia, ajena = crear_cuenta(s), crear_cuenta(s)
    envio_ajeno = _preparar(s, actores, ajena, ())
    actor = crear_actor(s, rol, cuenta_id=propia)
    antes = _foto(s, ajena), _foto(s, propia)
    with pytest.raises(EventoSinPermiso):
        registrar_evento(s, nuevo_evento(_T.ANULADO, _U, actor_id=actor, envio_id=envio_ajeno))
    with pytest.raises(EventoSinPermiso):
        registrar_evento(s, nuevo_evento(_T.ENVIO_CREADO, _U, actor_id=actor), envio_nuevo=_nuevo(ajena))
    assert (_foto(s, ajena), _foto(s, propia)) == antes
    r = registrar_evento(s, nuevo_evento(_T.ENVIO_CREADO, _U, actor_id=actor), envio_nuevo=_nuevo(propia))
    assert r.envio_creado and r.estado_operativo is EstadoOperativo.GUIA_CREADA


def test_externo_no_ve_el_estado_de_otra_cuenta(sesion_lucg: Session) -> None:
    """IN-05: crear sobre otra cuenta es 403 antes de mirarla; no revela que está INACTIVA (409)."""
    s = sesion_lucg
    propia, ajena = crear_cuenta(s), crear_cuenta(s)
    poner_estado_cuenta(s, ajena, "INACTIVA")
    actor = crear_actor(s, "operador", cuenta_id=propia)
    with pytest.raises(EventoSinPermiso):
        registrar_evento(s, nuevo_evento(_T.ENVIO_CREADO, _U, actor_id=actor), envio_nuevo=_nuevo(ajena))


@pytest.mark.parametrize("contexto", ["interno", "sistema"])
@pytest.mark.parametrize("rol", ["administrador", "operador"])
def test_externo_de_cuenta_inactiva_no_anula(
    sesion_lucg: Session, actores: Actores, rol: str, contexto: str
) -> None:
    """WR-04: el actor externo de una cuenta INACTIVA no registra nada (ni ANULADO sobre un envío de su
    cuenta), tampoco con el contexto de sistema del worker o del CLI (sin usuario de sesión)."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio_id = _preparar(s, actores, cuenta, ())
    actor = crear_actor(s, rol, cuenta_id=cuenta)
    poner_estado_cuenta(s, cuenta, "INACTIVA")
    if contexto == "sistema":
        fijar_contexto(s, *CONTEXTO_SISTEMA)
    antes = _foto(s, cuenta)
    with pytest.raises(EventoSinPermiso):
        registrar_evento(s, nuevo_evento(_T.ANULADO, _U, actor_id=actor, envio_id=envio_id))
    assert _foto(s, cuenta) == antes
    poner_estado_cuenta(s, cuenta, "ACTIVA")
    r = registrar_evento(s, nuevo_evento(_T.ANULADO, _U, actor_id=actor, envio_id=envio_id))
    assert r.estado_operativo is EstadoOperativo.ANULADO


@pytest.mark.parametrize("rol", ["administrador", "operador"])
def test_externo_con_contexto_de_cuenta_es_403_sin_rastro(
    sesion_lucg: Session, actores: Actores, rol: str
) -> None:
    """WR-03: con la sesión de cuenta del propio actor (como la usará 5.2), la RLS no deja escribir eventos
    ni envíos ni bloquear el envío. Hasta 5.2 el servicio responde 403 antes de tocar nada, no 404 ni el
    500 de la RLS; D-08 sigue valiendo con contexto interno (pruebas de arriba)."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio_id = _preparar(s, actores, cuenta, ())
    actor = crear_actor(s, rol, cuenta_id=cuenta)
    antes = _foto(s, cuenta)
    fijar_contexto(s, "cuenta", cuenta, [rol], actor)
    with pytest.raises(EventoSinPermiso):
        registrar_evento(s, nuevo_evento(_T.ANULADO, _U, actor_id=actor, envio_id=envio_id))
    with pytest.raises(EventoSinPermiso):
        registrar_evento(s, nuevo_evento(_T.ENVIO_CREADO, _U, actor_id=actor), envio_nuevo=_nuevo(cuenta))
    fijar_contexto(s, "lucg", None, ["coordinador"])
    assert _foto(s, cuenta) == antes


# --- D-09: siniestro ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"valor_cobrado": "1000"},
        {"soporte": "acta"},
        {"valor_cobrado": "-1", "soporte": "acta"},
        {"valor_cobrado": 1000, "soporte": "acta"},
        {"valor_cobrado": "mil", "soporte": "acta"},
        {"valor_cobrado": "NaN", "soporte": "acta"},
        {"valor_cobrado": "Infinity", "soporte": "acta"},
        {"valor_cobrado": "1000", "soporte": "   "},
        {"valor_cobrado": "1000", "soporte": 5},
    ],
)
def test_siniestro_sin_valor_o_soporte_no_registra(
    sesion_lucg: Session, actores: Actores, payload: dict[str, Any]
) -> None:
    cuenta, envio_id = _recibido(sesion_lucg, actores)
    antes = _foto(sesion_lucg, cuenta)
    with pytest.raises(PayloadInvalido) as exc:
        registrar_evento(sesion_lucg, de_usuario(actores, _T.SINIESTRO, envio_id=envio_id, payload=payload))
    assert "1000" not in exc.value.detalle and "acta" not in exc.value.detalle  # T-2.2-32: sin valores
    assert _foto(sesion_lucg, cuenta) == antes


def test_siniestro_con_valor_y_soporte(sesion_lucg: Session, actores: Actores) -> None:
    _, envio_id = _recibido(sesion_lucg, actores)
    ev = de_usuario(
        actores, _T.SINIESTRO, envio_id=envio_id, payload={"valor_cobrado": "125000.50", "soporte": "acta 7"}
    )
    assert registrar_evento(sesion_lucg, ev).estado_operativo is EstadoOperativo.SINIESTRADO


# --- tipos de CONECTOR y SISTEMA ----------------------------------------------------------------------


@pytest.mark.parametrize("tipo", [_T.IMILE_LLEGADA, _T.IMILE_ENTREGA, _T.CARGO_GENERADO], ids=str)
def test_tipo_de_conector_o_sistema_como_usuario_no_registra(
    sesion_lucg: Session, actores: Actores, tipo: TipoEvento
) -> None:
    """Nunca KeyError: el tipo sin permiso es 403 para cualquier usuario, también el superadministrador."""
    cuenta = crear_cuenta(sesion_lucg)
    envio_id = _preparar(sesion_lucg, actores, cuenta, ())
    antes = _foto(sesion_lucg, cuenta)
    ev = nuevo_evento(
        tipo, _U, actor_id=actores["superadministrador"], envio_id=envio_id, ubicacion_id=UBICACION
    )
    with pytest.raises(EventoSinPermiso):
        registrar_evento(sesion_lucg, ev)
    assert _foto(sesion_lucg, cuenta) == antes


def test_conector_registra_sin_actor(sesion_lucg: Session) -> None:
    """D-06: CONECTOR no pasa por roles (SISTEMA con CARGO_GENERADO: tests/envios/test_cargos.py)."""
    cuenta = crear_cuenta(sesion_lucg)
    ev: EventoNuevo = nuevo_evento(_T.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION)
    r = registrar_evento(sesion_lucg, ev, envio_nuevo=_nuevo(cuenta))
    assert r.estado_operativo is EstadoOperativo.RECIBIDO_BODEGA


# --- D-10: sin endpoint de escritura de eventos ----------------------------------------------------


def test_no_hay_post_de_eventos() -> None:
    """D-10: en 2.2 ninguna ruta escribe eventos; 2.3-2.5 agregan endpoints con nombre de negocio.

    La cadena de custodia (D-14) es solo lectura: tampoco hay escritura con «custodia». La prueba de campo
    de 0.3 (que tenía su propio `/eventos`) se retiró en 3.2 (D-21).

    Se recorre con `iter_route_contexts` (como test_permisos_rutas): `app.routes` solo trae el router incluido
    y no sus rutas, así que filtrar `app.routes` no encontraba nada. Se exige ver la ruta de la cola del
    teléfono para que la prueba no quede vacía si el recorrido vuelve a cambiar.
    """
    from fastapi.routing import iter_route_contexts

    from app.main import app

    escritura = {"POST", "PUT", "PATCH", "DELETE"}
    rutas = [
        (rc.path or "", rc.methods or set(), rc.endpoint.__module__)
        for rc in iter_route_contexts(app.routes)
        if getattr(rc, "endpoint", None) is not None
    ]
    # Fase 3.2 (ADR-030 §3): la cola del teléfono no recibe eventos crudos sino ítems de tipos con nombre de
    # negocio (`sync.tipos.MANEJADORES`), cada uno validado por su manejador antes de `registrar_evento`.
    sync = ("/api/v1/sync/eventos", "app.modules.sync.router")
    sospechosas = [
        path
        for path, metodos, modulo in rutas
        if metodos & escritura and ("evento" in path or "custodia" in path) and (path, modulo) != sync
    ]
    assert sospechosas == []
    assert (sync[0], {"POST"}) in [(p, m) for p, m, _ in rutas]
    cadena = [m for p, m, _ in rutas if p == "/api/v1/envios/{envio_id}/custodia"]
    assert cadena == [{"GET"}]
