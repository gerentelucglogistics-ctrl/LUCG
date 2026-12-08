# ruff: noqa: E501
"""Migración 0010 (fase 1.5): trigger t_sincronizar_usuario de auth.users hacia app.usuarios (D-15, D-18, ADR-019).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final).
"""

import json
import os
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection

MIGRACION = os.path.join(
    os.path.dirname(__file__),
    "..",
    "..",
    "..",
    "supabase",
    "migrations",
    "20261208000100_0010_usuarios_lucg.sql",
)


def _alta(con: Connection, app_meta: Any, user_meta: Any = None, correo: str | None = None) -> uuid.UUID:
    uid = uuid.uuid4()
    con.execute(
        text(
            "insert into auth.users (id, instance_id, aud, role, email, raw_app_meta_data, raw_user_meta_data,"
            " created_at, updated_at) values (:id, '00000000-0000-0000-0000-000000000000', 'authenticated',"
            " 'authenticated', :e, cast(:a as jsonb), cast(:u as jsonb), now(), now())"
        ),
        {
            "id": uid,
            "e": correo or f"prueba.{uid.hex[:8]}@example.test",
            "a": json.dumps(app_meta),
            "u": json.dumps(user_meta if user_meta is not None else {}),
        },
    )
    return uid


def _fila(con: Connection, uid: uuid.UUID) -> Any:
    return con.execute(
        text("select org_tipo, cuenta_id, nombre, roles, estado from app.usuarios where id = :id"),
        {"id": uid},
    ).one_or_none()


def test_usuario_lucg_nuevo_crea_fila(conexion: Connection) -> None:
    uid = _alta(conexion, {"org_tipo": "lucg", "roles": ["coordinador"]}, {"nombre": "Coordinación"})
    fila = _fila(conexion, uid)
    assert fila is not None
    assert fila.org_tipo == "lucg"
    assert fila.cuenta_id is None
    assert fila.nombre == "Coordinación"
    assert fila.roles == ["coordinador"]
    assert fila.estado == "ACTIVO"


def test_usuario_sin_nombre_usa_parte_local_del_correo(conexion: Connection) -> None:
    uid = _alta(conexion, {"org_tipo": "lucg", "roles": ["coordinador"]}, correo="ana.lopez@example.test")
    assert _fila(conexion, uid).nombre == "ana.lopez"


def test_usuario_actualizar_roles_conserva_nombre_y_estado(conexion: Connection) -> None:
    """Desde 0011 (ADR-020) el trigger solo crea la fila: cambiar app_metadata no toca roles, nombre ni estado."""
    uid = _alta(conexion, {"org_tipo": "lucg", "roles": ["coordinador"]}, {"nombre": "Coordinación"})
    conexion.execute(
        text("update app.usuarios set nombre = 'Editado a mano', estado = 'INACTIVO' where id = :id"),
        {"id": uid},
    )
    conexion.execute(
        text("update auth.users set raw_app_meta_data = cast(:a as jsonb) where id = :id"),
        {"id": uid, "a": json.dumps({"org_tipo": "lucg", "roles": ["superadministrador"]})},
    )
    fila = _fila(conexion, uid)
    assert fila.roles == ["coordinador"]
    assert fila.nombre == "Editado a mano"
    assert fila.estado == "INACTIVO"


def _cambiar_metadatos(con: Connection, uid: uuid.UUID, app_meta: Any) -> None:
    con.execute(
        text("update auth.users set raw_app_meta_data = cast(:a as jsonb) where id = :id"),
        {"id": uid, "a": json.dumps(app_meta)},
    )


@pytest.mark.parametrize(
    "app_meta",
    [
        {"org_tipo": "cuenta", "org_id": str(uuid.uuid4()), "roles": ["operador"]},
        {"roles": ["coordinador"]},
        {"org_tipo": "lucg", "roles": []},
        {"org_tipo": "lucg"},
    ],
)
def test_usuario_cambio_de_metadatos_no_modifica_la_fila(
    conexion: Connection, app_meta: dict[str, Any]
) -> None:
    """ADR-020: app_metadata es histórico; quitar roles o cambiar de organización no toca la fila existente."""
    uid = _alta(conexion, {"org_tipo": "lucg", "roles": ["coordinador"]}, {"nombre": "Coordinación"})
    _cambiar_metadatos(conexion, uid, app_meta)
    fila = _fila(conexion, uid)
    assert (fila.org_tipo, fila.roles, fila.estado, fila.nombre) == (
        "lucg",
        ["coordinador"],
        "ACTIVO",
        "Coordinación",
    )


def test_usuario_inactivo_no_se_reactiva_ni_cambia_con_metadatos(conexion: Connection) -> None:
    uid = _alta(conexion, {"org_tipo": "lucg", "roles": ["coordinador"]})
    conexion.execute(text("update app.usuarios set estado = 'INACTIVO' where id = :id"), {"id": uid})
    _cambiar_metadatos(conexion, uid, {"org_tipo": "lucg", "roles": ["coordinador"]})
    fila = _fila(conexion, uid)
    assert (fila.roles, fila.estado) == (["coordinador"], "INACTIVO")


def test_usuario_de_cuenta_con_org_inexistente_se_ignora(conexion: Connection) -> None:
    uid = _alta(conexion, {"org_tipo": "cuenta", "org_id": str(uuid.uuid4()), "roles": ["operador"]})
    assert _fila(conexion, uid) is None


def test_usuario_sin_metadatos_se_ignora(conexion: Connection) -> None:
    uid = _alta(conexion, {})
    assert _fila(conexion, uid) is None


@pytest.mark.parametrize(
    "app_meta",
    [
        {"org_tipo": "lucg"},
        {"org_tipo": "lucg", "roles": "coordinador"},
        {"org_tipo": "lucg", "roles": {"a": 1}},
        {"org_tipo": "lucg", "roles": None},
    ],
)
def test_usuario_roles_raros_no_bloquean_el_alta(conexion: Connection, app_meta: dict[str, Any]) -> None:
    uid = _alta(conexion, app_meta)
    assert _fila(conexion, uid).roles == []


def test_usuario_error_interno_no_bloquea_el_alta(conexion: Connection) -> None:
    """Si el insert en app.usuarios falla, el alta en auth.users sigue (warning, P-01.5-13)."""
    conexion.execute(text("alter table app.usuarios add constraint prueba_falla check (nombre <> 'Rompe')"))
    uid = _alta(conexion, {"org_tipo": "lucg", "roles": ["coordinador"]}, {"nombre": "Rompe"})
    assert (
        conexion.execute(text("select count(*) from auth.users where id = :id"), {"id": uid}).scalar_one()
        == 1
    )
    assert _fila(conexion, uid) is None


def test_usuario_relleno_de_existentes(conexion: Connection) -> None:
    """Un usuario lucg sin fila (como los anteriores a 0010) la obtiene al aplicar el relleno de la migración."""
    uid = _alta(conexion, {"org_tipo": "lucg", "roles": ["superadministrador"]}, {"nombre": "Previo"})
    # `postgres` no es dueño de auth.users y no puede desactivar el trigger: se simula el estado previo borrando la fila.
    conexion.execute(text("delete from app.usuarios where id = :id"), {"id": uid})
    assert _fila(conexion, uid) is None
    with open(MIGRACION, encoding="utf-8") as f:
        sql = f.read()
    relleno = sql[
        sql.index("insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)\nselect") :
    ]
    conexion.exec_driver_sql(relleno)
    fila = _fila(conexion, uid)
    assert fila.nombre == "Previo"
    assert fila.roles == ["superadministrador"]
    # Idempotente: correrlo otra vez no falla ni cambia la fila.
    conexion.exec_driver_sql(relleno)
    assert _fila(conexion, uid).roles == ["superadministrador"]


def test_usuario_funcion_sin_ejecucion_para_clientes(conexion: Connection) -> None:
    for rol in ("anon", "authenticated"):
        permitido = conexion.execute(
            text("select has_function_privilege(:r, 'app.sincronizar_usuario()', 'execute')"), {"r": rol}
        ).scalar_one()
        assert permitido is False
    definidor, config = conexion.execute(
        text("select prosecdef, proconfig from pg_proc where oid = 'app.sincronizar_usuario()'::regprocedure")
    ).one()
    assert definidor is True
    assert config == ['search_path=""']
