"""Migración 0025 (fase 3.4): evidencia exigida por causa de novedad y causas nuevas (D-02, D-04, ADR-033 §5).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final).
"""

from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection

MIGRACION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261219000000_0025_causas_novedad_evidencia.sql"
)
CON_FOTO = {
    "AUSENTE",
    "RECHAZADO",
    "DIRECCION_INCORRECTA",
    "NO_CONTACTABLE",
    "RECEPTOR_NO_AUTORIZADO",
    "DANO",
}
CON_NOTA = {"OTRO", "ZONA_RIESGO", "CLIMA", "DANO"}
NUEVAS = {
    "RECEPTOR_NO_AUTORIZADO": "Solo estaba un tercero sin autorización",
    "RECAUDO_INCOMPLETO": "No pagó el valor completo",
}


def _aplicar(con: Connection) -> None:
    con.exec_driver_sql(MIGRACION.read_text(encoding="utf-8").replace("%", "%%"))  # psycopg: % es marcador


def _codigos(con: Connection, columna: str) -> set[str]:
    assert columna in ("exige_foto", "exige_nota")
    consulta = f"select codigo from app.causas_novedad where {columna}"  # noqa: S608 - columna constante
    return set(con.execute(text(consulta)).scalars().all())


def test_columnas_not_null_con_default_false(conexion: Connection) -> None:
    filas = conexion.execute(
        text(
            "select column_name, is_nullable, column_default from information_schema.columns"
            " where table_schema = 'app' and table_name = 'causas_novedad'"
            " and column_name in ('exige_foto', 'exige_nota') order by column_name"
        )
    ).all()
    assert [tuple(f) for f in filas] == [("exige_foto", "NO", "false"), ("exige_nota", "NO", "false")]


def test_exige_foto_exactamente_en_sus_causas(conexion: Connection) -> None:
    assert _codigos(conexion, "exige_foto") == CON_FOTO


def test_exige_nota_exactamente_en_sus_causas(conexion: Connection) -> None:
    assert _codigos(conexion, "exige_nota") == CON_NOTA


def test_causas_nuevas(conexion: Connection) -> None:
    filas = conexion.execute(
        text(
            "select codigo, nombre, origen, categoria, alias, activo from app.causas_novedad"
            " where codigo in ('RECEPTOR_NO_AUTORIZADO', 'RECAUDO_INCOMPLETO')"
        )
    ).all()
    assert {f.codigo: f.nombre for f in filas} == NUEVAS
    for f in filas:
        assert (f.origen, f.categoria, f.alias, f.activo) == ("DESTINATARIO", "No entregado", [], True)


def test_migracion_idempotente(conexion: Connection) -> None:
    antes = conexion.execute(text("select count(*) from app.causas_novedad")).scalar_one()
    _aplicar(conexion)
    _aplicar(conexion)
    assert conexion.execute(text("select count(*) from app.causas_novedad")).scalar_one() == antes == 11
    assert _codigos(conexion, "exige_foto") == CON_FOTO
    assert _codigos(conexion, "exige_nota") == CON_NOTA


def test_reaplicar_no_pisa_nombres_editados(conexion: Connection) -> None:
    conexion.execute(
        text(
            "update app.causas_novedad set nombre = 'Editado'"
            " where codigo in ('RECEPTOR_NO_AUTORIZADO', 'RECAUDO_INCOMPLETO', 'AUSENTE')"
        )
    )
    _aplicar(conexion)
    nombres = conexion.execute(
        text(
            "select distinct nombre from app.causas_novedad"
            " where codigo in ('RECEPTOR_NO_AUTORIZADO', 'RECAUDO_INCOMPLETO', 'AUSENTE')"
        )
    ).scalars()
    assert list(nombres) == ["Editado"]
