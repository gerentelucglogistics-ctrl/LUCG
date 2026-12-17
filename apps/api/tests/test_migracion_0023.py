"""Migración 0023 (fase 3.3): hora efectiva de los eventos (D-17, WR-06, ADR-030 §4).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final). La
ejecución como `lucg_api` va en `_como_api(...)` (SAVEPOINT que se deshace al salir).
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

MIGRACION = (
    Path(__file__).resolve().parents[3] / "supabase" / "migrations" / "20261218000000_0023_hora_efectiva.sql"
)
INDICE = "eventos_cuenta_tipo_hora_efectiva"
HORA_DISPOSITIVO = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
HORA_SERVIDOR = datetime(2026, 12, 1, 16, 30, tzinfo=UTC)
FUTURA = '{"_servidor": {"hora_dispositivo_descartada": "FUTURA"}}'

SQL_EVENTO = (
    "insert into app.eventos (id, envio_id, cuenta_id, tipo, actor_tipo, hora_servidor,"
    " hora_dispositivo, payload)"
    " values (:id, :e, :c, 'IMILE_ENTREGA', 'CONECTOR', :hs, :hd, cast(:p as jsonb)) returning id"
)


@contextmanager
def _como_api(con: Connection) -> Iterator[None]:
    """`lucg_api` con contexto interno; todo se deshace al salir."""
    sp = con.begin_nested()
    try:
        con.execute(text("set local role lucg_api"))
        con.execute(text("select app.set_contexto('lucg', null, cast('{coordinador}' as text[]))"))
        yield
    finally:
        sp.rollback()
        con.execute(text("reset role"))


def _cuenta(con: Connection) -> uuid.UUID:
    fila = con.execute(
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta migración 0023') returning id")
    )
    return uuid.UUID(str(fila.scalar_one()))


def _evento(con: Connection, cuenta: uuid.UUID, payload: str, hora_dispositivo: datetime | None) -> uuid.UUID:
    envio = con.execute(text("insert into app.envios (cuenta_id) values (:c) returning id"), {"c": cuenta})
    params: dict[str, Any] = {
        "id": uuid.uuid4(),
        "e": envio.scalar_one(),
        "c": cuenta,
        "hs": HORA_SERVIDOR,
        "hd": hora_dispositivo,
        "p": payload,
    }
    return uuid.UUID(str(con.execute(text(SQL_EVENTO), params).scalar_one()))


def _efectiva(con: Connection, evento: uuid.UUID) -> datetime | None:
    sql = "select app.hora_efectiva(e) from app.eventos e where e.id = :id"
    fila = con.execute(text(sql), {"id": evento})
    hora: datetime | None = fila.scalar_one()
    return hora


# Migración ---------------------------------------------------------------------


def test_migracion_declara_funcion_inmutable_e_indice() -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    assert "app.hora_efectiva" in sql
    assert "immutable" in sql
    assert INDICE in sql
    assert "grant execute on function app.hora_efectiva(app.eventos) to lucg_api" in sql


def test_funcion_inmutable_y_paralela(conexion: Connection) -> None:
    fila = conexion.execute(
        text(
            "select p.provolatile, p.proparallel from pg_proc p join pg_namespace n on n.oid = p.pronamespace"
            " where n.nspname = 'app' and p.proname = 'hora_efectiva'"
        )
    ).one()
    assert (fila.provolatile, fila.proparallel) == ("i", "s")


def test_indice_de_0007_se_conserva(conexion: Connection) -> None:
    indices = (
        conexion.execute(
            text("select indexdef from pg_indexes where schemaname = 'app' and tablename = 'eventos'")
        )
        .scalars()
        .all()
    )
    assert any(INDICE in d for d in indices)
    assert any("(cuenta_id, tipo, hora_dispositivo)" in d for d in indices)


# Comportamiento ----------------------------------------------------------------


def test_marca_de_hora_descartada_usa_hora_servidor(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    evento = _evento(conexion, cuenta, FUTURA, HORA_DISPOSITIVO)
    assert _efectiva(conexion, evento) == HORA_SERVIDOR


def test_sin_marca_usa_hora_dispositivo(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    sin_servidor = _evento(conexion, cuenta, "{}", HORA_DISPOSITIVO)
    con_conflicto = _evento(conexion, cuenta, '{"_servidor": {"conflicto": "X"}}', HORA_DISPOSITIVO)
    sin_hora = _evento(conexion, cuenta, '{"_servidor": {}}', None)
    assert _efectiva(conexion, sin_servidor) == HORA_DISPOSITIVO
    assert _efectiva(conexion, con_conflicto) == HORA_DISPOSITIVO
    assert _efectiva(conexion, sin_hora) is None


def test_lucg_api_ejecuta_la_funcion(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    evento = _evento(conexion, cuenta, FUTURA, HORA_DISPOSITIVO)
    with _como_api(conexion):
        assert conexion.execute(text("select current_user")).scalar_one() == "lucg_api"
        assert _efectiva(conexion, evento) == HORA_SERVIDOR


def test_explain_usa_el_indice_de_expresion(conexion: Connection) -> None:
    """Pitfall 11: filtrar por cuenta, tipo y rango de hora efectiva usa el índice (la función se aplana)."""
    cuenta = _cuenta(conexion)
    _evento(conexion, cuenta, "{}", HORA_DISPOSITIVO)
    conexion.execute(text("set local enable_seqscan = off"))
    plan = (
        conexion.execute(
            text(
                "explain select v.id from app.eventos v where v.cuenta_id = :c and v.tipo = 'IMILE_ENTREGA'"
                " and app.hora_efectiva(v) >= :d"
            ),
            {"c": cuenta, "d": HORA_DISPOSITIVO},
        )
        .scalars()
        .all()
    )
    assert any(INDICE in linea for linea in plan), "\n".join(plan)
