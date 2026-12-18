"""Migración 0028 (fase 3.5): conflictos de sincronización y evidencias del ítem rechazado (ADR-034).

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
    / "20261220000000_0028_conflictos_sync.sql"
)
IDENTIDAD = "la identidad del conflicto es inmutable"
RESUELTO = "el conflicto ya está resuelto"
DOCUMENTO = "el documento del receptor solo puede borrarse"
IDENTIDAD_EVIDENCIA = "la identidad de la evidencia es inmutable"

SQL_CONFLICTO = (
    "insert into app.conflictos_sync (id, item_id, cuenta_id, envio_id, bultos, tipo, motivo,"
    " repartidor_usuario_id, dispositivo_id, lote_id, hora_dispositivo, huella, payload,"
    " receptor_documento_tipo, receptor_documento) values (:id, :item, :c, :e, array[cast(:b as uuid)],"
    " 'ENTREGA', 'NO_EN_TU_HOJA', :u, 'disp-0028', :lote, now(), :huella, cast('{}' as jsonb), 'CC',"
    " '12345678') returning id"
)
SQL_APLICAR = (
    "update app.conflictos_sync set estado = 'APLICADO', resuelto_por = :u, resuelto_en = now(),"
    " motivo_resolucion = 'Confirmado con el cliente' where id = :id"
)
SQL_EVIDENCIA = (
    "insert into app.evidencias_entrega (id, cuenta_id, envio_id, entrega_id, evento_id, conflicto_id, clase,"
    " sha256, bytes, declarada_por) values (gen_random_uuid(), :c, :e, :item, :ev, :cf, 'FOTO',"
    " repeat('a', 64), 1024, :u) returning id"
)


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


@contextmanager
def _como(con: Connection, org_tipo: str = "lucg", org_id: uuid.UUID | None = None) -> Iterator[None]:
    """`lucg_api` con contexto interno (coordinador) o de una cuenta; todo se deshace al salir."""
    roles = "{coordinador}" if org_tipo == "lucg" else "{administrador}"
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
        " values (gen_random_uuid(), 'lucg', 'Usuario 0028', '{coordinador}', 'ACTIVO') returning id",
        {},
    )


def _params(con: Connection) -> dict[str, Any]:
    """Cuenta, envío y bulto propios de la prueba (como `postgres`, revertidos por la fixture) y los
    parámetros de un conflicto ABIERTO sobre ellos."""
    cuenta = _id(
        con,
        "insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta migración 0028') returning id",
        {},
    )
    envio = _id(con, "insert into app.envios (cuenta_id) values (:c) returning id", {"c": cuenta})
    bulto = _id(
        con,
        "insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :cod) returning id",
        {"e": envio, "c": cuenta, "cod": f"B0028-{uuid.uuid4().hex[:8]}"},
    )
    return {
        "id": uuid.uuid4(),
        "item": uuid.uuid4(),
        "c": cuenta,
        "e": envio,
        "b": bulto,
        "u": _usuario(con),
        "lote": uuid.uuid4(),
        "huella": "f" * 64,
    }


def _conflicto(con: Connection) -> dict[str, Any]:
    params = _params(con)
    _id(con, SQL_CONFLICTO, params)
    return params


def _fila(con: Connection, conflicto: uuid.UUID) -> Any:
    return con.execute(
        text(
            "select estado, veces, resuelto_por, receptor_documento, receptor_documento_tipo"
            " from app.conflictos_sync where id = :id"
        ),
        {"id": conflicto},
    ).one()


# Migración ---------------------------------------------------------------------


def test_cabecera_de_la_migracion() -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    for frase in (
        "0028 · fase 3.5 · ADR-034",
        "Orden de operaciones",
        "Idempotente: se puede reejecutar",
        "Este archivo no se edita una vez aplicado",
        "uuid5(usuario:ítem)",
    ):
        assert frase in sql


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    indices = conexion.execute(
        text(
            "select count(*) from pg_indexes where schemaname = 'app' and indexname in"
            " ('conflictos_sync_cuenta', 'conflictos_sync_estado', 'conflictos_sync_envio',"
            " 'conflictos_sync_hoja', 'conflictos_sync_abiertos', 'evidencias_entrega_conflicto')"
        )
    ).scalar_one()
    assert indices == 6


def test_conflicto_nace_abierto(conexion: Connection) -> None:
    params = _conflicto(conexion)
    fila = conexion.execute(
        text(
            "select estado, veces, hora_servidor, ultimo_en, resuelto_en, hoja_ruta_id"
            " from app.conflictos_sync where id = :id"
        ),
        {"id": params["id"]},
    ).one()
    assert (fila.estado, fila.veces, fila.resuelto_en, fila.hoja_ruta_id) == ("ABIERTO", 1, None, None)
    assert fila.hora_servidor is not None and fila.ultimo_en is not None


# Checks ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("asignacion", "patron"),
    [
        ("estado = 'OTRO'", "conflictos_sync_estado"),
        ("estado = 'APLICADO'", "conflictos_sync_resuelto"),
        ("estado = 'APLICADO', resuelto_en = now()", "conflictos_sync_resuelto_por"),
        ("veces = 0", "conflictos_sync_veces"),
        ("motivo_resolucion = ''", "conflictos_sync_motivo_resolucion"),
        ("motivo_resolucion = repeat('x', 501)", "conflictos_sync_motivo_resolucion"),
    ],
)
def test_checks_del_conflicto(conexion: Connection, asignacion: str, patron: str) -> None:
    params = _conflicto(conexion)
    sql = f"update app.conflictos_sync set {asignacion} where id = :id"  # noqa: S608 - lista constante
    _debe_fallar(conexion, sql, {"id": params["id"]}, patron)


def test_sin_bultos_falla(conexion: Connection) -> None:
    params = _params(conexion)
    sql = SQL_CONFLICTO.replace("array[cast(:b as uuid)]", "cast('{}' as uuid[])")
    _debe_fallar(conexion, sql, params, "conflictos_sync_bultos")


# Transiciones ------------------------------------------------------------------


@pytest.mark.parametrize(
    "asignacion",
    [
        "id = gen_random_uuid()",
        "item_id = gen_random_uuid()",
        "cuenta_id = (select id from app.cuentas where id <> cuenta_id limit 1)",
        "envio_id = (select id from app.envios where id <> envio_id limit 1)",
        "bultos = array[gen_random_uuid()]",
        "hoja_ruta_id = gen_random_uuid()",  # el trigger va antes que la llave foránea
        "tipo = 'NOVEDAD'",
        "motivo = 'SIN_HOJA'",
        "repartidor_usuario_id = (select id from app.usuarios where id <> repartidor_usuario_id limit 1)",
        "dispositivo_id = 'otro'",
        "lote_id = gen_random_uuid()",
        "hora_dispositivo = now() - interval '1 day'",
        "hora_servidor = now() - interval '1 day'",
        "huella = repeat('0', 64)",
        "payload = cast('{\"x\": 1}' as jsonb)",
    ],
)
def test_identidad_del_conflicto_es_inmutable(conexion: Connection, asignacion: str) -> None:
    params = _conflicto(conexion)
    sql = f"update app.conflictos_sync set {asignacion} where id = :id"  # noqa: S608 - lista constante
    _debe_fallar(conexion, sql, {"id": params["id"]}, IDENTIDAD)


def test_aplicar_una_sola_vez(conexion: Connection) -> None:
    params = _conflicto(conexion)
    conexion.execute(text(SQL_APLICAR), {"id": params["id"], "u": params["u"]})
    assert _fila(conexion, params["id"]).estado == "APLICADO"
    _debe_fallar(
        conexion,
        "update app.conflictos_sync set estado = 'DESCARTADO' where id = :id",
        {"id": params["id"]},
        RESUELTO,
    )
    _debe_fallar(
        conexion,
        "update app.conflictos_sync set motivo_resolucion = 'otro' where id = :id",
        {"id": params["id"]},
        RESUELTO,
    )
    _debe_fallar(
        conexion,
        "update app.conflictos_sync set estado = 'ABIERTO', resuelto_en = null, resuelto_por = null,"
        " motivo_resolucion = null where id = :id",
        {"id": params["id"]},
        RESUELTO,
    )


def test_reenvio_cuenta_aunque_este_resuelto(conexion: Connection) -> None:
    params = _conflicto(conexion)
    conexion.execute(text(SQL_APLICAR), {"id": params["id"], "u": params["u"]})
    conexion.execute(
        text("update app.conflictos_sync set veces = veces + 1, ultimo_en = now() where id = :id"),
        {"id": params["id"]},
    )
    assert _fila(conexion, params["id"]).veces == 2


def test_documento_solo_pasa_a_null(conexion: Connection) -> None:
    params = _conflicto(conexion)
    for asignacion in ("receptor_documento = '87654321'", "receptor_documento_tipo = 'CE'"):
        sql = f"update app.conflictos_sync set {asignacion} where id = :id"  # noqa: S608 - lista constante
        _debe_fallar(conexion, sql, {"id": params["id"]}, DOCUMENTO)
    conexion.execute(
        text("update app.conflictos_sync set receptor_documento = null where id = :id"), {"id": params["id"]}
    )
    _debe_fallar(
        conexion,
        "update app.conflictos_sync set receptor_documento = '12345678' where id = :id",
        {"id": params["id"]},
        DOCUMENTO,
    )


@pytest.mark.parametrize("estado", ["APLICADO", "DESCARTADO"])
def test_resolver_borra_el_documento_en_la_misma_actualizacion(conexion: Connection, estado: str) -> None:
    params = _conflicto(conexion)
    with _como(conexion):
        conexion.execute(
            text(
                "update app.conflictos_sync set estado = :estado, resuelto_por = :u, resuelto_en = now(),"
                " motivo_resolucion = 'Revisado', receptor_documento = null, receptor_documento_tipo = null"
                " where id = :id"
            ),
            {"id": params["id"], "u": params["u"], "estado": estado},
        )
        fila = _fila(conexion, params["id"])
    assert (fila.estado, fila.receptor_documento, fila.receptor_documento_tipo) == (estado, None, None)


# Permisos de lucg_api y RLS ------------------------------------------------------


def test_lucg_api_interno_inserta_lee_y_cuenta_reenvios(conexion: Connection) -> None:
    params = _params(conexion)
    with _como(conexion):
        _id(conexion, SQL_CONFLICTO, params)
        conexion.execute(
            text(
                "insert into app.conflictos_sync (id, item_id, cuenta_id, envio_id, bultos, tipo, motivo,"
                " repartidor_usuario_id, dispositivo_id, lote_id, hora_dispositivo, huella, payload)"
                " values (:id, :item, :c, :e, array[cast(:b as uuid)], 'ENTREGA', 'NO_EN_TU_HOJA', :u,"
                " 'disp-0028', :lote, now(), :huella, cast('{}' as jsonb)) on conflict (id) do update set"
                " veces = app.conflictos_sync.veces + 1, ultimo_en = now()"
            ),
            params,
        )
        veces = _fila(conexion, params["id"]).veces
    assert veces == 2


def test_lucg_api_no_borra_conflictos(conexion: Connection) -> None:
    params = _conflicto(conexion)
    with _como(conexion):
        _debe_fallar(
            conexion,
            "delete from app.conflictos_sync where id = :id",
            {"id": params["id"]},
            "permission denied",
        )


@pytest.mark.parametrize("asignacion", ["envio_id = envio_id", "motivo = 'SIN_HOJA'", "payload = payload"])
def test_lucg_api_no_actualiza_la_identidad(conexion: Connection, asignacion: str) -> None:
    params = _conflicto(conexion)
    sql = f"update app.conflictos_sync set {asignacion} where id = :id"  # noqa: S608 - lista constante
    with _como(conexion):
        _debe_fallar(conexion, sql, {"id": params["id"]}, "permission denied")


def test_rls_activa(conexion: Connection) -> None:
    rls = conexion.execute(
        text(
            "select relrowsecurity from pg_class c join pg_namespace n on n.oid = c.relnamespace"
            " where n.nspname = 'app' and c.relname = 'conflictos_sync'"
        )
    ).scalar_one()
    assert rls is True


def test_una_cuenta_no_lee_conflictos_ni_los_propios(conexion: Connection) -> None:
    params = _conflicto(conexion)
    with _como(conexion, "cuenta", params["c"]):
        visibles = conexion.execute(text("select count(*) from app.conflictos_sync")).scalar_one()
    assert visibles == 0


def test_una_cuenta_no_registra_conflictos(conexion: Connection) -> None:
    params = _params(conexion)
    with _como(conexion, "cuenta", params["c"]):
        _debe_fallar(conexion, SQL_CONFLICTO, params, "row-level security")


# Evidencias del ítem rechazado (D-09) ---------------------------------------------


def test_evento_id_es_nullable(conexion: Connection) -> None:
    nulo = conexion.execute(
        text(
            "select is_nullable from information_schema.columns where table_schema = 'app'"
            " and table_name = 'evidencias_entrega' and column_name = 'evento_id'"
        )
    ).scalar_one()
    assert nulo == "YES"


def test_evidencia_declarada_contra_el_conflicto(conexion: Connection) -> None:
    params = _conflicto(conexion)
    with _como(conexion):
        evidencia = _id(conexion, SQL_EVIDENCIA, params | {"ev": None, "cf": params["id"]})
        conflicto = conexion.execute(
            text("select conflicto_id from app.evidencias_entrega where id = :id"), {"id": evidencia}
        ).scalar_one()
    assert conflicto == params["id"]


def test_evidencia_sin_evento_ni_conflicto_falla(conexion: Connection) -> None:
    params = _params(conexion)
    _debe_fallar(conexion, SQL_EVIDENCIA, params | {"ev": None, "cf": None}, "evidencias_entrega_origen")


def test_conflicto_de_la_evidencia_es_inmutable(conexion: Connection) -> None:
    params = _conflicto(conexion)
    evidencia = _id(conexion, SQL_EVIDENCIA, params | {"ev": None, "cf": params["id"]})
    otro = _params(conexion)
    _id(conexion, SQL_CONFLICTO, otro)
    _debe_fallar(
        conexion,
        "update app.evidencias_entrega set conflicto_id = :cf where id = :id",
        {"id": evidencia, "cf": otro["id"]},
        IDENTIDAD_EVIDENCIA,
    )
