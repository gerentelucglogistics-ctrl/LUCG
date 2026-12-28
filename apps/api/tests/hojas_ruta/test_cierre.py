"""Cierre de ruta (fase 3.4, R44; D-09, D-10, D-11, D-16; ADR-033 §9).

Servicio directo (`resumen_cierre`, `retornar`) sobre el escenario `hoja_para_cierre` (eventos reales, nunca
INSERT de eventos) y, por HTTP, los permisos de ruta y la idempotencia. El retorno registra RETORNO_BODEGA y,
si quedan intentos y la última novedad no fue por daño, la NOVEDAD_DECISION automática de quien escanea.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.cierre import confirmar_faltante, resumen_cierre, retornar
from app.modules.hojas_ruta.descarga import instantanea
from app.modules.hojas_ruta.esquemas_cierre import FaltanteIn, RetornoIn
from tests.envios.conftest import (
    comparar_con_derivacion,
    de_usuario,
    hoja_de,
    llevar_a_novedad,
    llevar_a_ruta,
    nuevo_evento,
    payload_rutas,
)
from tests.fabricas_bodega import crear_envio_bultos, crear_rotulo_repetido
from tests.fabricas_devoluciones import (
    cancelar_por_devolver,
    llevar_bulto,
    sembrar_lote,
    sembrar_por_devolver,
)
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.hojas_ruta.ayudas_ruta import (
    HojaParaCierre,
    asignar,
    contexto_coordinador,
    disponible,
    hoja_para_cierre,
    repartidor,
)
from tests.hojas_ruta.conftest import Cabeceras
from tests.recepcion.conftest import crear_cuenta_relacion

E = EstadoOperativo
AHORA = datetime.now(UTC)
URL = "/api/v1/hojas-ruta"


# --- fixtures y ayudas ----------------------------------------------------------------------------------


def _principal(actores: ActoresRutas, rol: str) -> Principal:
    return Principal(user_id=str(actores[rol]), org_tipo="lucg", org_id=None, roles=[rol])


@pytest.fixture
def coordinador(actores: ActoresRutas) -> Principal:
    return _principal(actores, "coordinador")


@pytest.fixture
def bodega(actores: ActoresRutas) -> Principal:
    return _principal(actores, "bodega")


@pytest.fixture
def escenario(sesion_lucg: Session, actores: ActoresRutas) -> HojaParaCierre:
    return hoja_para_cierre(sesion_lucg, actores)


def _clave() -> str:
    return str(uuid.uuid4())


def _codigo(s: Session, bulto_id: uuid.UUID) -> str:
    codigo: str = s.execute(text("select codigo from app.bultos where id = :b"), {"b": bulto_id}).scalar_one()
    return codigo


def _retornar(
    s: Session, p: Principal, hoja: uuid.UUID, bulto_id: uuid.UUID, clave: str | None = None
) -> Any:
    datos = RetornoIn(codigo=_codigo(s, bulto_id), hora_dispositivo=AHORA)
    return retornar(s, p, hoja, datos, clave or _clave())


def _bulto(s: Session, bulto_id: uuid.UUID) -> tuple[str, str, uuid.UUID | None]:
    f = s.execute(
        text("select estado::text, custodia_tipo::text, hoja_ruta_id from app.bultos where id = :b"),
        {"b": bulto_id},
    ).one()
    return f[0], f[1], f[2]


def _eventos(s: Session, bulto_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select tipo::text as tipo, payload, actor_id from app.eventos where bulto_id = :b"
            " order by hora_servidor, id"
        ),
        {"b": bulto_id},
    ).mappings()
    return [dict(f) for f in filas]


def _ids(bultos: list[Any]) -> set[uuid.UUID]:
    return {b.bulto_id for b in bultos}


def _telefono(s: Session, usuario: uuid.UUID, pendientes: int) -> None:
    """Teléfono activo del repartidor con `pendientes` ítems reportados sin subir (0027)."""
    contexto_coordinador(s)
    s.execute(
        text(
            "insert into app.dispositivos_repartidor (usuario_id, dispositivo_id, sesion_id,"
            " ultima_sincronizacion_en, pendientes_reportados) values (:u, :d, :s, now(), :p)"
        ),
        {"u": usuario, "d": f"tel-{uuid.uuid4().hex[:8]}", "s": uuid.uuid4(), "p": pendientes},
    )


# --- resumen --------------------------------------------------------------------------------------------


def test_resumen_antes_del_retorno(
    sesion_lucg: Session, escenario: HojaParaCierre, coordinador: Principal
) -> None:
    """Sin resolver = B, C, D y E; F asignado sin recoger; A entregado; nada retornado; no se puede cerrar."""
    s, h = sesion_lucg, escenario
    r = resumen_cierre(s, coordinador, h.hoja_id)
    assert r.hoja.id == h.hoja_id and r.hoja.estado == "EN_CURSO"
    calle = {h.novedad.bultos[0], h.en_ruta.bultos[0], h.danado.bultos[0], h.agotado.bultos[0]}
    assert _ids(r.sin_resolver) == calle
    assert _ids(r.asignados_sin_recoger) == {h.sin_recoger.bultos[0]}
    assert _ids(r.entregados) == {h.entregado.bultos[0]}
    assert r.retornados == [] and r.faltantes == []
    assert r.puede_cerrar is False
    causas = {b.bulto_id: b.causa for b in r.sin_resolver}
    assert causas[h.novedad.bultos[0]] == "AUSENTE" and causas[h.danado.bultos[0]] == "DANO"
    assert causas[h.en_ruta.bultos[0]] is None
    assert r.recaudo == []  # el coordinador tiene recaudo.ver; las filas las llena el plan 10


def test_resumen_un_bulto_siniestrado_en_la_calle_no_desaparece(
    sesion_lucg: Session, escenario: HojaParaCierre, coordinador: Principal
) -> None:
    """El siniestro declarado desde la PQR conserva la hoja: sale en su propia lista y deja de impedir el
    cierre."""
    s, h = sesion_lucg, escenario
    contexto_coordinador(s)
    bulto = h.en_ruta.bultos[0]
    antes = resumen_cierre(s, coordinador, h.hoja_id)
    assert antes.siniestrados == []
    registrar_evento(
        s,
        nuevo_evento(
            TipoEvento.SINIESTRO,
            ActorTipo.USUARIO,
            actor_id=uuid.UUID(coordinador.user_id),
            envio_id=h.en_ruta.envio_id,
            bulto_id=bulto,
            payload={"valor_cobrado": "1000", "soporte": "No apareció al descargar"},
        ),
    )

    r = resumen_cierre(s, coordinador, h.hoja_id)

    assert _ids(r.siniestrados) == {bulto}
    assert _ids(r.sin_resolver) == _ids(antes.sin_resolver) - {bulto}
    assert r.puede_cerrar is False  # quedan otros sin resolver


def test_resumen_recaudo_solo_con_recaudo_ver(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal
) -> None:
    """T-3.4-33: bodega ve el cierre pero no el recaudo."""
    assert resumen_cierre(sesion_lucg, bodega, escenario.hoja_id).recaudo is None


def test_resumen_sin_datos_del_destinatario(
    sesion_lucg: Session, escenario: HojaParaCierre, coordinador: Principal
) -> None:
    """T-3.1-35: el resumen no lleva nombre, teléfono ni dirección del destinatario."""
    cuerpo = resumen_cierre(sesion_lucg, coordinador, escenario.hoja_id).model_dump_json()
    for campo in ("destinatario", "direccion", "telefono_destinatario"):
        assert campo not in cuerpo


# --- retorno --------------------------------------------------------------------------------------------


def test_retorno_novedad_reintenta_automatico(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal, actores: ActoresRutas
) -> None:
    """D-09, D-10, D-16: B (CON_NOVEDAD por AUSENTE) vuelve a bodega y queda disponible para otra hoja con la
    decisión automática de quien escanea; la hoja vigente queda limpia."""
    s, h = sesion_lucg, escenario
    bulto = h.novedad.bultos[0]
    r = _retornar(s, bodega, h.hoja_id, bulto)
    assert r.resultado == "RETORNADO" and r.bulto_id == bulto
    assert r.decision_automatica is True and r.motivo_sin_decision is None
    assert r.estado_bulto is E.DISPONIBLE_ASIGNACION
    assert _bulto(s, bulto) == ("DISPONIBLE_ASIGNACION", "BODEGA", None)
    retorno, decision = _eventos(s, bulto)[-2:]
    assert retorno["tipo"] == "RETORNO_BODEGA"
    assert retorno["payload"]["hoja_ruta_id"] == str(h.hoja_id)
    assert decision["tipo"] == "NOVEDAD_DECISION"
    assert decision["payload"]["decision"] == "REINTENTAR" and decision["payload"]["automatica"] is True
    assert decision["payload"]["hoja_ruta_id"] == str(h.hoja_id)
    assert uuid.UUID(str(decision["actor_id"])) == actores.bodega
    contexto_coordinador(s)
    comparar_con_derivacion(s, h.novedad.envio_id)


def test_retorno_en_ruta_sin_novedad_queda_disponible(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal
) -> None:
    """D-10: C (EN_RUTA, sin novedad) vuelve y queda disponible."""
    s, h = sesion_lucg, escenario
    r = _retornar(s, bodega, h.hoja_id, h.en_ruta.bultos[0])
    assert r.resultado == "RETORNADO" and r.decision_automatica is True
    assert _bulto(s, h.en_ruta.bultos[0]) == ("DISPONIBLE_ASIGNACION", "BODEGA", None)


def test_retorno_danado_queda_devuelto_con_motivo_dano(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal
) -> None:
    """D-16: la novedad por daño no se reintenta sola; el bulto queda DEVUELTO_BODEGA sin decisión."""
    s, h = sesion_lucg, escenario
    bulto = h.danado.bultos[0]
    r = _retornar(s, bodega, h.hoja_id, bulto)
    assert r.resultado == "RETORNADO" and r.estado_bulto is E.DEVUELTO_BODEGA
    assert r.decision_automatica is False and r.motivo_sin_decision == "DANO"
    assert _bulto(s, bulto) == ("DEVUELTO_BODEGA", "BODEGA", None)
    assert _eventos(s, bulto)[-1]["tipo"] == "RETORNO_BODEGA"


def test_retorno_sin_novedad_hoy_no_mira_un_dano_de_otra_salida(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal, actores: ActoresRutas
) -> None:
    """WR-05 (revisión de 3.4): el envío tuvo una novedad DANO en la hoja del repartidor B, volvió, el
    coordinador lo reintentó y hoy salió con A y volvió sin novedad. El D-16 de la hoja de A mira solo la
    novedad de esta hoja: reintenta solo, y el resumen no muestra la causa vieja."""
    s, h = sesion_lucg, escenario
    contexto_coordinador(s)
    e = crear_envio_bultos(s, crear_cuenta_relacion(s, "DIRECTO"), n=1, actores=h.operacion)
    con_b = {**h.operacion, "repartidor": actores.repartidor_b.usuario_id}
    llevar_a_novedad(s, con_b, e.envio_id, causa="DANO")
    hoja_b = hoja_de(s, actores.repartidor_b.usuario_id).id
    assert _retornar(s, bodega, hoja_b, e.bultos[0]).motivo_sin_decision == "DANO"
    contexto_coordinador(s)
    reintentar = de_usuario(
        h.operacion, TipoEvento.NOVEDAD_DECISION, envio_id=e.envio_id, payload={"decision": "REINTENTAR"}
    )
    registrar_evento(s, reintentar)
    hoja_a = hoja_de(s, h.operacion["repartidor"])
    asignado = payload_rutas(TipoEvento.ASIGNADO, hoja_a)
    registrar_evento(s, de_usuario(h.operacion, TipoEvento.ASIGNADO, envio_id=e.envio_id, payload=asignado))
    for tipo in (TipoEvento.CUSTODIA_REPARTIDOR, TipoEvento.RUTA_INICIADA):
        ev = nuevo_evento(
            tipo,
            ActorTipo.USUARIO,
            actor_id=h.operacion["repartidor"],
            envio_id=e.envio_id,
            payload=payload_rutas(tipo, hoja_a),
        )
        registrar_evento(s, ev)

    r = _retornar(s, bodega, h.hoja_id, e.bultos[0])
    assert r.decision_automatica is True and r.motivo_sin_decision is None
    assert _bulto(s, e.bultos[0])[0] == "DISPONIBLE_ASIGNACION"
    resumen = resumen_cierre(s, bodega, h.hoja_id)
    [retornado] = [b for b in resumen.retornados if b.bulto_id == e.bultos[0]]
    assert retornado.causa is None


def test_retorno_agotado_queda_devuelto_con_motivo_agotado(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal
) -> None:
    """D-16, T-3.4-34: con los intentos agotados el bulto espera al coordinador en DEVUELTO_BODEGA."""
    s, h = sesion_lucg, escenario
    bulto = h.agotado.bultos[0]
    r = _retornar(s, bodega, h.hoja_id, bulto)
    assert r.resultado == "RETORNADO" and r.estado_bulto is E.DEVUELTO_BODEGA
    assert r.decision_automatica is False and r.motivo_sin_decision == "AGOTADO"
    assert [ev["tipo"] for ev in _eventos(s, bulto)].count("NOVEDAD_DECISION") == 0
    contexto_coordinador(s)
    comparar_con_derivacion(s, h.agotado.envio_id)


@pytest.mark.parametrize("cancelada", [False, True])
def test_retorno_de_un_envio_por_devolver_no_reintenta(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal, cancelada: bool
) -> None:
    """D-03 de 4.1, ADR-035 §3: el bulto 1 espera en bodega por devolver y el 2 vuelve de la ruta. El retorno
    queda, sin decisión automática: no pasa a estar disponible para otra hoja. Con la decisión cancelada
    (D-06), el retorno reintenta como siempre."""
    s, h = sesion_lucg, escenario
    contexto_coordinador(s)
    e = crear_envio_bultos(s, crear_cuenta_relacion(s, "DIRECTO"), n=2, actores=h.operacion)
    uno, dos = e.bultos
    llevar_a_ruta(s, h.operacion, e.envio_id, dos)
    decision = sembrar_por_devolver(s, e.envio_id, h.operacion["coordinador"])
    if cancelada:
        cancelar_por_devolver(s, decision, h.operacion["coordinador"])
    r = _retornar(s, bodega, h.hoja_id, dos)
    assert r.resultado == "RETORNADO"
    esperado = E.DISPONIBLE_ASIGNACION if cancelada else E.DEVUELTO_BODEGA
    assert r.estado_bulto is esperado and _bulto(s, dos) == (esperado.value, "BODEGA", None)
    assert r.decision_automatica is cancelada
    assert r.motivo_sin_decision == (None if cancelada else "POR_DEVOLVER")
    decisiones = s.execute(
        text("select count(*) from app.eventos where envio_id = :e and tipo = 'NOVEDAD_DECISION'"),
        {"e": e.envio_id},
    ).scalar_one()
    assert decisiones == (1 if cancelada else 0)
    assert _bulto(s, uno)[0] == "RECIBIDO_BODEGA"
    contexto_coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


@pytest.mark.parametrize("recibido", [False, True])
def test_retorno_con_otro_bulto_ya_en_devolucion_no_reintenta(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal, recibido: bool
) -> None:
    """D-01 de 4.1, ADR-035 §3: el lote se cerró con el bulto 1 y la decisión ya no rige; el 2 vuelve después
    y espera al coordinador, que sí puede reintentar a propósito: la puerta de ASIGNADO no lo impide."""
    s, h = sesion_lucg, escenario
    contexto_coordinador(s)
    cuenta = crear_cuenta_relacion(s, "DIRECTO")
    e = crear_envio_bultos(s, cuenta, n=2, actores=h.operacion)
    uno, dos = e.bultos
    llevar_a_ruta(s, h.operacion, e.envio_id, dos)
    sembrar_lote(s, cuenta, [uno], "CON_SALIDA", actor=h.operacion["coordinador"])
    if recibido:
        llevar_bulto(s, h.operacion, e.envio_id, uno, E.DEVUELTO_REMITENTE)

    r = _retornar(s, bodega, h.hoja_id, dos)
    assert (r.resultado, r.estado_bulto) == ("RETORNADO", E.DEVUELTO_BODEGA)
    assert (r.decision_automatica, r.motivo_sin_decision) == (False, "DEVUELTO_EN_PARTE")
    assert "NOVEDAD_DECISION" not in [ev["tipo"] for ev in _eventos(s, dos)]

    contexto_coordinador(s)
    reintentar = de_usuario(
        h.operacion,
        TipoEvento.NOVEDAD_DECISION,
        envio_id=e.envio_id,
        bulto_id=dos,
        payload={"decision": "REINTENTAR"},
    )
    registrar_evento(s, reintentar)
    otra = hoja_de(s, h.operacion["repartidor"])
    asignar(s, h.operacion, e.envio_id, [dos], otra.id)
    assert _bulto(s, dos)[0] == "ASIGNADO"
    comparar_con_derivacion(s, e.envio_id)


def test_retorno_por_devolver_antes_que_agotado_y_dano(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal
) -> None:
    """La devolución es lo que explica por qué no se reintenta, aunque además esté agotado o dañado."""
    s, h = sesion_lucg, escenario
    for e in (h.agotado, h.danado):
        contexto_coordinador(s)
        sembrar_por_devolver(s, e.envio_id, h.operacion["coordinador"])
        r = _retornar(s, bodega, h.hoja_id, e.bultos[0])
        assert (r.resultado, r.motivo_sin_decision) == ("RETORNADO", "POR_DEVOLVER")
        assert r.estado_bulto is E.DEVUELTO_BODEGA


def test_retorno_dos_veces_da_ya_retornado(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal
) -> None:
    """Escanear otra vez lo ya retornado (otra clave) no registra nada."""
    s, h = sesion_lucg, escenario
    bulto = h.novedad.bultos[0]
    _retornar(s, bodega, h.hoja_id, bulto)
    antes = len(_eventos(s, bulto))
    r = _retornar(s, bodega, h.hoja_id, bulto)
    assert r.resultado == "YA_RETORNADO" and r.estado_bulto is E.DISPONIBLE_ASIGNACION
    assert len(_eventos(s, bulto)) == antes


def test_retorno_de_otra_hoja(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal, actores: ActoresRutas
) -> None:
    """T-3.4-31: un bulto con la hoja de otro repartidor no se retorna en esta."""
    s, h = sesion_lucg, escenario
    otra = crear_hoja(s, repartidor_id=actores.repartidor_b.repartidor_id, vehiculo_id=actores.vehiculo_b)
    ajeno = disponible(s, crear_cuenta_relacion(s, "DIRECTO"), h.operacion)
    asignar(s, h.operacion, ajeno.envio_id, ajeno.bultos, otra)
    r = _retornar(s, bodega, h.hoja_id, ajeno.bultos[0])
    assert r.resultado == "DE_OTRA_HOJA" and r.estado_bulto is E.ASIGNADO
    assert _bulto(s, ajeno.bultos[0])[2] == otra


def test_retorno_entregado(sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal) -> None:
    s, h = sesion_lucg, escenario
    r = _retornar(s, bodega, h.hoja_id, h.entregado.bultos[0])
    assert r.resultado == "ENTREGADO" and r.decision_automatica is False
    assert _bulto(s, h.entregado.bultos[0])[0] == "ENTREGADO"


def test_retorno_asignado_sin_recoger_no_retornable(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal
) -> None:
    """F nunca salió con el repartidor: no vuelve por retorno (lo desasigna el regreso, plan 10)."""
    s, h = sesion_lucg, escenario
    r = _retornar(s, bodega, h.hoja_id, h.sin_recoger.bultos[0])
    assert r.resultado == "NO_RETORNABLE" and r.estado_bulto is E.ASIGNADO
    assert _bulto(s, h.sin_recoger.bultos[0])[0] == "ASIGNADO"


def test_retorno_codigo_ambiguo_y_desconocido(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal
) -> None:
    """Lo que no señala un bulto único no escribe nada (AMBIGUO, NO_ENCONTRADO)."""
    s, h = sesion_lucg, escenario
    codigo, _ = crear_rotulo_repetido(s, crear_cuenta_relacion(s, "DIRECTO"), actores=h.operacion)
    r = retornar(s, bodega, h.hoja_id, RetornoIn(codigo=codigo, hora_dispositivo=AHORA), _clave())
    assert r.resultado == "AMBIGUO" and r.bulto_id is None
    r = retornar(s, bodega, h.hoja_id, RetornoIn(codigo="NO-EXISTE-XYZ", hora_dispositivo=AHORA), _clave())
    assert r.resultado == "NO_ENCONTRADO"


def test_retorno_reenvio_misma_clave_no_duplica(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal
) -> None:
    """Regla 4, T-3.4-31: reenviar con la misma clave devuelve la misma respuesta sin eventos nuevos."""
    s, h = sesion_lucg, escenario
    bulto, clave = h.novedad.bultos[0], _clave()
    primera = _retornar(s, bodega, h.hoja_id, bulto, clave)
    antes = len(_eventos(s, bulto))
    segunda = _retornar(s, bodega, h.hoja_id, bulto, clave)
    assert segunda == primera and segunda.resultado == "RETORNADO"
    assert len(_eventos(s, bulto)) == antes


def test_retorno_resumen_despues_cuenta_retornados_por_eventos(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal, coordinador: Principal
) -> None:
    """Pitfall 1: tras retornar B, C, D y E no queda nada sin resolver y los retornados salen de los eventos
    (los cuatro ya no tienen la hoja vigente)."""
    s, h = sesion_lucg, escenario
    calle = [h.novedad, h.en_ruta, h.danado, h.agotado]
    for e in calle:
        _retornar(s, bodega, h.hoja_id, e.bultos[0])
    r = resumen_cierre(s, coordinador, h.hoja_id)
    assert r.sin_resolver == []
    assert _ids(r.retornados) == {e.bultos[0] for e in calle}
    estados = {b.bulto_id: b.estado for b in r.retornados}
    assert estados[h.danado.bultos[0]] is E.DEVUELTO_BODEGA
    assert estados[h.novedad.bultos[0]] is E.DISPONIBLE_ASIGNACION
    assert _ids(r.asignados_sin_recoger) == {h.sin_recoger.bultos[0]}
    assert _ids(r.entregados) == {h.entregado.bultos[0]}
    assert r.puede_cerrar is True


def test_retorno_http_bodega_puede_y_repartidor_no(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, escenario: HojaParaCierre
) -> None:
    """Permiso de ruta `hojas_ruta.cierre` {S, C, B}: bodega retorna; el repartidor recibe 403. El reenvío
    por HTTP con la misma clave da la misma respuesta."""
    s, h = sesion_lucg, escenario
    cuerpo = {"codigo": _codigo(s, h.en_ruta.bultos[0]), "hora_dispositivo": AHORA.isoformat()}
    url = f"{URL}/{h.hoja_id}/retornos"
    assert api.post(url, json=cuerpo, headers=cabeceras("repartidor")).status_code == 403
    clave = _clave()
    r = api.post(url, json=cuerpo, headers=cabeceras("bodega", clave))
    assert r.status_code == 200, r.text
    assert r.json()["resultado"] == "RETORNADO" and r.json()["decision_automatica"] is True
    otra = api.post(url, json=cuerpo, headers=cabeceras("bodega", clave))
    assert otra.status_code == 200 and otra.json() == r.json()
    sin_clave = api.post(url, json=cuerpo, headers=cabeceras("bodega", None))
    assert sin_clave.status_code == 400


def test_resumen_http_por_rol(api: TestClient, cabeceras: Cabeceras, escenario: HojaParaCierre) -> None:
    """GET /cierre: bodega lo ve sin recaudo, el coordinador con recaudo y el repartidor no lo ve."""
    url = f"{URL}/{escenario.hoja_id}/cierre"
    r = api.get(url, headers=cabeceras("bodega", None))
    assert r.status_code == 200, r.text
    assert r.json()["recaudo"] is None and len(r.json()["sin_resolver"]) == 4
    assert api.get(url, headers=cabeceras("coordinador", None)).json()["recaudo"] == []
    assert api.get(url, headers=cabeceras("repartidor", None)).status_code == 403
    assert api.get(f"{URL}/{uuid.uuid4()}/cierre", headers=cabeceras("bodega", None)).status_code == 404


# --- teléfono del repartidor ------------------------------------------------------------------------------


def test_telefono_con_pendientes_avisa_en_resumen_y_retorno(
    sesion_lucg: Session,
    escenario: HojaParaCierre,
    bodega: Principal,
    coordinador: Principal,
    actores: ActoresRutas,
) -> None:
    """D-11, Pitfall 1: con ítems sin subir el cierre avisa; el retorno trae el mismo aviso sin bloquear."""
    s, h = sesion_lucg, escenario
    _telefono(s, actores.repartidor_a.usuario_id, 3)
    t = resumen_cierre(s, coordinador, h.hoja_id).telefono
    assert t is not None and t.pendientes_reportados == 3 and t.aviso == "ITEMS_SIN_SUBIR"
    assert t.ultima_sincronizacion_en is not None
    r = _retornar(s, bodega, h.hoja_id, h.en_ruta.bultos[0])
    assert r.resultado == "RETORNADO" and r.aviso_telefono == "ITEMS_SIN_SUBIR"


def test_telefono_sin_pendientes_no_avisa(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal, actores: ActoresRutas
) -> None:
    s, h = sesion_lucg, escenario
    _telefono(s, actores.repartidor_a.usuario_id, 0)
    t = resumen_cierre(s, bodega, h.hoja_id).telefono
    assert t is not None and t.pendientes_reportados == 0 and t.aviso is None
    assert _retornar(s, bodega, h.hoja_id, h.en_ruta.bultos[0]).aviso_telefono is None


def test_telefono_sin_registrar_es_null(
    sesion_lucg: Session, escenario: HojaParaCierre, bodega: Principal
) -> None:
    assert resumen_cierre(sesion_lucg, bodega, escenario.hoja_id).telefono is None


# --- FALTANTE confirmado por el coordinador (D-11) ---------------------------------------------------------


def _faltante(
    s: Session,
    p: Principal,
    hoja: uuid.UUID,
    bulto_id: uuid.UUID,
    observacion: str = "No volvió al cierre",
    clave: str | None = None,
) -> Any:
    return confirmar_faltante(
        s, p, hoja, FaltanteIn(bulto_id=bulto_id, observacion=observacion), clave or _clave()
    )


@pytest.mark.parametrize("caso", ["novedad", "en_ruta", "agotado"])
def test_faltante_desde_la_calle_con_observacion(
    sesion_lucg: Session,
    escenario: HojaParaCierre,
    coordinador: Principal,
    actores: ActoresRutas,
    caso: str,
) -> None:
    """D-11, T-3.4-32: FALTANTE desde CON_NOVEDAD o EN_RUTA con observación; custodia NINGUNA, conserva la
    hoja, responsable = el repartidor (último custodio) y aparece en `faltantes` del resumen."""
    s, h = sesion_lucg, escenario
    envio = getattr(h, caso)
    bulto = envio.bultos[0]
    r = _faltante(s, coordinador, h.hoja_id, bulto)
    repartidor = actores.repartidor_a.usuario_id
    assert r.bulto_id == bulto and r.estado_bulto is E.FALTANTE and r.responsable_id == repartidor
    assert _bulto(s, bulto) == ("FALTANTE", "NINGUNA", h.hoja_id)
    ev = _eventos(s, bulto)[-1]
    assert ev["tipo"] == "FALTANTE" and ev["payload"]["observacion"] == "No volvió al cierre"
    assert ev["payload"]["hoja_ruta_id"] == str(h.hoja_id)
    assert ev["payload"]["_servidor"]["responsables"][0]["custodia_id"] == str(repartidor)
    resumen = resumen_cierre(s, coordinador, h.hoja_id)
    assert bulto in _ids(resumen.faltantes) and bulto not in _ids(resumen.sin_resolver)
    contexto_coordinador(s)
    comparar_con_derivacion(s, envio.envio_id)


def test_faltante_no_baja_en_la_ruta_del_telefono(
    sesion_lucg: Session, escenario: HojaParaCierre, coordinador: Principal, actores: ActoresRutas
) -> None:
    """El faltante conserva la hoja, pero la app lo pintaba «Por recibir» si volvía a bajar (4.4)."""
    s, h = sesion_lucg, escenario
    rep = repartidor(actores.repartidor_a.usuario_id)

    def en_ruta() -> set[uuid.UUID]:
        return {b.bulto_id for p in instantanea(s, rep).paradas for b in p.bultos}

    bulto = h.en_ruta.bultos[0]
    antes = en_ruta()
    assert bulto in antes
    _faltante(s, coordinador, h.hoja_id, bulto)
    assert en_ruta() == antes - {bulto}


def test_faltante_reprogramado_y_en_poder(
    sesion_lucg: Session, escenario: HojaParaCierre, coordinador: Principal, actores: ActoresRutas
) -> None:
    """D-11: también desde REPROGRAMADO y EN_PODER_REPARTIDOR (filas de ADR-033 §1)."""
    s, h = sesion_lucg, escenario
    contexto_coordinador(s)
    reprogramado = h.novedad.bultos[0]
    registrar_evento(
        s,
        nuevo_evento(
            TipoEvento.REPROGRAMADO,
            ActorTipo.USUARIO,
            actor_id=actores.repartidor_a.usuario_id,
            envio_id=h.novedad.envio_id,
            bulto_id=reprogramado,
            payload={"hoja_ruta_id": str(h.hoja_id)},
        ),
    )
    assert _bulto(s, reprogramado)[0] == "REPROGRAMADO"
    assert _faltante(s, coordinador, h.hoja_id, reprogramado).estado_bulto is E.FALTANTE

    en_poder = disponible(s, crear_cuenta_relacion(s, "DIRECTO"), h.operacion)
    asignar(s, h.operacion, en_poder.envio_id, en_poder.bultos, h.hoja_id)
    registrar_evento(
        s,
        nuevo_evento(
            TipoEvento.CUSTODIA_REPARTIDOR,
            ActorTipo.USUARIO,
            actor_id=actores.repartidor_a.usuario_id,
            envio_id=en_poder.envio_id,
            bulto_id=en_poder.bultos[0],
            payload={"hoja_ruta_id": str(h.hoja_id), "vehiculo_id": str(_vehiculo(s, h.hoja_id))},
        ),
    )
    assert _bulto(s, en_poder.bultos[0])[0] == "EN_PODER_REPARTIDOR"
    r = _faltante(s, coordinador, h.hoja_id, en_poder.bultos[0])
    assert r.estado_bulto is E.FALTANTE and r.responsable_id == actores.repartidor_a.usuario_id


def _vehiculo(s: Session, hoja: uuid.UUID) -> uuid.UUID:
    v: uuid.UUID = s.execute(
        text("select vehiculo_id from app.hojas_ruta where id = :h"), {"h": hoja}
    ).scalar_one()
    return v


@pytest.mark.parametrize("observacion", ["   ", "\t\n"])
def test_faltante_sin_observacion_422(
    sesion_lucg: Session, escenario: HojaParaCierre, coordinador: Principal, observacion: str
) -> None:
    """D-11: la observación es obligatoria; solo espacios es PAYLOAD_INVALIDO y no se registra nada."""
    s, h = sesion_lucg, escenario
    bulto = h.novedad.bultos[0]
    antes = len(_eventos(s, bulto))
    with pytest.raises(ErrorDominio) as e:
        _faltante(s, coordinador, h.hoja_id, bulto, observacion)
    assert e.value.codigo == "PAYLOAD_INVALIDO" and e.value.status == 422
    assert len(_eventos(s, bulto)) == antes and _bulto(s, bulto)[0] == "CON_NOVEDAD"


def test_faltante_de_otra_hoja_o_ya_retornado_409(
    sesion_lucg: Session,
    escenario: HojaParaCierre,
    coordinador: Principal,
    bodega: Principal,
    actores: ActoresRutas,
) -> None:
    """T-3.4-31: un bulto sin esta hoja vigente (de otra hoja o ya retornado) da NO_ES_DE_ESTA_HOJA; uno ya
    FALTANTE, TRANSICION_INVALIDA."""
    s, h = sesion_lucg, escenario
    otra = crear_hoja(s, repartidor_id=actores.repartidor_b.repartidor_id, vehiculo_id=actores.vehiculo_b)
    ajeno = disponible(s, crear_cuenta_relacion(s, "DIRECTO"), h.operacion)
    asignar(s, h.operacion, ajeno.envio_id, ajeno.bultos, otra)
    with pytest.raises(ErrorDominio) as e:
        _faltante(s, coordinador, h.hoja_id, ajeno.bultos[0])
    assert e.value.codigo == "NO_ES_DE_ESTA_HOJA" and e.value.status == 409

    _retornar(s, bodega, h.hoja_id, h.danado.bultos[0])  # DEVUELTO_BODEGA, sin hoja vigente
    with pytest.raises(ErrorDominio) as e:
        _faltante(s, coordinador, h.hoja_id, h.danado.bultos[0])
    assert e.value.codigo == "NO_ES_DE_ESTA_HOJA"

    _faltante(s, coordinador, h.hoja_id, h.en_ruta.bultos[0])
    with pytest.raises(ErrorDominio) as e:
        _faltante(s, coordinador, h.hoja_id, h.en_ruta.bultos[0])
    assert e.value.codigo == "TRANSICION_INVALIDA"


def test_faltante_reenvio_misma_clave_no_duplica(
    sesion_lucg: Session, escenario: HojaParaCierre, coordinador: Principal
) -> None:
    """Regla 4: reenviar con la misma clave devuelve la misma respuesta sin otro evento."""
    s, h = sesion_lucg, escenario
    bulto, clave = h.novedad.bultos[0], _clave()
    primera = _faltante(s, coordinador, h.hoja_id, bulto, clave=clave)
    antes = len(_eventos(s, bulto))
    assert _faltante(s, coordinador, h.hoja_id, bulto, clave=clave) == primera
    assert len(_eventos(s, bulto)) == antes


def test_faltante_que_aparece_se_retorna(
    sesion_lucg: Session, escenario: HojaParaCierre, coordinador: Principal, bodega: Principal
) -> None:
    """D-11: con la hoja todavía EN_CURSO, el FALTANTE que aparece se escanea y vuelve
    (FALTANTE → DEVUELTO_BODEGA, luego disponible si quedan intentos)."""
    s, h = sesion_lucg, escenario
    bulto = h.novedad.bultos[0]
    _faltante(s, coordinador, h.hoja_id, bulto)
    r = _retornar(s, bodega, h.hoja_id, bulto)
    assert r.resultado == "RETORNADO"
    tipos = [ev["tipo"] for ev in _eventos(s, bulto)]
    assert tipos[-3:] == ["FALTANTE", "RETORNO_BODEGA", "NOVEDAD_DECISION"]
    resumen = resumen_cierre(s, coordinador, h.hoja_id)
    assert bulto in _ids(resumen.retornados) and bulto not in _ids(resumen.faltantes)


def test_faltante_http_coordinador_puede_y_bodega_no(
    api: TestClient, cabeceras: Cabeceras, escenario: HojaParaCierre
) -> None:
    """T-3.4-30: permiso de ruta `hojas_ruta.faltante` {S, C}: bodega y repartidor reciben 403."""
    h = escenario
    url = f"{URL}/{h.hoja_id}/faltantes"
    cuerpo = {"bulto_id": str(h.en_ruta.bultos[0]), "observacion": "No volvió"}
    assert api.post(url, json=cuerpo, headers=cabeceras("bodega")).status_code == 403
    assert api.post(url, json=cuerpo, headers=cabeceras("repartidor")).status_code == 403
    r = api.post(url, json=cuerpo, headers=cabeceras("coordinador"))
    assert r.status_code == 200, r.text
    assert r.json()["estado_bulto"] == "FALTANTE"
    vacio = api.post(url, json={**cuerpo, "observacion": ""}, headers=cabeceras("coordinador"))
    assert vacio.status_code == 422


def test_retorno_con_hoja_cerrada_solo_faltante(
    sesion_lucg: Session,
    escenario: HojaParaCierre,
    coordinador: Principal,
    bodega: Principal,
    actores: ActoresRutas,
) -> None:
    """D-10, D-11: con la hoja CERRADA solo vuelve un FALTANTE de esa hoja (el bulto aparece); lo demás no se
    retorna en ella. La hoja se cierra por SQL (el regreso es del plan 10) para preparar el caso."""
    s, h = sesion_lucg, escenario
    _faltante(s, coordinador, h.hoja_id, h.novedad.bultos[0])
    contexto_coordinador(s)
    s.execute(
        text(
            "update app.hojas_ruta set estado = 'CERRADA', regreso_recibido_por = :u, regreso_en = now()"
            " where id = :h"
        ),
        {"u": actores.coordinador, "h": h.hoja_id},
    )
    r = _retornar(s, bodega, h.hoja_id, h.en_ruta.bultos[0])
    assert r.resultado == "NO_RETORNABLE" and r.estado_bulto is E.EN_RUTA
    r = _retornar(s, bodega, h.hoja_id, h.novedad.bultos[0])
    assert r.resultado == "RETORNADO" and r.estado_bulto is E.DISPONIBLE_ASIGNACION
