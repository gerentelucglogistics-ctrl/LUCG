"""Migración 0017 (fase 2.3, ME-04): el bucket actas admite el PDF del acta más grande posible."""

from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection

MIGRACION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261212000100_0017_bucket_actas_50mb.sql"
)
#: 5.000 filas de 99 bultos a ~56 bytes por renglón (medido): ~28 MB.
PEOR_PDF = 5000 * 99 * 56


def _tope(con: Connection) -> int:
    return int(
        con.execute(text("select file_size_limit from storage.buckets where id = 'actas'")).scalar_one()
    )


def test_bucket_actas_admite_el_peor_caso(conexion: Connection) -> None:
    assert _tope(conexion) == 50 * 1024 * 1024 >= PEOR_PDF


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    assert _tope(conexion) == 50 * 1024 * 1024
