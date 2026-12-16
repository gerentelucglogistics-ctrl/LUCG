"""Migración 0022 (fase 3.2): teléfonos del repartidor (D-01, D-02, ADR-030).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final). Cada intento
que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga usable; los intentos como
`lucg_api` van en `_como(...)`.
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
    Path(__file__).resolve().parents[3] / "supabase" / "migrations" / "20261217000000_0022_dispositivos.sql"
)
TRANSICION = "transición de teléfono inválida"
IDENTIDAD = "inmutable|DEFAULT"
REVOCACION_FIJA = "la revocación ya registrada no se cambia"
TABLAS_INTERNAS = ("dispositivos_repartidor",)

SQL_TELEFONO = (
    "insert into app.dispositivos_repartidor (usuario_id, dispositivo_id, sesion_id)"
    " values (:u, :d, :s) returning id"
)
SQL_REVOCAR = (
    "update app.dispositivos_repartidor set estado = 'REVOCADO', revocado_en = now(),"
    " revocado_por = :p, motivo_revocacion = 'COORDINADOR' where id = :t"
)


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


@contextmanager
def _como(con: Connection, org_tipo: str = "lucg", org_id: uuid.UUID | None = None) -> Iterator[None]:
    """`lucg_api` con contexto interno (coordinador) o de una cuenta; todo se deshace al salir."""
    roles = "{coordinador}" if org_tipo == "lucg" else "{}"
    sp = con.begin_nested()
    try:
        con.execute(text("set local role lucg_api"))
        con.execute(
            text("select app.set_contexto(:t, :o, cast(:r as text[]))"),
            {"t": org_tipo, "o": org_id, "r": roles},
        )
        yield
    finally:
        sp.rollback()
        con.execute(text("reset role"))


def _id(con: Connection, sql: str, params: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(str(con.execute(text(sql), params).scalar_one()))


def _usuario(con: Connection) -> uuid.UUID:
    return _id(
        con,
        "insert into app.usuarios (id, org_tipo, nombre, roles, estado)"
        " values (gen_random_uuid(), 'lucg', 'Repartidor 0022', '{repartidor}', 'ACTIVO') returning id",
        {},
    )


def _telefono(
    con: Connection, usuario: uuid.UUID | None = None, *, sesion: uuid.UUID | None = None
) -> uuid.UUID:
    params = {"u": usuario or _usuario(con), "d": f"disp-{uuid.uuid4().hex[:8]}", "s": sesion or uuid.uuid4()}
    return _id(con, SQL_TELEFONO, params)


def _revocado(con: Connection) -> uuid.UUID:
    telefono = _telefono(con)
    con.execute(text(SQL_REVOCAR), {"t": telefono, "p": _usuario(con)})
    return telefono


def _estado(con: Connection, telefono: uuid.UUID) -> str:
    fila = con.execute(text("select estado from app.dispositivos_repartidor where id = :t"), {"t": telefono})
    return str(fila.scalar_one())


# Migración ---------------------------------------------------------------------


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    indices = conexion.execute(
        text(
            "select count(*) from pg_indexes where schemaname = 'app'"
            " and indexname in ('dispositivos_un_activo', 'dispositivos_sesion')"
        )
    ).scalar_one()
    assert indices == 2


def test_telefono_nace_activo(conexion: Connection) -> None:
    telefono = _telefono(conexion)
    fila = conexion.execute(
        text("select estado, instalada, revocado_en from app.dispositivos_repartidor where id = :t"),
        {"t": telefono},
    ).one()
    assert (fila.estado, fila.instalada, fila.revocado_en) == ("ACTIVO", False, None)


# Unicidades --------------------------------------------------------------------


def test_dos_activos_del_mismo_usuario_fallan(conexion: Connection) -> None:
    usuario = _usuario(conexion)
    _telefono(conexion, usuario)
    _debe_fallar(
        conexion,
        SQL_TELEFONO,
        {"u": usuario, "d": "disp-otro", "s": uuid.uuid4()},
        "dispositivos_un_activo",
    )


def test_activo_nuevo_tras_revocar_pasa(conexion: Connection) -> None:
    usuario = _usuario(conexion)
    viejo = _telefono(conexion, usuario)
    conexion.execute(text(SQL_REVOCAR), {"t": viejo, "p": usuario})
    assert _estado(conexion, _telefono(conexion, usuario)) == "ACTIVO"


def test_misma_sesion_en_dos_filas_falla(conexion: Connection) -> None:
    sesion = uuid.uuid4()
    usuario = _usuario(conexion)
    telefono = _telefono(conexion, usuario, sesion=sesion)
    conexion.execute(text(SQL_REVOCAR), {"t": telefono, "p": usuario})
    _debe_fallar(
        conexion,
        SQL_TELEFONO,
        {"u": usuario, "d": "disp-otro", "s": sesion},
        "dispositivos_sesion",
    )


@pytest.mark.parametrize("dispositivo_id", ["", "x" * 101])
def test_dispositivo_id_fuera_de_rango_falla(conexion: Connection, dispositivo_id: str) -> None:
    _debe_fallar(
        conexion,
        SQL_TELEFONO,
        {"u": _usuario(conexion), "d": dispositivo_id, "s": uuid.uuid4()},
        "dispositivos_repartidor_dispositivo_id_check",
    )


def test_modelo_de_mas_de_80_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "update app.dispositivos_repartidor set modelo = :m where id = :t",
        {"m": "m" * 81, "t": _telefono(conexion)},
        "dispositivos_repartidor_modelo_check",
    )


# Transiciones ------------------------------------------------------------------


def test_revocar_sin_revocado_en_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "update app.dispositivos_repartidor set estado = 'REVOCADO' where id = :t",
        {"t": _telefono(conexion)},
        "dispositivos_revocacion",
    )


def test_activo_a_revocado_pasa(conexion: Connection) -> None:
    assert _estado(conexion, _revocado(conexion)) == "REVOCADO"


def test_revocado_a_activo_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "update app.dispositivos_repartidor set estado = 'ACTIVO', revocado_en = null where id = :t",
        {"t": _revocado(conexion)},
        TRANSICION,
    )


@pytest.mark.parametrize(
    "asignacion",
    [
        "usuario_id = (select id from app.usuarios where id <> usuario_id limit 1)",
        "dispositivo_id = 'disp-cambiado'",
        "sesion_id = gen_random_uuid()",
        "registrado_en = now() - interval '1 day'",
        "id = gen_random_uuid()",
    ],
)
def test_identidad_del_telefono_es_inmutable(conexion: Connection, asignacion: str) -> None:
    telefono = _telefono(conexion)
    _usuario(conexion)  # al menos otro usuario para el caso usuario_id
    sql = f"update app.dispositivos_repartidor set {asignacion} where id = :t"  # noqa: S608 - lista constante
    _debe_fallar(conexion, sql, {"t": telefono}, IDENTIDAD)


@pytest.mark.parametrize(
    "asignacion",
    [
        "revocado_en = now() + interval '1 hour'",
        "revocado_por = (select id from app.usuarios where id <> revocado_por limit 1)",
        "motivo_revocacion = 'REEMPLAZADO'",
    ],
)
def test_revocacion_registrada_no_cambia(conexion: Connection, asignacion: str) -> None:
    telefono = _revocado(conexion)
    sql = f"update app.dispositivos_repartidor set {asignacion} where id = :t"  # noqa: S608 - lista constante
    _debe_fallar(conexion, sql, {"t": telefono}, REVOCACION_FIJA)


def test_ultima_sincronizacion_libre_en_revocado(conexion: Connection) -> None:
    telefono = _revocado(conexion)
    conexion.execute(
        text("update app.dispositivos_repartidor set ultima_sincronizacion_en = now() where id = :t"),
        {"t": telefono},
    )
    conexion.execute(
        text(
            "update app.dispositivos_repartidor set ultima_sincronizacion_en = now() + interval '1 minute'"
            " where id = :t"
        ),
        {"t": telefono},
    )
    fila = conexion.execute(
        text("select ultima_sincronizacion_en from app.dispositivos_repartidor where id = :t"), {"t": telefono}
    )
    assert fila.scalar_one() is not None


# Permisos de lucg_api y RLS ------------------------------------------------------


def test_lucg_api_interno_registra_lee_y_revoca(conexion: Connection) -> None:
    usuario = _usuario(conexion)
    with _como(conexion):
        telefono = _telefono(conexion, usuario)
        conexion.execute(text(SQL_REVOCAR), {"t": telefono, "p": usuario})
        assert _estado(conexion, telefono) == "REVOCADO"


def test_lucg_api_no_borra_telefonos(conexion: Connection) -> None:
    telefono = _telefono(conexion)
    with _como(conexion):
        _debe_fallar(
            conexion,
            "delete from app.dispositivos_repartidor where id = :t",
            {"t": telefono},
            "permission denied",
        )


def test_rls_activa(conexion: Connection) -> None:
    rls = conexion.execute(
        text(
            "select relrowsecurity from pg_class c join pg_namespace n on n.oid = c.relnamespace"
            " where n.nspname = 'app' and c.relname = 'dispositivos_repartidor'"
        )
    ).scalar_one()
    assert rls is True


def test_una_cuenta_no_lee_telefonos(conexion: Connection) -> None:
    _telefono(conexion)
    cuenta = _id(
        conexion, "insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta 0022') returning id", {}
    )
    with _como(conexion, "cuenta", cuenta):
        conteos = tuple(
            conexion.execute(text(f"select count(*) from app.{tabla}")).scalar_one()  # noqa: S608 - constante
            for tabla in TABLAS_INTERNAS
        )
    assert conteos == (0,)


def test_una_cuenta_no_registra_telefonos(conexion: Connection) -> None:
    usuario = _usuario(conexion)
    cuenta = _id(
        conexion, "insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta 0022b') returning id", {}
    )
    with _como(conexion, "cuenta", cuenta):
        _debe_fallar(
            conexion,
            SQL_TELEFONO,
            {"u": usuario, "d": "disp-externo", "s": uuid.uuid4()},
            "row-level security",
        )
