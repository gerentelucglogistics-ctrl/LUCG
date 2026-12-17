"""Migración 0024 (fase 3.3): evidencias de entrega (D-08, D-20, ADR-031).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final). Cada
intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga usable; los intentos
como `lucg_api` van en `_como(...)`.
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
    / "20261218000100_0024_evidencias_entrega.sql"
)
IDENTIDAD = "la identidad de la evidencia es inmutable"
SUBIDA_FIJA = "la subida ya registrada no se cambia"
SHA = "a" * 64

SQL_EVIDENCIA = (
    "insert into app.evidencias_entrega (id, cuenta_id, envio_id, entrega_id, evento_id, clase, sha256,"
    " bytes, declarada_por) values (:id, :c, :e, :en, :ev, :clase, :sha, :bytes, :u) returning id"
)
SQL_SUBIR = "update app.evidencias_entrega set subida_en = now(), subida_por = :u where id = :id"


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


@contextmanager
def _como(con: Connection, org_tipo: str = "lucg", org_id: uuid.UUID | None = None) -> Iterator[None]:
    """`lucg_api` con contexto interno (repartidor) o de una cuenta; todo se deshace al salir."""
    roles = "{repartidor}" if org_tipo == "lucg" else "{administrador}"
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
        " values (gen_random_uuid(), 'lucg', 'Repartidor 0024', '{repartidor}', 'ACTIVO') returning id",
        {},
    )


def _params(con: Connection, **cambios: Any) -> dict[str, Any]:
    """Cuenta, envío y evento propios de la prueba (como `postgres`, revertidos por la fixture), y los
    parámetros de una evidencia declarada sobre ellos."""
    cuenta = _id(
        con,
        "insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta migración 0024') returning id",
        {},
    )
    envio = _id(con, "insert into app.envios (cuenta_id) values (:c) returning id", {"c": cuenta})
    evento = _id(
        con,
        "insert into app.eventos (id, envio_id, cuenta_id, tipo, actor_tipo, hora_servidor, payload)"
        " values (gen_random_uuid(), :e, :c, 'IMILE_ENTREGA', 'CONECTOR', now(), '{}') returning id",
        {"e": envio, "c": cuenta},
    )
    params: dict[str, Any] = {
        "id": uuid.uuid4(),
        "c": cuenta,
        "e": envio,
        "en": uuid.uuid4(),
        "ev": evento,
        "clase": "FOTO",
        "sha": SHA,
        "bytes": 1024,
        "u": _usuario(con),
    }
    return params | cambios


def _evidencia(con: Connection, **cambios: Any) -> uuid.UUID:
    return _id(con, SQL_EVIDENCIA, _params(con, **cambios))


# Migración ---------------------------------------------------------------------


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    indices = conexion.execute(
        text(
            "select count(*) from pg_indexes where schemaname = 'app' and indexname in"
            " ('evidencias_entrega_cuenta', 'evidencias_entrega_envio', 'evidencias_entrega_entrega',"
            " 'evidencias_entrega_pendientes')"
        )
    ).scalar_one()
    assert indices == 4


def test_evidencia_nace_pendiente(conexion: Connection) -> None:
    evidencia = _evidencia(conexion)
    fila = conexion.execute(
        text("select subida_en, subida_por, declarada_en from app.evidencias_entrega where id = :id"),
        {"id": evidencia},
    ).one()
    assert (fila.subida_en, fila.subida_por) == (None, None)
    assert fila.declarada_en is not None


# Checks ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cambio", "patron"),
    [
        ({"clase": "VIDEO"}, "evidencias_entrega_clase_check"),
        ({"sha": "A" * 64}, "evidencias_entrega_sha256_check"),
        ({"sha": "a" * 63}, "evidencias_entrega_sha256_check"),
        ({"bytes": 0}, "evidencias_entrega_bytes_check"),
        ({"bytes": 524289}, "evidencias_entrega_bytes_check"),
    ],
)
def test_valores_fuera_de_rango_fallan(conexion: Connection, cambio: dict[str, Any], patron: str) -> None:
    _debe_fallar(conexion, SQL_EVIDENCIA, _params(conexion, **cambio), patron)


def test_bytes_en_el_tope_pasa(conexion: Connection) -> None:
    assert _evidencia(conexion, bytes=524288, clase="FIRMA")


def test_subida_sin_usuario_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "update app.evidencias_entrega set subida_en = now() where id = :id",
        {"id": _evidencia(conexion)},
        "evidencias_entrega_subida",
    )


# Transiciones ------------------------------------------------------------------


def test_subida_una_sola_vez(conexion: Connection) -> None:
    evidencia = _evidencia(conexion)
    usuario = _usuario(conexion)
    conexion.execute(text(SQL_SUBIR), {"id": evidencia, "u": usuario})
    # now() es fijo en la transacción: la segunda subida cambia la hora a propósito.
    _debe_fallar(
        conexion,
        "update app.evidencias_entrega set subida_en = now() + interval '1 minute' where id = :id",
        {"id": evidencia},
        SUBIDA_FIJA,
    )
    _debe_fallar(conexion, SQL_SUBIR, {"id": evidencia, "u": _usuario(conexion)}, SUBIDA_FIJA)
    _debe_fallar(
        conexion,
        "update app.evidencias_entrega set subida_en = null, subida_por = null where id = :id",
        {"id": evidencia},
        SUBIDA_FIJA,
    )


@pytest.mark.parametrize(
    "asignacion",
    [
        "id = gen_random_uuid()",
        "cuenta_id = (select id from app.cuentas where id <> cuenta_id limit 1)",
        "envio_id = (select id from app.envios where id <> envio_id limit 1)",
        "entrega_id = gen_random_uuid()",
        "evento_id = (select id from app.eventos where id <> evento_id limit 1)",
        "clase = 'FIRMA'",
        "sha256 = repeat('b', 64)",
        "bytes = 2048",
        "declarada_por = (select id from app.usuarios where id <> declarada_por limit 1)",
        "declarada_en = now() - interval '1 day'",
    ],
)
def test_identidad_de_la_evidencia_es_inmutable(conexion: Connection, asignacion: str) -> None:
    evidencia = _evidencia(conexion)
    sql = f"update app.evidencias_entrega set {asignacion} where id = :id"  # noqa: S608 - lista constante
    _debe_fallar(conexion, sql, {"id": evidencia}, IDENTIDAD)


# Permisos de lucg_api y RLS ------------------------------------------------------


def test_lucg_api_interno_declara_lee_y_sube(conexion: Connection) -> None:
    params = _params(conexion)
    with _como(conexion):
        evidencia = _id(conexion, SQL_EVIDENCIA, params)
        conexion.execute(text(SQL_SUBIR), {"id": evidencia, "u": params["u"]})
        fila = conexion.execute(
            text("select subida_por from app.evidencias_entrega where id = :id"), {"id": evidencia}
        ).scalar_one()
    assert fila == params["u"]


def test_lucg_api_no_borra_evidencias(conexion: Connection) -> None:
    evidencia = _evidencia(conexion)
    with _como(conexion):
        _debe_fallar(
            conexion,
            "delete from app.evidencias_entrega where id = :id",
            {"id": evidencia},
            "permission denied",
        )


@pytest.mark.parametrize("asignacion", ["sha256 = repeat('b', 64)", "envio_id = envio_id", "bytes = 1"])
def test_lucg_api_no_actualiza_la_identidad(conexion: Connection, asignacion: str) -> None:
    evidencia = _evidencia(conexion)
    sql = f"update app.evidencias_entrega set {asignacion} where id = :id"  # noqa: S608 - lista constante
    with _como(conexion):
        _debe_fallar(conexion, sql, {"id": evidencia}, "permission denied")


def test_rls_activa(conexion: Connection) -> None:
    rls = conexion.execute(
        text(
            "select relrowsecurity from pg_class c join pg_namespace n on n.oid = c.relnamespace"
            " where n.nspname = 'app' and c.relname = 'evidencias_entrega'"
        )
    ).scalar_one()
    assert rls is True


def test_una_cuenta_no_lee_evidencias_ni_las_propias(conexion: Connection) -> None:
    params = _params(conexion)
    _id(conexion, SQL_EVIDENCIA, params)
    with _como(conexion, "cuenta", params["c"]):
        visibles = conexion.execute(text("select count(*) from app.evidencias_entrega")).scalar_one()
    assert visibles == 0


def test_una_cuenta_no_declara_evidencias(conexion: Connection) -> None:
    params = _params(conexion)
    with _como(conexion, "cuenta", params["c"]):
        _debe_fallar(conexion, SQL_EVIDENCIA, params, "row-level security")
