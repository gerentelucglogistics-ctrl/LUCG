"""Consultas negativas de seguridad contra la base local (skill supabase-convenciones).

Se conectan como `postgres` y cambian de rol dentro de una transacción que siempre termina en rollback.
"""

import os
import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import ProgrammingError


@pytest.fixture
def conexion() -> Iterator[Connection]:
    engine = create_engine(os.environ["DATABASE_URL_ADMIN"])
    with engine.connect() as con:
        trans = con.begin()
        try:
            # `postgres` no es superusuario en Supabase: necesita pertenecer al rol para hacer SET ROLE.
            con.execute(text("grant lucg_api to postgres"))
            yield con
        finally:
            trans.rollback()
    engine.dispose()


@pytest.mark.parametrize("rol", ["anon", "authenticated"])
def test_data_api_no_lee_la_cola(conexion: Connection, rol: str) -> None:
    conexion.execute(text(f"set local role {rol}"))
    with pytest.raises(ProgrammingError, match="permission denied"):
        conexion.execute(text("select count(*) from public.procrastinate_jobs"))


def test_lucg_api_usa_la_cola(conexion: Connection) -> None:
    conexion.execute(text("set local role lucg_api"))
    total = conexion.execute(text("select count(*) from public.procrastinate_jobs")).scalar_one()
    assert total >= 0


def test_rls_sin_contexto_no_ve_cuentas(conexion: Connection) -> None:
    conexion.execute(text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta de prueba RLS')"))
    visibles_como_dueno = conexion.execute(text("select count(*) from app.cuentas")).scalar_one()
    assert visibles_como_dueno >= 1

    conexion.execute(text("set local role lucg_api"))
    visibles_sin_contexto = conexion.execute(text("select count(*) from app.cuentas")).scalar_one()
    assert visibles_sin_contexto == 0


CONTAR = {
    "app.prueba_campo_eventos": "select count(*) from app.prueba_campo_eventos",
    "app.prueba_campo_fotos": "select count(*) from app.prueba_campo_fotos",
}
TABLAS_PRUEBA_CAMPO = list(CONTAR)
COLUMNAS_EVENTOS = [
    "id",
    "envio_id",
    "bulto_id",
    "cuenta_id",
    "tipo",
    "hora_servidor",
    "hora_dispositivo",
    "actor_tipo",
    "actor_id",
    "ubicacion_id",
    "coordenadas",
    "dispositivo_id",
    "payload",
    "evidencia_pendiente",
    "corrige_evento_id",
]


def _sembrar_prueba_campo(con: Connection) -> None:
    """Como `postgres`: una cuenta, un evento de prueba y una foto."""
    cuenta = con.execute(
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Prueba campo RLS') returning id")
    ).scalar_one()
    evento = uuid.uuid4()
    con.execute(
        text(
            "insert into app.prueba_campo_eventos (id, cuenta_id, lote_id, tipo, envio_ref, hora_dispositivo,"
            " usuario_id, dispositivo_id) values (:id, :c, :l, 'PASO_PRUEBA', 'ENV-1', now(), :u, 'disp-1')"
        ),
        {"id": evento, "c": cuenta, "l": uuid.uuid4(), "u": uuid.uuid4()},
    )
    con.execute(
        text("insert into app.prueba_campo_fotos (id, evento_id, cuenta_id, ruta) values (:id, :e, :c, :r)"),
        {"id": uuid.uuid4(), "e": evento, "c": cuenta, "r": f"prueba/{uuid.uuid4()}.jpg"},
    )


@pytest.mark.parametrize("tabla", TABLAS_PRUEBA_CAMPO)
def test_rls_prueba_campo_sin_contexto_ve_cero(conexion: Connection, tabla: str) -> None:
    _sembrar_prueba_campo(conexion)
    assert conexion.execute(text(CONTAR[tabla])).scalar_one() >= 1
    conexion.execute(text("set local role lucg_api"))
    assert conexion.execute(text(CONTAR[tabla])).scalar_one() == 0


@pytest.mark.parametrize("tabla", TABLAS_PRUEBA_CAMPO)
def test_rls_prueba_campo_otra_cuenta_ve_cero(conexion: Connection, tabla: str) -> None:
    _sembrar_prueba_campo(conexion)
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto('cuenta', :o, '{}')"), {"o": uuid.uuid4()})
    assert conexion.execute(text(CONTAR[tabla])).scalar_one() == 0
    conexion.execute(text("select app.set_contexto('lucg', null, '{repartidor}')"))
    assert conexion.execute(text(CONTAR[tabla])).scalar_one() >= 1


def test_bucket_prueba_campo_privado(conexion: Connection) -> None:
    fila = conexion.execute(
        text(
            "select public, file_size_limit, allowed_mime_types"
            " from storage.buckets where id = 'prueba-campo'"
        )
    ).one()
    assert fila.public is False
    assert fila.file_size_limit == 512000
    assert list(fila.allowed_mime_types) == ["image/jpeg"]


def test_eventos_sin_columnas_nuevas(conexion: Connection) -> None:
    columnas = (
        conexion.execute(
            text(
                "select column_name from information_schema.columns"
                " where table_schema = 'app' and table_name = 'eventos' order by ordinal_position"
            )
        )
        .scalars()
        .all()
    )
    assert list(columnas) == COLUMNAS_EVENTOS


# Tablas internas de 1.1 (sin cuenta_id): solo el personal de LUCG las ve ----------
CONTAR_INTERNAS = {
    "app.tarifas_repartidor": "select count(*) from app.tarifas_repartidor",
    "app.motivos_bloqueo": "select count(*) from app.motivos_bloqueo",
    "app.parametros": "select count(*) from app.parametros",
}
TABLAS_INTERNAS = list(CONTAR_INTERNAS)


def _sembrar_internas(con: Connection) -> None:
    """Como `postgres`: una fila en cada tabla interna (parametros ya trae lucg_habilitacion_postal)."""
    repartidor = con.execute(
        text("insert into app.repartidores (nombre) values ('Repartidor RLS') returning id")
    ).scalar_one()
    con.execute(
        text(
            "insert into app.tarifas_repartidor (repartidor_id, valor, vigente_desde)"
            " values (:r, 5000, current_date)"
        ),
        {"r": repartidor},
    )
    con.execute(
        text(
            "insert into app.motivos_bloqueo (codigo, nombre) values ('PRUEBA_RLS', 'Motivo de prueba RLS')"
            " on conflict (codigo) do nothing"
        )
    )


@pytest.mark.parametrize("tabla", TABLAS_INTERNAS)
def test_rls_internas_sin_contexto_ve_cero(conexion: Connection, tabla: str) -> None:
    _sembrar_internas(conexion)
    assert conexion.execute(text(CONTAR_INTERNAS[tabla])).scalar_one() >= 1
    conexion.execute(text("set local role lucg_api"))
    assert conexion.execute(text(CONTAR_INTERNAS[tabla])).scalar_one() == 0


@pytest.mark.parametrize("tabla", TABLAS_INTERNAS)
def test_rls_internas_cuenta_ve_cero(conexion: Connection, tabla: str) -> None:
    _sembrar_internas(conexion)
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto('cuenta', :o, '{}')"), {"o": uuid.uuid4()})
    assert conexion.execute(text(CONTAR_INTERNAS[tabla])).scalar_one() == 0
    conexion.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))
    assert conexion.execute(text(CONTAR_INTERNAS[tabla])).scalar_one() >= 1
