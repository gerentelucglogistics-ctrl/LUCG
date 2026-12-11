"""Migración 0018 (fase 2.3.1, D-01): los códigos de bulto son únicos por envío, no por cuenta.

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final). El intento
que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga usable.
"""

import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

MIGRACION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261213000000_0018_codigos_bulto_por_envio.sql"
)
CONTEO_RESTRICCION = (
    "select count(*) from pg_constraint where conname = :n and conrelid = 'app.bultos'::regclass"
)


def _cuenta(con: Connection) -> uuid.UUID:
    fila = con.execute(
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta 0018') returning id")
    ).scalar_one()
    return uuid.UUID(str(fila))


def _envio(con: Connection, cuenta: uuid.UUID) -> uuid.UUID:
    fila = con.execute(text("insert into app.envios (cuenta_id) values (:c) returning id"), {"c": cuenta})
    return uuid.UUID(str(fila.scalar_one()))


def _bulto(con: Connection, envio: uuid.UUID, cuenta: uuid.UUID, codigo: str) -> None:
    con.execute(
        text("insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :cod)"),
        {"e": envio, "c": cuenta, "cod": codigo},
    )


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    por_envio = conexion.execute(text(CONTEO_RESTRICCION), {"n": "bultos_envio_id_codigo_key"}).scalar_one()
    por_cuenta = conexion.execute(text(CONTEO_RESTRICCION), {"n": "bultos_cuenta_id_codigo_key"}).scalar_one()
    indices = conexion.execute(
        text(
            "select count(*) from pg_indexes where schemaname = 'app' and tablename = 'bultos'"
            " and indexname = 'bultos_cuenta_codigo'"
        )
    ).scalar_one()
    assert (por_envio, por_cuenta, indices) == (1, 0, 1)


def test_unicidad_por_envio_y_no_por_cuenta(conexion: Connection) -> None:
    por_envio = conexion.execute(text(CONTEO_RESTRICCION), {"n": "bultos_envio_id_codigo_key"}).scalar_one()
    por_cuenta = conexion.execute(text(CONTEO_RESTRICCION), {"n": "bultos_cuenta_id_codigo_key"}).scalar_one()
    assert (por_envio, por_cuenta) == (1, 0)


def test_indice_de_busqueda_por_cuenta_y_codigo(conexion: Connection) -> None:
    definicion = conexion.execute(
        text(
            "select indexdef from pg_indexes where schemaname = 'app' and tablename = 'bultos'"
            " and indexname = 'bultos_cuenta_codigo'"
        )
    ).scalar_one()
    assert "(cuenta_id, codigo)" in definicion
    assert "UNIQUE" not in definicion


def test_comentario_de_codigo_propio(conexion: Connection) -> None:
    comentario = conexion.execute(
        text(
            "select col_description('app.relacion_bultos'::regclass, attnum) from pg_attribute"
            " where attrelid = 'app.relacion_bultos'::regclass and attname = 'codigo_propio'"
        )
    ).scalar_one()
    assert comentario.startswith("true: código impreso por la cuenta")
    assert "false: sintético de LUCG" in comentario


def test_mismo_codigo_en_dos_envios_de_la_cuenta_se_admite(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    _bulto(conexion, _envio(conexion, cuenta), cuenta, "ROTULO-1")
    _bulto(conexion, _envio(conexion, cuenta), cuenta, "ROTULO-1")
    total = conexion.execute(
        text("select count(*) from app.bultos where cuenta_id = :c and codigo = 'ROTULO-1'"), {"c": cuenta}
    ).scalar_one()
    assert total == 2


def test_mismo_codigo_dentro_del_envio_se_rechaza(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio = _envio(conexion, cuenta)
    _bulto(conexion, envio, cuenta, "ROTULO-1")
    with pytest.raises(DBAPIError, match="bultos_envio_id_codigo_key"), conexion.begin_nested():
        _bulto(conexion, envio, cuenta, "ROTULO-1")
