"""Notificación del acta por correo (plan 02.3-10, D-12 y D-13).

El acta y la relación se siembran con INSERT directo (este plan no depende de actas.py); el PDF va en
`storage_falso` y el correo en `TransporteMemoria`. Las pruebas de administradores siembran como `postgres`
con la fixture `conexion` (auth.users) y llaman al servicio como `lucg_api`.
"""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.core import storage
from app.core.correo import (
    CorreoNoConfigurado,
    CorreoRechazado,
    CorreoSinConfirmar,
    Mensaje,
    ProveedorCorreoNoDisponible,
    TransporteMemoria,
)
from app.core.storage import StorageNoDisponible
from app.modules.recepcion import notificaciones
from app.modules.recepcion.contenido import ContenidoActa, huella
from app.modules.recepcion.errores import ActaNoEncontrada, NotificacionYaEnviada, SinDestinatarios
from tests.conftest import StorageFalso
from tests.fabricas import CONTEXTO_COORDINADOR, crear_cuenta, fijar_contexto

AHORA = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
#: Texto de un renglón que no debe salir en el correo (datos de quien recibe un envío).
DATO_PERSONAL = "Marta Destinataria 3001234567"
PDF = b"%PDF-1.7 acta de prueba"


def _cuenta(s: Session | Connection, nombre: str | None = None, correos: tuple[str, ...] = ()) -> uuid.UUID:
    cuenta = crear_cuenta(s, nombre, tipo="DIRECTO")  # type: ignore[arg-type]
    if correos:
        s.execute(
            text("update app.cuentas set correos_notificacion = :c where id = :i"),
            {"c": list(correos), "i": cuenta},
        )
    return cuenta


def _contenido(cuenta: uuid.UUID, relacion: uuid.UUID, nombre: str, numero: int) -> dict[str, Any]:
    return ContenidoActa.model_validate(
        {
            "cuenta": {"id": cuenta, "nombre": nombre},
            "relacion": {
                "id": relacion,
                "fecha_anunciada": date(2026, 12, 9),
                "nombre_archivo": "llegada<b>.xlsx",
            },
            "acta": {"numero": numero, "tipo": "PRINCIPAL", "cerrada_en": AHORA},
            "totales": {"esperados": 3, "recibidos": 2, "faltantes": 1, "sobrantes": 0, "danados": 1},
            "renglones": [
                {"tipo": "RECIBIDO", "referencia": "REF-1", "codigo_bulto": "REF-1#1"},
                {
                    "tipo": "DANADO",
                    "referencia": "REF-2",
                    "codigo_bulto": "REF-2#1",
                    "observacion": DATO_PERSONAL,
                },
                {"tipo": "FALTANTE", "referencia": "REF-3"},
            ],
        }
    ).model_dump(mode="json")


def _acta(
    s: Session | Connection,
    cuenta: uuid.UUID,
    *,
    nombre: str = "Cuenta de prueba",
    numero: int = 1,
    pdf: bool = True,
) -> uuid.UUID:
    relacion = s.execute(
        text(
            "insert into app.relaciones (cuenta_id, nombre_archivo, sha256, formato, ruta_original,"
            " fecha_anunciada, estado, creado_por) values (:c, 'llegada.xlsx', :h, 'XLSX',"
            " 'relaciones/x.xlsx', current_date, 'EN_RECEPCION', gen_random_uuid()) returning id"
        ),
        {"c": cuenta, "h": "a" * 64},
    ).scalar_one()
    contenido = _contenido(cuenta, relacion, nombre, numero)
    acta = s.execute(
        text(
            "insert into app.actas_recepcion (cuenta_id, relacion_id, numero, tipo, contenido, huella,"
            " cerrada_por, cerrada_en, pdf_ruta) values (:c, :r, :n, 'PRINCIPAL', cast(:j as jsonb), :h,"
            " gen_random_uuid(), :t, :p) returning id"
        ),
        {
            "c": cuenta,
            "r": relacion,
            "n": numero,
            "j": json.dumps(contenido),
            "h": huella(contenido),
            "t": AHORA,
            "p": f"{cuenta}/{relacion}/acta-{numero}.pdf" if pdf else None,
        },
    ).scalar_one()
    return uuid.UUID(str(acta))


def _notificacion(s: Session, nid: uuid.UUID) -> Any:
    return s.execute(text("select * from app.notificaciones where id = :i"), {"i": nid}).mappings().one()


def _vence_en(s: Session, acta: uuid.UUID) -> Any:
    return s.execute(text("select vence_en from app.actas_recepcion where id = :i"), {"i": acta}).scalar_one()


# --- destinatarios y creación (task 1) ---------------------------------------------------------------


def _usuario_auth(con: Connection, cuenta: uuid.UUID, estado: str) -> str:
    uid = uuid.uuid4()
    correo = f"admin.{uid.hex[:8]}@example.test"
    con.execute(
        text(
            "insert into auth.users (id, instance_id, aud, role, email, raw_app_meta_data,"
            " raw_user_meta_data, created_at, updated_at) values (:id,"
            " '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', :e,"
            " cast('{}' as jsonb), cast('{}' as jsonb), now(), now())"
        ),
        {"id": uid, "e": correo},
    )
    con.execute(
        text(
            "insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)"
            " values (:id, 'cuenta', :c, 'Prueba', array['administrador'], :e)"
            " on conflict (id) do update set org_tipo = 'cuenta', cuenta_id = excluded.cuenta_id,"
            " roles = excluded.roles, estado = excluded.estado"
        ),
        {"id": uid, "c": cuenta, "e": estado},
    )
    return correo


@contextmanager
def _como_api(con: Connection) -> Iterator[Session]:
    """Sesión `lucg_api` (contexto de coordinador) sobre la transacción de `conexion`, ya sembrada."""
    con.execute(text("set local role lucg_api"))
    con.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    with Session(bind=con, join_transaction_mode="create_savepoint") as s:
        yield s


def test_destinatarios_usa_los_correos_de_la_cuenta(conexion: Connection) -> None:
    cuenta = _cuenta(conexion, correos=("a@x.test",))
    _usuario_auth(conexion, cuenta, "ACTIVO")
    with _como_api(conexion) as s:
        assert notificaciones.destinatarios(s, cuenta) == ("a@x.test",)


def test_destinatarios_respaldo_en_administradores_activos(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    activo = _usuario_auth(conexion, cuenta, "ACTIVO")
    _usuario_auth(conexion, cuenta, "INACTIVO")
    with _como_api(conexion) as s:
        assert notificaciones.destinatarios(s, cuenta) == (activo,)
        acta = _acta(s, cuenta)
        nid = notificaciones.crear_notificacion(s, acta_id=acta, cuenta_id=cuenta)
        n = _notificacion(s, nid)
        assert (n["estado"], n["destinatarios"], n["intentos"]) == ("PENDIENTE", [activo], 0)


def test_crear_notificacion_pendiente_sin_commit(sesion_lucg: Session) -> None:
    cuenta = _cuenta(sesion_lucg, correos=("a@x.test", "b@x.test"))
    acta = _acta(sesion_lucg, cuenta)
    nid = notificaciones.crear_notificacion(sesion_lucg, acta_id=acta, cuenta_id=cuenta)
    n = _notificacion(sesion_lucg, nid)
    assert n["estado"] == "PENDIENTE"
    assert n["destinatarios"] == ["a@x.test", "b@x.test"]
    assert n["acta_id"] == acta and n["cuenta_id"] == cuenta
    assert n["codigo_error"] is None and n["siguiente_intento_en"] is None
    # Sin commit: al revertir la transacción del cierre la notificación desaparece con el acta.
    sesion_lucg.rollback()
    assert (
        sesion_lucg.execute(
            text("select count(*) from app.notificaciones where id = :i"), {"i": nid}
        ).scalar_one()
        == 0
    )


def test_crear_notificacion_sin_destinatarios_queda_fallida(sesion_lucg: Session) -> None:
    cuenta = _cuenta(sesion_lucg)
    acta = _acta(sesion_lucg, cuenta)
    nid = notificaciones.crear_notificacion(sesion_lucg, acta_id=acta, cuenta_id=cuenta)
    n = _notificacion(sesion_lucg, nid)
    assert (n["estado"], n["codigo_error"], n["destinatarios"]) == ("FALLIDA", "SIN_DESTINATARIOS", [])
    assert _vence_en(sesion_lucg, acta) is None


# --- envío, reintentos, plazo y reenvío (task 2) -------------------------------------------------------


class TransporteQueFalla:
    """Transporte que siempre lanza el error dado; cuenta las llamadas."""

    def __init__(self, error: type[Exception]) -> None:
        self.error = error
        self.llamadas = 0

    def enviar(self, m: Mensaje, *, clave: str) -> str:
        self.llamadas += 1
        raise self.error()


def _con_pdf(s: Session, storage: StorageFalso, acta: uuid.UUID) -> None:
    ruta = s.execute(text("select pdf_ruta from app.actas_recepcion where id = :i"), {"i": acta}).scalar_one()
    storage["actas", ruta] = PDF


def _lista(
    s: Session, storage: StorageFalso, *, nombre: str = "Cuenta de prueba"
) -> tuple[uuid.UUID, uuid.UUID]:
    """(acta con PDF en storage, notificación PENDIENTE) de una cuenta con correo propio."""
    cuenta = _cuenta(s, nombre, correos=("a@x.test",))
    acta = _acta(s, cuenta, nombre=nombre)
    _con_pdf(s, storage, acta)
    return acta, notificaciones.crear_notificacion(s, acta_id=acta, cuenta_id=cuenta)


def test_enviar_queda_enviada_y_arranca_el_plazo(
    sesion_lucg: Session, storage_falso: StorageFalso, correo_memoria: TransporteMemoria
) -> None:
    acta, nid = _lista(sesion_lucg, storage_falso)
    assert _vence_en(sesion_lucg, acta) is None
    estado = notificaciones.enviar(sesion_lucg, nid, transporte=correo_memoria, ahora=AHORA)
    assert estado == "ENVIADA"
    n = _notificacion(sesion_lucg, nid)
    assert (n["estado"], n["enviada_en"], n["proveedor_id"]) == ("ENVIADA", AHORA, f"memoria-{nid}")
    assert n["intentos"] == 1 and n["codigo_error"] is None
    assert _vence_en(sesion_lucg, acta) == AHORA + notificaciones.PLAZO_ACEPTACION
    assert notificaciones.PLAZO_ACEPTACION == timedelta(hours=24)
    ((clave, m),) = correo_memoria.enviados
    assert clave == str(nid)
    assert m.para == ("a@x.test",)
    assert m.asunto == "LUCG · Acta de recepción n.º 1 (principal) · Cuenta de prueba"
    (adjunto,) = m.adjuntos
    assert (adjunto.nombre, adjunto.mime, adjunto.datos) == ("acta-1.pdf", "application/pdf", PDF)
    for cuerpo in (m.texto, m.html):
        assert "24 horas" in cuerpo and "respond" in cuerpo
        assert "Esperados: 3" in cuerpo and "Faltantes: 1" in cuerpo and "Dañados: 1" in cuerpo
        # Vence el 11/12/2026 a las 10:00 de Bogotá (15:00 UTC + 24 h).
        assert "11/12/2026 10:00" in cuerpo


class TransporteQueFallaPrimero:
    """Falla el primer intento con el error dado y acepta los siguientes; guarda cada mensaje intentado."""

    def __init__(self, error: type[Exception]) -> None:
        self.error = error
        self.intentados: list[tuple[str, Mensaje]] = []

    def enviar(self, m: Mensaje, *, clave: str) -> str:
        self.intentados.append((clave, m))
        if len(self.intentados) == 1:
            raise self.error()
        return f"prov-{clave}"


def test_el_reintento_lleva_el_mismo_correo_con_el_plazo_del_primer_intento(
    sesion_lucg: Session, storage_falso: StorageFalso
) -> None:
    """HI-02: misma Idempotency-Key, mismo cuerpo; el plazo aplicado nunca es anterior al anunciado."""
    acta, nid = _lista(sesion_lucg, storage_falso)
    transporte = TransporteQueFallaPrimero(ProveedorCorreoNoDisponible)
    assert notificaciones.enviar(sesion_lucg, nid, transporte=transporte, ahora=AHORA) == "PENDIENTE"
    assert _notificacion(sesion_lucg, nid)["primer_intento_en"] == AHORA
    despues = AHORA + timedelta(minutes=1)
    assert notificaciones.enviar(sesion_lucg, nid, transporte=transporte, ahora=despues) == "ENVIADA"
    (clave1, m1), (clave2, m2) = transporte.intentados
    assert clave1 == clave2 == str(nid)
    assert m2 == m1
    assert "11/12/2026 10:00" in m2.texto  # AHORA + 24 h en Bogotá, no 10:01
    n = _notificacion(sesion_lucg, nid)
    assert (n["primer_intento_en"], n["enviada_en"]) == (AHORA, despues)
    assert _vence_en(sesion_lucg, acta) == despues + notificaciones.PLAZO_ACEPTACION


def test_sin_pdf_o_sin_transporte_no_fija_el_primer_intento(
    sesion_lucg: Session, storage_falso: StorageFalso, correo_memoria: TransporteMemoria
) -> None:
    _, nid = _lista(sesion_lucg, storage_falso)
    notificaciones.enviar(sesion_lucg, nid, transporte=None, ahora=AHORA)
    assert _notificacion(sesion_lucg, nid)["primer_intento_en"] is None
    despues = AHORA + timedelta(hours=3)
    assert notificaciones.enviar(sesion_lucg, nid, transporte=correo_memoria, ahora=despues) == "ENVIADA"
    ((_, m),) = correo_memoria.enviados
    assert "11/12/2026 13:00" in m.texto  # el plazo sale del primer intento real, no de la espera
    assert _notificacion(sesion_lucg, nid)["primer_intento_en"] == despues


def test_primer_intento_se_fija_una_sola_vez(sesion_lucg: Session, storage_falso: StorageFalso) -> None:
    _, nid = _lista(sesion_lucg, storage_falso)
    poner = text("update app.notificaciones set primer_intento_en = :t where id = :i")
    sesion_lucg.execute(poner, {"t": AHORA, "i": nid})
    with pytest.raises(Exception, match="primer_intento_en ya fijado"), sesion_lucg.begin_nested():
        sesion_lucg.execute(poner, {"t": AHORA + timedelta(minutes=1), "i": nid})


def test_clave_ya_usada_con_otro_cuerpo_queda_enviada_sin_confirmar(
    sesion_lucg: Session, storage_falso: StorageFalso
) -> None:
    """HI-02: el 409 invalid_idempotent_request no es un rechazo: el correo pudo salir. Queda ENVIADA con
    el código que lo señala y el plazo corre desde ahora (nunca antes de lo que el correo anunció)."""
    acta, nid = _lista(sesion_lucg, storage_falso)
    sin_confirmar = TransporteQueFalla(CorreoSinConfirmar)
    assert notificaciones.enviar(sesion_lucg, nid, transporte=sin_confirmar, ahora=AHORA) == "ENVIADA"
    n = _notificacion(sesion_lucg, nid)
    assert (n["estado"], n["codigo_error"], n["proveedor_id"]) == ("ENVIADA", "CORREO_SIN_CONFIRMAR", None)
    assert (n["enviada_en"], n["intentos"], n["siguiente_intento_en"]) == (AHORA, 1, None)
    assert _vence_en(sesion_lucg, acta) == AHORA + notificaciones.PLAZO_ACEPTACION
    assert notificaciones.enviar(sesion_lucg, nid, transporte=sin_confirmar, ahora=AHORA) == "ENVIADA"
    assert sin_confirmar.llamadas == 1


def test_enviar_dos_veces_no_reenvia(
    sesion_lucg: Session, storage_falso: StorageFalso, correo_memoria: TransporteMemoria
) -> None:
    acta, nid = _lista(sesion_lucg, storage_falso)
    notificaciones.enviar(sesion_lucg, nid, transporte=correo_memoria, ahora=AHORA)
    falla = TransporteQueFalla(ProveedorCorreoNoDisponible)
    despues = AHORA + timedelta(hours=1)
    assert notificaciones.enviar(sesion_lucg, nid, transporte=falla, ahora=despues) == "ENVIADA"
    assert falla.llamadas == 0 and len(correo_memoria.enviados) == 1
    assert _notificacion(sesion_lucg, nid)["enviada_en"] == AHORA
    assert _vence_en(sesion_lucg, acta) == AHORA + notificaciones.PLAZO_ACEPTACION


def test_enviar_inexistente_es_no_op(sesion_lucg: Session, correo_memoria: TransporteMemoria) -> None:
    assert notificaciones.enviar(sesion_lucg, uuid.uuid4(), transporte=correo_memoria, ahora=AHORA) is None
    assert correo_memoria.enviados == []


def test_proveedor_no_disponible_reintenta_con_espera_y_tope(
    sesion_lucg: Session, storage_falso: StorageFalso
) -> None:
    acta, nid = _lista(sesion_lucg, storage_falso)
    falla = TransporteQueFalla(ProveedorCorreoNoDisponible)
    ahora = AHORA
    for intento, espera in enumerate(notificaciones.ESPERAS, start=1):
        assert notificaciones.enviar(sesion_lucg, nid, transporte=falla, ahora=ahora) == "PENDIENTE"
        n = _notificacion(sesion_lucg, nid)
        assert n["intentos"] == intento
        assert n["siguiente_intento_en"] == ahora + timedelta(minutes=espera)
        assert n["codigo_error"] == "PROVEEDOR_CORREO_NO_DISPONIBLE"
        ahora = n["siguiente_intento_en"]
    assert notificaciones.enviar(sesion_lucg, nid, transporte=falla, ahora=ahora) == "FALLIDA"
    n = _notificacion(sesion_lucg, nid)
    assert (n["estado"], n["intentos"], n["codigo_error"]) == ("FALLIDA", 6, "PROVEEDOR_CORREO_NO_DISPONIBLE")
    assert n["siguiente_intento_en"] is None
    assert falla.llamadas == notificaciones.MAX_INTENTOS == 6
    assert _vence_en(sesion_lucg, acta) is None


def test_correo_rechazado_queda_fallida_sin_reintento(
    sesion_lucg: Session, storage_falso: StorageFalso
) -> None:
    acta, nid = _lista(sesion_lucg, storage_falso)
    rechazo = TransporteQueFalla(CorreoRechazado)
    assert notificaciones.enviar(sesion_lucg, nid, transporte=rechazo, ahora=AHORA) == "FALLIDA"
    n = _notificacion(sesion_lucg, nid)
    assert (n["estado"], n["codigo_error"], n["intentos"]) == ("FALLIDA", "CORREO_RECHAZADO", 1)
    assert n["siguiente_intento_en"] is None
    assert notificaciones.enviar(sesion_lucg, nid, transporte=rechazo, ahora=AHORA) == "FALLIDA"
    assert rechazo.llamadas == 1
    assert _vence_en(sesion_lucg, acta) is None


@pytest.mark.parametrize("con_ruta", [False, True])
def test_pdf_aun_no_generado_sigue_pendiente_sin_contar(
    sesion_lucg: Session, storage_falso: StorageFalso, correo_memoria: TransporteMemoria, con_ruta: bool
) -> None:
    """Sin pdf_ruta, o con la ruta fijada pero el objeto aún no subido."""
    cuenta = _cuenta(sesion_lucg, correos=("a@x.test",))
    acta = _acta(sesion_lucg, cuenta, pdf=con_ruta)
    nid = notificaciones.crear_notificacion(sesion_lucg, acta_id=acta, cuenta_id=cuenta)
    assert notificaciones.enviar(sesion_lucg, nid, transporte=correo_memoria, ahora=AHORA) == "PENDIENTE"
    n = _notificacion(sesion_lucg, nid)
    assert (n["estado"], n["intentos"], n["siguiente_intento_en"]) == ("PENDIENTE", 0, None)
    assert correo_memoria.enviados == []


def test_storage_no_disponible_cuenta_como_intento(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    correo_memoria: TransporteMemoria,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, nid = _lista(sesion_lucg, storage_falso)

    def caido(bucket: str, ruta: str) -> bytes:
        raise StorageNoDisponible()

    monkeypatch.setattr(storage, "descargar", caido)
    assert notificaciones.enviar(sesion_lucg, nid, transporte=correo_memoria, ahora=AHORA) == "PENDIENTE"
    n = _notificacion(sesion_lucg, nid)
    assert (n["intentos"], n["codigo_error"]) == (1, "STORAGE_NO_DISPONIBLE")
    assert n["siguiente_intento_en"] == AHORA + timedelta(minutes=1)


def test_transporte_desactivado_sigue_pendiente(sesion_lucg: Session, storage_falso: StorageFalso) -> None:
    _, nid = _lista(sesion_lucg, storage_falso)
    assert notificaciones.enviar(sesion_lucg, nid, transporte=None, ahora=AHORA) == "PENDIENTE"
    n = _notificacion(sesion_lucg, nid)
    assert (n["estado"], n["intentos"], n["codigo_error"]) == ("PENDIENTE", 0, "CORREO_DESACTIVADO")


def test_correo_no_configurado_sigue_pendiente(sesion_lucg: Session, storage_falso: StorageFalso) -> None:
    _, nid = _lista(sesion_lucg, storage_falso)
    sin_config = TransporteQueFalla(CorreoNoConfigurado)
    assert notificaciones.enviar(sesion_lucg, nid, transporte=sin_config, ahora=AHORA) == "PENDIENTE"
    n = _notificacion(sesion_lucg, nid)
    assert (n["estado"], n["intentos"], n["codigo_error"]) == ("PENDIENTE", 0, "CORREO_NO_CONFIGURADO")


def test_reintentar_pendientes_segun_la_hora(sesion_lucg: Session, storage_falso: StorageFalso) -> None:
    _, nueva = _lista(sesion_lucg, storage_falso)
    _, lista = _lista(sesion_lucg, storage_falso)
    _, despues = _lista(sesion_lucg, storage_falso)
    _, enviada = _lista(sesion_lucg, storage_falso)
    poner = text("update app.notificaciones set siguiente_intento_en = :t, estado = :e where id = :i")
    sesion_lucg.execute(poner, {"t": AHORA, "e": "PENDIENTE", "i": lista})
    sesion_lucg.execute(poner, {"t": AHORA + timedelta(seconds=1), "e": "PENDIENTE", "i": despues})
    sesion_lucg.execute(poner, {"t": None, "e": "ENVIADA", "i": enviada})
    ids = notificaciones.reintentar_pendientes(sesion_lucg, ahora=AHORA)
    assert nueva in ids and lista in ids
    assert despues not in ids and enviada not in ids


def test_reenviar_tras_fallida_crea_otra_y_audita(
    sesion_lucg: Session, usuario_coordinador: uuid.UUID
) -> None:
    cuenta = _cuenta(sesion_lucg)
    acta = _acta(sesion_lucg, cuenta)
    fallida = notificaciones.crear_notificacion(sesion_lucg, acta_id=acta, cuenta_id=cuenta)
    sesion_lucg.execute(
        text("update app.cuentas set correos_notificacion = array['b@x.test'] where id = :c"), {"c": cuenta}
    )
    nueva = notificaciones.reenviar(sesion_lucg, acta, actor_id=usuario_coordinador, ahora=AHORA)
    assert nueva != fallida
    n = _notificacion(sesion_lucg, nueva)
    assert (n["estado"], n["destinatarios"], n["intentos"]) == ("PENDIENTE", ["b@x.test"], 0)
    auditoria = (
        sesion_lucg.execute(
            text(
                "select * from app.auditoria where accion = 'ACTA_NOTIFICACION_REENVIADA' and objeto_id = :a"
            ),
            {"a": acta},
        )
        .mappings()
        .one()
    )
    assert auditoria["actor_id"] == usuario_coordinador
    assert auditoria["valor_nuevo"]["notificacion_id"] == str(nueva)
    assert "b@x.test" not in str(dict(auditoria))
    # Con una PENDIENTE en curso, reenviar devuelve esa misma (no duplica el correo).
    assert notificaciones.reenviar(sesion_lucg, acta, actor_id=usuario_coordinador, ahora=AHORA) == nueva


def test_reenviar_con_una_enviada_es_409(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    correo_memoria: TransporteMemoria,
    usuario_coordinador: uuid.UUID,
) -> None:
    acta, nid = _lista(sesion_lucg, storage_falso)
    notificaciones.enviar(sesion_lucg, nid, transporte=correo_memoria, ahora=AHORA)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"], usuario_coordinador)
    with pytest.raises(NotificacionYaEnviada) as e:
        notificaciones.reenviar(sesion_lucg, acta, actor_id=usuario_coordinador, ahora=AHORA)
    assert e.value.status == 409


def test_reenviar_sin_destinatarios_ni_acta(sesion_lucg: Session, usuario_coordinador: uuid.UUID) -> None:
    cuenta = _cuenta(sesion_lucg)
    acta = _acta(sesion_lucg, cuenta)
    notificaciones.crear_notificacion(sesion_lucg, acta_id=acta, cuenta_id=cuenta)
    with pytest.raises(SinDestinatarios):
        notificaciones.reenviar(sesion_lucg, acta, actor_id=usuario_coordinador, ahora=AHORA)
    with pytest.raises(ActaNoEncontrada) as e:
        notificaciones.reenviar(sesion_lucg, uuid.uuid4(), actor_id=usuario_coordinador, ahora=AHORA)
    assert (e.value.codigo, e.value.status) == ("ACTA_NO_ENCONTRADA", 404)


def test_asunto_sin_saltos_y_html_escapado(
    sesion_lucg: Session, storage_falso: StorageFalso, correo_memoria: TransporteMemoria
) -> None:
    nombre = "Tienda <b>Ñ</b> & Cía\r\nBcc: x@y.test"
    _, nid = _lista(sesion_lucg, storage_falso, nombre=nombre)
    notificaciones.enviar(sesion_lucg, nid, transporte=correo_memoria, ahora=AHORA)
    ((_, m),) = correo_memoria.enviados
    assert "\r" not in m.asunto and "\n" not in m.asunto
    assert m.asunto.endswith("· Tienda <b>Ñ</b> & Cía Bcc: x@y.test")
    assert "<b>Ñ</b>" not in m.html and "&lt;b&gt;Ñ&lt;/b&gt; &amp; Cía" in m.html
    assert "llegada&lt;b&gt;.xlsx" in m.html and "llegada<b>.xlsx" not in m.html
    assert m.para == ("a@x.test",)


def test_correo_sin_datos_de_destinatarios_de_envios(
    sesion_lucg: Session, storage_falso: StorageFalso, correo_memoria: TransporteMemoria
) -> None:
    _, nid = _lista(sesion_lucg, storage_falso)
    notificaciones.enviar(sesion_lucg, nid, transporte=correo_memoria, ahora=AHORA)
    ((_, m),) = correo_memoria.enviados
    for parte in (m.asunto, m.texto, m.html):
        assert "Marta" not in parte and "3001234567" not in parte
        assert "REF-2" not in parte  # el detalle por bulto va solo en el PDF
