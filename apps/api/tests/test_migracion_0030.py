"""Migración 0030 (fase 4.2): reporte diario, listas de facturables y su correo (ADR-036).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final). Cada
intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga usable; los intentos
como `lucg_api` van en `_como(...)`.
"""

import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

from tests.test_migracion_0029 import SQL_LOTE, _acta, _como, _cuenta, _debe_fallar, _id

MIGRACION = (
    Path(__file__).resolve().parents[3] / "supabase" / "migrations" / "20261226000000_0030_reportes.sql"
)
TABLAS = ("reportes_diarios", "reporte_diario_eventos", "listas_facturables", "lista_facturable_envios")
INMUTABLES = TABLAS[1:]
CONGELADO = "el reporte emitido no se modifica"
FIJADO = "valor ya fijado"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

SQL_REPORTE = (
    "insert into app.reportes_diarios (cuenta_id, dia, contenido, huella, totales, con_contenido,"
    " datos_hasta, datos_incompletos) values (:c, :dia, cast('{}' as jsonb), repeat('a', 64),"
    " cast('{}' as jsonb), :con, now(), false) returning id"
)
SQL_EVENTO_INFORMADO = (
    "insert into app.reporte_diario_eventos (evento_id, reporte_id, cuenta_id) values (:ev, :r, :c)"
)
SQL_LISTA = (
    "insert into app.listas_facturables (cuenta_id, periodo, evento_facturable, contenido, huella,"
    " confirmada_por) values (:c, :per, 'ENTREGADO', cast('{}' as jsonb), repeat('b', 64), :u) returning id"
)
SQL_RENGLON = (
    "insert into app.lista_facturable_envios (lista_id, cuenta_id, envio_id, clase, hecho_en)"
    " values (:l, :c, :e, :clase, now()) returning id"
)
SQL_NOTIFICACION = (
    "insert into app.notificaciones (cuenta_id, acta_id, lote_devolucion_id, reporte_diario_id)"
    " values (:c, :a, :l, :r) returning id"
)


def _base(con: Connection) -> dict[str, Any]:
    """Cuenta, envío, evento y usuario propios de la prueba (como `postgres`, revertidos por la fixture)."""
    cuenta = _cuenta(con)
    usuario = uuid.uuid4()
    con.execute(
        text(
            "insert into app.usuarios (id, org_tipo, nombre, roles, estado)"
            " values (:u, 'lucg', 'Usuario de prueba', '{coordinador}', 'ACTIVO')"
        ),
        {"u": usuario},
    )
    envio = _id(con, "insert into app.envios (cuenta_id) values (:c) returning id", {"c": cuenta})
    p: dict[str, Any] = {"c": cuenta, "u": usuario, "e": envio, "dia": "2026-12-20", "con": True}
    p |= {"per": "2026-12", "clase": "FACTURABLE"}
    p["ev"] = _evento(con, p)
    return p


def _evento(con: Connection, p: dict[str, Any]) -> uuid.UUID:
    return _id(
        con,
        "insert into app.eventos (id, envio_id, cuenta_id, tipo, actor_tipo, hora_servidor, payload)"
        " values (gen_random_uuid(), :e, :c, 'IMILE_ENTREGA', 'CONECTOR', now(), '{}') returning id",
        p,
    )


def _sembrado(con: Connection) -> dict[str, Any]:
    """Una fila en cada tabla nueva: reporte (`r`), su evento informado, lista (`l`) y renglón (`n`)."""
    p = _base(con)
    p["r"] = _id(con, SQL_REPORTE, p)
    con.execute(text(SQL_EVENTO_INFORMADO), p)
    p["l"] = _id(con, SQL_LISTA, p)
    p["n"] = _id(con, SQL_RENGLON, p)
    return p


def _cambiar_reporte(asignacion: str) -> str:
    return f"update app.reportes_diarios set {asignacion} where id = :r"  # noqa: S608 - lista constante


# Migración ---------------------------------------------------------------------


def test_cabecera_de_la_migracion() -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    for frase in (
        "0030 · Fase 4.2 · ADR-036",
        "Orden de operaciones",
        "Idempotente: se puede reejecutar",
        "Este archivo no se edita una vez aplicado",
    ):
        assert frase in sql


def test_migracion_idempotente(conexion: Connection) -> None:
    _sembrado(conexion)  # con filas: el check y los índices se vuelven a crear sobre datos
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)


def test_bucket_privado_de_reportes(conexion: Connection) -> None:
    fila = conexion.execute(
        text("select public, file_size_limit, allowed_mime_types from storage.buckets where id = 'reportes'")
    ).one()
    assert tuple(fila) == (False, 10485760, [XLSX])
    politicas = conexion.execute(
        text(
            "select count(*) from pg_policies where schemaname = 'storage' and tablename = 'objects'"
            " and coalesce(qual, '') || coalesce(with_check, '') like '%reportes%'"
        )
    ).scalar_one()
    assert politicas == 0


# Reporte diario ----------------------------------------------------------------


def test_un_reporte_por_cuenta_y_dia(conexion: Connection) -> None:
    p = _base(conexion)
    _id(conexion, SQL_REPORTE, p)
    _debe_fallar(conexion, SQL_REPORTE, p, "reportes_diarios_uno_por_dia")
    assert _id(conexion, SQL_REPORTE, p | {"dia": "2026-12-21"})
    assert _id(conexion, SQL_REPORTE, _base(conexion))  # otra cuenta, mismo día


@pytest.mark.parametrize(
    "asignacion",
    [
        "contenido = cast('{\"x\": 1}' as jsonb)",
        "huella = repeat('c', 64)",
        "dia = dia + 1",
        "totales = cast('{\"x\": 1}' as jsonb)",
        "datos_hasta = datos_hasta - interval '1 hour'",
        "datos_incompletos = true",
        "con_contenido = false",
        "emitido_en = emitido_en - interval '1 hour'",
        "cuenta_id = gen_random_uuid()",
        "creado_en = creado_en - interval '1 hour'",
    ],
)
def test_el_reporte_emitido_no_cambia(conexion: Connection, asignacion: str) -> None:
    p = _sembrado(conexion)
    with pytest.raises(DBAPIError, match=CONGELADO) as error, conexion.begin_nested():
        conexion.execute(text(_cambiar_reporte(asignacion)), p)
    assert getattr(error.value.orig, "sqlstate", None) == "P0001"


def test_el_reporte_emitido_no_se_borra(conexion: Connection) -> None:
    p = _base(conexion)
    p["r"] = _id(conexion, SQL_REPORTE, p)  # sin eventos informados: lo impide el trigger, no la FK
    sql = "delete from app.reportes_diarios where id = :r"
    _debe_fallar(conexion, sql, p, CONGELADO)
    with _como(conexion):
        _debe_fallar(conexion, sql, p, "permission denied")


@pytest.mark.parametrize(
    ("fijar", "cambios"),
    [
        (
            "xlsx_ruta = 'reportes/1.xlsx', xlsx_sha256 = repeat('d', 64)",
            ["xlsx_ruta = 'reportes/2.xlsx'", "xlsx_sha256 = repeat('e', 64)", "xlsx_ruta = null"],
        ),
        (
            "reconteo = cast('{}' as jsonb), reconteo_en = now()",
            ["reconteo = cast('{\"x\": 1}' as jsonb)", "reconteo_en = now() + interval '1 hour'"],
        ),
    ],
    ids=["excel", "reconteo"],
)
def test_excel_y_reconteo_se_fijan_una_vez(conexion: Connection, fijar: str, cambios: list[str]) -> None:
    p = _sembrado(conexion)
    with _como(conexion):
        conexion.execute(text(_cambiar_reporte(fijar)), p)
        for asignacion in cambios:
            _debe_fallar(conexion, _cambiar_reporte(asignacion), p, FIJADO)


@pytest.mark.parametrize(
    ("asignacion", "patron"),
    [
        ("xlsx_ruta = 'x.xlsx'", "reportes_diarios_xlsx_completo"),
        ("xlsx_sha256 = repeat('d', 64)", "reportes_diarios_xlsx_completo"),
        ("xlsx_ruta = 'x.xlsx', xlsx_sha256 = 'corta'", "xlsx_sha256"),
        ("reconteo = cast('{}' as jsonb)", "reportes_diarios_reconteo_completo"),
        ("reconteo_en = now()", "reportes_diarios_reconteo_completo"),
    ],
)
def test_checks_de_lo_que_se_escribe_despues(conexion: Connection, asignacion: str, patron: str) -> None:
    p = _sembrado(conexion)
    _debe_fallar(conexion, _cambiar_reporte(asignacion), p, patron)


def test_un_reporte_sin_contenido_no_admite_excel(conexion: Connection) -> None:
    p = _base(conexion)
    p["r"] = _id(conexion, SQL_REPORTE, p | {"con": False})
    sql = _cambiar_reporte("xlsx_ruta = 'x.xlsx', xlsx_sha256 = repeat('d', 64)")
    _debe_fallar(conexion, sql, p, "reportes_diarios_xlsx_con_contenido")


def test_un_evento_se_informa_una_vez(conexion: Connection) -> None:
    p = _sembrado(conexion)
    _debe_fallar(conexion, SQL_EVENTO_INFORMADO, p, "reporte_diario_eventos_pkey")
    otro = _id(conexion, SQL_REPORTE, p | {"dia": "2026-12-21"})
    _debe_fallar(conexion, SQL_EVENTO_INFORMADO, p | {"r": otro}, "reporte_diario_eventos_pkey")


# Listas de facturables ---------------------------------------------------------


def test_una_lista_por_cuenta_y_periodo(conexion: Connection) -> None:
    p = _sembrado(conexion)
    _debe_fallar(conexion, SQL_LISTA, p, "listas_facturables_una_por_periodo")
    assert _id(conexion, SQL_LISTA, p | {"per": "2027-01"})
    assert _id(conexion, SQL_LISTA, _base(conexion))  # otra cuenta, mismo periodo


@pytest.mark.parametrize("periodo", ["2026-13", "2026-00", "1999-12", "2026-1", "2026-12-01"])
def test_el_periodo_es_un_mes(conexion: Connection, periodo: str) -> None:
    _debe_fallar(conexion, SQL_LISTA, _base(conexion) | {"per": periodo}, "listas_facturables_periodo")


def test_un_envio_entra_como_facturable_en_una_sola_lista(conexion: Connection) -> None:
    p = _sembrado(conexion)
    otra = p | {"l": _id(conexion, SQL_LISTA, p | {"per": "2027-01"})}
    _debe_fallar(conexion, SQL_RENGLON, otra, "lista_facturable_envios_una_vez")
    assert _id(conexion, SQL_RENGLON, otra | {"clase": "DEVUELTO"})


def test_la_clase_del_renglon_es_facturable_o_devuelto(conexion: Connection) -> None:
    p = _sembrado(conexion)
    _debe_fallar(conexion, SQL_RENGLON, p | {"clase": "PREFACTURADO"}, "lista_facturable_envios_clase")


@pytest.mark.parametrize(
    ("sql", "patron"),
    [
        (SQL_EVENTO_INFORMADO, "reporte_diario_eventos_reporte"),
        (SQL_RENGLON, "lista_facturable_envios_lista"),
    ],
    ids=["reporte", "lista"],
)
def test_el_renglon_es_de_la_cuenta_de_su_documento(conexion: Connection, sql: str, patron: str) -> None:
    p = _sembrado(conexion)
    otra = _base(conexion)
    _debe_fallar(conexion, sql, p | {"c": otra["c"], "e": otra["e"], "ev": otra["ev"]}, patron)


@pytest.mark.parametrize("tabla", INMUTABLES)
def test_eventos_informados_listas_y_renglones_son_inmutables(conexion: Connection, tabla: str) -> None:
    p = _sembrado(conexion)
    for sql in (
        f"update app.{tabla} set cuenta_id = cuenta_id where cuenta_id = :c",  # noqa: S608 - lista constante
        f"delete from app.{tabla} where cuenta_id = :c",  # noqa: S608 - lista constante
    ):
        _debe_fallar(conexion, sql, p, f"app.{tabla} es inmutable")
        with _como(conexion):
            _debe_fallar(conexion, sql, p, "permission denied")


def test_lucg_api_no_actualiza_el_contenido_del_reporte(conexion: Connection) -> None:
    p = _sembrado(conexion)
    with _como(conexion):
        _debe_fallar(conexion, _cambiar_reporte("contenido = contenido"), p, "permission denied")


def test_lucg_api_emite_y_confirma(conexion: Connection) -> None:
    p = _base(conexion)
    with _como(conexion):
        p["r"] = _id(conexion, SQL_REPORTE, p)
        conexion.execute(text(SQL_EVENTO_INFORMADO), p)
        p["l"] = _id(conexion, SQL_LISTA, p)
        _id(conexion, SQL_RENGLON, p)
        conexion.execute(text("select 1 from app.reportes_diarios where id = :r for update"), p)
        _id(conexion, SQL_NOTIFICACION, p | {"a": None, "l": None})


# Notificaciones ----------------------------------------------------------------


def _origenes(con: Connection, p: dict[str, Any]) -> dict[str, uuid.UUID]:
    """Los tres orígenes posibles de un correo: acta (`a`), lote (`l`) y reporte (`r`)."""
    lote = _id(con, SQL_LOTE, p)
    return {"a": _acta(con, p), "l": lote, "r": _id(con, SQL_REPORTE, p)}


def _solo(p: dict[str, Any], origenes: dict[str, uuid.UUID], *claves: str) -> dict[str, Any]:
    return p | {k: (v if k in claves else None) for k, v in origenes.items()}


def test_la_notificacion_tiene_exactamente_un_origen(conexion: Connection) -> None:
    p = _base(conexion)
    origenes = _origenes(conexion, p)
    with _como(conexion):
        for clave in origenes:
            assert _id(conexion, SQL_NOTIFICACION, _solo(p, origenes, clave))
        for claves in ((), ("a", "r"), ("l", "r"), ("a", "l", "r")):
            _debe_fallar(conexion, SQL_NOTIFICACION, _solo(p, origenes, *claves), "notificaciones_origen")


# RLS ---------------------------------------------------------------------------


@pytest.mark.parametrize("tabla", TABLAS)
def test_una_cuenta_no_ve_las_tablas_de_reportes(conexion: Connection, tabla: str) -> None:
    p = _sembrado(conexion)
    sql = text(f"select count(*) from app.{tabla} where cuenta_id = :c")  # noqa: S608 - lista constante
    with _como(conexion):
        assert conexion.execute(sql, p).scalar_one() == 1
    with _como(conexion, "cuenta", p["c"]):
        assert conexion.execute(sql, p).scalar_one() == 0


def test_una_cuenta_no_ve_los_correos_de_reporte(conexion: Connection) -> None:
    p = _base(conexion)
    origenes = _origenes(conexion, p)
    ids = {k: _id(conexion, SQL_NOTIFICACION, _solo(p, origenes, k)) for k in origenes}
    with _como(conexion, "cuenta", p["c"]):
        visibles = conexion.execute(text("select id from app.notificaciones where cuenta_id = :c"), p).all()
    assert [uuid.UUID(str(f.id)) for f in visibles] == [ids["a"]]


def test_una_cuenta_no_escribe_reportes_ni_listas(conexion: Connection) -> None:
    p = _base(conexion)
    with _como(conexion, "cuenta", p["c"]):
        _debe_fallar(conexion, SQL_REPORTE, p, "row-level security")
        _debe_fallar(conexion, SQL_LISTA, p, "row-level security")
