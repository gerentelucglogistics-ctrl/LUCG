"""Migración 0019 (fase 2.4): relación de captura, sobrante con envío, guía-posición y auditoría de impresión.

D-02, D-03, D-06, D-07. Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con
rollback al final). Cada intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción
siga usable; los intentos como `lucg_api` van en `_como_coordinador(...)`.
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
    / "20261214000000_0019_captura_etiquetas.sql"
)
HUELLA = "b" * 64


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


@contextmanager
def _como_coordinador(con: Connection) -> Iterator[None]:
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


def _cuenta(con: Connection) -> uuid.UUID:
    return _id(
        con, "insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta 0019') returning id", {}
    )


def _envio(con: Connection, cuenta: uuid.UUID) -> uuid.UUID:
    return _id(con, "insert into app.envios (cuenta_id) values (:c) returning id", {"c": cuenta})


def _bulto(con: Connection, envio: uuid.UUID, cuenta: uuid.UUID, codigo: str) -> uuid.UUID:
    return _id(
        con,
        "insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :cod) returning id",
        {"e": envio, "c": cuenta, "cod": codigo},
    )


SQL_ARCHIVO = (
    "insert into app.relaciones (cuenta_id, nombre_archivo, sha256, formato, ruta_original, fecha_anunciada,"
    " estado, creado_por) values (:c, 'llegada.xlsx', :h, 'XLSX', 'relaciones/x.xlsx', current_date,"
    " 'ABIERTA', gen_random_uuid()) returning id"
)
SQL_CAPTURA = (
    "insert into app.relaciones (cuenta_id, origen, sha256, fecha_anunciada, estado, creado_por)"
    " values (:c, 'CAPTURA', :h, current_date, :estado, gen_random_uuid()) returning id"
)


def _relacion_archivo(con: Connection, cuenta: uuid.UUID) -> uuid.UUID:
    return _id(con, SQL_ARCHIVO, {"c": cuenta, "h": HUELLA})


def _relacion_captura(con: Connection, cuenta: uuid.UUID, estado: str = "ABIERTA") -> uuid.UUID:
    return _id(con, SQL_CAPTURA, {"c": cuenta, "h": None, "estado": estado})


def _relacion_bulto(
    con: Connection, relacion: uuid.UUID, cuenta: uuid.UUID, envio: uuid.UUID, bulto: uuid.UUID, posicion: int
) -> None:
    con.execute(
        text(
            "insert into app.relacion_bultos (relacion_id, cuenta_id, envio_id, bulto_id, posicion,"
            " codigo_propio) values (:r, :c, :e, :b, :p, false)"
        ),
        {"r": relacion, "c": cuenta, "e": envio, "b": bulto, "p": posicion},
    )


def _novedad(con: Connection, cuenta: uuid.UUID, relacion: uuid.UUID) -> uuid.UUID:
    return _id(
        con,
        "insert into app.recepcion_novedades (cuenta_id, relacion_id, tipo, codigo_leido, registrado_por,"
        " registrado_en) values (:c, :r, 'SOBRANTE', 'SOBRA-1', gen_random_uuid(), now()) returning id",
        {"c": cuenta, "r": relacion},
    )


SQL_IMPRESION = (
    "insert into app.impresiones_etiqueta (cuenta_id, envio_id, bulto_ids, motivo, lote, impreso_por)"
    " values (:c, :e, cast(:b as uuid[]), :m, gen_random_uuid(), gen_random_uuid()) returning id"
)


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    restricciones = conexion.execute(
        text(
            "select count(*) from pg_constraint where conname in ('relacion_bultos_envio_posicion_key',"
            " 'relaciones_archivo_por_origen', 'relaciones_captura_estado', 'relaciones_origen_valido')"
        )
    ).scalar_one()
    indice = conexion.execute(
        text("select count(*) from pg_indexes where indexname = 'relaciones_captura_abierta'")
    ).scalar_one()
    assert (restricciones, indice) == (4, 1)


def test_origen_por_defecto_es_archivo(conexion: Connection) -> None:
    relacion = _relacion_archivo(conexion, _cuenta(conexion))
    origen = conexion.execute(
        text("select origen from app.relaciones where id = :i"), {"i": relacion}
    ).scalar_one()
    assert origen == "ARCHIVO"


def test_archivo_y_captura_segun_origen(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    _debe_fallar(conexion, SQL_ARCHIVO, {"c": cuenta, "h": None}, "relaciones_archivo_por_origen")
    _debe_fallar(
        conexion,
        SQL_CAPTURA,
        {"c": cuenta, "h": HUELLA, "estado": "ABIERTA"},
        "relaciones_archivo_por_origen",
    )
    _debe_fallar(
        conexion, SQL_CAPTURA, {"c": cuenta, "h": None, "estado": "IMPORTANDO"}, "relaciones_captura_estado"
    )
    _debe_fallar(
        conexion, SQL_CAPTURA, {"c": cuenta, "h": None, "estado": "FALLIDA"}, "relaciones_captura_estado"
    )
    _debe_fallar(
        conexion,
        "insert into app.relaciones (cuenta_id, origen, fecha_anunciada, estado, creado_por)"
        " values (:c, 'OTRO', current_date, 'ABIERTA', gen_random_uuid())",
        {"c": cuenta},
        "relaciones_origen_valido",
    )
    assert _relacion_captura(conexion, cuenta)


def test_una_sola_captura_abierta_por_cuenta(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    _relacion_captura(conexion, cuenta, "CERRADA")
    _relacion_captura(conexion, cuenta)
    _debe_fallar(
        conexion,
        SQL_CAPTURA,
        {"c": cuenta, "h": None, "estado": "EN_RECEPCION"},
        "relaciones_captura_abierta",
    )
    assert _relacion_captura(conexion, _cuenta(conexion))


def test_guia_y_posicion_identifican_un_bulto(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio = _envio(conexion, cuenta)
    relacion = _relacion_archivo(conexion, cuenta)
    _relacion_bulto(conexion, relacion, cuenta, envio, _bulto(conexion, envio, cuenta, "B-1"), 1)
    otro = _bulto(conexion, envio, cuenta, "B-2")
    with pytest.raises(DBAPIError, match="relacion_bultos_envio_posicion_key"), conexion.begin_nested():
        _relacion_bulto(conexion, relacion, cuenta, envio, otro, 1)
    _relacion_bulto(conexion, relacion, cuenta, envio, otro, 2)
    anunciados = conexion.execute(
        text("select bool_and(anunciado) from app.relacion_bultos where envio_id = :e"), {"e": envio}
    ).scalar_one()
    assert anunciados is True


def test_envio_de_la_novedad_se_fija_una_sola_vez(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    novedad = _novedad(conexion, cuenta, _relacion_captura(conexion, cuenta))
    e1, e2 = _envio(conexion, cuenta), _envio(conexion, cuenta)
    actualizar = "update app.recepcion_novedades set envio_id = :e where id = :n"
    conexion.execute(text(actualizar), {"e": e1, "n": novedad})
    _debe_fallar(conexion, actualizar, {"e": e2, "n": novedad}, "NOVEDAD_ENVIO_INMUTABLE")
    _debe_fallar(conexion, actualizar, {"e": None, "n": novedad}, "NOVEDAD_ENVIO_INMUTABLE")
    conexion.execute(text(actualizar), {"e": e1, "n": novedad})  # mismo valor: no cambia nada


def test_impresiones_etiqueta_valida_bultos_y_motivo(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio = _envio(conexion, cuenta)
    bultos = "{" + str(_bulto(conexion, envio, cuenta, "B-1")) + "}"
    assert _id(conexion, SQL_IMPRESION, {"c": cuenta, "e": envio, "b": bultos, "m": "PRIMERA"})
    _debe_fallar(conexion, SQL_IMPRESION, {"c": cuenta, "e": envio, "b": "{}", "m": "PRIMERA"}, "bulto_ids")
    _debe_fallar(conexion, SQL_IMPRESION, {"c": cuenta, "e": envio, "b": bultos, "m": "OTRO"}, "motivo")


def test_impresiones_etiqueta_inmutable_para_lucg_api(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio = _envio(conexion, cuenta)
    bultos = "{" + str(_bulto(conexion, envio, cuenta, "B-1")) + "}"
    with _como_coordinador(conexion):
        impresion = _id(conexion, SQL_IMPRESION, {"c": cuenta, "e": envio, "b": bultos, "m": "REIMPRESION"})
        _debe_fallar(
            conexion,
            "update app.impresiones_etiqueta set motivo = 'A_PEDIDO' where id = :i",
            {"i": impresion},
            "permission denied",
        )
        _debe_fallar(
            conexion,
            "delete from app.impresiones_etiqueta where id = :i",
            {"i": impresion},
            "permission denied",
        )


def test_impresiones_etiqueta_con_rls_y_tres_politicas(conexion: Connection) -> None:
    rls = conexion.execute(
        text("select relrowsecurity from pg_class where oid = 'app.impresiones_etiqueta'::regclass")
    ).scalar_one()
    politicas = conexion.execute(
        text(
            "select array_agg(policyname order by policyname) from pg_policies"
            " where schemaname = 'app' and tablename = 'impresiones_etiqueta'"
        )
    ).scalar_one()
    assert rls is True
    assert politicas == ["cuenta_lee", "interno_inserta", "interno_lee"]
