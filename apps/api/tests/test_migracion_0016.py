"""Migración 0016 (fase 2.3, HI-02): hora del primer intento de la notificación, fijada una sola vez."""

from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection

MIGRACION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261212000000_0016_notificaciones_primer_intento.sql"
)


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    columnas = conexion.execute(
        text(
            "select count(*) from information_schema.columns where table_schema = 'app'"
            " and table_name = 'notificaciones' and column_name = 'primer_intento_en'"
        )
    ).scalar_one()
    disparadores = conexion.execute(
        text(
            "select count(*) from pg_trigger where tgname = 't_notificaciones_primer_intento'"
            " and not tgisinternal"
        )
    ).scalar_one()
    assert (columnas, disparadores) == (1, 1)
