"""Corrección de zona por CORRECCION (fase 2.5, D-06; ADR-028 §2 y P4).

Solo el coordinador o el superadministrador (`envios.corregir`); solo en envíos no terminales con algún bulto
DISPONIBLE_ASIGNACION, BLOQUEADO_BODEGA o ASIGNADO. La CORRECCION no lleva `estado_destino`: cambia la zona
y nada más.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.bodega import errores
from app.modules.bodega.bloqueos import corregir_zona
from app.modules.bodega.comun import NAMESPACE_BODEGA
from app.modules.bodega.esquemas import CorreccionZonaIn
from app.modules.envios.errores import CorreccionSinPermiso, ZonaInvalida
from app.modules.envios.estados import EstadoOperativo
from tests.envios.conftest import Actores, bultos_detalle, comparar_con_derivacion
from tests.fabricas import CONTEXTO_COORDINADOR
from tests.fabricas_bodega import crear_envio_bultos, crear_zona

E = EstadoOperativo
HORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)


@pytest.fixture
def bodega(actores: Actores) -> Principal:
    return Principal(user_id=str(actores["bodega"]), org_tipo="lucg", org_id=None, roles=["bodega"])


@pytest.fixture
def coordinador(actores: Actores) -> Principal:
    return Principal(user_id=str(actores["coordinador"]), org_tipo="lucg", org_id=None, roles=["coordinador"])


def _datos(
    envio_id: uuid.UUID,
    zona_id: uuid.UUID,
    motivo: str = "Dirección en otro barrio",
    hora: datetime = HORA,
) -> CorreccionZonaIn:
    return CorreccionZonaIn(envio_id=envio_id, zona_id=zona_id, motivo=motivo, hora_dispositivo=hora)


def _foto(s: Session, envio_id: uuid.UUID) -> tuple[object, list[tuple[str, str, object]]]:
    fila = s.execute(
        text("select estado_operativo::text, custodia_tipo::text, custodia_id from app.envios where id = :e"),
        {"e": envio_id},
    ).one()
    bultos = [(b["estado"], b["custodia_tipo"], b["custodia_id"]) for b in bultos_detalle(s, envio_id)]
    return tuple(fila), bultos


def _zona(s: Session, envio_id: uuid.UUID) -> uuid.UUID | None:
    zona: uuid.UUID | None = s.execute(
        text("select zona_id from app.envios where id = :e"), {"e": envio_id}
    ).scalar_one()
    return zona


@pytest.mark.parametrize("estado", [E.DISPONIBLE_ASIGNACION, E.BLOQUEADO_BODEGA, E.ASIGNADO])
def test_corregir_zona_cambia_solo_la_zona(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    coordinador: Principal,
    estado: EstadoOperativo,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=estado, actores=actores)
    # El BLOQUEADO de la fábrica sale de RECIBIDO_BODEGA: ese envío aún no tiene zona y la corrección la fija.
    assert _zona(s, e.envio_id) == (None if estado is E.BLOQUEADO_BODEGA else zona_activa)
    otra = crear_zona(s)
    antes = _foto(s, e.envio_id)
    clave = str(uuid.uuid4())
    r = corregir_zona(s, coordinador, datos=_datos(e.envio_id, otra), clave=clave)
    assert r.evento_id == uuid.uuid5(NAMESPACE_BODEGA, f"correcciones_zona:{clave}:{e.envio_id}")
    assert r.zona.id == otra and _zona(s, e.envio_id) == otra
    assert _foto(s, e.envio_id) == antes
    ev = s.execute(
        text("select tipo::text, bulto_id, payload, hora_dispositivo from app.eventos where id = :i"),
        {"i": r.evento_id},
    ).one()
    assert ev.tipo == "CORRECCION" and ev.bulto_id is None
    assert ev.hora_dispositivo == HORA  # regla 7 (LO-05)
    assert ev.payload == {"motivo": "Dirección en otro barrio", "zona_id": str(otra)}
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    comparar_con_derivacion(s, e.envio_id)


def test_corregir_zona_idempotente(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, coordinador: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    otra = crear_zona(s)
    clave = str(uuid.uuid4())
    primera = corregir_zona(s, coordinador, datos=_datos(e.envio_id, otra), clave=clave)
    assert corregir_zona(s, coordinador, datos=_datos(e.envio_id, otra), clave=clave) == primera
    with pytest.raises(ErrorDominio) as exc:
        corregir_zona(s, coordinador, datos=_datos(e.envio_id, otra, "Otro motivo"), clave=clave)
    assert exc.value.codigo == "IDEMPOTENCY_KEY_REUTILIZADA"


@pytest.mark.parametrize("estado", [E.GUIA_CREADA, E.RECIBIDO_BODEGA, E.ENTREGADO])
def test_zona_no_corregible_409(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    estado: EstadoOperativo,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=estado, actores=actores)
    with pytest.raises(errores.ZonaNoCorregible) as exc:
        corregir_zona(s, coordinador, datos=_datos(e.envio_id, crear_zona(s)), clave=str(uuid.uuid4()))
    assert exc.value.status == 409


def test_misma_zona_no_corregible_409(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    coordinador: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    with pytest.raises(errores.ZonaNoCorregible):
        corregir_zona(s, coordinador, datos=_datos(e.envio_id, zona_activa), clave=str(uuid.uuid4()))


def test_corregir_zona_inexistente_422(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, coordinador: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    with pytest.raises(ZonaInvalida) as exc:
        corregir_zona(s, coordinador, datos=_datos(e.envio_id, uuid.uuid4()), clave=str(uuid.uuid4()))
    assert exc.value.status == 422


def test_corregir_zona_envio_inexistente_404(sesion_lucg: Session, coordinador: Principal) -> None:
    with pytest.raises(ErrorDominio) as exc:
        corregir_zona(
            sesion_lucg, coordinador, datos=_datos(uuid.uuid4(), uuid.uuid4()), clave=str(uuid.uuid4())
        )
    assert exc.value.status == 404


def test_corregir_zona_bodega_403(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    with pytest.raises(CorreccionSinPermiso) as exc:
        corregir_zona(s, bodega, datos=_datos(e.envio_id, crear_zona(s)), clave=str(uuid.uuid4()))
    assert exc.value.status == 403


@pytest.mark.parametrize("motivo", ["", "   "])
def test_corregir_zona_motivo_vacio_422(motivo: str) -> None:
    with pytest.raises(ValidationError):
        _datos(uuid.uuid4(), uuid.uuid4(), motivo)


def test_corregir_zona_hora_del_dispositivo_no_entra_en_la_idempotencia(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
) -> None:
    """LO-05: reenviar con la misma clave y otra hora del dispositivo da lo mismo; vale la primera hora."""
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    otra = crear_zona(s)
    clave = str(uuid.uuid4())
    primera = corregir_zona(s, coordinador, datos=_datos(e.envio_id, otra), clave=clave)
    tarde = _datos(e.envio_id, otra, hora=HORA + timedelta(minutes=3))
    assert corregir_zona(s, coordinador, datos=tarde, clave=clave) == primera
    hora = s.execute(
        text("select hora_dispositivo from app.eventos where id = :i"), {"i": primera.evento_id}
    ).scalar_one()
    assert hora == HORA


def test_corregir_zona_exige_hora_del_dispositivo() -> None:
    with pytest.raises(ValidationError):
        CorreccionZonaIn.model_validate(
            {"envio_id": str(uuid.uuid4()), "zona_id": str(uuid.uuid4()), "motivo": "Barrio"}
        )
