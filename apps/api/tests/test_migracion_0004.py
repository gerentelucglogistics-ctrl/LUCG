"""Esquema de la migración 0004 (fase 1.1, especificacion-migracion-1.1.md §1-4c y §6).

Se conectan como `postgres` dentro de una transacción que siempre termina en rollback.
"""

import os
import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

CLAVES_REGLAS = {
    "intentos_max": 3,
    "intentos_ventana_dias": 3,
    "plazo_dias": 3,
    "plazo_habiles": False,
    "plazo_corte": "fin_de_dia",
    "multa": {"tipo": None, "valor": None},
    "riesgo_perdido_dias": None,
    "semaforo_amarillo_horas": 24,
    "pqr_plazo_habiles": 15,
    "pqr_recurso_plazo_habiles": 15,
    "evidencias_requeridas": ["foto"],
    "receptores_permitidos": ["DESTINATARIO"],
    "firma_delegada_permitida": False,
    "recaudo_permitido": False,
    "evento_facturable": "ENTREGADO",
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


def _cuenta(con: Connection) -> uuid.UUID:
    fila = con.execute(
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta migración 0004') returning id")
    ).scalar_one()
    return uuid.UUID(str(fila))


def _repartidor(con: Connection) -> uuid.UUID:
    fila = con.execute(text("insert into app.repartidores (nombre) values ('Repartidor 0004') returning id"))
    return uuid.UUID(str(fila.scalar_one()))


@pytest.mark.parametrize(
    ("tabla", "columna", "nulable"),
    [
        # 0004 la crea nullable; 0005 la rellena y la vuelve not null (§1 pasos 2 y 3).
        ("causas_novedad", "categoria", "NO"),
        ("causas_novedad", "alias", "NO"),
        ("tipos_receptor", "alias", "NO"),
    ],
)
def test_columnas_de_catalogos(conexion: Connection, tabla: str, columna: str, nulable: str) -> None:
    fila = conexion.execute(
        text(
            "select is_nullable, column_default from information_schema.columns"
            " where table_schema = 'app' and table_name = :t and column_name = :c"
        ),
        {"t": tabla, "c": columna},
    ).one()
    assert fila.is_nullable == nulable
    if columna == "alias":
        assert fila.column_default.startswith("'{}'")


def test_tarifa_negativa_falla(conexion: Connection) -> None:
    repartidor = _repartidor(conexion)
    with pytest.raises(DBAPIError, match="check"):
        conexion.execute(
            text(
                "insert into app.tarifas_repartidor (repartidor_id, valor, vigente_desde) values (:r, -1, :d)"
            ),
            {"r": repartidor, "d": date(2026, 12, 1)},
        )


def test_tarifa_con_vigencia_invertida_falla(conexion: Connection) -> None:
    repartidor = _repartidor(conexion)
    with pytest.raises(DBAPIError, match="check"):
        conexion.execute(
            text(
                "insert into app.tarifas_repartidor (repartidor_id, valor, vigente_desde, vigente_hasta)"
                " values (:r, 5000, :d, :h)"
            ),
            {"r": repartidor, "d": date(2026, 12, 1), "h": date(2026, 11, 1)},
        )


def test_tarifa_valida_se_inserta(conexion: Connection) -> None:
    repartidor = _repartidor(conexion)
    fila = conexion.execute(
        text(
            "insert into app.tarifas_repartidor (repartidor_id, valor, vigente_desde)"
            " values (:r, 5000, :d) returning municipio_codigo, vigente_hasta"
        ),
        {"r": repartidor, "d": date(2026, 12, 1)},
    ).one()
    assert fila.municipio_codigo is None
    assert fila.vigente_hasta is None


def test_default_de_reglas_trae_las_claves_nuevas(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    reglas = conexion.execute(
        text("insert into app.contratos (cuenta_id, vigente_desde) values (:c, :d) returning reglas"),
        {"c": cuenta, "d": date(2026, 12, 1)},
    ).scalar_one()
    # Migraciones posteriores agregan claves (0007: flete_por_envio, controles_calidad); las de 0004 siguen iguales.
    assert {clave: reglas[clave] for clave in CLAVES_REGLAS} == CLAVES_REGLAS


def test_modalidad_legal_por_defecto_subcontratista(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    fila = conexion.execute(
        text(
            "insert into app.contratos (cuenta_id, vigente_desde) values (:c, :d)"
            " returning modalidad_legal, operador_responsable"
        ),
        {"c": cuenta, "d": date(2026, 12, 1)},
    ).one()
    assert fila.modalidad_legal == "SUBCONTRATISTA"
    assert fila.operador_responsable is None


def test_modalidad_legal_invalida_falla(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    with pytest.raises(DBAPIError, match="modalidad_legal"):
        conexion.execute(
            text(
                "insert into app.contratos (cuenta_id, vigente_desde, modalidad_legal)"
                " values (:c, :d, 'OTRA')"
            ),
            {"c": cuenta, "d": date(2026, 12, 1)},
        )


def test_parametro_habilitacion_postal_nulo(conexion: Connection) -> None:
    fila = conexion.execute(
        text("select valor, descripcion from app.parametros where clave = 'lucg_habilitacion_postal'")
    ).one()
    assert fila.valor is None
    assert fila.descripcion


def test_indice_de_bultos_por_codigo(conexion: Connection) -> None:
    definiciones = (
        conexion.execute(
            text("select indexdef from pg_indexes where schemaname = 'app' and tablename = 'bultos'")
        )
        .scalars()
        .all()
    )
    assert any(d.endswith("(codigo)") for d in definiciones)


@pytest.mark.parametrize(("tipo", "esperado"), [("estado_operativo", 21), ("tipo_evento", 32)])
def test_enums_sin_cambios(conexion: Connection, tipo: str, esperado: int) -> None:
    total = conexion.execute(
        text(
            "select count(*) from pg_enum e join pg_type t on t.oid = e.enumtypid"
            " join pg_namespace n on n.oid = t.typnamespace where n.nspname = 'app' and t.typname = :t"
        ),
        {"t": tipo},
    ).scalar_one()
    assert total == esperado


def test_motivos_bloqueo_existe(conexion: Connection) -> None:
    columnas = (
        conexion.execute(
            text(
                "select column_name from information_schema.columns"
                " where table_schema = 'app' and table_name = 'motivos_bloqueo' order by ordinal_position"
            )
        )
        .scalars()
        .all()
    )
    assert list(columnas) == ["codigo", "nombre", "activo"]
