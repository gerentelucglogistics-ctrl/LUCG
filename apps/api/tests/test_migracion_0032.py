"""Migración 0032 (fase 4.4): tablas del cruce contra los archivos de IMILE, su catálogo de causas, la
inmutabilidad y la RLS (ADR-038).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final). Cada
intento que debe fallar va en un SAVEPOINT (`begin_nested`); los intentos como `lucg_api` van en `_como(...)`.
"""

# Los nombres de tabla de los f-strings salen de las constantes de este módulo.
# ruff: noqa: S608
import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection

from tests.test_migracion_0029 import _como, _cuenta, _debe_fallar, _id

MIGRACION = Path(__file__).resolve().parents[3] / "supabase" / "migrations" / "20261228000000_0032_cruce.sql"
#: De solo inserción: el trigger `app.cruce_inmutable()` y sin UPDATE ni DELETE para `lucg_api`.
INMUTABLES = (
    "cruce_archivos",
    "cruce_hechos",
    "cruce_mediciones",
    "cruce_diferencias",
    "cruce_causas",
    "cruce_inicios",
    "cruce_errores_corregidos",
    "cruce_logros",
)
TABLAS = (*INMUTABLES, "cruce_revisiones")
DENEGADO = "permission denied"
NOTA = "Nota de prueba suficiente"

SQL_IMPORTACION = (
    "insert into app.importaciones (cuenta_id, tipo, sha256, ruta_storage, origen)"
    " values (:c, 'ENTREGAS', :sha, 'importaciones/cruce.xlsx', 'CLI') returning id"
)
SQL_ARCHIVO = (
    "insert into app.cruce_archivos (cuenta_id, importacion_id, intento, tipo, sha256, cargado_en, error)"
    " values (:c, :imp, :intento, 'ENTREGAS', :sha, now(), :error) returning id"
)
SQL_HECHO = (
    "insert into app.cruce_hechos (cuenta_id, archivo_id, tipo, guia, hora, dia)"
    " values (:c, :a, 'ENTREGAS', 'GUIA-PRUEBA', '2026-12-20 15:00+00', '2026-12-20') returning id"
)
SQL_MEDICION = (
    "insert into app.cruce_mediciones (cuenta_id, dia, numero, huella, motivo, resultado, contenido,"
    " diferencias) values (:c, '2026-12-20', :numero, :sha, :motivo, :resultado, cast('{}' as jsonb), 1)"
    " returning id"
)
SQL_DIFERENCIA = (
    "insert into app.cruce_diferencias (cuenta_id, medicion_id, dia, guia, concepto, situacion, envio_id,"
    " valor_archivo, valor_plataforma, valor_propio) values (:c, :m, '2026-12-20', 'GUIA-PRUEBA',"
    " :concepto, :situacion, :e, cast(:va as jsonb), cast(:vp as jsonb), cast(:vo as jsonb)) returning id"
)
SQL_CAUSA = (
    "insert into app.cruce_causas (cuenta_id, dia, guia, concepto, situacion, causa, nota,"
    " motivo_correccion, reemplaza_id, medicion_id, lote_id, actor_id) values (:c, '2026-12-20', :guia,"
    " 'ENTREGAS', 'APP_SIN_ARCHIVO', :causa, :nota, :motivo_correccion, :reemplaza, :m, gen_random_uuid(),"
    " :u) returning id"
)
SQL_INICIO = (
    "insert into app.cruce_inicios (cuenta_id, dia, motivo, actor_id)"
    " values (:c, '2026-12-01', :motivo_inicio, :u) returning id"
)
SQL_CORREGIDO = (
    "insert into app.cruce_errores_corregidos (cuenta_id, dia, nota, actor_id)"
    " values (:c, '2026-12-20', :nota, :u) returning id"
)
SQL_LOGRO = (
    "insert into app.cruce_logros (cuenta_id, completado_el, inicio)"
    " values (:c, '2026-12-20', '2026-12-01') returning id"
)
SQL_REVISION = (
    "insert into app.cruce_revisiones (cuenta_id, dia, marca) values (:c, '2026-12-20', 'm1') returning id"
)


def _base(con: Connection) -> dict[str, Any]:
    """Cuenta, envío, usuario e importación propios de la prueba, con los parámetros por defecto."""
    cuenta = _cuenta(con)
    usuario = uuid.uuid4()
    con.execute(
        text(
            "insert into app.usuarios (id, org_tipo, nombre, roles, estado)"
            " values (:u, 'lucg', 'Usuario de prueba', '{coordinador}', 'ACTIVO')"
        ),
        {"u": usuario},
    )
    p: dict[str, Any] = {"c": cuenta, "u": usuario, "sha": "a" * 64, "intento": 1, "error": None}
    p["e"] = _id(con, "insert into app.envios (cuenta_id) values (:c) returning id", p)
    p["imp"] = _id(con, SQL_IMPORTACION, p)
    p |= {"numero": 1, "motivo": "PRIMERA", "resultado": "POR_EXPLICAR"}
    p |= {"concepto": "ENTREGAS", "situacion": "APP_SIN_ARCHIVO", "guia": "GUIA-PRUEBA"}
    p |= {"va": None, "vp": '[{"estado": "ENTREGADO"}]', "vo": "[]"}
    p |= {"causa": "ARCHIVO_TARDIO", "nota": NOTA, "motivo_correccion": None, "reemplaza": None}
    p |= {"motivo_inicio": None}
    return p


def _sembrado(con: Connection) -> dict[str, Any]:
    """Una fila en cada tabla del cruce, todas de la misma cuenta."""
    p = _base(con)
    p["a"] = _id(con, SQL_ARCHIVO, p)
    p["m"] = _id(con, SQL_MEDICION, p)
    p["causa_id"] = _id(con, SQL_CAUSA, p)
    for sql in (SQL_HECHO, SQL_DIFERENCIA, SQL_INICIO, SQL_CORREGIDO, SQL_LOGRO, SQL_REVISION):
        _id(con, sql, p)
    return p


def _correr_migracion(con: Connection) -> None:
    con.exec_driver_sql(MIGRACION.read_text(encoding="utf-8").replace("%", "%%"))  # psycopg: % es marcador


# Migración ---------------------------------------------------------------------


def test_cabecera_de_la_migracion() -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    for frase in (
        "0032 · Fase 4.4 · ADR-038",
        "Orden de operaciones",
        "Idempotente: se puede reejecutar",
        "Este archivo no se edita una vez aplicado",
    ):
        assert frase in sql


def test_migracion_idempotente_y_no_pisa_el_nombre(conexion: Connection) -> None:
    _sembrado(conexion)  # con filas: índices, triggers y políticas se vuelven a crear sobre datos
    conexion.execute(text("update app.causas_cruce set nombre = 'Editado' where codigo = 'OTRA'"))
    _correr_migracion(conexion)
    _correr_migracion(conexion)
    nombre = conexion.execute(text("select nombre from app.causas_cruce where codigo = 'OTRA'")).scalar_one()
    assert nombre == "Editado"


def test_catalogo_de_causas(conexion: Connection) -> None:
    filas = conexion.execute(text("select codigo, activo from app.causas_cruce order by orden"))
    assert [tuple(f) for f in filas] == [
        ("ARCHIVO_TARDIO", True),
        ("REGISTRO_TARDIO", True),
        ("ERROR_OPERACION", True),
        ("ERROR_IMILE", True),
        ("ERROR_PLATAFORMA", True),
        ("OTRA", True),
    ]


# Causas y notas ----------------------------------------------------------------


def test_una_sola_causa_inicial_por_llave(conexion: Connection) -> None:
    p = _sembrado(conexion)
    _debe_fallar(conexion, SQL_CAUSA, p, "cruce_causas_una_inicial")
    assert _id(conexion, SQL_CAUSA, p | {"guia": "OTRA-GUIA"})


def test_la_correccion_exige_motivo_y_es_unica(conexion: Connection) -> None:
    p = _sembrado(conexion)
    correccion = p | {"reemplaza": p["causa_id"], "causa": "ERROR_IMILE"}
    _debe_fallar(conexion, SQL_CAUSA, correccion, "cruce_causas_correccion_con_motivo")
    motivo = {"motivo_correccion": "Se revisó con la cuenta"}
    _debe_fallar(conexion, SQL_CAUSA, p | motivo | {"guia": "X"}, "cruce_causas_correccion_con_motivo")
    assert _id(conexion, SQL_CAUSA, correccion | motivo)
    _debe_fallar(conexion, SQL_CAUSA, correccion | motivo, "cruce_causas_reemplaza_id_key")


def test_la_correccion_es_de_la_misma_llave(conexion: Connection) -> None:
    p = _sembrado(conexion) | {"motivo_correccion": "Se revisó con la cuenta"}
    otra = p | {"reemplaza": p["causa_id"], "guia": "OTRA-GUIA"}
    _debe_fallar(conexion, SQL_CAUSA, otra, "cruce_causas_reemplaza")


@pytest.mark.parametrize(
    ("sql", "campo"),
    [
        (SQL_CAUSA, "nota"),
        (SQL_CAUSA, "motivo_correccion"),
        (SQL_INICIO, "motivo_inicio"),
        (SQL_CORREGIDO, "nota"),
    ],
    ids=["causa", "correccion", "inicio", "corregido"],
)
def test_textos_de_10_a_1000(conexion: Connection, sql: str, campo: str) -> None:
    p = _sembrado(conexion) | {"guia": "OTRA-GUIA"}
    if campo == "motivo_correccion":
        p |= {"reemplaza": p["causa_id"], "guia": "GUIA-PRUEBA"}
    _debe_fallar(conexion, sql, p | {campo: "x" * 9}, "check constraint")
    _debe_fallar(conexion, sql, p | {campo: "x" * 1001}, "check constraint")
    assert _id(conexion, sql, p | {campo: "x" * 10})


def test_causa_desconocida(conexion: Connection) -> None:
    p = _sembrado(conexion) | {"guia": "OTRA-GUIA", "causa": "INVENTADA"}
    _debe_fallar(conexion, SQL_CAUSA, p, "foreign key")


# Mediciones y diferencias ------------------------------------------------------


@pytest.mark.parametrize(
    ("campo", "sql"),
    [("resultado", SQL_MEDICION), ("motivo", SQL_MEDICION), ("situacion", SQL_DIFERENCIA)],
)
def test_codigos_desconocidos(conexion: Connection, campo: str, sql: str) -> None:
    p = _sembrado(conexion) | {"numero": 2}
    _debe_fallar(conexion, sql, p | {campo: "INVENTADO"}, "check constraint")


@pytest.mark.parametrize("campo", ["va", "vp", "vo"])
@pytest.mark.parametrize("valor", ['{"a": 1}', '"texto"', "null"], ids=["objeto", "texto", "null-json"])
def test_un_valor_es_nulo_o_una_lista(conexion: Connection, campo: str, valor: str) -> None:
    p = _sembrado(conexion) | {"concepto": "LLEGADAS"}
    _debe_fallar(conexion, SQL_DIFERENCIA, p | {campo: valor}, "cruce_diferencias_valores_en_lista")
    assert _id(conexion, SQL_DIFERENCIA, p)


def test_una_diferencia_por_guia_concepto_y_situacion(conexion: Connection) -> None:
    p = _sembrado(conexion)
    _debe_fallar(conexion, SQL_DIFERENCIA, p, "cruce_diferencias_una_por_medicion")


def test_la_diferencia_no_cruza_de_cuenta(conexion: Connection) -> None:
    p = _sembrado(conexion)
    ajena = p | {"c": _cuenta(conexion), "e": None, "concepto": "LLEGADAS"}
    _debe_fallar(conexion, SQL_DIFERENCIA, ajena, "cruce_diferencias_medicion")


def test_el_hecho_no_cruza_de_cuenta(conexion: Connection) -> None:
    p = _base(conexion)
    p["a"] = _id(conexion, SQL_ARCHIVO, p)
    _debe_fallar(conexion, SQL_HECHO, p | {"c": _cuenta(conexion)}, "cruce_hechos_archivo")
    assert _id(conexion, SQL_HECHO, p)
    _debe_fallar(conexion, SQL_HECHO, p, "cruce_hechos_uno")


def test_un_solo_logro_por_cuenta(conexion: Connection) -> None:
    p = _sembrado(conexion)
    _debe_fallar(conexion, SQL_LOGRO, p, "cruce_logros_cuenta_id_key")


# Archivos ----------------------------------------------------------------------


def test_un_original_no_encontrado_admite_otro_intento(conexion: Connection) -> None:
    p = _base(conexion)
    _id(conexion, SQL_ARCHIVO, p | {"error": "ORIGINAL_NO_ENCONTRADO"})
    _id(conexion, SQL_ARCHIVO, p | {"intento": 2, "error": "ORIGINAL_NO_ENCONTRADO"})
    assert _id(conexion, SQL_ARCHIVO, p | {"intento": 3})


@pytest.mark.parametrize("error", [None, "SHA256_NO_COINCIDE", "LIBRO_ILEGIBLE", "DEMASIADAS_FILAS"], ids=str)
def test_cualquier_otro_resultado_es_definitivo(conexion: Connection, error: str | None) -> None:
    p = _base(conexion) | {"error": error}
    _id(conexion, SQL_ARCHIVO, p)
    _debe_fallar(conexion, SQL_ARCHIVO, p | {"intento": 2, "error": None}, "cruce_archivos_uno_definitivo")


def test_archivo_con_error_desconocido_o_intento_cero(conexion: Connection) -> None:
    p = _base(conexion)
    _debe_fallar(conexion, SQL_ARCHIVO, p | {"error": "INVENTADO"}, "check constraint")
    _debe_fallar(conexion, SQL_ARCHIVO, p | {"intento": 0}, "check constraint")


# Inmutabilidad y privilegios ---------------------------------------------------


@pytest.mark.parametrize("tabla", INMUTABLES)
def test_el_historial_no_cambia_ni_se_borra(conexion: Connection, tabla: str) -> None:
    p = _sembrado(conexion)
    for sql in (
        f"update app.{tabla} set cuenta_id = cuenta_id where cuenta_id = :c",
        f"delete from app.{tabla} where cuenta_id = :c",
    ):
        _debe_fallar(conexion, sql, p, f"app.{tabla} es inmutable")  # como postgres: el trigger (P0001)
        with _como(conexion):
            _debe_fallar(conexion, sql, p, DENEGADO)


def test_la_marca_de_revision_se_actualiza_y_no_se_borra(conexion: Connection) -> None:
    p = _sembrado(conexion)
    with _como(conexion):
        cambio = text("update app.cruce_revisiones set marca = 'm2' where cuenta_id = :c")
        assert conexion.execute(cambio, p).rowcount == 1
        _debe_fallar(conexion, "delete from app.cruce_revisiones where cuenta_id = :c", p, DENEGADO)


def test_lucg_api_registra_el_cruce_y_solo_lee_el_catalogo(conexion: Connection) -> None:
    p = _base(conexion)
    with _como(conexion):
        p["a"] = _id(conexion, SQL_ARCHIVO, p)
        p["m"] = _id(conexion, SQL_MEDICION, p)
        for sql in (SQL_HECHO, SQL_DIFERENCIA, SQL_CAUSA, SQL_INICIO, SQL_CORREGIDO, SQL_LOGRO, SQL_REVISION):
            assert _id(conexion, sql, p)
        for sql in (
            "insert into app.causas_cruce (codigo, nombre, orden) values ('NUEVA', 'Nueva', 9)",
            "update app.causas_cruce set nombre = 'Otro'",
            "delete from app.causas_cruce",
        ):
            _debe_fallar(conexion, sql, {}, DENEGADO)


# RLS ---------------------------------------------------------------------------


@pytest.mark.parametrize("tabla", [*TABLAS, "causas_cruce"])
def test_una_cuenta_no_ve_ninguna_tabla_del_cruce(conexion: Connection, tabla: str) -> None:
    p = _sembrado(conexion)
    sql = text(f"select count(*) from app.{tabla}")
    with _como(conexion):
        assert conexion.execute(sql).scalar_one() > 0
    with _como(conexion, "cuenta", p["c"]):
        assert conexion.execute(sql).scalar_one() == 0


def test_una_cuenta_no_escribe_el_cruce(conexion: Connection) -> None:
    p = _sembrado(conexion) | {"numero": 2}
    with _como(conexion, "cuenta", p["c"]):
        _debe_fallar(conexion, SQL_MEDICION, p, "row-level security")
        _debe_fallar(conexion, SQL_INICIO, p, "row-level security")
