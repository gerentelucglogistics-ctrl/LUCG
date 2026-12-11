"""Clasificación por zona en el módulo bodega (fase 2.5, D-01..D-05, D-14; ADR-028).

Servicio directo (`leer_para_clasificar`, `clasificar`) con el usuario real de bodega. La lectura nunca
escribe; clasificar registra un CLASIFICADO por bulto por `registrar_evento`, idempotente por clave.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.bodega import errores
from app.modules.bodega.clasificacion import clasificar, leer_para_clasificar
from app.modules.bodega.comun import (
    ADMITE_BLOQUEAR,
    ADMITE_CLASIFICAR,
    NAMESPACE_BODEGA,
    listar_motivos,
    listar_zonas,
    proponer_zona,
)
from app.modules.bodega.esquemas import ClasificacionIn, ClasificacionOut
from app.modules.envios.errores import DiferenciaSinConfirmar, ZonaDistinta, ZonaInvalida
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.etiquetas.codigo import codigo_etiqueta
from tests.envios.conftest import (
    UBICACION,
    Actores,
    bultos_detalle,
    comparar_con_derivacion,
    de_usuario,
    nuevo_evento,
)
from tests.fabricas import CONTEXTO_COORDINADOR
from tests.fabricas_bodega import (
    crear_envio_bultos,
    crear_rotulo_repetido,
    crear_zona,
    envio_imile_legado,
)

E = EstadoOperativo
T = TipoEvento
AHORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)


@pytest.fixture
def bodega(actores: Actores) -> Principal:
    return Principal(user_id=str(actores["bodega"]), org_tipo="lucg", org_id=None, roles=["bodega"])


def _coordinador(s: Session) -> None:
    """Vuelve al contexto de coordinador de la sesión (el servicio fija el del principal)."""
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)


def _eventos(s: Session, envio_id: uuid.UUID, tipo: str | None = None) -> int:
    n: int = s.execute(
        text(
            "select count(*) from app.eventos"
            " where envio_id = :e and (cast(:t as text) is null or tipo::text = :t)"
        ),
        {"e": envio_id, "t": tipo},
    ).scalar_one()
    return n


def _datos(bulto: uuid.UUID, zona: uuid.UUID, *, confirma: bool = False) -> ClasificacionIn:
    return ClasificacionIn(bulto_id=bulto, zona_id=zona, confirma_diferencia=confirma, hora_dispositivo=AHORA)


# --- estados admitidos y catálogos ----------------------------------------------------------------


def test_admitidos_salen_de_la_matriz() -> None:
    assert ADMITE_CLASIFICAR == {"RECIBIDO_BODEGA", "CON_DIFERENCIA_RECEPCION"}
    assert {"RECIBIDO_BODEGA", "DISPONIBLE_ASIGNACION"} <= ADMITE_BLOQUEAR
    assert "ASIGNADO" not in ADMITE_BLOQUEAR
    assert NAMESPACE_BODEGA == uuid.uuid5(uuid.NAMESPACE_URL, "lucg/bodega")


def test_catalogos_zonas_y_motivos(sesion_lucg: Session, zona_activa: uuid.UUID) -> None:
    zonas = listar_zonas(sesion_lucg)
    assert zona_activa in {z.id for z in zonas}
    motivos = {m.codigo: m.seleccionable for m in listar_motivos(sesion_lucg)}
    assert motivos["NO_UBICADO"] is False and motivos["OTRO"] is True


# --- propuesta de zona (D-01, Pitfall 6) -------------------------------------------------------------


def test_propuesta_es_la_zona_del_envio(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, zona_activa: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    crear_zona(sesion_lucg)  # otra zona del municipio no cambia la del envío
    p = proponer_zona(sesion_lucg, e.envio_id)
    assert p.actual is not None and p.propuesta is not None
    assert p.actual.id == p.propuesta.id == zona_activa


def test_propuesta_unica_zona_del_municipio(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, zona_activa: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, actores=actores)
    p = proponer_zona(sesion_lucg, e.envio_id)
    assert p.actual is None and p.propuesta is not None and p.propuesta.id == zona_activa


def test_propuesta_sin_zona_con_dos_zonas_activas(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, actores=actores)
    crear_zona(sesion_lucg)
    assert proponer_zona(sesion_lucg, e.envio_id).propuesta is None


def test_propuesta_sin_municipio(sesion_lucg: Session, cuenta_imile: uuid.UUID) -> None:
    envio = envio_imile_legado(sesion_lucg, cuenta_imile, [f"IMI{uuid.uuid4().hex[:8]}"])
    p = proponer_zona(sesion_lucg, envio)
    assert p.actual is None and p.propuesta is None


# --- lectura sin escritura (D-01, D-03..D-05) --------------------------------------------------------


def test_leer_identificado_sin_escritura(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    antes = _eventos(s, e.envio_id)
    r = leer_para_clasificar(s, bodega, codigo=f"  {e.codigos[1]} ")
    assert r.resultado == "IDENTIFICADO"
    assert (r.bulto_id, r.envio_id, r.cuenta_id) == (e.bultos[1], e.envio_id, cuenta_directo)
    assert r.posicion == "2 de 3" and r.codigo_mostrado == e.codigos[1]
    assert r.guia_lucg and r.cuenta and r.municipio_codigo == "05045" and r.municipio
    assert r.estado_bulto is E.RECIBIDO_BODEGA and r.estado_envio is E.RECIBIDO_BODEGA
    assert r.zona_propuesta is not None and r.zona_propuesta.id == zona_activa
    assert r.requiere_confirmar_diferencia is False and r.aviso_envio_con_diferencia is False
    assert r.retenible is True
    assert _eventos(s, e.envio_id) == antes


def test_leer_diferencia_requiere_confirmar(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, estado=E.CON_DIFERENCIA_RECEPCION, actores=actores)
    r = leer_para_clasificar(sesion_lucg, bodega, codigo=e.codigos[0])
    assert r.resultado == "IDENTIFICADO" and r.estado_bulto is E.CON_DIFERENCIA_RECEPCION
    assert r.requiere_confirmar_diferencia is True and r.aviso_envio_con_diferencia is False


def test_leer_envio_con_diferencia_por_recibir_solo_avisa(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.GUIA_CREADA, actores=actores)
    ev = de_usuario(
        actores, T.RECEPCION_ESCANEO, envio_id=e.envio_id, bulto_id=e.bultos[0], ubicacion_id=UBICACION
    )
    registrar_evento(s, ev)
    r = leer_para_clasificar(s, bodega, codigo=e.codigos[0])
    assert r.resultado == "IDENTIFICADO" and r.estado_bulto is E.RECIBIDO_BODEGA
    assert r.estado_envio is E.CON_DIFERENCIA_RECEPCION
    assert r.requiere_confirmar_diferencia is False and r.aviso_envio_con_diferencia is True


@pytest.mark.parametrize(("estado", "retenible"), [(E.DISPONIBLE_ASIGNACION, True), (E.ASIGNADO, False)])
def test_leer_no_clasificable(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    estado: EstadoOperativo,
    retenible: bool,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, estado=estado, actores=actores)
    r = leer_para_clasificar(sesion_lucg, bodega, codigo=e.codigos[2])
    assert r.resultado == "NO_CLASIFICABLE" and r.estado_bulto is estado and r.bulto_id == e.bultos[2]
    assert r.zona_propuesta is None and r.retenible is retenible


def test_leer_guia_sin_codigo_propio_ya_clasificado(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(
        s, cuenta_directo, codigo_propio=False, estado=E.DISPONIBLE_ASIGNACION, actores=actores
    )
    guia = s.execute(text("select guia_lucg from app.envios where id = :e"), {"e": e.envio_id}).scalar_one()
    assert leer_para_clasificar(s, bodega, codigo=guia).resultado == "YA_CLASIFICADO"


def test_leer_guia_sin_codigo_propio_avisa_que_el_bulto_se_eligio_por_guia(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    """HI-01 (P1 de ADR-028): por guía se clasifica el primer bulto que lo admite, y la lectura lo dice para
    que la consola pida la etiqueta LUCG; leído por su etiqueta, o con un solo bulto, no hay aviso."""
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, codigo_propio=False, actores=actores)
    guia = s.execute(text("select guia_lucg from app.envios where id = :e"), {"e": e.envio_id}).scalar_one()
    r = leer_para_clasificar(s, bodega, codigo=guia)
    assert r.resultado == "IDENTIFICADO" and r.bulto_id == e.bultos[0]
    assert r.elegido_por_guia is True and r.posicion == "1 de 3"
    por_etiqueta = leer_para_clasificar(s, bodega, codigo=codigo_etiqueta(guia, 2))
    assert por_etiqueta.bulto_id == e.bultos[1] and por_etiqueta.elegido_por_guia is False
    uno = crear_envio_bultos(s, cuenta_directo, n=1, codigo_propio=False, actores=actores)
    guia_uno = s.execute(
        text("select guia_lucg from app.envios where id = :e"), {"e": uno.envio_id}
    ).scalar_one()
    assert leer_para_clasificar(s, bodega, codigo=guia_uno).elegido_por_guia is False


def test_leer_guia_con_codigo_propio_pide_rotulo(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    guia = s.execute(text("select guia_lucg from app.envios where id = :e"), {"e": e.envio_id}).scalar_one()
    r = leer_para_clasificar(s, bodega, codigo=guia)
    assert r.resultado == "LEER_CODIGO_BULTO" and r.bulto_id is None


def test_leer_ambiguo_rotulo_repetido_admite_etiqueta(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    codigo, envios = crear_rotulo_repetido(sesion_lucg, cuenta_directo, actores=actores)
    r = leer_para_clasificar(sesion_lucg, bodega, codigo=codigo)
    assert r.resultado == "AMBIGUO" and r.bulto_id is None
    assert sorted(c.envio_id for c in r.candidatos) == sorted(envios)
    assert all(c.admite_etiqueta and c.cuenta for c in r.candidatos)


def test_leer_imile_codigo_unico_identifica_sin_etiqueta(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, bodega: Principal
) -> None:
    codigo = f"IMI{uuid.uuid4().hex[:10]}"
    envio = envio_imile_legado(sesion_lucg, cuenta_imile, [codigo])
    r = leer_para_clasificar(sesion_lucg, bodega, codigo=codigo)
    assert r.resultado == "IDENTIFICADO" and r.envio_id == envio and r.posicion == "1 de 1"
    assert r.codigo_mostrado == codigo and r.zona_propuesta is None  # sin municipio: el operador elige


def test_leer_imile_ambiguo_no_admite_etiqueta(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, bodega: Principal
) -> None:
    codigo = f"IMI{uuid.uuid4().hex[:10]}"
    envio_imile_legado(sesion_lucg, cuenta_imile, [codigo])
    envio_imile_legado(sesion_lucg, cuenta_imile, [codigo])
    r = leer_para_clasificar(sesion_lucg, bodega, codigo=codigo)
    assert r.resultado == "AMBIGUO" and len(r.candidatos) == 2
    assert not any(c.admite_etiqueta for c in r.candidatos)


def test_leer_no_encontrado(sesion_lucg: Session, bodega: Principal) -> None:
    assert leer_para_clasificar(sesion_lucg, bodega, codigo="NO-EXISTE-XYZ").resultado == "NO_ENCONTRADO"


# --- clasificar (D-01, D-02, D-05, D-14) -------------------------------------------------------------


def test_clasificar_con_zona_propuesta(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    r = clasificar(s, bodega, datos=_datos(e.bultos[0], zona_activa), clave=str(uuid.uuid4()))
    assert r.bulto_id == e.bultos[0] and r.envio_id == e.envio_id
    assert r.estado_bulto is E.DISPONIBLE_ASIGNACION
    assert r.estado_envio is E.RECIBIDO_BODEGA  # A4: el menos avanzado (Pitfall 7)
    assert (r.clasificados, r.total_bultos) == (1, 3) and r.zona.id == zona_activa
    payload = s.execute(
        text("select payload from app.eventos where id = :i"), {"i": r.evento_id}
    ).scalar_one()
    assert payload == {"zona_id": str(zona_activa)}
    _coordinador(s)
    comparar_con_derivacion(s, e.envio_id)
    # El segundo bulto: la propuesta es la zona del envío.
    assert leer_para_clasificar(s, bodega, codigo=e.codigos[1]).zona_propuesta.id == zona_activa  # type: ignore[union-attr]


def test_clasificar_todos_los_bultos_deja_el_envio_disponible(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=2, actores=actores)
    for b in e.bultos:
        r = clasificar(s, bodega, datos=_datos(b, zona_activa), clave=str(uuid.uuid4()))
    assert r.estado_envio is E.DISPONIBLE_ASIGNACION and (r.clasificados, r.total_bultos) == (2, 2)
    _coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


def test_clasificar_idempotente_misma_clave_y_cuerpo(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    clave = str(uuid.uuid4())
    primera = clasificar(s, bodega, datos=_datos(e.bultos[0], zona_activa), clave=clave)
    # Otra hora del dispositivo no cambia la escritura (queda fuera del cuerpo comparado).
    otra = ClasificacionIn(
        bulto_id=e.bultos[0], zona_id=zona_activa, hora_dispositivo=AHORA + timedelta(minutes=3)
    )
    segunda = clasificar(s, bodega, datos=otra, clave=clave)
    assert segunda == primera
    assert primera.evento_id == uuid.uuid5(NAMESPACE_BODEGA, f"clasificaciones:{clave}:{e.bultos[0]}")
    assert _eventos(s, e.envio_id, "CLASIFICADO") == 1


def test_clasificar_idempotente_otra_zona_misma_clave_422(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    otra_zona = crear_zona(s)
    clave = str(uuid.uuid4())
    clasificar(s, bodega, datos=_datos(e.bultos[0], zona_activa), clave=clave)
    with pytest.raises(ErrorDominio) as exc:
        clasificar(s, bodega, datos=_datos(e.bultos[0], otra_zona), clave=clave)
    assert exc.value.codigo == "IDEMPOTENCY_KEY_REUTILIZADA" and exc.value.status == 422
    assert _eventos(s, e.envio_id, "CLASIFICADO") == 1


def test_clasificar_zona_distinta_o_invalida(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    otra_zona = crear_zona(s)
    clasificar(s, bodega, datos=_datos(e.bultos[0], zona_activa), clave=str(uuid.uuid4()))
    with pytest.raises(ZonaDistinta):
        clasificar(s, bodega, datos=_datos(e.bultos[1], otra_zona), clave=str(uuid.uuid4()))
    with pytest.raises(ZonaInvalida):
        clasificar(s, bodega, datos=_datos(e.bultos[1], uuid.uuid4()), clave=str(uuid.uuid4()))
    assert _eventos(s, e.envio_id, "CLASIFICADO") == 1


def test_clasificar_diferencia_sin_confirmar_409(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.CON_DIFERENCIA_RECEPCION, actores=actores)
    with pytest.raises(DiferenciaSinConfirmar) as exc:
        clasificar(s, bodega, datos=_datos(e.bultos[0], zona_activa), clave=str(uuid.uuid4()))
    assert exc.value.status == 409
    assert _eventos(s, e.envio_id, "CLASIFICADO") == 0


def test_clasificar_diferencia_confirmada_queda_en_payload(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.CON_DIFERENCIA_RECEPCION, actores=actores)
    r = clasificar(s, bodega, datos=_datos(e.bultos[0], zona_activa, confirma=True), clave=str(uuid.uuid4()))
    assert r.estado_bulto is E.DISPONIBLE_ASIGNACION
    payload = s.execute(
        text("select payload from app.eventos where id = :i"), {"i": r.evento_id}
    ).scalar_one()
    assert payload == {"zona_id": str(zona_activa), "confirma_diferencia": True}
    _coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


def test_clasificar_imile_y_luego_entrega(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, zona_activa: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    codigo = f"IMI{uuid.uuid4().hex[:10]}"
    envio = envio_imile_legado(s, cuenta_imile, [codigo])
    lectura = leer_para_clasificar(s, bodega, codigo=codigo)
    assert lectura.bulto_id is not None
    r = clasificar(s, bodega, datos=_datos(lectura.bulto_id, zona_activa), clave=str(uuid.uuid4()))
    assert r.estado_bulto is E.DISPONIBLE_ASIGNACION and r.estado_envio is E.DISPONIBLE_ASIGNACION
    _coordinador(s)
    comparar_con_derivacion(s, envio)
    registrar_evento(s, nuevo_evento(T.IMILE_ENTREGA, ActorTipo.CONECTOR, envio_id=envio))
    assert [b["estado"] for b in bultos_detalle(s, envio)] == ["ENTREGADO"]
    comparar_con_derivacion(s, envio)


def test_clasificar_bulto_inexistente_404(
    sesion_lucg: Session, zona_activa: uuid.UUID, bodega: Principal
) -> None:
    with pytest.raises(errores.BultoNoEncontrado) as exc:
        clasificar(sesion_lucg, bodega, datos=_datos(uuid.uuid4(), zona_activa), clave=str(uuid.uuid4()))
    assert exc.value.status == 404


def test_clasificar_respuesta_serializable(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    r = clasificar(sesion_lucg, bodega, datos=_datos(e.bultos[0], zona_activa), clave=str(uuid.uuid4()))
    assert ClasificacionOut.model_validate(r.model_dump(mode="json")) == r
