"""Notificación del acta por correo (plan 02.3-10, D-12 y D-13).

El acta y la relación se siembran con INSERT directo (este plan no depende de actas.py); el PDF va en
`storage_falso` y el correo en `TransporteMemoria`. Las pruebas de administradores siembran como `postgres`
con la fixture `conexion` (auth.users) y llaman al servicio como `lucg_api`.
"""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.modules.recepcion import notificaciones
from app.modules.recepcion.contenido import ContenidoActa, huella
from tests.fabricas import CONTEXTO_COORDINADOR, crear_cuenta

AHORA = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
#: Texto de un renglón que no debe salir en el correo (datos de quien recibe un envío).
DATO_PERSONAL = "Marta Destinataria 3001234567"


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
