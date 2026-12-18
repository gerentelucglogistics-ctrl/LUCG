"""Migración 0027 (fase 3.4): pendientes reportados por el teléfono del repartidor (D-11).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final). Cada
intento que debe fallar va en un SAVEPOINT (`begin_nested`).
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

MIGRACION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261219000200_0027_pendientes_telefono.sql"
)
SQL_PENDIENTES = "update app.dispositivos_repartidor set pendientes_reportados = :n where id = :t"


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


@contextmanager
def _como_interno(con: Connection) -> Iterator[None]:
    """`lucg_api` con contexto interno (repartidor); todo se deshace al salir."""
    sp = con.begin_nested()
    try:
        con.execute(text("set local role lucg_api"))
        con.execute(text("select app.set_contexto('lucg', null, cast('{repartidor}' as text[]))"))
        yield
    finally:
        sp.rollback()
        con.execute(text("reset role"))


def _telefono(con: Connection) -> uuid.UUID:
    usuario = con.execute(
        text(
            "insert into app.usuarios (id, org_tipo, nombre, roles, estado)"
            " values (gen_random_uuid(), 'lucg', 'Repartidor 0027', '{repartidor}', 'ACTIVO') returning id"
        )
    ).scalar_one()
    telefono = con.execute(
        text(
            "insert into app.dispositivos_repartidor (usuario_id, dispositivo_id, sesion_id)"
            " values (:u, :d, gen_random_uuid()) returning id"
        ),
        {"u": usuario, "d": f"disp-{uuid.uuid4().hex[:8]}"},
    ).scalar_one()
    return uuid.UUID(str(telefono))


def _pendientes(con: Connection, telefono: uuid.UUID) -> int | None:
    valor: int | None = con.execute(
        text("select pendientes_reportados from app.dispositivos_repartidor where id = :t"), {"t": telefono}
    ).scalar_one()
    return valor


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    nulable = conexion.execute(
        text(
            "select is_nullable from information_schema.columns where table_schema = 'app'"
            " and table_name = 'dispositivos_repartidor' and column_name = 'pendientes_reportados'"
        )
    ).scalar_one()
    assert nulable == "YES"


def test_telefono_nace_sin_pendientes_reportados(conexion: Connection) -> None:
    assert _pendientes(conexion, _telefono(conexion)) is None


@pytest.mark.parametrize("valor", [0, 1, 10000, None])
def test_acepta_null_y_enteros_no_negativos(conexion: Connection, valor: int | None) -> None:
    telefono = _telefono(conexion)
    conexion.execute(text(SQL_PENDIENTES), {"n": 5, "t": telefono})
    conexion.execute(text(SQL_PENDIENTES), {"n": valor, "t": telefono})
    assert _pendientes(conexion, telefono) == valor


def test_negativo_falla(conexion: Connection) -> None:
    _debe_fallar(conexion, SQL_PENDIENTES, {"n": -1, "t": _telefono(conexion)}, "pendientes_reportados_check")


def test_lucg_api_actualiza_en_telefono_activo(conexion: Connection) -> None:
    telefono = _telefono(conexion)
    with _como_interno(conexion):
        conexion.execute(text(SQL_PENDIENTES), {"n": 3, "t": telefono})
        conexion.execute(text(SQL_PENDIENTES), {"n": 0, "t": telefono})
        assert _pendientes(conexion, telefono) == 0
