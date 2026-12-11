"""Job del acta: RECEPCION_CERRADA por envío y PDF, reanudable e idempotente (D-11; T-2.3-55).

Corre en `sesion_lucg` (cada commit del job libera un savepoint; nada queda en la base) con `storage_falso`.
"""

import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.db import fijar_contexto
from app.modules.envios.errores import EventoSinPermiso, TransicionInvalida
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.recepcion import actas, captura, lecturas
from app.modules.recepcion.errores import IntegridadActa
from app.modules.recepcion.esquemas import ActaOut, EnvioDeSobranteIn
from tests.conftest import StorageFalso
from tests.fabricas import BODEGA_PRINCIPAL
from tests.recepcion.conftest import fila_csv, importar_relacion, principal

HORA = datetime(2026, 12, 9, 14, 30, tzinfo=UTC)
CIERRE = datetime(2026, 12, 9, 18, 0, tzinfo=UTC)


@pytest.fixture
def acta(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> ActaOut:
    """Acta 1 de A (A-1 recibido), B (B#1 recibido, B#2 y B#3 faltantes) y D (D-1, totalmente faltante)."""
    s = sesion_lucg
    s.execute(
        text("update app.cuentas set correos_notificacion = :c where id = :i"),
        {"c": ["acta@cuenta.example.test"], "i": cuenta_directo},
    )
    relacion = importar_relacion(
        s,
        usuario_coordinador,
        cuenta_directo,
        fila_csv("A", 1, "A-1"),
        fila_csv("B", 3),
        fila_csv("D", 1, "D-1"),
    )
    for codigo in ("A-1", "B#1"):
        lecturas.recibir(
            s,
            principal=principal(usuario_bodega),
            relacion_id=relacion.id,
            codigo=codigo,
            danado=None,
            hora_dispositivo=HORA,
        )
    return actas.cerrar(s, principal=principal(usuario_bodega), relacion_id=relacion.id, ahora=CIERRE)


def _cierres(s: Session, acta_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select e.id, e.envio_id, e.bulto_id, e.actor_tipo::text as actor_tipo, e.actor_id, e.payload,"
            " x.valor as referencia from app.eventos e"
            " join app.referencias_externas x on x.envio_id = e.envio_id"
            " where e.tipo = 'RECEPCION_CERRADA' and e.payload ->> 'acta_id' = :a order by x.valor"
        ),
        {"a": str(acta_id)},
    ).mappings()
    return [dict(f) for f in filas]


def _fila(s: Session, acta_id: uuid.UUID) -> dict[str, Any]:
    fila = s.execute(
        text("select pdf_ruta, pdf_sha256, cierre_eventos_en from app.actas_recepcion where id = :a"),
        {"a": acta_id},
    ).mappings()
    return dict(fila.one())


def _estado_envio(s: Session, envio_id: uuid.UUID) -> str:
    return str(
        s.execute(
            text("select estado_operativo::text from app.envios where id = :e"), {"e": envio_id}
        ).scalar_one()
    )


def test_procesar_registra_un_cierre_por_envio_y_sube_el_pdf(
    sesion_lucg: Session, storage_falso: StorageFalso, acta: ActaOut, usuario_bodega: uuid.UUID
) -> None:
    s = sesion_lucg
    estados_antes = {
        e: _estado_envio(s, e)
        for e in s.execute(
            text("select distinct envio_id from app.acta_renglones where acta_id = :a"), {"a": acta.id}
        ).scalars()
    }

    pendientes = actas.procesar_acta(s, acta.id)

    cierres = _cierres(s, acta.id)
    assert [c["referencia"] for c in cierres] == ["A", "B", "D"]  # D: totalmente faltante, en GUIA_CREADA
    for c in cierres:
        assert c["id"] == uuid.uuid5(actas.NAMESPACE_ACTAS, f"{acta.id}|{c['envio_id']}")
        assert (c["actor_tipo"], c["actor_id"], c["bulto_id"]) == ("USUARIO", usuario_bodega, None)
        assert c["payload"] == {"relacion_id": str(acta.relacion_id), "acta_id": str(acta.id), "numero": 1}
        assert _estado_envio(s, c["envio_id"]) == estados_antes[c["envio_id"]]  # sin cambio de estado

    fila = _fila(s, acta.id)
    assert fila["pdf_ruta"] == f"{acta.cuenta_id}/{acta.id}.pdf"
    pdf = storage_falso["actas", fila["pdf_ruta"]]
    assert pdf.startswith(b"%PDF")
    assert fila["pdf_sha256"] == hashlib.sha256(pdf).hexdigest()
    assert fila["cierre_eventos_en"] is not None
    notificacion = s.execute(
        text("select id from app.notificaciones where acta_id = :a and estado = 'PENDIENTE'"), {"a": acta.id}
    ).scalar_one()
    assert pendientes == [notificacion]
    assert actas.leer_acta(s, acta.id).pdf_listo is True


def test_reprocesar_no_crea_eventos_ni_cambia_el_pdf(
    sesion_lucg: Session, storage_falso: StorageFalso, acta: ActaOut
) -> None:
    s = sesion_lucg
    actas.procesar_acta(s, acta.id)
    antes = (_cierres(s, acta.id), _fila(s, acta.id))

    actas.procesar_acta(s, acta.id)

    assert (_cierres(s, acta.id), _fila(s, acta.id)) == antes


def test_envio_que_ya_no_admite_el_cierre_se_salta(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    acta: ActaOut,
    usuario_coordinador: uuid.UUID,
) -> None:
    s = sesion_lucg
    envio_a = s.execute(
        text(
            "select e.id from app.envios e join app.referencias_externas x on x.envio_id = e.id"
            " where x.cuenta_id = :c and x.valor = 'A'"
        ),
        {"c": acta.cuenta_id},
    ).scalar_one()
    fijar_contexto(s, principal(usuario_coordinador, "coordinador"))
    registrar_evento(
        s,
        EventoNuevo(
            id=uuid.uuid4(),
            envio_id=envio_a,
            tipo=TipoEvento.CORRECCION,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=usuario_coordinador,
            payload={
                "motivo": "Prueba: el envío ya avanzó",
                "estado_destino": "DISPONIBLE_ASIGNACION",
                "custodia": {"tipo": "BODEGA", "id": str(BODEGA_PRINCIPAL)},
            },
        ),
    )

    actas.procesar_acta(s, acta.id)

    assert [c["referencia"] for c in _cierres(s, acta.id)] == ["B", "D"]
    assert _fila(s, acta.id)["pdf_sha256"] is not None


def test_falla_de_storage_conserva_los_eventos_y_el_reintento_completa(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    acta: ActaOut,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg

    def caido(*_: Any, **__: Any) -> None:
        raise storage.StorageNoDisponible()

    with monkeypatch.context() as m:
        m.setattr(storage, "subir", caido)
        with pytest.raises(storage.StorageNoDisponible):
            actas.procesar_acta(s, acta.id)

    assert len(_cierres(s, acta.id)) == 3  # cada cierre se confirmó en su propia transacción
    assert _fila(s, acta.id) == {"pdf_ruta": None, "pdf_sha256": None, "cierre_eventos_en": None}

    actas.procesar_acta(s, acta.id)

    assert len(_cierres(s, acta.id)) == 3
    fila = _fila(s, acta.id)
    assert fila["pdf_sha256"] == hashlib.sha256(storage_falso["actas", fila["pdf_ruta"]]).hexdigest()
    assert fila["cierre_eventos_en"] is not None


def test_acta_inexistente_es_no_op(sesion_lucg: Session, storage_falso: StorageFalso) -> None:
    assert actas.procesar_acta(sesion_lucg, uuid.uuid4()) == []
    assert ("actas", "x") not in storage_falso


def test_acta_alterada_no_se_procesa(
    sesion_lucg: Session, storage_falso: StorageFalso, acta: ActaOut, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si la huella no cuadra (contenido cambiado fuera de la API) el job no registra nada ni sube el PDF."""
    monkeypatch.setattr(actas.sentry_sdk, "capture_message", lambda *a, **kw: None)
    monkeypatch.setattr(actas, "huella", lambda _c: "0" * 64)
    with pytest.raises(IntegridadActa):
        actas.procesar_acta(sesion_lucg, acta.id)
    assert _cierres(sesion_lucg, acta.id) == []
    assert not any(b == "actas" for b, _ in storage_falso)


def test_relacion_del_acta_no_cambia(
    sesion_lucg: Session, storage_falso: StorageFalso, acta: ActaOut
) -> None:
    actas.procesar_acta(sesion_lucg, acta.id)
    estado = sesion_lucg.execute(
        text("select estado from app.relaciones where id = :r"), {"r": acta.relacion_id}
    ).scalar_one()
    assert estado == "EN_RECEPCION"


@pytest.mark.parametrize("error", ["permiso", "transicion"])
def test_cierre_rechazado_no_detiene_el_job(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    acta: ActaOut,
    monkeypatch: pytest.MonkeyPatch,
    error: str,
) -> None:
    """Quien cerró ya no puede registrar (o hubo una carrera): el envío se salta y el PDF sale igual; solo el
    caso sin permiso avisa a Sentry, con el id del acta."""
    avisos: list[dict[str, Any]] = []
    monkeypatch.setattr(actas.sentry_sdk, "capture_message", lambda m, **kw: avisos.append(kw))

    def rechazar(*_: Any, **__: Any) -> None:
        if error == "permiso":
            raise EventoSinPermiso(TipoEvento.RECEPCION_CERRADA)
        raise TransicionInvalida(None, TipoEvento.RECEPCION_CERRADA, ActorTipo.USUARIO)

    monkeypatch.setattr(actas, "registrar_evento", rechazar)

    actas.procesar_acta(sesion_lucg, acta.id)

    assert _cierres(sesion_lucg, acta.id) == []
    assert _fila(sesion_lucg, acta.id)["pdf_sha256"] is not None
    esperados = [{"level": "warning", "tags": {"acta_id": str(acta.id)}}] * 3 if error == "permiso" else []
    assert avisos == esperados


def test_cierre_sin_permiso_queda_pendiente_y_reprocesar_lo_completa(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    acta: ActaOut,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ME-07: sin permiso del actor no se marca `cierre_eventos_en`; el acta sigue en la lista de
    reconciliación y, cuando el actor vuelve a poder registrar, el reproceso registra los cierres."""
    monkeypatch.setattr(actas.sentry_sdk, "capture_message", lambda *a, **kw: None)
    real = actas.registrar_evento

    def sin_permiso(*_: Any, **__: Any) -> None:
        raise EventoSinPermiso(TipoEvento.RECEPCION_CERRADA)

    with monkeypatch.context() as m:
        m.setattr(actas, "registrar_evento", sin_permiso)
        actas.procesar_acta(sesion_lucg, acta.id)

    fila = _fila(sesion_lucg, acta.id)
    assert fila["pdf_sha256"] is not None and fila["cierre_eventos_en"] is None
    tarde = CIERRE + actas.ESPERA_REPROCESO
    assert acta.id in actas.actas_sin_procesar(sesion_lucg, ahora=tarde)

    assert actas.registrar_evento is real
    actas.procesar_acta(sesion_lucg, acta.id)

    assert [c["referencia"] for c in _cierres(sesion_lucg, acta.id)] == ["A", "B", "D"]
    assert _fila(sesion_lucg, acta.id)["cierre_eventos_en"] is not None
    assert acta.id not in actas.actas_sin_procesar(sesion_lucg, ahora=tarde)


def test_procesar_cierra_tambien_el_envio_del_sobrante_capturado(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """D-02 de 2.4: el renglón SOBRANTE lleva el envío creado; el job le registra RECEPCION_CERRADA."""
    s = sesion_lucg
    relacion = importar_relacion(s, usuario_coordinador, cuenta_directo, fila_csv("A", 1, "A-1"))
    novedad = lecturas.registrar_sobrante(
        s,
        principal=principal(usuario_bodega),
        relacion_id=relacion.id,
        codigo="AJENO-1",
        observacion=None,
        foto_id=None,
        ahora=HORA,
    )
    capturado = captura.capturar_sobrante(
        s,
        principal=principal(usuario_bodega),
        relacion_id=relacion.id,
        novedad_id=novedad.id,
        datos=EnvioDeSobranteIn(
            bultos=2,
            destinatario="Destinatario Prueba",
            telefono="3000000000",
            direccion="Calle 1",
            municipio="Apartadó",
        ),
        ahora=CIERRE,
        clave=None,
    )
    acta = actas.cerrar(s, principal=principal(usuario_bodega), relacion_id=relacion.id, ahora=CIERRE)

    actas.procesar_acta(s, acta.id)

    cierres = s.execute(
        text(
            "select envio_id, id from app.eventos where tipo = 'RECEPCION_CERRADA'"
            " and payload ->> 'acta_id' = :a and envio_id = :e"
        ),
        {"a": str(acta.id), "e": capturado.id},
    ).all()
    assert [(c.envio_id, c.id) for c in cierres] == [(capturado.id, actas.id_cierre(acta.id, capturado.id))]
    assert _estado_envio(s, capturado.id) == "RECIBIDO_BODEGA"
