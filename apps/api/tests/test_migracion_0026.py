"""Migración 0026 (fase 3.4): regreso del vehículo y cierre de la hoja de ruta (D-12, R34, ADR-033 §8).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final). Cada
intento que debe fallar va en un SAVEPOINT (`begin_nested`). Las reglas de la salida de 0021 siguen en
`test_migracion_0021.py`; aquí se repite una para confirmar que el cuerpo de 0021 se conservó.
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
    / "20261219000100_0026_regreso_hoja_ruta.sql"
)
TRANSICION = "transición de hoja de ruta inválida"
REGRESO_FIJO = "el regreso ya registrado no se cambia"

SQL_HOJA = (
    "insert into app.hojas_ruta (repartidor_id, fecha, vehiculo_id, creada_por)"
    " values (:r, '2026-12-19', :v, gen_random_uuid()) returning id"
)
SQL_SALIDA = (
    "update app.hojas_ruta set estado = 'EN_CURSO', salida_en = now(),"
    " salida_autorizada_por = gen_random_uuid() where id = :h"
)
SQL_CIERRE = (
    "update app.hojas_ruta set estado = 'CERRADA', regreso_en = now(),"
    " regreso_recibido_por = gen_random_uuid(), regreso_hora_dispositivo = now() - interval '1 minute',"
    " regreso_km = 150 where id = :h"
)


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


@contextmanager
def _como_interno(con: Connection) -> Iterator[None]:
    """`lucg_api` con contexto interno (coordinador); todo se deshace al salir."""
    sp = con.begin_nested()
    try:
        con.execute(text("set local role lucg_api"))
        con.execute(text("select app.set_contexto('lucg', null, cast('{coordinador}' as text[]))"))
        yield
    finally:
        sp.rollback()
        con.execute(text("reset role"))


def _id(con: Connection, sql: str, params: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(str(con.execute(text(sql), params).scalar_one()))


def _hoja(con: Connection) -> uuid.UUID:
    repartidor = _id(con, "insert into app.repartidores (nombre) values ('Repartidor 0026') returning id", {})
    vehiculo = _id(
        con,
        "insert into app.vehiculos (placa, tipo, capacidad, propietario_tipo, categoria_licencia_requerida)"
        " values (:p, 'MOTO', 20, 'LUCG', 'A2') returning id",
        {"p": f"R{uuid.uuid4().hex[:5].upper()}"},
    )
    return _id(con, SQL_HOJA, {"r": repartidor, "v": vehiculo})


def _hoja_en_curso(con: Connection) -> uuid.UUID:
    hoja = _hoja(con)
    con.execute(text(SQL_SALIDA), {"h": hoja})
    return hoja


def _hoja_cerrada(con: Connection) -> uuid.UUID:
    hoja = _hoja_en_curso(con)
    con.execute(text(SQL_CIERRE), {"h": hoja})
    return hoja


def _estado(con: Connection, hoja: uuid.UUID) -> str:
    return str(con.execute(text("select estado from app.hojas_ruta where id = :h"), {"h": hoja}).scalar_one())


# Migración ---------------------------------------------------------------------


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    checks = conexion.execute(
        text(
            "select count(*) from pg_constraint where conrelid = 'app.hojas_ruta'::regclass"
            " and conname in ('hojas_ruta_regreso', 'hojas_ruta_regreso_datos', 'hojas_ruta_salida')"
        )
    ).scalar_one()
    assert checks == 3
    assert _estado(conexion, _hoja_cerrada(conexion)) == "CERRADA"


def _validado(con: Connection, nombre: str) -> bool:
    return bool(
        con.execute(
            text(
                "select convalidated from pg_constraint where conrelid = 'app.hojas_ruta'::regclass"
                " and conname = :n"
            ),
            {"n": nombre},
        ).scalar_one()
    )


def test_migracion_valida_los_checks_sin_filas_viejas(conexion: Connection) -> None:
    conexion.exec_driver_sql(MIGRACION.read_text(encoding="utf-8").replace("%", "%%"))
    assert _validado(conexion, "hojas_ruta_regreso") and _validado(conexion, "hojas_ruta_regreso_datos")


def test_migracion_no_aborta_con_una_cerrada_sin_regreso(conexion: Connection) -> None:
    """IN-03 (revisión de 3.4): una hoja CERRADA a mano antes de 0026 (el trigger de 0021 lo permitía) no hace
    abortar la migración ni su reejecución: el check queda NOT VALID y sigue rigiendo los cambios."""
    hoja = _hoja_en_curso(conexion)
    conexion.execute(text("alter table app.hojas_ruta drop constraint hojas_ruta_regreso"))
    conexion.execute(text("update app.hojas_ruta set estado = 'CERRADA' where id = :h"), {"h": hoja})
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    assert not _validado(conexion, "hojas_ruta_regreso")
    assert _validado(conexion, "hojas_ruta_regreso_datos")
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set estado = 'CERRADA' where id = :h",
        {"h": _hoja_en_curso(conexion)},
        "hojas_ruta_regreso",
    )


# Cierre ------------------------------------------------------------------------


def test_cerrada_sin_regreso_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set estado = 'CERRADA' where id = :h",
        {"h": _hoja_en_curso(conexion)},
        "hojas_ruta_regreso",
    )


def test_regreso_sin_cerrar_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set regreso_en = now() where id = :h",
        {"h": _hoja_en_curso(conexion)},
        "hojas_ruta_regreso",
    )


@pytest.mark.parametrize(
    "asignacion",
    [
        "regreso_recibido_por = gen_random_uuid()",
        "regreso_hora_dispositivo = now()",
        "regreso_km = 90",
    ],
)
@pytest.mark.parametrize("abierta", [True, False])
def test_datos_de_regreso_sin_cerrar_fallan(conexion: Connection, asignacion: str, abierta: bool) -> None:
    """IN-03: quién recibe, la hora del dispositivo y el km del regreso solo con la hoja CERRADA; si no, el
    trigger los congelaría en una hoja abierta o en curso."""
    hoja = _hoja(conexion) if abierta else _hoja_en_curso(conexion)
    sql = f"update app.hojas_ruta set {asignacion} where id = :h"  # noqa: S608 - lista constante del módulo
    _debe_fallar(conexion, sql, {"h": hoja}, "hojas_ruta_regreso_datos")


def test_en_curso_a_cerrada_con_regreso_pasa(conexion: Connection) -> None:
    hoja = _hoja_cerrada(conexion)
    fila = conexion.execute(
        text(
            "select estado, regreso_en, regreso_recibido_por, regreso_hora_dispositivo, regreso_km"
            " from app.hojas_ruta where id = :h"
        ),
        {"h": hoja},
    ).one()
    assert fila.estado == "CERRADA"
    assert None not in (fila.regreso_en, fila.regreso_recibido_por, fila.regreso_hora_dispositivo)
    assert fila.regreso_km == 150


def test_abierta_a_cerrada_con_regreso_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set estado = 'CERRADA', regreso_en = now() where id = :h",
        {"h": _hoja(conexion)},
        TRANSICION,
    )


def test_cerrada_no_reabre(conexion: Connection) -> None:
    hoja = _hoja_cerrada(conexion)
    _debe_fallar(
        conexion, "update app.hojas_ruta set estado = 'EN_CURSO' where id = :h", {"h": hoja}, TRANSICION
    )
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set estado = 'EN_CURSO', regreso_en = null where id = :h",
        {"h": hoja},
        TRANSICION,
    )


@pytest.mark.parametrize(
    "asignacion",
    [
        "regreso_en = now() + interval '1 hour'",
        "regreso_recibido_por = gen_random_uuid()",
        "regreso_hora_dispositivo = now()",
        "regreso_km = 151",
        "regreso_km = null",
    ],
)
def test_regreso_registrado_no_cambia(conexion: Connection, asignacion: str) -> None:
    hoja = _hoja_cerrada(conexion)
    sql = f"update app.hojas_ruta set {asignacion} where id = :h"  # noqa: S608 - lista constante del módulo
    _debe_fallar(conexion, sql, {"h": hoja}, REGRESO_FIJO)


def test_regreso_km_se_puede_fijar_despues_una_vez(conexion: Connection) -> None:
    hoja = _hoja_en_curso(conexion)
    conexion.execute(
        text("update app.hojas_ruta set estado = 'CERRADA', regreso_en = now() where id = :h"), {"h": hoja}
    )
    conexion.execute(text("update app.hojas_ruta set regreso_km = 90 where id = :h"), {"h": hoja})
    sql = "update app.hojas_ruta set regreso_km = 91 where id = :h"
    _debe_fallar(conexion, sql, {"h": hoja}, REGRESO_FIJO)


def test_regreso_km_negativo_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set estado = 'CERRADA', regreso_en = now(), regreso_km = -1 where id = :h",
        {"h": _hoja_en_curso(conexion)},
        "regreso_km",
    )


# Reglas de 0021 conservadas ----------------------------------------------------


def test_salida_registrada_sigue_sin_cambiar(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set salida_en = now() + interval '1 hour' where id = :h",
        {"h": _hoja_cerrada(conexion)},
        "la salida ya registrada no se cambia",
    )


def test_en_curso_sin_salida_sigue_fallando(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set estado = 'EN_CURSO' where id = :h",
        {"h": _hoja(conexion)},
        "hojas_ruta_salida",
    )


def test_identidad_sigue_inmutable(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set fecha = fecha + 1 where id = :h",
        {"h": _hoja_cerrada(conexion)},
        "inmutable",
    )


# lucg_api ----------------------------------------------------------------------


def test_lucg_api_interno_cierra_con_regreso(conexion: Connection) -> None:
    hoja = _hoja_en_curso(conexion)
    with _como_interno(conexion):
        conexion.execute(text(SQL_CIERRE), {"h": hoja})
        assert _estado(conexion, hoja) == "CERRADA"
