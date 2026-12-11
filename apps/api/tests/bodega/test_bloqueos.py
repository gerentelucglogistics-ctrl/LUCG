"""Retener y desbloquear por bulto (fase 2.5, D-10, D-14..D-17; ADR-028 §4).

Servicio directo (`retener`, `desbloquear`) con los usuarios reales de bodega y coordinador. Retener un envío
registra un BLOQUEADO por cada bulto que la matriz deja bloquear; NO_UBICADO bloquea solo un bulto no
encontrado en un conteo cerrado; desbloquear registra un DESBLOQUEADO por bulto retenido (o solo el pedido).
"""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.config import get_settings
from app.core.errors import ErrorDominio
from app.modules.bodega import errores
from app.modules.bodega.bloqueos import PREFIJO_FOTO_BLOQUEO, desbloquear, retener
from app.modules.bodega.comun import NAMESPACE_BODEGA
from app.modules.bodega.esquemas import DesbloqueoIn, RetencionIn
from app.modules.envios.errores import EventoSinPermiso, MotivoInvalido, PayloadInvalido, ZonaRequerida
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.inventario.conteos import abrir_conteo
from app.modules.inventario.esquemas import AbrirConteoIn
from app.modules.inventario.lecturas import leer_en_conteo
from app.modules.recepcion.errores import FotoNoEncontrada
from tests.conftest import StorageFalso
from tests.envios.conftest import UBICACION, Actores, bultos_detalle, comparar_con_derivacion, de_usuario
from tests.fabricas import CONTEXTO_COORDINADOR
from tests.fabricas_bodega import EnvioBultos, crear_conteo, crear_envio_bultos, renglon_conteo

E = EstadoOperativo
T = TipoEvento
AHORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)
FOTO = b"\xff\xd8\xff\xe0" + b"bloqueo de prueba" * 10


@pytest.fixture
def bodega(actores: Actores) -> Principal:
    return Principal(user_id=str(actores["bodega"]), org_tipo="lucg", org_id=None, roles=["bodega"])


@pytest.fixture
def coordinador(actores: Actores) -> Principal:
    return Principal(user_id=str(actores["coordinador"]), org_tipo="lucg", org_id=None, roles=["coordinador"])


def _coordinador(s: Session) -> None:
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)


def _clave() -> str:
    return str(uuid.uuid4())


def _retencion(**kw: Any) -> RetencionIn:
    return RetencionIn.model_validate({"motivo": "RETENIDO_POR_CUENTA", "hora_dispositivo": AHORA, **kw})


def _desbloqueo(envio_id: uuid.UUID, **kw: Any) -> DesbloqueoIn:
    return DesbloqueoIn.model_validate(
        {"envio_id": envio_id, "observacion": "La cuenta autorizó", "hora_dispositivo": AHORA, **kw}
    )


def _estados(s: Session, envio_id: uuid.UUID) -> list[str]:
    return [b["estado"] for b in bultos_detalle(s, envio_id)]


def _bloqueados(s: Session, envio_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select id, bulto_id, payload from app.eventos where envio_id = :e and tipo = 'BLOQUEADO'"
            " order by hora_servidor, id"
        ),
        {"e": envio_id},
    ).mappings()
    return [dict(f) for f in filas]


def _conteo_cerrado(
    s: Session, actores: Actores, renglones: list[dict[str, Any]], *, estado: str = "CERRADO"
) -> uuid.UUID:
    return crear_conteo(s, actores["coordinador"], renglones, estado=estado)


def _no_encontrado(e: EnvioBultos, i: int, grupo: str = "NO_ENCONTRADO") -> dict[str, Any]:
    return renglon_conteo(e, i, grupo)


# --- retener un envío (D-14, D-15) ----------------------------------------------------------------


def test_retener_envio_bultos_admitidos(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.GUIA_CREADA, actores=actores)
    for b in e.bultos[:2]:
        registrar_evento(
            s,
            de_usuario(actores, T.RECEPCION_ESCANEO, envio_id=e.envio_id, bulto_id=b, ubicacion_id=UBICACION),
        )
    clave = _clave()
    r = retener(s, bodega, datos=_retencion(envio_id=e.envio_id), clave=clave)
    assert (r.envio_id, r.retenidos, r.total_bultos) == (e.envio_id, 2, 3)
    assert r.eventos == [uuid.uuid5(NAMESPACE_BODEGA, f"bloqueos:{clave}:{b}") for b in e.bultos[:2]]
    assert _estados(s, e.envio_id) == ["BLOQUEADO_BODEGA", "BLOQUEADO_BODEGA", "GUIA_CREADA"]
    eventos = _bloqueados(s, e.envio_id)
    assert {ev["bulto_id"] for ev in eventos} == set(e.bultos[:2])
    assert all(ev["payload"] == {"motivo": "RETENIDO_POR_CUENTA"} for ev in eventos)
    _coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


def test_retener_envio_disponible_con_observacion(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    r = retener(
        s, bodega, datos=_retencion(envio_id=e.envio_id, observacion="  Pide la cuenta  "), clave=_clave()
    )
    assert (r.retenidos, r.total_bultos) == (3, 3)
    assert _estados(s, e.envio_id) == ["BLOQUEADO_BODEGA"] * 3
    payloads = [ev["payload"] for ev in _bloqueados(s, e.envio_id)][-3:]
    assert payloads == [{"motivo": "RETENIDO_POR_CUENTA", "observacion": "Pide la cuenta"}] * 3
    _coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


@pytest.mark.parametrize("estado", [E.ASIGNADO, E.BLOQUEADO_BODEGA])
def test_retener_envio_nada_que_retener_409(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    estado: EstadoOperativo,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=estado, actores=actores)
    antes = len(_bloqueados(s, e.envio_id))
    with pytest.raises(errores.NadaQueRetener) as exc:
        retener(s, bodega, datos=_retencion(envio_id=e.envio_id), clave=_clave())
    assert exc.value.status == 409
    assert len(_bloqueados(s, e.envio_id)) == antes


def test_retener_envio_inexistente_404(sesion_lucg: Session, bodega: Principal) -> None:
    with pytest.raises(ErrorDominio) as exc:
        retener(sesion_lucg, bodega, datos=_retencion(envio_id=uuid.uuid4()), clave=_clave())
    assert exc.value.status == 404


def test_retener_otro_sin_observacion_422(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    with pytest.raises(PayloadInvalido) as exc:
        retener(s, bodega, datos=_retencion(envio_id=e.envio_id, motivo="OTRO"), clave=_clave())
    assert exc.value.status == 422
    assert _bloqueados(s, e.envio_id) == []
    r = retener(
        s,
        bodega,
        datos=_retencion(envio_id=e.envio_id, motivo="OTRO", observacion="Caja mojada"),
        clave=_clave(),
    )
    assert r.retenidos == 3


def test_retener_motivo_inexistente_422(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    with pytest.raises(MotivoInvalido) as exc:
        retener(s, bodega, datos=_retencion(envio_id=e.envio_id, motivo="NO_EXISTE"), clave=_clave())
    assert exc.value.status == 422
    assert _bloqueados(s, e.envio_id) == []


def test_retencion_exactamente_envio_o_bulto() -> None:
    with pytest.raises(ValidationError):
        _retencion()
    with pytest.raises(ValidationError):
        _retencion(envio_id=uuid.uuid4(), bulto_id=uuid.uuid4())
    with pytest.raises(ValidationError):
        _retencion(envio_id=uuid.uuid4(), motivo="X" * 41)


# --- NO_UBICADO (D-10) ----------------------------------------------------------------------------


def test_no_ubicado_con_envio_409(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    conteo = _conteo_cerrado(s, actores, [_no_encontrado(e, 0)])
    with pytest.raises(errores.NoUbicadoInvalido) as exc:
        retener(
            s,
            bodega,
            datos=_retencion(envio_id=e.envio_id, motivo="NO_UBICADO", conteo_id=conteo),
            clave=_clave(),
        )
    assert exc.value.status == 409
    assert _bloqueados(s, e.envio_id) == []


def test_no_ubicado_bulto_de_conteo_cerrado(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    conteo = _conteo_cerrado(s, actores, [_no_encontrado(e, 0, "PRESENTE"), _no_encontrado(e, 1)])
    clave = _clave()
    datos = _retencion(bulto_id=e.bultos[1], motivo="NO_UBICADO", conteo_id=conteo)
    r = retener(s, bodega, datos=datos, clave=clave)
    assert (r.envio_id, r.retenidos, r.total_bultos) == (e.envio_id, 1, 3)
    assert r.eventos == [uuid.uuid5(NAMESPACE_BODEGA, f"bloqueos:{clave}:{e.bultos[1]}")]
    assert _estados(s, e.envio_id) == ["DISPONIBLE_ASIGNACION", "BLOQUEADO_BODEGA", "DISPONIBLE_ASIGNACION"]
    (ev,) = _bloqueados(s, e.envio_id)
    assert ev["bulto_id"] == e.bultos[1]
    assert ev["payload"] == {"motivo": "NO_UBICADO", "conteo_id": str(conteo)}
    _coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


@pytest.mark.parametrize("caso", ["abierto", "otro_grupo", "inexistente", "sin_conteo", "otro_motivo"])
def test_no_ubicado_invalido_409(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal, caso: str
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    motivo = "RETENIDO_POR_CUENTA" if caso == "otro_motivo" else "NO_UBICADO"
    conteo: uuid.UUID | None
    if caso == "abierto":
        conteo = _conteo_cerrado(s, actores, [], estado="ABIERTO")
    elif caso == "otro_grupo":
        conteo = _conteo_cerrado(s, actores, [_no_encontrado(e, 0, "PRESENTE")])
    elif caso == "inexistente":
        conteo = uuid.uuid4()
    elif caso == "sin_conteo":
        conteo = None
    else:
        conteo = _conteo_cerrado(s, actores, [_no_encontrado(e, 0)])
    datos = _retencion(bulto_id=e.bultos[0], motivo=motivo, conteo_id=conteo)
    with pytest.raises(errores.NoUbicadoInvalido) as exc:
        retener(s, bodega, datos=datos, clave=_clave())
    assert exc.value.status == 409
    assert _bloqueados(s, e.envio_id) == []


def test_no_ubicado_desde_un_reporte_viejo_tras_liberarlo_409(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    coordinador: Principal,
) -> None:
    """ME-02: el coordinador libera el bulto porque apareció (D-10); el mismo reporte ya no lo retiene."""
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    conteo = _conteo_cerrado(s, actores, [_no_encontrado(e, 0)])
    datos = _retencion(bulto_id=e.bultos[0], motivo="NO_UBICADO", conteo_id=conteo)
    retener(s, bodega, datos=datos, clave=_clave())
    desbloquear(s, coordinador, datos=_desbloqueo(e.envio_id, bulto_id=e.bultos[0]), clave=_clave())
    with pytest.raises(errores.NoUbicadoInvalido) as exc:
        retener(s, bodega, datos=datos, clave=_clave())
    assert exc.value.status == 409 and "después del conteo" in exc.value.detalle
    assert _estados(s, e.envio_id)[0] == "DISPONIBLE_ASIGNACION"
    assert len(_bloqueados(s, e.envio_id)) == 1


def test_no_ubicado_con_movimiento_posterior_409_y_correccion_de_zona_no_cuenta(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    coordinador: Principal,
) -> None:
    """ME-02: un CLASIFICADO posterior al cierre (se escaneó la caja) invalida el NO_UBICADO; una CORRECCION
    solo de zona (D-06) no dice nada de la presencia y no lo invalida."""
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    conteo = _conteo_cerrado(s, actores, [_no_encontrado(e, 0), _no_encontrado(e, 1)])
    _coordinador(s)
    zona = s.execute(text("select id from app.zonas where activo order by codigo limit 1")).scalar_one()
    registrar_evento(
        s,
        de_usuario(
            actores, T.CORRECCION, envio_id=e.envio_id, payload={"motivo": "Zona", "zona_id": str(zona)}
        ),
    )
    registrar_evento(
        s,
        de_usuario(
            actores, T.CLASIFICADO, envio_id=e.envio_id, bulto_id=e.bultos[0], payload={"zona_id": str(zona)}
        ),
    )
    with pytest.raises(errores.NoUbicadoInvalido):
        retener(
            s,
            bodega,
            datos=_retencion(bulto_id=e.bultos[0], motivo="NO_UBICADO", conteo_id=conteo),
            clave=_clave(),
        )
    otro = _retencion(bulto_id=e.bultos[1], motivo="NO_UBICADO", conteo_id=conteo)
    r = retener(s, bodega, datos=otro, clave=_clave())
    assert r.retenidos == 1


def test_no_ubicado_leido_en_un_conteo_posterior_409(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    coordinador: Principal,
) -> None:
    """ME-02: un conteo posterior leyó el bulto: el NO_ENCONTRADO del reporte viejo ya no vale."""
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
    viejo = _conteo_cerrado(s, actores, [_no_encontrado(e, 0)])
    nuevo = abrir_conteo(
        s, bodega, datos=AbrirConteoIn(bodega_id=UBICACION, filtro_cuenta_id=cuenta_directo), clave=_clave()
    ).id
    leer_en_conteo(s, bodega, conteo_id=nuevo, codigo=e.codigos[0], hora_dispositivo=AHORA, clave=_clave())
    with pytest.raises(errores.NoUbicadoInvalido):
        retener(
            s,
            bodega,
            datos=_retencion(bulto_id=e.bultos[0], motivo="NO_UBICADO", conteo_id=viejo),
            clave=_clave(),
        )


def test_no_ubicado_bulto_inexistente_404(sesion_lucg: Session, bodega: Principal) -> None:
    datos = _retencion(bulto_id=uuid.uuid4(), motivo="NO_UBICADO", conteo_id=uuid.uuid4())
    with pytest.raises(errores.BultoNoEncontrado):
        retener(sesion_lucg, bodega, datos=datos, clave=_clave())


def test_no_ubicado_bulto_que_no_admite_bloqueo_409(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.ASIGNADO, actores=actores)
    conteo = _conteo_cerrado(s, actores, [_no_encontrado(e, 0)])
    with pytest.raises(errores.NadaQueRetener):
        retener(
            s,
            bodega,
            datos=_retencion(bulto_id=e.bultos[0], motivo="NO_UBICADO", conteo_id=conteo),
            clave=_clave(),
        )


# --- idempotencia (D-14) --------------------------------------------------------------------------


def test_retener_idempotente_misma_clave_y_cuerpo(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    clave = _clave()
    primera = retener(s, bodega, datos=_retencion(envio_id=e.envio_id), clave=clave)
    otra_hora = _retencion(envio_id=e.envio_id, hora_dispositivo=AHORA + timedelta(minutes=5))
    segunda = retener(s, bodega, datos=otra_hora, clave=clave)
    assert segunda == primera
    assert len(_bloqueados(s, e.envio_id)) == 3


def test_retener_idempotente_otro_motivo_misma_clave_422(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    clave = _clave()
    retener(s, bodega, datos=_retencion(envio_id=e.envio_id), clave=clave)
    with pytest.raises(ErrorDominio) as exc:
        retener(s, bodega, datos=_retencion(envio_id=e.envio_id, motivo="OTRO", observacion="x"), clave=clave)
    assert exc.value.codigo == "IDEMPOTENCY_KEY_REUTILIZADA" and exc.value.status == 422
    assert len(_bloqueados(s, e.envio_id)) == 3


# --- foto del bloqueo (D-16) ----------------------------------------------------------------------


def _bucket() -> str:
    return get_settings().storage_bucket_evidencias


def test_foto_en_ruta_de_bloqueos(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    storage_falso: StorageFalso,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
    sha = hashlib.sha256(FOTO).hexdigest()
    storage_falso[_bucket(), f"{PREFIJO_FOTO_BLOQUEO}/{cuenta_directo}/{sha}.jpg"] = FOTO
    retener(s, bodega, datos=_retencion(envio_id=e.envio_id, foto_id=sha), clave=_clave())
    (ev,) = _bloqueados(s, e.envio_id)
    assert ev["payload"] == {"motivo": "RETENIDO_POR_CUENTA", "foto_sha256": sha}


def test_foto_de_recepcion_no_sirve(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    storage_falso: StorageFalso,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
    sha = hashlib.sha256(FOTO).hexdigest()
    storage_falso[_bucket(), f"recepcion/{cuenta_directo}/{sha}.jpg"] = FOTO
    with pytest.raises(FotoNoEncontrada) as exc:
        retener(s, bodega, datos=_retencion(envio_id=e.envio_id, foto_id=sha), clave=_clave())
    assert exc.value.codigo == "FOTO_NO_ENCONTRADA"
    assert _bloqueados(s, e.envio_id) == []


@pytest.mark.parametrize("foto_id", ["0" * 64, "no-es-un-sha"])
def test_foto_inexistente(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    storage_falso: StorageFalso,
    foto_id: str,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
    with pytest.raises(FotoNoEncontrada):
        retener(s, bodega, datos=_retencion(envio_id=e.envio_id, foto_id=foto_id), clave=_clave())


# --- desbloquear (D-17) ---------------------------------------------------------------------------


def test_desbloquear_envio_sin_zona_exige_zona(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
    coordinador: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    retener(s, bodega, datos=_retencion(envio_id=e.envio_id), clave=_clave())
    with pytest.raises(ZonaRequerida) as exc:
        desbloquear(s, coordinador, datos=_desbloqueo(e.envio_id), clave=_clave())
    assert exc.value.status == 422
    assert _estados(s, e.envio_id) == ["BLOQUEADO_BODEGA"] * 3
    clave = _clave()
    r = desbloquear(s, coordinador, datos=_desbloqueo(e.envio_id, zona_id=zona_activa), clave=clave)
    assert (r.envio_id, r.liberados) == (e.envio_id, 3)
    assert r.zona is not None and r.zona.id == zona_activa
    assert r.eventos == [uuid.uuid5(NAMESPACE_BODEGA, f"desbloqueos:{clave}:{b}") for b in e.bultos]
    assert _estados(s, e.envio_id) == ["DISPONIBLE_ASIGNACION"] * 3
    _coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


def test_desbloquear_un_bulto_deja_otro_retenido_con_zona(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
    coordinador: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    retener(s, bodega, datos=_retencion(envio_id=e.envio_id), clave=_clave())
    r = desbloquear(s, coordinador, datos=_desbloqueo(e.envio_id, bulto_id=e.bultos[0]), clave=_clave())
    assert r.liberados == 1 and r.zona is not None and r.zona.id == zona_activa
    assert _estados(s, e.envio_id) == ["DISPONIBLE_ASIGNACION", "BLOQUEADO_BODEGA", "BLOQUEADO_BODEGA"]
    payload = s.execute(
        text("select payload from app.eventos where id = :i"), {"i": r.eventos[0]}
    ).scalar_one()
    assert payload == {"observacion": "La cuenta autorizó"}
    _coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


def test_desbloquear_envio_no_libera_el_bulto_no_ubicado(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    coordinador: Principal,
) -> None:
    """ME-01: liberar el envío deja retenido el bulto NO_UBICADO (no está en la bodega, D-10) y lo cuenta en
    `omitidos_no_ubicado`; ese bulto se libera solo uno a uno."""
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    conteo = _conteo_cerrado(s, actores, [_no_encontrado(e, 0)])
    no_ubicado = _retencion(bulto_id=e.bultos[0], motivo="NO_UBICADO", conteo_id=conteo)
    retener(s, bodega, datos=no_ubicado, clave=_clave())
    retener(s, bodega, datos=_retencion(envio_id=e.envio_id), clave=_clave())
    assert _estados(s, e.envio_id) == ["BLOQUEADO_BODEGA"] * 3

    r = desbloquear(s, coordinador, datos=_desbloqueo(e.envio_id), clave=_clave())
    assert (r.liberados, r.omitidos_no_ubicado) == (2, 1)
    assert _estados(s, e.envio_id) == ["BLOQUEADO_BODEGA", "DISPONIBLE_ASIGNACION", "DISPONIBLE_ASIGNACION"]
    with pytest.raises(errores.NadaQueRetener) as exc:
        desbloquear(s, coordinador, datos=_desbloqueo(e.envio_id), clave=_clave())
    assert "uno a uno" in exc.value.detalle

    uno = desbloquear(s, coordinador, datos=_desbloqueo(e.envio_id, bulto_id=e.bultos[0]), clave=_clave())
    assert (uno.liberados, uno.omitidos_no_ubicado) == (1, 0)
    assert _estados(s, e.envio_id) == ["DISPONIBLE_ASIGNACION"] * 3
    _coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


def test_desbloquear_sin_retenidos_409(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, coordinador: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    with pytest.raises(errores.NadaQueRetener) as exc:
        desbloquear(s, coordinador, datos=_desbloqueo(e.envio_id), clave=_clave())
    assert exc.value.status == 409


def test_desbloquear_sin_observacion_422() -> None:
    with pytest.raises(ValidationError):
        _desbloqueo(uuid.uuid4(), observacion="   ")


def test_desbloquear_bodega_403(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.BLOQUEADO_BODEGA, actores=actores)
    with pytest.raises(EventoSinPermiso) as exc:
        desbloquear(s, bodega, datos=_desbloqueo(e.envio_id), clave=_clave())
    assert exc.value.status == 403
    assert _estados(s, e.envio_id) == ["BLOQUEADO_BODEGA"] * 3


def test_desbloquear_idempotente(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    coordinador: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.BLOQUEADO_BODEGA, actores=actores)
    clave = _clave()
    datos = _desbloqueo(e.envio_id, zona_id=zona_activa)
    primera = desbloquear(s, coordinador, datos=datos, clave=clave)
    assert desbloquear(s, coordinador, datos=datos, clave=clave) == primera
    with pytest.raises(ErrorDominio) as exc:
        desbloquear(s, coordinador, datos=_desbloqueo(e.envio_id, observacion="Otra"), clave=clave)
    assert exc.value.codigo == "IDEMPOTENCY_KEY_REUTILIZADA"
    n = s.execute(
        text("select count(*) from app.eventos where envio_id = :e and tipo = 'DESBLOQUEADO'"),
        {"e": e.envio_id},
    ).scalar_one()
    assert n == 3 and primera.zona is not None and primera.zona.id == zona_activa
