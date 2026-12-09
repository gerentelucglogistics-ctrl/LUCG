"""Aceptación tácita, objeción y resolución del acta (D-12; T-2.3-51, T-2.3-52).

`ahora` siempre inyectado (nunca el reloj). El acta se emite con `actas.cerrar` en `sesion_lucg` y su plazo se
fija como lo hace la notificación enviada (`vence_en` de null a valor).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.recepcion import actas
from app.modules.recepcion.errores import (
    ActaNoEncontrada,
    ObjecionFutura,
    ObjecionTardia,
    TransicionActaInvalida,
)
from app.modules.recepcion.esquemas import ActaOut
from tests.conftest import StorageFalso
from tests.recepcion.conftest import fila_csv, importar_relacion, principal

CIERRE = datetime(2026, 12, 9, 18, 0, tzinfo=UTC)
#: Vencimiento del plazo: 24 h después de una notificación enviada a las 19:00 del cierre.
VENCE = datetime(2026, 12, 10, 19, 0, tzinfo=UTC)


@pytest.fixture
def acta(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> ActaOut:
    """Acta 1 EMITIDA de una relación de un envío, todavía sin plazo (notificación sin enviar)."""
    relacion = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("P1", 1, "P-1"))
    return actas.cerrar(
        sesion_lucg, principal=principal(usuario_bodega), relacion_id=relacion.id, ahora=CIERRE
    )


def _con_plazo(s: Session, acta_id: uuid.UUID, vence: datetime = VENCE) -> None:
    s.execute(text("update app.actas_recepcion set vence_en = :v where id = :a"), {"v": vence, "a": acta_id})


def _acta(s: Session, acta_id: uuid.UUID) -> dict[str, Any]:
    fila = s.execute(text("select * from app.actas_recepcion where id = :a"), {"a": acta_id}).mappings().one()
    return dict(fila)


def _auditoria(s: Session, acta_id: uuid.UUID, accion: str) -> list[Any]:
    return list(
        s.execute(
            text(
                "select actor_id, motivo, valor_anterior, valor_nuevo from app.auditoria"
                " where objeto_id = :a and accion = :x"
            ),
            {"a": acta_id, "x": accion},
        ).all()
    )


def _objetar(
    s: Session, acta_id: uuid.UUID, actor: uuid.UUID, recibida_en: datetime, ahora: datetime
) -> ActaOut:
    return actas.objetar(
        s, acta_id=acta_id, actor_id=actor, recibida_en=recibida_en, motivo="Faltan dos cajas", ahora=ahora
    )


def _aceptar(s: Session, acta_id: uuid.UUID) -> None:
    _con_plazo(s, acta_id)
    assert actas.aceptar_vencidas(s, ahora=VENCE) == 1


# --- aceptación tácita ---------------------------------------------------------------------------------


def test_no_se_acepta_un_segundo_antes_del_plazo(sesion_lucg: Session, acta: ActaOut) -> None:
    _con_plazo(sesion_lucg, acta.id)

    assert actas.aceptar_vencidas(sesion_lucg, ahora=VENCE - timedelta(seconds=1)) == 0

    fila = _acta(sesion_lucg, acta.id)
    assert (fila["estado"], fila["aceptada_en"]) == ("EMITIDA", None)


def test_se_acepta_al_cumplirse_el_plazo(sesion_lucg: Session, acta: ActaOut) -> None:
    _con_plazo(sesion_lucg, acta.id)

    assert actas.aceptar_vencidas(sesion_lucg, ahora=VENCE) == 1

    fila = _acta(sesion_lucg, acta.id)
    assert (fila["estado"], fila["aceptada_en"]) == ("ACEPTADA_TACITA", VENCE)
    (auditoria,) = _auditoria(sesion_lucg, acta.id, "ACTA_ACEPTADA_TACITA")
    assert auditoria.actor_id is None  # sistema
    assert auditoria.valor_nuevo["estado"] == "ACEPTADA_TACITA"
    assert actas.aceptar_vencidas(sesion_lucg, ahora=VENCE + timedelta(days=1)) == 0  # una sola vez


def test_sin_notificacion_enviada_nunca_se_acepta(sesion_lucg: Session, acta: ActaOut) -> None:
    """Sin vence_en (notificación PENDIENTE o FALLIDA) el plazo no corre."""
    assert actas.aceptar_vencidas(sesion_lucg, ahora=CIERRE + timedelta(days=365)) == 0
    assert _acta(sesion_lucg, acta.id)["estado"] == "EMITIDA"


def test_no_toca_actas_objetadas_ni_resueltas(
    sesion_lucg: Session, acta: ActaOut, usuario_coordinador: uuid.UUID
) -> None:
    s = sesion_lucg
    _con_plazo(s, acta.id)
    _objetar(s, acta.id, usuario_coordinador, VENCE - timedelta(hours=2), VENCE - timedelta(hours=1))

    assert actas.aceptar_vencidas(s, ahora=VENCE + timedelta(days=2)) == 0
    actas.resolver(s, acta_id=acta.id, actor_id=usuario_coordinador, resolucion="Se reconoce", ahora=VENCE)
    assert actas.aceptar_vencidas(s, ahora=VENCE + timedelta(days=3)) == 0
    assert _acta(s, acta.id)["estado"] == "RESUELTA"


# --- objeción ------------------------------------------------------------------------------------------


def test_objetar_acta_emitida(sesion_lucg: Session, acta: ActaOut, usuario_coordinador: uuid.UUID) -> None:
    s = sesion_lucg
    recibida = CIERRE + timedelta(hours=3)

    out = _objetar(s, acta.id, usuario_coordinador, recibida, CIERRE + timedelta(hours=4))

    assert out.estado == "OBJETADA"
    fila = _acta(s, acta.id)
    assert (fila["objecion_recibida_en"], fila["objecion_registrada_por"], fila["objecion_motivo"]) == (
        recibida,
        usuario_coordinador,
        "Faltan dos cajas",
    )
    (auditoria,) = _auditoria(s, acta.id, "ACTA_OBJETADA")
    assert auditoria.actor_id == usuario_coordinador
    assert auditoria.motivo == "Faltan dos cajas"
    assert auditoria.valor_anterior == {"estado": "EMITIDA"}
    assert auditoria.valor_nuevo["estado"] == "OBJETADA"


def test_objecion_recibida_en_el_futuro(
    sesion_lucg: Session, acta: ActaOut, usuario_coordinador: uuid.UUID
) -> None:
    with pytest.raises(ObjecionFutura) as e:
        _objetar(
            sesion_lucg,
            acta.id,
            usuario_coordinador,
            CIERRE + timedelta(hours=2),
            CIERRE + timedelta(hours=1),
        )
    assert (e.value.codigo, e.value.status) == ("OBJECION_FUTURA", 422)
    assert _acta(sesion_lucg, acta.id)["estado"] == "EMITIDA"


def test_objetar_aceptada_tacita_dentro_del_plazo(
    sesion_lucg: Session, acta: ActaOut, usuario_coordinador: uuid.UUID
) -> None:
    """Pitfall 8: la cuenta respondió a tiempo y el coordinador lo registra después del periódico."""
    s = sesion_lucg
    _aceptar(s, acta.id)

    out = _objetar(s, acta.id, usuario_coordinador, VENCE - timedelta(hours=1), VENCE + timedelta(hours=6))

    assert out.estado == "OBJETADA"


def test_objetar_aceptada_tacita_fuera_del_plazo(
    sesion_lucg: Session, acta: ActaOut, usuario_coordinador: uuid.UUID
) -> None:
    s = sesion_lucg
    _aceptar(s, acta.id)

    with pytest.raises(ObjecionTardia):
        _objetar(s, acta.id, usuario_coordinador, VENCE + timedelta(minutes=1), VENCE + timedelta(hours=6))
    assert _acta(s, acta.id)["estado"] == "ACEPTADA_TACITA"


def test_objecion_tardia_aunque_el_periodico_no_haya_corrido(
    sesion_lucg: Session, acta: ActaOut, usuario_coordinador: uuid.UUID
) -> None:
    s = sesion_lucg
    _con_plazo(s, acta.id)
    with pytest.raises(ObjecionTardia):
        _objetar(s, acta.id, usuario_coordinador, VENCE + timedelta(minutes=1), VENCE + timedelta(hours=1))
    assert _acta(s, acta.id)["estado"] == "EMITIDA"


def test_objetar_dos_veces_es_transicion_invalida(
    sesion_lucg: Session, acta: ActaOut, usuario_coordinador: uuid.UUID
) -> None:
    s = sesion_lucg
    _objetar(s, acta.id, usuario_coordinador, CIERRE, CIERRE)
    with pytest.raises(TransicionActaInvalida):
        _objetar(s, acta.id, usuario_coordinador, CIERRE, CIERRE)


# --- resolución ----------------------------------------------------------------------------------------


def test_resolver_acta_objetada(sesion_lucg: Session, acta: ActaOut, usuario_coordinador: uuid.UUID) -> None:
    s = sesion_lucg
    _objetar(s, acta.id, usuario_coordinador, CIERRE, CIERRE)
    resuelta_en = CIERRE + timedelta(days=1)

    out = actas.resolver(
        s,
        acta_id=acta.id,
        actor_id=usuario_coordinador,
        resolucion="Llegaron en la complementaria",
        ahora=resuelta_en,
    )

    assert out.estado == "RESUELTA"
    fila = _acta(s, acta.id)
    assert (fila["resuelta_en"], fila["resuelta_por"], fila["resolucion"]) == (
        resuelta_en,
        usuario_coordinador,
        "Llegaron en la complementaria",
    )
    (auditoria,) = _auditoria(s, acta.id, "ACTA_RESUELTA")
    assert (auditoria.actor_id, auditoria.motivo) == (usuario_coordinador, "Llegaron en la complementaria")
    assert auditoria.valor_anterior == {"estado": "OBJETADA"}
    # Sin estados operativos nuevos: la resolución no registra eventos.
    eventos = s.execute(
        text("select count(*) from app.eventos where payload ->> 'acta_id' = :a"), {"a": str(acta.id)}
    ).scalar_one()
    assert eventos == 0


def test_resolver_acta_emitida_es_transicion_invalida(
    sesion_lucg: Session, acta: ActaOut, usuario_coordinador: uuid.UUID
) -> None:
    with pytest.raises(TransicionActaInvalida) as e:
        actas.resolver(
            sesion_lucg, acta_id=acta.id, actor_id=usuario_coordinador, resolucion="x", ahora=CIERRE
        )
    assert (e.value.codigo, e.value.status) == ("TRANSICION_ACTA_INVALIDA", 409)


def test_acta_inexistente(sesion_lucg: Session, usuario_coordinador: uuid.UUID) -> None:
    with pytest.raises(ActaNoEncontrada):
        _objetar(sesion_lucg, uuid.uuid4(), usuario_coordinador, CIERRE, CIERRE)
    with pytest.raises(ActaNoEncontrada):
        actas.resolver(
            sesion_lucg, acta_id=uuid.uuid4(), actor_id=usuario_coordinador, resolucion="x", ahora=CIERRE
        )


def test_rechazo_del_trigger_se_traduce_sin_500(sesion_lucg: Session, acta: ActaOut) -> None:
    """Si la validación previa dejara pasar una transición, el error de la base sale como 409, no como 500."""
    with pytest.raises(TransicionActaInvalida):
        actas._cambiar(
            sesion_lucg,
            text("update app.actas_recepcion set estado = 'RESUELTA' where id = :a"),
            {"a": acta.id},
        )
    assert _acta(sesion_lucg, acta.id)["estado"] == "EMITIDA"  # la sesión sigue usable
