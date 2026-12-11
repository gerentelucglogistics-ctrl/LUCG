"""Migración 0020 (fase 2.5): NO_UBICADO, zona protegida y conteo de inventario (ADR-028).

D-07, D-08, D-10, D-13. Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con
rollback al final). Cada intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción
siga usable; los intentos como `lucg_api` van en `_como(...)`. La zona en la proyección se prueba en
`test_proyeccion_protegida.py`.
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

from tests.fabricas import BODEGA_PRINCIPAL

MIGRACION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261215000000_0020_clasificacion_inventario.sql"
)
HUELLA = "c" * 64
INMUTABLE = "inmutable"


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


def _cuenta(con: Connection) -> uuid.UUID:
    return _id(
        con, "insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta 0020') returning id", {}
    )


def _bulto(con: Connection, cuenta: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    envio = _id(con, "insert into app.envios (cuenta_id) values (:c) returning id", {"c": cuenta})
    bulto = _id(
        con,
        "insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :cod) returning id",
        {"e": envio, "c": cuenta, "cod": f"B-{uuid.uuid4().hex[:10]}"},
    )
    return envio, bulto


SQL_CONTEO = (
    "insert into app.conteos_inventario (bodega_id, filtro_cuenta_id, abierto_por)"
    " values (:b, :fc, gen_random_uuid()) returning id"
)
SQL_LECTURA = (
    "insert into app.conteo_lecturas (conteo_id, cuenta_id, codigo_leido, resultado, envio_id, bulto_id,"
    " leido_por) values (:k, :c, 'COD-1', :r, :e, :b, gen_random_uuid()) returning id"
)
SQL_CERRAR = (
    "update app.conteos_inventario set estado = 'CERRADO', contenido = '{\"version\": 1}'::jsonb,"
    " huella = :h, cerrado_por = gen_random_uuid(), cerrado_en = now() where id = :k"
)


def _conteo(con: Connection, filtro_cuenta: uuid.UUID | None = None) -> uuid.UUID:
    return _id(con, SQL_CONTEO, {"b": BODEGA_PRINCIPAL, "fc": filtro_cuenta})


def _conteo_cerrado(con: Connection) -> uuid.UUID:
    conteo = _conteo(con, _cuenta(con))
    con.execute(text(SQL_CERRAR), {"h": HUELLA, "k": conteo})
    return conteo


def _lectura(
    con: Connection, conteo: uuid.UUID, cuenta: uuid.UUID, envio: uuid.UUID, bulto: uuid.UUID
) -> uuid.UUID:
    return _id(con, SQL_LECTURA, {"k": conteo, "c": cuenta, "r": "IDENTIFICADO", "e": envio, "b": bulto})


def _estado(con: Connection, conteo: uuid.UUID) -> str:
    fila = con.execute(text("select estado from app.conteos_inventario where id = :k"), {"k": conteo})
    return str(fila.scalar_one())


# Migración ------------------------------------------------------------------


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    motivo = conexion.execute(
        text("select count(*) from app.motivos_bloqueo where codigo = 'NO_UBICADO'")
    ).scalar_one()
    indices = conexion.execute(
        text(
            "select count(*) from pg_indexes where indexname in ('conteo_lecturas_bulto',"
            " 'conteo_lecturas_cuenta', 'conteo_lecturas_conteo', 'conteos_uno_abierto', 'bultos_en_bodega')"
        )
    ).scalar_one()
    assert (motivo, indices) == (1, 5)


def test_no_ubicado_con_su_nombre(conexion: Connection) -> None:
    nombre = conexion.execute(
        text("select nombre from app.motivos_bloqueo where codigo = 'NO_UBICADO'")
    ).scalar_one()
    assert nombre == "No ubicado en conteo"


# Conteo: transiciones y congelado ---------------------------------------------


def test_abierto_a_cerrado_pasa(conexion: Connection) -> None:
    conteo = _conteo(conexion)
    conexion.execute(text(SQL_CERRAR), {"h": HUELLA, "k": conteo})
    assert _estado(conexion, conteo) == "CERRADO"


def test_cerrado_sin_huella_falla_por_el_check(conexion: Connection) -> None:
    conteo = _conteo(conexion)
    _debe_fallar(
        conexion,
        "update app.conteos_inventario set estado = 'CERRADO', contenido = '{}'::jsonb, cerrado_en = now()"
        " where id = :k",
        {"k": conteo},
        "conteos_inventario_cerrado_completo",
    )


def test_cerrado_a_abierto_falla(conexion: Connection) -> None:
    conteo = _conteo_cerrado(conexion)
    _debe_fallar(
        conexion,
        "update app.conteos_inventario set estado = 'ABIERTO', contenido = null, huella = null,"
        " cerrado_en = null where id = :k",
        {"k": conteo},
        "transición de conteo inválida",
    )


def test_contenido_de_un_cerrado_es_inmutable(conexion: Connection) -> None:
    conteo = _conteo_cerrado(conexion)
    _debe_fallar(
        conexion,
        "update app.conteos_inventario set contenido = '{\"version\": 2}'::jsonb where id = :k",
        {"k": conteo},
        INMUTABLE,
    )


def test_identidad_del_conteo_no_cambia(conexion: Connection) -> None:
    conteo = _conteo(conexion)
    _debe_fallar(
        conexion,
        "update app.conteos_inventario set filtro_cuenta_id = :c where id = :k",
        {"c": _cuenta(conexion), "k": conteo},
        INMUTABLE,
    )


def test_pdf_se_fija_una_sola_vez(conexion: Connection) -> None:
    conteo = _conteo_cerrado(conexion)
    fijar = "update app.conteos_inventario set pdf_ruta = :r, pdf_sha256 = :s where id = :k"
    conexion.execute(text(fijar), {"r": "conteos/1.pdf", "s": "d" * 64, "k": conteo})
    _debe_fallar(conexion, fijar, {"r": "conteos/2.pdf", "s": "d" * 64, "k": conteo}, "valor ya fijado")
    _debe_fallar(conexion, fijar, {"r": "conteos/1.pdf", "s": "e" * 64, "k": conteo}, "valor ya fijado")


def test_abierto_a_anulado_pasa_con_motivo(conexion: Connection) -> None:
    conteo = _conteo(conexion)
    anular = (
        "update app.conteos_inventario set estado = 'ANULADO', anulado_por = gen_random_uuid(),"
        " anulado_en = now(), motivo_anulacion = :m where id = :k"
    )
    _debe_fallar(conexion, anular, {"m": None, "k": conteo}, "conteos_inventario_anulado_completo")
    conexion.execute(text(anular), {"m": "Abierto por error", "k": conteo})
    assert _estado(conexion, conteo) == "ANULADO"
    _debe_fallar(conexion, SQL_CERRAR, {"h": HUELLA, "k": conteo}, "transición de conteo inválida")


def test_un_solo_conteo_abierto_por_bodega_y_filtros(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    _conteo(conexion, cuenta)
    _debe_fallar(conexion, SQL_CONTEO, {"b": BODEGA_PRINCIPAL, "fc": cuenta}, "conteos_uno_abierto")
    assert _conteo(conexion, _cuenta(conexion))


# Lecturas -------------------------------------------------------------------


def test_lectura_en_conteo_cerrado_falla(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio, bulto = _bulto(conexion, cuenta)
    conteo = _conteo_cerrado(conexion)
    _debe_fallar(
        conexion,
        SQL_LECTURA,
        {"k": conteo, "c": cuenta, "r": "IDENTIFICADO", "e": envio, "b": bulto},
        "no está abierto",
    )


def test_segunda_lectura_del_mismo_bulto_falla(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio, bulto = _bulto(conexion, cuenta)
    conteo = _conteo(conexion, cuenta)
    _lectura(conexion, conteo, cuenta, envio, bulto)
    _debe_fallar(
        conexion,
        SQL_LECTURA,
        {"k": conteo, "c": cuenta, "r": "IDENTIFICADO", "e": envio, "b": bulto},
        "conteo_lecturas_bulto",
    )


def test_identificado_exige_bulto_y_no_identificado_no(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    conteo = _conteo(conexion, cuenta)
    _debe_fallar(
        conexion,
        SQL_LECTURA,
        {"k": conteo, "c": cuenta, "r": "IDENTIFICADO", "e": None, "b": None},
        "conteo_lecturas_identificado_completo",
    )
    assert _id(conexion, SQL_LECTURA, {"k": conteo, "c": None, "r": "NO_IDENTIFICADO", "e": None, "b": None})


@pytest.mark.parametrize(
    "sql",
    [
        "update app.conteo_lecturas set codigo_leido = 'OTRO' where id = :i",
        "delete from app.conteo_lecturas where id = :i",
    ],
)
def test_lecturas_inmutables_para_lucg_api(conexion: Connection, sql: str) -> None:
    cuenta = _cuenta(conexion)
    envio, bulto = _bulto(conexion, cuenta)
    with _como(conexion):
        conteo = _conteo(conexion, cuenta)
        lectura = _lectura(conexion, conteo, cuenta, envio, bulto)
        _debe_fallar(conexion, sql, {"i": lectura}, "permission denied")


def test_lecturas_inmutables_para_postgres(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio, bulto = _bulto(conexion, cuenta)
    lectura = _lectura(conexion, _conteo(conexion, cuenta), cuenta, envio, bulto)
    _debe_fallar(conexion, "delete from app.conteo_lecturas where id = :i", {"i": lectura}, INMUTABLE)


def test_lucg_api_no_borra_conteos(conexion: Connection) -> None:
    with _como(conexion):
        conteo = _conteo(conexion)
        _debe_fallar(
            conexion, "delete from app.conteos_inventario where id = :k", {"k": conteo}, "permission denied"
        )


# RLS ------------------------------------------------------------------------


def test_rls_activa_en_las_dos_tablas(conexion: Connection) -> None:
    rls = conexion.execute(
        text(
            "select array_agg(relrowsecurity order by relname) from pg_class"
            " where oid in ('app.conteos_inventario'::regclass, 'app.conteo_lecturas'::regclass)"
        )
    ).scalar_one()
    politicas = conexion.execute(
        text(
            "select array_agg(tablename || '.' || policyname order by tablename, policyname) from pg_policies"
            " where schemaname = 'app' and tablename in ('conteos_inventario', 'conteo_lecturas')"
        )
    ).scalar_one()
    assert rls == [True, True]
    assert politicas == [
        "conteo_lecturas.interno_inserta",
        "conteo_lecturas.interno_lee",
        "conteos_inventario.interno_actualiza",
        "conteos_inventario.interno_inserta",
        "conteos_inventario.interno_lee",
    ]


def test_una_cuenta_no_lee_el_conteo(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio, bulto = _bulto(conexion, cuenta)
    _lectura(conexion, _conteo(conexion, cuenta), cuenta, envio, bulto)
    with _como(conexion, "cuenta", cuenta):
        conteos = conexion.execute(text("select count(*) from app.conteos_inventario")).scalar_one()
        lecturas = conexion.execute(text("select count(*) from app.conteo_lecturas")).scalar_one()
    assert (conteos, lecturas) == (0, 0)
