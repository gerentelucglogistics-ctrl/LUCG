"""Migración 0033 (fase 4.4): rol `lucg_respaldo`, de solo lectura, para copiar la base (ADR-039).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection

from tests.test_migracion_0029 import _debe_fallar

MIGRACION = (
    Path(__file__).resolve().parents[3] / "supabase" / "migrations" / "20261228000100_0033_rol_respaldo.sql"
)


@contextmanager
def _como_respaldo(con: Connection) -> Iterator[None]:
    sp = con.begin_nested()
    try:
        con.execute(text("grant lucg_respaldo to postgres"))  # revertido: `postgres` no es superusuario
        con.execute(text("set local role lucg_respaldo"))
        yield
    finally:
        sp.rollback()
        con.execute(text("reset role"))


def test_cabecera_de_la_migracion_sin_contrasena() -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    for frase in ("Fase 4.4 · ADR-039", "Idempotente", "Este archivo no se edita una vez aplicado"):
        assert frase in sql
    instrucciones = "\n".join(linea.split("--")[0] for linea in sql.splitlines())
    assert "password" not in instrucciones.lower()


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)


def test_atributos_del_rol(conexion: Connection) -> None:
    rol = conexion.execute(
        text(
            "select rolcanlogin, rolbypassrls, rolsuper, rolcreatedb, rolcreaterole, rolreplication,"
            " rolconfig from pg_roles where rolname = 'lucg_respaldo'"
        )
    ).one()
    assert rol.rolcanlogin and rol.rolbypassrls
    assert not (rol.rolsuper or rol.rolcreatedb or rol.rolcreaterole or rol.rolreplication)
    assert "default_transaction_read_only=on" in rol.rolconfig


def test_solo_pertenece_a_pg_read_all_data(conexion: Connection) -> None:
    roles = conexion.execute(
        text(
            "select g.rolname from pg_auth_members m join pg_roles g on g.oid = m.roleid"
            " where m.member = 'lucg_respaldo'::regrole"
        )
    ).scalars()
    assert set(roles) == {"pg_read_all_data"}


def test_sin_permiso_de_escritura_en_app(conexion: Connection) -> None:
    con_escritura = conexion.execute(
        text(
            "select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace"
            " where n.nspname = 'app' and c.relkind in ('r', 'p', 'v', 'm')"
            " and has_table_privilege('lucg_respaldo', c.oid, 'insert,update,delete,truncate')"
        )
    ).scalars()
    assert list(con_escritura) == []
    assert not conexion.execute(
        text("select has_schema_privilege('lucg_respaldo', 'app', 'create')")
    ).scalar_one()


def test_lee_todo_y_no_borra(conexion: Connection) -> None:
    conexion.execute(
        text("insert into auth.users (id, email) values (gen_random_uuid(), 'respaldo-prueba@example.com')")
    )
    cuenta = conexion.execute(
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta 0033') returning id")
    ).scalar_one()
    envio = conexion.execute(
        text("insert into app.envios (cuenta_id) values (:c) returning id"), {"c": cuenta}
    ).scalar_one()
    conexion.execute(
        text(
            "insert into app.eventos (id, envio_id, cuenta_id, tipo, actor_tipo)"
            " values (gen_random_uuid(), :e, :c, 'ENVIO_CREADO', 'SISTEMA')"
        ),
        {"e": envio, "c": cuenta},
    )
    with _como_respaldo(conexion):
        for tabla in ("app.eventos", "auth.users"):
            assert conexion.execute(text(f"select count(*) from {tabla}")).scalar_one() > 0  # noqa: S608
        _debe_fallar(conexion, "delete from app.eventos", {}, "permission denied")


@pytest.mark.parametrize(
    "sql",
    ["update app.cuentas set nombre = 'x'", "insert into app.causas_cruce values ('X', 'x', 9, true)"],
    ids=["update", "insert"],
)
def test_no_escribe(conexion: Connection, sql: str) -> None:
    with _como_respaldo(conexion):
        _debe_fallar(conexion, sql, {}, "permission denied")
