"""Esquema de la migración 0006 (fase 1.2, D-07): importaciones, filas de importación y bucket privado.

Se conectan como `postgres` dentro de una transacción que siempre termina en rollback.
"""

import os
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

SHA = "a" * 64


@pytest.fixture
def conexion() -> Iterator[Connection]:
    engine = create_engine(os.environ["DATABASE_URL_ADMIN"])
    with engine.connect() as con:
        trans = con.begin()
        try:
            yield con
        finally:
            trans.rollback()
    engine.dispose()


def _cuenta(con: Connection) -> uuid.UUID:
    fila = con.execute(
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta migración 0006') returning id")
    ).scalar_one()
    return uuid.UUID(str(fila))


def _insertar(con: Connection, tabla: str, valores: dict[str, Any], devolver: str = "") -> Any:
    """Insert con columnas fijadas por la prueba (no por datos externos); los valores van por parámetros."""
    columnas = ", ".join(valores)
    marcadores = ", ".join(f":{c}" for c in valores)
    sql = f"insert into app.{tabla} ({columnas}) values ({marcadores}) {devolver}"  # noqa: S608
    return con.execute(text(sql), valores)


def _importacion(con: Connection, cuenta: uuid.UUID, **campos: Any) -> uuid.UUID:
    valores: dict[str, Any] = {
        "cuenta_id": cuenta,
        "tipo": "LLEGADA",
        "sha256": SHA,
        "origen": "CLI",
        "ruta_storage": "x/y.xlsx",
        **campos,
    }
    return uuid.UUID(str(_insertar(con, "importaciones", valores, "returning id").scalar_one()))


def _fila(con: Connection, importacion: uuid.UUID, cuenta: uuid.UUID, **campos: Any) -> None:
    valores = {"importacion_id": importacion, "cuenta_id": cuenta, "fila": 2, "resultado": "creada", **campos}
    _insertar(con, "importacion_filas", valores)


def test_defaults_de_importaciones(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    importacion = _importacion(conexion, cuenta)
    fila = (
        conexion.execute(text("select * from app.importaciones where id = :i"), {"i": importacion})
        .mappings()
        .one()
    )
    assert fila["estado"] == "PENDIENTE"
    assert fila["conector"] == "IMILE"
    for contador in (
        "creadas",
        "aplicadas",
        "repetidas",
        "conflictos",
        "errores",
        "sin_llegada_registrada",
        "fuera_cobertura",
    ):
        assert fila[contador] == 0, contador
    assert fila["filas_total"] is None
    assert fila["creado_en"] is not None
    assert fila["actualizado_en"] is not None


@pytest.mark.parametrize(
    "campos",
    [
        {"tipo": "OTRO"},
        {"estado": "X"},
        {"origen": "WEB"},
        {"conector": "OTRO"},
        {"sha256": "z" * 64},
        {"sha256": "a" * 63},
        {"sha256": "A" * 64},
    ],
    ids=["tipo", "estado", "origen", "conector", "sha_no_hex", "sha_corto", "sha_mayusculas"],
)
def test_checks_de_importaciones(conexion: Connection, campos: dict[str, Any]) -> None:
    cuenta = _cuenta(conexion)
    with pytest.raises(DBAPIError, match="check"):
        _importacion(conexion, cuenta, **campos)


@pytest.mark.parametrize(
    "campos", [{"resultado": "otro"}, {"fila": 1}], ids=["resultado", "fila_de_cabecera"]
)
def test_checks_de_filas(conexion: Connection, campos: dict[str, Any]) -> None:
    cuenta = _cuenta(conexion)
    importacion = _importacion(conexion, cuenta)
    with pytest.raises(DBAPIError, match="check"):
        _fila(conexion, importacion, cuenta, **campos)


def test_defaults_de_filas(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    importacion = _importacion(conexion, cuenta)
    _fila(conexion, importacion, cuenta)
    fila = conexion.execute(
        text(
            "select diferencias, marcas, evento_id, envio_id from app.importacion_filas"
            " where importacion_id = :i"
        ),
        {"i": importacion},
    ).one()
    assert fila.diferencias == []
    assert fila.marcas == []
    assert fila.evento_id is None
    assert fila.envio_id is None


def test_fila_repetida_falla(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    importacion = _importacion(conexion, cuenta)
    _fila(conexion, importacion, cuenta, fila=5)
    with pytest.raises(DBAPIError, match="importacion_filas_importacion_id_fila_key"):
        _fila(conexion, importacion, cuenta, fila=5, resultado="repetida")


def test_evento_inexistente_falla_por_fk(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    importacion = _importacion(conexion, cuenta)
    with pytest.raises(DBAPIError, match="foreign key"):
        _fila(conexion, importacion, cuenta, evento_id=uuid.uuid4())


def test_importacion_inexistente_falla_por_fk(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    with pytest.raises(DBAPIError, match="foreign key"):
        _fila(conexion, uuid.uuid4(), cuenta)


def test_trigger_touch_actualiza(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    # now() es fijo dentro de la transacción: se inserta una marca vieja (el trigger solo corre en UPDATE).
    importacion = _importacion(conexion, cuenta, actualizado_en="2026-01-01T00:00:00Z")
    conexion.execute(
        text("update app.importaciones set estado = 'PROCESANDO' where id = :i"), {"i": importacion}
    )
    fila = conexion.execute(
        text("select actualizado_en = now() as renovada from app.importaciones where id = :i"),
        {"i": importacion},
    ).one()
    assert fila.renovada is True


@pytest.mark.parametrize(
    ("tabla", "sufijo"),
    [
        ("importaciones", "(cuenta_id, creado_en DESC)"),
        ("importaciones", "(sha256)"),
        ("importacion_filas", "(cuenta_id)"),
        ("importacion_filas", "(importacion_id, resultado)"),
        ("importacion_filas", "(importacion_id, fila)"),
    ],
)
def test_indices(conexion: Connection, tabla: str, sufijo: str) -> None:
    definiciones = (
        conexion.execute(
            text("select indexdef from pg_indexes where schemaname = 'app' and tablename = :t"), {"t": tabla}
        )
        .scalars()
        .all()
    )
    assert any(d.endswith(sufijo) for d in definiciones), definiciones


@pytest.mark.parametrize("tabla", ["importaciones", "importacion_filas"])
def test_rls_habilitada(conexion: Connection, tabla: str) -> None:
    habilitada = conexion.execute(
        text(
            "select c.relrowsecurity from pg_class c join pg_namespace n on n.oid = c.relnamespace"
            " where n.nspname = 'app' and c.relname = :t"
        ),
        {"t": tabla},
    ).scalar_one()
    assert habilitada is True
    politicas = (
        conexion.execute(
            text("select policyname from pg_policies where schemaname = 'app' and tablename = :t order by 1"),
            {"t": tabla},
        )
        .scalars()
        .all()
    )
    assert list(politicas) == ["cuenta_propia", "interno_todo"]
