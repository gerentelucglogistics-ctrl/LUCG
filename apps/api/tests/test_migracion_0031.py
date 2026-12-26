"""Migración 0031 (fase 4.3): PQR, su historial inmutable y los plazos de datos personales (ADR-037).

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

from tests.test_migracion_0029 import _como, _cuenta, _debe_fallar, _id

MIGRACION = Path(__file__).resolve().parents[3] / "supabase" / "migrations" / "20261227000000_0031_pqr.sql"
TABLAS = ("pqr", "pqr_movimientos")
DENEGADO = "permission denied"

SQL_PQR = (
    "insert into app.pqr (clase, motivo_reclamo, valor_declarado, cuenta_id, envio_id, descripcion, nombre,"
    " relacion, telefono, correo, canal, recibida_en, inicio_plazo, plazo_habiles, vence_en, registrado_por)"
    " values (:clase, :motivo, :valor, :c, :e, 'Descripción de prueba', 'Persona de prueba', 'DESTINATARIO',"
    " :tel, :correo, 'TELEFONO', '2026-12-21', '2026-12-22', 15, '2027-01-14', :u) returning id"
)
SQL_MOVIMIENTO = (
    "insert into app.pqr_movimientos (pqr_id, cuenta_id, tipo, archivo_ruta, archivo_sha256, archivo_mime,"
    " actor_id) values (:p, :c, :tipo, :ruta, :sha, :mime, :u) returning id"
)
ARCHIVO = {"ruta": "pqr/x/respuesta.pdf", "sha": "a" * 64, "mime": "application/pdf"}
SIN_ARCHIVO: dict[str, Any] = {"ruta": None, "sha": None, "mime": None}


def _base(con: Connection) -> dict[str, Any]:
    """Cuenta, envío y usuario propios de la prueba; los parámetros de una PETICION sin envío ni cuenta."""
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
    p: dict[str, Any] = {"cuenta": cuenta, "envio": envio, "u": usuario, "c": None, "e": None}
    p |= {"clase": "PETICION", "motivo": None, "valor": None, "tel": "3000000000", "correo": None}
    p |= {"tipo": "REGISTRO"} | SIN_ARCHIVO
    return p


def _reclamo(p: dict[str, Any], motivo: str = "PERDIDA") -> dict[str, Any]:
    return p | {"clase": "RECLAMO", "motivo": motivo, "c": p["cuenta"], "e": p["envio"]}


def _sembrado(con: Connection) -> dict[str, Any]:
    """Una PQR de la cuenta (`p`), otra sin cuenta (`sin`) y un movimiento de cada una (`m`, `m_sin`)."""
    p = _base(con)
    p["sin"] = _id(con, SQL_PQR, p)
    p["m_sin"] = _id(con, SQL_MOVIMIENTO, p | {"p": p["sin"]})
    p |= {"c": p["cuenta"], "e": p["envio"]}
    p["p"] = _id(con, SQL_PQR, p)
    p["m"] = _id(con, SQL_MOVIMIENTO, p)
    return p


def _cambiar(asignacion: str) -> str:
    return f"update app.pqr set {asignacion} where id = :p"  # noqa: S608 - lista constante


# Migración ---------------------------------------------------------------------


def test_cabecera_de_la_migracion() -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    for frase in (
        "0031 · Fase 4.3 · ADR-037",
        "Orden de operaciones",
        "Idempotente: se puede reejecutar",
        "Este archivo no se edita una vez aplicado",
    ):
        assert frase in sql


def test_migracion_idempotente(conexion: Connection) -> None:
    _sembrado(conexion)  # con filas: los índices y triggers se vuelven a crear sobre datos
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)


def test_parametros_de_datos_personales(conexion: Connection) -> None:
    consulta = text(
        "select clave, valor from app.parametros"
        " where clave like 'datos\\_%\\_plazo\\_habiles' order by clave"
    )
    assert [tuple(f) for f in conexion.execute(consulta)] == [
        ("datos_consulta_plazo_habiles", 10),
        ("datos_reclamo_plazo_habiles", 15),
    ]
    conexion.execute(
        text("update app.parametros set valor = '8' where clave = 'datos_consulta_plazo_habiles'")
    )
    conexion.exec_driver_sql(MIGRACION.read_text(encoding="utf-8").replace("%", "%%"))
    assert [f.valor for f in conexion.execute(consulta)] == [8, 15]


def test_indice_de_fecha_limite_completo(conexion: Connection) -> None:
    definicion = conexion.execute(
        text(
            "select indexdef from pg_indexes where schemaname = 'app'"
            " and indexname = 'envios_fecha_limite_completo'"
        )
    ).scalar_one()
    assert "(fecha_limite)" in definicion and "WHERE" not in definicion


# Checks de la PQR --------------------------------------------------------------


def test_un_reclamo_exige_envio(conexion: Connection) -> None:
    p = _reclamo(_base(conexion))
    _debe_fallar(conexion, SQL_PQR, p | {"e": None}, "pqr_reclamo_con_envio")
    assert _id(conexion, SQL_PQR, p)


@pytest.mark.parametrize("clase", ["PETICION", "QUEJA", "CONSULTA_DATOS", "RECLAMO_DATOS"])
def test_las_otras_clases_entran_sin_envio_ni_cuenta(conexion: Connection, clase: str) -> None:
    assert _id(conexion, SQL_PQR, _base(conexion) | {"clase": clase})


def test_con_envio_hay_cuenta(conexion: Connection) -> None:
    p = _base(conexion)
    _debe_fallar(conexion, SQL_PQR, p | {"e": p["envio"]}, "pqr_envio_con_cuenta")


def test_el_motivo_es_solo_y_siempre_del_reclamo(conexion: Connection) -> None:
    p = _base(conexion)
    _debe_fallar(conexion, SQL_PQR, _reclamo(p) | {"motivo": None}, "pqr_motivo_solo_en_reclamo")
    _debe_fallar(conexion, SQL_PQR, p | {"motivo": "PERDIDA"}, "pqr_motivo_solo_en_reclamo")


@pytest.mark.parametrize(
    "cambios",
    [{"motivo": "PERDIDA", "valor": -1}, {"motivo": "OTRO", "valor": 1000}],
    ids=["negativo", "motivo-otro"],
)
def test_valor_declarado_invalido(conexion: Connection, cambios: dict[str, Any]) -> None:
    p = _reclamo(_base(conexion)) | cambios
    _debe_fallar(conexion, SQL_PQR, p, "pqr_valor_declarado")


def test_valor_declarado_solo_en_perdida_o_dano(conexion: Connection) -> None:
    p = _base(conexion)
    _debe_fallar(conexion, SQL_PQR, p | {"valor": 1000}, "pqr_valor_declarado")
    assert _id(conexion, SQL_PQR, _reclamo(p, "DANO") | {"valor": 0})


def test_hace_falta_telefono_o_correo(conexion: Connection) -> None:
    p = _base(conexion) | {"tel": None}
    _debe_fallar(conexion, SQL_PQR, p, "pqr_contacto")
    assert _id(conexion, SQL_PQR, p | {"correo": "persona@example.com"})


@pytest.mark.parametrize(
    "asignacion", ["estado = 'CERRADA'", "cerrada_en = now()", "estado = 'REABIERTA', cerrada_en = now()"]
)
def test_cerrada_va_con_su_hora(conexion: Connection, asignacion: str) -> None:
    p = _sembrado(conexion)
    _debe_fallar(conexion, _cambiar(asignacion), p, "pqr_cerrada")


# Movimientos -------------------------------------------------------------------


@pytest.mark.parametrize("falta", ["ruta", "sha", "mime"])
def test_el_archivo_va_completo(conexion: Connection, falta: str) -> None:
    p = _sembrado(conexion) | {"tipo": "RESPUESTA"} | ARCHIVO
    _debe_fallar(conexion, SQL_MOVIMIENTO, p | {falta: None}, "pqr_movimientos_archivo_completo")
    assert _id(conexion, SQL_MOVIMIENTO, p)


def test_solo_la_respuesta_lleva_archivo(conexion: Connection) -> None:
    p = _sembrado(conexion) | {"tipo": "NOTA"} | ARCHIVO
    _debe_fallar(conexion, SQL_MOVIMIENTO, p, "pqr_movimientos_archivo_de_respuesta")


@pytest.mark.parametrize(
    "sql",
    [
        "update app.pqr_movimientos set texto = 'otro' where id = :m",
        "delete from app.pqr_movimientos where id = :m",
    ],
    ids=["update", "delete"],
)
def test_un_movimiento_no_cambia_ni_se_borra(conexion: Connection, sql: str) -> None:
    p = _sembrado(conexion)
    _debe_fallar(conexion, sql, p, "app.pqr_movimientos es inmutable")  # como postgres: el trigger (P0001)
    with _como(conexion):
        _debe_fallar(conexion, sql, p, DENEGADO)


# Privilegios de lucg_api -------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "delete from app.pqr where id = :p",
        "update app.pqr set numero = default where id = :p",
        "update app.pqr set nombre = 'Otro' where id = :p",
        "update app.pqr set registrado_por = registrado_por where id = :p",
    ],
    ids=["delete", "numero", "nombre", "registrado_por"],
)
def test_lucg_api_no_borra_ni_reescribe_la_pqr(conexion: Connection, sql: str) -> None:
    p = _sembrado(conexion)
    with _como(conexion):
        _debe_fallar(conexion, sql, p, DENEGADO)


def test_lucg_api_registra_y_atiende(conexion: Connection) -> None:
    p = _base(conexion)
    with _como(conexion):
        p["p"] = _id(conexion, SQL_PQR, p)
        _id(conexion, SQL_MOVIMIENTO, p)
        conexion.execute(text("select 1 from app.pqr where id = :p for update"), p)
        conexion.execute(text(_cambiar("responsable_id = :u, version = version + 1")), p)
        conexion.execute(text(_cambiar("estado = 'CERRADA', cerrada_en = now()")), p)
        estado = conexion.execute(text("select estado from app.pqr where id = :p"), p).scalar_one()
    assert estado == "CERRADA"


# RLS ---------------------------------------------------------------------------


@pytest.mark.parametrize("tabla", TABLAS)
def test_una_cuenta_no_ve_las_tablas_de_pqr(conexion: Connection, tabla: str) -> None:
    p = _sembrado(conexion)
    ids = [p["p"], p["sin"]] if tabla == "pqr" else [p["m"], p["m_sin"]]
    sql = text(f"select count(*) from app.{tabla} where id = any(:ids)")  # noqa: S608 - lista constante
    with _como(conexion):
        assert conexion.execute(sql, {"ids": ids}).scalar_one() == 2
    with _como(conexion, "cuenta", p["cuenta"]):
        assert conexion.execute(sql, {"ids": ids}).scalar_one() == 0


def test_una_cuenta_no_escribe_pqr(conexion: Connection) -> None:
    p = _sembrado(conexion)
    with _como(conexion, "cuenta", p["cuenta"]):
        _debe_fallar(conexion, SQL_PQR, p, "row-level security")
        _debe_fallar(conexion, SQL_MOVIMIENTO, p, "row-level security")
