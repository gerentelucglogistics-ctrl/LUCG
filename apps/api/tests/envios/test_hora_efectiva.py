"""Paridad de la hora efectiva (D-17): `envios.horas.hora_efectiva` ↔ `app.hora_efectiva(ev)` de la 0023."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.modules.envios.horas import hora_efectiva

HORA_DISPOSITIVO = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
HORA_SERVIDOR = datetime(2026, 12, 1, 16, 30, tzinfo=UTC)
FUTURA = {"_servidor": {"hora_dispositivo_descartada": "FUTURA"}}
ANTERIOR = {"_servidor": {"hora_dispositivo_descartada": "ANTERIOR_A_ASIGNACION"}}
SQL_EVENTO = (
    "insert into app.eventos (id, envio_id, cuenta_id, tipo, actor_tipo, hora_servidor,"
    " hora_dispositivo, payload)"
    " values (:id, :e, :c, 'IMILE_ENTREGA', 'CONECTOR', :hs, :hd, cast(:p as jsonb)) returning id"
)
SQL_EFECTIVA = "select app.hora_efectiva(e) from app.eventos e where e.id = :id"

CASOS: list[tuple[str, dict[str, Any], datetime | None]] = [
    ("marca_futura", FUTURA, HORA_DISPOSITIVO),
    ("marca_anterior", ANTERIOR, HORA_DISPOSITIVO),
    ("sin_servidor", {}, HORA_DISPOSITIVO),
    ("conflicto_sin_marca", {"_servidor": {"conflicto": "ENTREGADO"}}, HORA_DISPOSITIVO),
    ("sin_marca_sin_hora", {"_servidor": {}}, None),
    ("marca_sin_hora", FUTURA, None),
]


def _sql(con: Connection, payload: dict[str, Any], hora_dispositivo: datetime | None) -> datetime | None:
    cuenta = con.execute(
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta hora efectiva') returning id")
    ).scalar_one()
    envio = con.execute(text("insert into app.envios (cuenta_id) values (:c) returning id"), {"c": cuenta})
    evento = con.execute(
        text(SQL_EVENTO),
        {
            "id": uuid.uuid4(),
            "e": envio.scalar_one(),
            "c": cuenta,
            "hs": HORA_SERVIDOR,
            "hd": hora_dispositivo,
            "p": json.dumps(payload),
        },
    ).scalar_one()
    fila = con.execute(text(SQL_EFECTIVA), {"id": evento})
    hora: datetime | None = fila.scalar_one()
    return hora


@pytest.mark.parametrize(("payload", "hora_dispositivo"), [c[1:] for c in CASOS], ids=[c[0] for c in CASOS])
def test_paridad_python_sql(
    conexion: Connection, payload: dict[str, Any], hora_dispositivo: datetime | None
) -> None:
    esperado = _sql(conexion, payload, hora_dispositivo)
    assert hora_efectiva(hora_dispositivo, HORA_SERVIDOR, payload) == esperado


def test_marca_usa_hora_servidor() -> None:
    assert hora_efectiva(HORA_DISPOSITIVO, HORA_SERVIDOR, FUTURA) == HORA_SERVIDOR


def test_sin_marca_usa_hora_dispositivo() -> None:
    conflicto = {"_servidor": {"conflicto": "X"}}
    assert hora_efectiva(HORA_DISPOSITIVO, HORA_SERVIDOR, conflicto) == HORA_DISPOSITIVO
