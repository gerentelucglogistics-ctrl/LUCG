"""Catálogos y contrato IMILE del seed tras `supabase db reset` (fase 0.2, D-01c).

Se conectan como `postgres` y leen dentro de una transacción que siempre termina en rollback.
"""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

CUENTA_IMILE = "00000000-0000-0000-0000-000000000001"

# Lista constante del módulo: los nombres de tabla nunca vienen de entrada externa.
TABLAS_CATALOGO = ["municipios", "zonas", "causas_novedad", "tipos_receptor", "conceptos_cargo"]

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
        ("causas_novedad", 9),
        ("tipos_receptor", 10),
        ("conceptos_cargo", 7),
    ],
)
def test_conteo_catalogo(conexion: Connection, tabla: str, esperado: int) -> None:
    assert tabla in TABLAS_CATALOGO
    consulta = f"select count(*) from app.{tabla}"  # noqa: S608 - tabla de lista constante
    total = conexion.execute(text(consulta)).scalar_one()
    assert total == esperado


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
