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

from tests.fabricas import (
    BODEGA_PRINCIPAL,
    crear_actor,
    crear_bodega,
    crear_cuenta,
    crear_repartidor,
    sesion_en,
)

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


# --- fábricas de actores (tests/fabricas.py) -----------------------------------------------------------


def test_bodega_principal_de_las_fabricas_es_la_sembrada() -> None:
    assert BODEGA_PRINCIPAL == PRINCIPAL


def test_crear_bodega_inactiva(conexion: Connection) -> None:
    with sesion_en(conexion) as s:
        bodega = crear_bodega(s, codigo="OTRA", activo=False)
        fila = s.execute(
            text("select codigo, activo, principal from app.bodegas where id = :i"), {"i": bodega}
        ).one()
    assert tuple(fila) == ("OTRA", False, False)
    assert bodega != PRINCIPAL


def test_crear_repartidor_una_ficha_por_usuario(conexion: Connection) -> None:
    with sesion_en(conexion) as s:
        usuario = crear_actor(s, "bodega")
        ficha = crear_repartidor(s, usuario, activo=False)
        fila = s.execute(
            text("select usuario_id, activo, vinculacion from app.repartidores where id = :i"), {"i": ficha}
        ).one()
        assert tuple(fila) == (usuario, False, "POR_ENTREGA")
        with pytest.raises(DBAPIError, match="repartidores_usuario_unico"), s.begin_nested():
            crear_repartidor(s, usuario)


def test_crear_actor_por_rol(conexion: Connection) -> None:
    with sesion_en(conexion) as s:
        cuenta = crear_cuenta(s)
        repartidor = crear_actor(s, "repartidor")
        bodega = crear_actor(s, "bodega")
        inactivo = crear_actor(s, "repartidor", ficha_activa=False)
        admin = crear_actor(s, "administrador", cuenta_id=cuenta)
        with pytest.raises(ValueError, match="cuenta_id"):
            crear_actor(s, "operador")
        with pytest.raises(ValueError, match="catálogo"):
            crear_actor(s, "inventado")
        ids = [repartidor, bodega, inactivo, admin]
        usuarios = {
            f.id: (f.org_tipo, f.cuenta_id, list(f.roles), f.estado)
            for f in s.execute(
                text("select id, org_tipo, cuenta_id, roles, estado from app.usuarios where id = any(:i)"),
                {"i": ids},
            )
        }
        fichas = {
            f.usuario_id: f.activo
            for f in s.execute(
                text("select usuario_id, activo from app.repartidores where usuario_id = any(:i)"), {"i": ids}
            )
        }
    assert usuarios[repartidor] == ("lucg", None, ["repartidor"], "ACTIVO")
    assert usuarios[bodega] == ("lucg", None, ["bodega"], "ACTIVO")
    assert usuarios[admin] == ("cuenta", cuenta, ["administrador"], "ACTIVO")
    assert fichas == {repartidor: True, inactivo: False}
