"""Catálogos de la migración 0005 y contrato IMILE del seed tras `supabase db reset` (fases 0.2 y 1.1, D-13).

Se conectan como `postgres` y leen dentro de una transacción que siempre termina en rollback.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

CUENTA_IMILE = "00000000-0000-0000-0000-000000000001"

# Lista constante del módulo: los nombres de tabla nunca vienen de entrada externa.
TABLAS_CATALOGO = [
    "municipios",
    "zonas",
    "causas_novedad",
    "tipos_receptor",
    "conceptos_cargo",
    "motivos_bloqueo",
    "tipos_vehiculo",
    "categorias_licencia",
    "motivos_devolucion",
]

_MIGRACIONES_0005 = sorted(
    (Path(__file__).resolve().parents[3] / "supabase" / "migrations").glob("*_0005_catalogos.sql")
)
assert len(_MIGRACIONES_0005) == 1, f"se esperaba una sola migración 0005: {_MIGRACIONES_0005}"
SQL_0005 = _MIGRACIONES_0005[0].read_text(encoding="utf-8")

# Alias del informe y de la CRC (docs/dominio/catalogos.md) -> causa
ALIAS_CAUSAS = {
    "Apagado": "NO_CONTACTABLE",
    "Rehusado": "RECHAZADO",
    "Dirección errada": "DIRECCION_INCORRECTA",
    "Desconocido": "DIRECCION_INCORRECTA",
    "No reside": "DIRECCION_INCORRECTA",
    "No reclamado": "AUSENTE",
    "Otros": "OTRO",
}

CODIGOS_ZONA = {
    "APARTADO",
    "CAREPA",
    "CHIGORODO",
    "MUTATA",
    "NECOCLI",
    "SAN_PEDRO_DE_URABA",
    "SAN_JUAN_DE_URABA",
    "ARBOLETES",
    "TURBO",
}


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


@pytest.mark.parametrize(
    ("tabla", "esperado"),
    [
        ("municipios", 9),
        ("zonas", 9),
        ("causas_novedad", 11),
        ("tipos_receptor", 10),
        ("conceptos_cargo", 7),
        ("motivos_bloqueo", 6),
        ("tipos_vehiculo", 4),
        ("categorias_licencia", 8),
        ("motivos_devolucion", 4),
    ],
)
def test_conteo_catalogo(conexion: Connection, tabla: str, esperado: int) -> None:
    assert tabla in TABLAS_CATALOGO
    consulta = f"select count(*) from app.{tabla}"  # noqa: S608 - tabla de lista constante
    total = conexion.execute(text(consulta)).scalar_one()
    assert total == esperado


def test_solo_otro_motivo_de_devolucion_exige_observacion(conexion: Connection) -> None:
    exigen = conexion.execute(
        text("select codigo from app.motivos_devolucion where exige_observacion")
    ).scalars()
    assert list(exigen) == ["OTRO"]


def test_una_zona_por_municipio(conexion: Connection) -> None:
    municipios = conexion.execute(text("select count(distinct municipio_codigo) from app.zonas")).scalar_one()
    assert municipios == 9
    codigos = {fila[0] for fila in conexion.execute(text("select codigo from app.zonas"))}
    assert codigos == CODIGOS_ZONA


def test_catalogos_sin_paquete(conexion: Connection) -> None:
    for tabla in TABLAS_CATALOGO:
        consulta = f"select count(*) from app.{tabla} where nombre ilike '%paquete%'"  # noqa: S608
        total = conexion.execute(text(consulta)).scalar_one()
        assert total == 0, tabla


def test_causas_con_nombre_del_informe(conexion: Connection) -> None:
    nombres = dict(conexion.execute(text("select codigo, nombre from app.causas_novedad")).all())
    assert nombres["ZONA_RIESGO"] == "Zona peligrosa"
    assert nombres["DANO"] == "Bulto dañado"


def test_contrato_imile(conexion: Connection) -> None:
    reglas = conexion.execute(
        text("select reglas from app.contratos where cuenta_id = :c"), {"c": CUENTA_IMILE}
    ).scalar_one()
    assert reglas["intentos_max"] == 3
    assert reglas["intentos_ventana_dias"] == 3
    assert reglas["plazo_dias"] == 2
    assert reglas["plazo_habiles"] is False
    assert reglas["plazo_corte"] == "fin_de_dia"
    assert reglas["multa"] == {"tipo": None, "valor": None}
    assert reglas["riesgo_perdido_dias"] is None
    assert reglas["semaforo_amarillo_horas"] == 24
    assert reglas["pqr_plazo_habiles"] == 15
    assert reglas["pqr_recurso_plazo_habiles"] == 15
    assert reglas["flete_por_envio"] is None
    assert reglas["controles_calidad"]["MISMO_PUNTO"] == {"activo": True, "max_por_dia": 5, "radio_m": 20}
    assert set(reglas["controles_calidad"]) == {
        "WEB_SIN_APP",
        "SIN_COORDENADAS",
        "MISMO_PUNTO",
        "RAFAGA",
        "RECEPTOR_OTROS_SIN_NOMBRE",
        "FUERA_HORARIO",
        "OFFLINE_TARDIO",
        "MUNICIPIO_DISTINTO",
    }


def test_contrato_imile_legal(conexion: Connection) -> None:
    fila = conexion.execute(
        text("select modalidad_legal, operador_responsable from app.contratos where cuenta_id = :c"),
        {"c": CUENTA_IMILE},
    ).one()
    assert fila.modalidad_legal == "SUBCONTRATISTA"
    assert fila.operador_responsable is not None
    assert fila.operador_responsable["razon_social"]


def test_categoria_not_null(conexion: Connection) -> None:
    nulable = conexion.execute(
        text(
            "select is_nullable from information_schema.columns"
            " where table_schema = 'app' and table_name = 'causas_novedad' and column_name = 'categoria'"
        )
    ).scalar_one()
    assert nulable == "NO"
    sin_categoria = conexion.execute(
        text("select count(*) from app.causas_novedad where categoria is null or categoria = ''")
    ).scalar_one()
    assert sin_categoria == 0


@pytest.mark.parametrize(("alias", "codigo"), sorted(ALIAS_CAUSAS.items()))
def test_alias_de_causas(conexion: Connection, alias: str, codigo: str) -> None:
    codigos = (
        conexion.execute(text("select codigo from app.causas_novedad where :a = any(alias)"), {"a": alias})
        .scalars()
        .all()
    )
    assert codigos == [codigo]


def test_receptores_con_alias(conexion: Connection) -> None:
    alias = dict(conexion.execute(text("select codigo, alias from app.tipos_receptor")).all())
    assert "Concierge" in alias["PORTERIA"]
    assert "En persona" in alias["DESTINATARIO"]


def _conteos(con: Connection) -> dict[str, int]:
    res = {}
    for tabla in TABLAS_CATALOGO:
        consulta = f"select count(*) from app.{tabla}"  # noqa: S608 - tabla de lista constante
        res[tabla] = con.execute(text(consulta)).scalar_one()
    return res


def test_migracion_catalogos_idempotente(conexion: Connection) -> None:
    """Reaplicar 0005 no cambia conteos, conserva nombres editados por LUCG y no duplica alias (T-01.1-09)."""
    antes = _conteos(conexion)
    alias_antes = dict(
        conexion.execute(text("select codigo, cardinality(alias) from app.causas_novedad")).all()
    )
    conexion.execute(text("update app.causas_novedad set nombre = 'Editado' where codigo = 'OTRO'"))
    conexion.execute(text("update app.motivos_bloqueo set nombre = 'Editado' where codigo = 'OTRO'"))
    conexion.exec_driver_sql(SQL_0005)
    conexion.exec_driver_sql(SQL_0005)
    assert _conteos(conexion) == antes
    alias_despues = dict(
        conexion.execute(text("select codigo, cardinality(alias) from app.causas_novedad")).all()
    )
    assert alias_despues == alias_antes
    for tabla in ("causas_novedad", "motivos_bloqueo"):
        consulta = f"select nombre from app.{tabla} where codigo = 'OTRO'"  # noqa: S608 - tabla constante
        assert conexion.execute(text(consulta)).scalar_one() == "Editado"


def test_migracion_catalogos_idempotente_rellena_categoria(conexion: Connection) -> None:
    """Una causa sin categoría cargada antes de 0005 queda con la categoría por defecto al reaplicar."""
    conexion.execute(text("alter table app.causas_novedad alter column categoria drop not null"))
    conexion.execute(
        text(
            "insert into app.causas_novedad (codigo, nombre, origen) values ('PRUEBA_0005', 'Prueba', 'OTRO')"
        )
    )
    conexion.exec_driver_sql(SQL_0005)
    categoria = conexion.execute(
        text("select categoria from app.causas_novedad where codigo = 'PRUEBA_0005'")
    ).scalar_one()
    assert categoria == "Novedad"
