# ruff: noqa: E501
"""Migración 0014 (fase 2.2): catálogo de bodegas con la principal APARTADO (D-11, ADR-010, regla 8).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final).
Cada intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga usable.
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
    Path(__file__).resolve().parents[3] / "supabase" / "migrations" / "20261210000000_0014_bodegas.sql"
)
PRINCIPAL = uuid.UUID("b0de9a00-0000-4000-8000-000000000001")


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


@contextmanager
def _como(con: Connection, org_tipo: str, org_id: uuid.UUID | None, rol: str) -> Iterator[None]:
    sp = con.begin_nested()
    try:
        con.execute(text("set local role lucg_api"))
        con.execute(
            text("select app.set_contexto(:t, :o, cast(:r as text[]))"),
            {"t": org_tipo, "o": org_id, "r": "{" + rol + "}"},
        )
        yield
    finally:
        sp.rollback()
        con.execute(text("reset role"))


def _cuenta(con: Connection) -> uuid.UUID:
    return uuid.UUID(
        str(
            con.execute(
                text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta 0014') returning id")
            ).scalar_one()
        )
    )


def test_semilla_principal_apartado(conexion: Connection) -> None:
    fila = (
        conexion.execute(
            text(
                "select id, codigo, nombre, principal, activo, municipio_codigo from app.bodegas where codigo = 'APARTADO'"
            )
        )
        .mappings()
        .one()
    )
    assert fila["id"] == PRINCIPAL
    assert fila["nombre"] == "Bodega principal Apartadó"
    assert fila["principal"] is True
    assert fila["activo"] is True
    assert fila["municipio_codigo"] is None
    assert conexion.execute(text("select count(*) from app.bodegas where principal")).scalar_one() == 1


def test_una_sola_principal(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "insert into app.bodegas (codigo, nombre, principal) values ('OTRA', 'Otra', true)",
        {},
        "bodegas_una_principal",
    )
    conexion.execute(text("insert into app.bodegas (codigo, nombre) values ('OTRA', 'Otra')"))


def test_codigo_unico(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "insert into app.bodegas (codigo, nombre) values ('APARTADO', 'Copia')",
        {},
        "bodegas_codigo_key",
    )


def test_municipio_fuera_de_catalogo_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "insert into app.bodegas (codigo, nombre, municipio_codigo) values ('X', 'X', 'NO_EXISTE')",
        {},
        "foreign key",
    )


def test_touch_actualizado_en(conexion: Connection) -> None:
    conexion.execute(
        text(
            "update app.bodegas set actualizado_en = '2000-01-01', nombre = nombre where codigo = 'APARTADO'"
        )
    )
    # El trigger pisa el valor puesto a mano con now().
    anio = conexion.execute(
        text("select extract(year from actualizado_en) from app.bodegas where codigo = 'APARTADO'")
    ).scalar_one()
    assert anio > 2000


def test_migracion_idempotente(conexion: Connection) -> None:
    conexion.exec_driver_sql(MIGRACION.read_text(encoding="utf-8").replace("%", "%%"))
    conexion.exec_driver_sql(MIGRACION.read_text(encoding="utf-8").replace("%", "%%"))
    assert conexion.execute(text("select count(*) from app.bodegas")).scalar_one() >= 1
    assert (
        conexion.execute(text("select count(*) from app.bodegas where codigo = 'APARTADO'")).scalar_one() == 1
    )
    assert conexion.execute(text("select count(*) from app.bodegas where principal")).scalar_one() == 1


def test_cuenta_y_lucg_leen_la_principal(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    for org_tipo, org_id, rol in (("cuenta", cuenta, "consulta"), ("lucg", None, "bodega")):
        with _como(conexion, org_tipo, org_id, rol):
            ids = conexion.execute(text("select id from app.bodegas where principal")).scalars().all()
        assert ids == [PRINCIPAL]


def test_sin_contexto_no_se_ve(conexion: Connection) -> None:
    with _como(conexion, "", None, ""):
        assert conexion.execute(text("select count(*) from app.bodegas")).scalar_one() == 0


@pytest.mark.parametrize(
    "sql",
    [
        "insert into app.bodegas (codigo, nombre) values ('FALSA', 'Falsa')",
        "update app.bodegas set nombre = 'Cambiada'",
        "delete from app.bodegas",
    ],
)
def test_lucg_api_no_escribe_ni_siendo_interno(conexion: Connection, sql: str) -> None:
    with _como(conexion, "lucg", None, "superadministrador"):
        _debe_fallar(conexion, sql, {}, "permission denied")
