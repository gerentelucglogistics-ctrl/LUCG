"""Migración 0021 (fase 3.1): catálogos, vehículos, conductores y hojas de ruta (ADR-029).

D-05, D-06, D-14, D-17. Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con
rollback al final). Cada intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción
siga usable; los intentos como `lucg_api` van en `_como(...)`. La hoja vigente del bulto en la proyección se
prueba en `test_proyeccion_protegida.py`.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

MIGRACION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261216000000_0021_hojas_ruta_vehiculos.sql"
)
TRANSICION = "transición de hoja de ruta inválida"
IDENTIDAD = "inmutable|DEFAULT"
TABLAS_INTERNAS = ("vehiculos", "vehiculo_conductores", "hojas_ruta")


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


@contextmanager
def _como(con: Connection, org_tipo: str = "lucg", org_id: uuid.UUID | None = None) -> Iterator[None]:
    """`lucg_api` con contexto interno (coordinador) o de una cuenta; todo se deshace al salir."""
    roles = "{coordinador}" if org_tipo == "lucg" else "{}"
    sp = con.begin_nested()
    try:
        con.execute(text("set local role lucg_api"))
        con.execute(
            text("select app.set_contexto(:t, :o, cast(:r as text[]))"),
            {"t": org_tipo, "o": org_id, "r": roles},
        )
        yield
    finally:
        sp.rollback()
        con.execute(text("reset role"))


def _id(con: Connection, sql: str, params: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(str(con.execute(text(sql), params).scalar_one()))


def _placa() -> str:
    return f"T{uuid.uuid4().hex[:5].upper()}"


def _repartidor(con: Connection) -> uuid.UUID:
    return _id(con, "insert into app.repartidores (nombre) values ('Repartidor 0021') returning id", {})


SQL_VEHICULO = (
    "insert into app.vehiculos (placa, tipo, capacidad, propietario_tipo, propietario_repartidor_id,"
    " propietario_nombre, categoria_licencia_requerida)"
    " values (:placa, 'MOTO', :cap, :pt, :pr, :pn, 'A2') returning id"
)
SQL_CONDUCTOR = (
    "insert into app.vehiculo_conductores (vehiculo_id, repartidor_id, por_defecto) values (:v, :r, :d)"
)
SQL_HOJA = (
    "insert into app.hojas_ruta (repartidor_id, fecha, vehiculo_id, creada_por)"
    " values (:r, :f, :v, gen_random_uuid()) returning id"
)
SQL_SALIDA = (
    "update app.hojas_ruta set estado = 'EN_CURSO', salida_en = now(),"
    " salida_autorizada_por = gen_random_uuid() where id = :h"
)


def _vehiculo(
    con: Connection,
    *,
    placa: str | None = None,
    capacidad: int = 20,
    propietario_tipo: str = "LUCG",
    propietario_repartidor: uuid.UUID | None = None,
    propietario_nombre: str | None = None,
) -> uuid.UUID:
    return _id(
        con,
        SQL_VEHICULO,
        {
            "placa": placa or _placa(),
            "cap": capacidad,
            "pt": propietario_tipo,
            "pr": propietario_repartidor,
            "pn": propietario_nombre,
        },
    )


def _hoja(con: Connection, repartidor: uuid.UUID | None = None, fecha: str = "2026-12-16") -> uuid.UUID:
    return _id(con, SQL_HOJA, {"r": repartidor or _repartidor(con), "f": fecha, "v": _vehiculo(con)})


def _hoja_en_curso(con: Connection) -> uuid.UUID:
    hoja = _hoja(con)
    con.execute(text(SQL_SALIDA), {"h": hoja})
    return hoja


def _estado(con: Connection, hoja: uuid.UUID) -> str:
    return str(con.execute(text("select estado from app.hojas_ruta where id = :h"), {"h": hoja}).scalar_one())


# Migración y catálogos --------------------------------------------------------


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    tipos = conexion.execute(text("select count(*) from app.tipos_vehiculo")).scalar_one()
    categorias = conexion.execute(text("select count(*) from app.categorias_licencia")).scalar_one()
    indices = conexion.execute(
        text(
            "select count(*) from pg_indexes where schemaname = 'app' and indexname in ('vehiculos_placa',"
            " 'vehiculo_por_defecto', 'bultos_hoja', 'hojas_ruta_unica')"
        )
    ).scalar_one()
    assert (tipos, categorias, indices) == (4, 8, 4)


def test_catalogos_con_sus_codigos(conexion: Connection) -> None:
    tipos = conexion.execute(
        text("select array_agg(codigo order by codigo) from app.tipos_vehiculo")
    ).scalar_one()
    categorias = conexion.execute(
        text("select array_agg(codigo order by codigo) from app.categorias_licencia")
    ).scalar_one()
    assert tipos == ["CAMIONETA", "CARRO", "FURGON", "MOTO"]
    assert categorias == ["A1", "A2", "B1", "B2", "B3", "C1", "C2", "C3"]


@pytest.mark.parametrize(
    ("codigo", "incluida"),
    [("A2", "A1"), ("B2", "B1"), ("B3", "B2"), ("B3", "B1"), ("C1", "B1"), ("C2", "B2"), ("C3", "B3")],
)
def test_incluye_jerarquia_de_licencias(conexion: Connection, codigo: str, incluida: str) -> None:
    incluye = conexion.execute(
        text("select incluye from app.categorias_licencia where codigo = :c"), {"c": codigo}
    ).scalar_one()
    assert codigo in incluye and incluida in incluye


def test_a1_no_incluye_a2_ni_b1_incluye_a1(conexion: Connection) -> None:
    filas = {
        codigo: incluye
        for codigo, incluye in conexion.execute(text("select codigo, incluye from app.categorias_licencia"))
    }
    assert "A2" not in filas["A1"]
    assert "A1" not in filas["B1"]
    assert "C1" not in filas["B3"]


# Vehículos -----------------------------------------------------------------


def test_placa_duplicada_falla(conexion: Connection) -> None:
    placa = _placa()
    _vehiculo(conexion, placa=placa)
    _debe_fallar(
        conexion,
        SQL_VEHICULO,
        {"placa": placa, "cap": 10, "pt": "LUCG", "pr": None, "pn": None},
        "vehiculos_placa",
    )


def test_repartidor_sin_ficha_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        SQL_VEHICULO,
        {"placa": _placa(), "cap": 10, "pt": "REPARTIDOR", "pr": None, "pn": None},
        "vehiculos_propietario",
    )


def test_lucg_con_ficha_de_repartidor_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        SQL_VEHICULO,
        {"placa": _placa(), "cap": 10, "pt": "LUCG", "pr": _repartidor(conexion), "pn": None},
        "vehiculos_propietario",
    )


def test_proveedor_sin_nombre_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        SQL_VEHICULO,
        {"placa": _placa(), "cap": 10, "pt": "PROVEEDOR", "pr": None, "pn": None},
        "vehiculos_propietario",
    )


def test_propietarios_validos_pasan(conexion: Connection) -> None:
    _vehiculo(conexion, propietario_tipo="REPARTIDOR", propietario_repartidor=_repartidor(conexion))
    _vehiculo(conexion, propietario_tipo="PROVEEDOR", propietario_nombre="Proveedor 0021")


def test_capacidad_cero_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        SQL_VEHICULO,
        {"placa": _placa(), "cap": 0, "pt": "LUCG", "pr": None, "pn": None},
        "capacidad",
    )


def test_un_solo_vehiculo_por_defecto_por_repartidor(conexion: Connection) -> None:
    repartidor = _repartidor(conexion)
    conexion.execute(text(SQL_CONDUCTOR), {"v": _vehiculo(conexion), "r": repartidor, "d": True})
    conexion.execute(text(SQL_CONDUCTOR), {"v": _vehiculo(conexion), "r": repartidor, "d": False})
    _debe_fallar(
        conexion,
        SQL_CONDUCTOR,
        {"v": _vehiculo(conexion), "r": repartidor, "d": True},
        "vehiculo_por_defecto",
    )


def test_por_defecto_de_otro_repartidor_pasa(conexion: Connection) -> None:
    vehiculo = _vehiculo(conexion)
    conexion.execute(text(SQL_CONDUCTOR), {"v": vehiculo, "r": _repartidor(conexion), "d": True})
    conexion.execute(text(SQL_CONDUCTOR), {"v": vehiculo, "r": _repartidor(conexion), "d": True})


# Hojas de ruta: unicidad y transiciones ----------------------------------------


def test_una_hoja_por_repartidor_y_fecha(conexion: Connection) -> None:
    repartidor = _repartidor(conexion)
    _hoja(conexion, repartidor)
    _hoja(conexion, repartidor, fecha="2026-12-17")
    _debe_fallar(
        conexion,
        SQL_HOJA,
        {"r": repartidor, "f": "2026-12-16", "v": _vehiculo(conexion)},
        "hojas_ruta_unica",
    )


def test_hoja_nace_abierta(conexion: Connection) -> None:
    assert _estado(conexion, _hoja(conexion)) == "ABIERTA"


def test_en_curso_sin_salida_falla(conexion: Connection) -> None:
    hoja = _hoja(conexion)
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set estado = 'EN_CURSO' where id = :h",
        {"h": hoja},
        "hojas_ruta_salida",
    )


def test_abierta_a_en_curso_con_salida_pasa(conexion: Connection) -> None:
    assert _estado(conexion, _hoja_en_curso(conexion)) == "EN_CURSO"


def test_en_curso_a_cerrada_pasa(conexion: Connection) -> None:
    hoja = _hoja_en_curso(conexion)
    conexion.execute(
        text("update app.hojas_ruta set estado = 'CERRADA', regreso_en = now() where id = :h"), {"h": hoja}
    )
    assert _estado(conexion, hoja) == "CERRADA"


def test_en_curso_a_abierta_falla(conexion: Connection) -> None:
    hoja = _hoja_en_curso(conexion)
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set estado = 'ABIERTA', salida_en = null where id = :h",
        {"h": hoja},
        TRANSICION,
    )


def test_abierta_a_cerrada_falla(conexion: Connection) -> None:
    hoja = _hoja(conexion)
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set estado = 'CERRADA', salida_en = now() where id = :h",
        {"h": hoja},
        TRANSICION,
    )


def test_cerrada_no_reabre(conexion: Connection) -> None:
    hoja = _hoja_en_curso(conexion)
    conexion.execute(
        text("update app.hojas_ruta set estado = 'CERRADA', regreso_en = now() where id = :h"), {"h": hoja}
    )
    _debe_fallar(
        conexion, "update app.hojas_ruta set estado = 'EN_CURSO' where id = :h", {"h": hoja}, TRANSICION
    )


def test_vehiculo_cambia_en_abierta(conexion: Connection) -> None:
    hoja = _hoja(conexion)
    otro = _vehiculo(conexion)
    conexion.execute(text("update app.hojas_ruta set vehiculo_id = :v where id = :h"), {"v": otro, "h": hoja})
    actual = conexion.execute(text("select vehiculo_id from app.hojas_ruta where id = :h"), {"h": hoja})
    assert actual.scalar_one() == otro


def test_vehiculo_no_cambia_en_curso(conexion: Connection) -> None:
    hoja = _hoja_en_curso(conexion)
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set vehiculo_id = :v where id = :h",
        {"v": _vehiculo(conexion), "h": hoja},
        "el vehículo solo cambia con la hoja abierta",
    )


@pytest.mark.parametrize(
    "asignacion",
    [
        "fecha = fecha + 1",
        "repartidor_id = (select id from app.repartidores where id <> repartidor_id limit 1)",
        "numero = numero + 1000",
        "creada_por = gen_random_uuid()",
        "creado_en = now() - interval '1 day'",
    ],
)
def test_identidad_de_la_hoja_es_inmutable(conexion: Connection, asignacion: str) -> None:
    hoja = _hoja(conexion)
    _repartidor(conexion)  # al menos otro repartidor para el caso repartidor_id
    sql = f"update app.hojas_ruta set {asignacion} where id = :h"  # noqa: S608 - lista constante del módulo
    _debe_fallar(conexion, sql, {"h": hoja}, IDENTIDAD)


@pytest.mark.parametrize(
    "asignacion",
    [
        "salida_en = now() + interval '1 hour'",
        "salida_autorizada_por = gen_random_uuid()",
    ],
)
def test_salida_registrada_no_cambia(conexion: Connection, asignacion: str) -> None:
    hoja = _hoja_en_curso(conexion)
    sql = f"update app.hojas_ruta set {asignacion} where id = :h"  # noqa: S608 - lista constante del módulo
    _debe_fallar(conexion, sql, {"h": hoja}, "la salida ya registrada no se cambia")


def test_salida_km_se_fija_una_vez(conexion: Connection) -> None:
    hoja = _hoja_en_curso(conexion)
    conexion.execute(text("update app.hojas_ruta set salida_km = 120 where id = :h"), {"h": hoja})
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set salida_km = 130 where id = :h",
        {"h": hoja},
        "salida ya registrada",
    )


def test_salida_km_negativo_falla(conexion: Connection) -> None:
    hoja = _hoja(conexion)
    _debe_fallar(
        conexion,
        "update app.hojas_ruta set estado = 'EN_CURSO', salida_en = now(), salida_km = -1 where id = :h",
        {"h": hoja},
        "salida_km",
    )


# Permisos de lucg_api y RLS -----------------------------------------------------


def test_lucg_api_no_borra_hojas(conexion: Connection) -> None:
    hoja = _hoja(conexion)
    with _como(conexion):
        _debe_fallar(conexion, "delete from app.hojas_ruta where id = :h", {"h": hoja}, "permission denied")


def test_lucg_api_no_borra_vehiculos(conexion: Connection) -> None:
    vehiculo = _vehiculo(conexion)
    with _como(conexion):
        _debe_fallar(
            conexion, "delete from app.vehiculos where id = :v", {"v": vehiculo}, "permission denied"
        )


def test_lucg_api_reemplaza_conductores(conexion: Connection) -> None:
    vehiculo = _vehiculo(conexion)
    conexion.execute(text(SQL_CONDUCTOR), {"v": vehiculo, "r": _repartidor(conexion), "d": False})
    with _como(conexion):
        borrados = conexion.execute(
            text("delete from app.vehiculo_conductores where vehiculo_id = :v"), {"v": vehiculo}
        ).rowcount
    assert borrados == 1


def test_lucg_api_interno_crea_vehiculo_y_hoja(conexion: Connection) -> None:
    repartidor = _repartidor(conexion)
    with _como(conexion):
        hoja = _hoja(conexion, repartidor)
        conexion.execute(text(SQL_SALIDA), {"h": hoja})
        assert _estado(conexion, hoja) == "EN_CURSO"


def test_rls_activa_en_las_cinco_tablas(conexion: Connection) -> None:
    rls = conexion.execute(
        text(
            "select bool_and(relrowsecurity) from pg_class c join pg_namespace n on n.oid = c.relnamespace"
            " where n.nspname = 'app' and c.relname in ('tipos_vehiculo', 'categorias_licencia', 'vehiculos',"
            " 'vehiculo_conductores', 'hojas_ruta')"
        )
    ).scalar_one()
    assert rls is True


def test_una_cuenta_no_lee_vehiculos_ni_hojas(conexion: Connection) -> None:
    repartidor = _repartidor(conexion)
    hoja = _hoja(conexion, repartidor)
    vehiculo = conexion.execute(text("select vehiculo_id from app.hojas_ruta where id = :h"), {"h": hoja})
    conexion.execute(text(SQL_CONDUCTOR), {"v": vehiculo.scalar_one(), "r": repartidor, "d": True})
    cuenta = _id(
        conexion, "insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta 0021') returning id", {}
    )
    with _como(conexion, "cuenta", cuenta):
        conteos = tuple(
            conexion.execute(text(f"select count(*) from app.{tabla}")).scalar_one()  # noqa: S608 - constante
            for tabla in TABLAS_INTERNAS
        )
        tipos = conexion.execute(text("select count(*) from app.tipos_vehiculo")).scalar_one()
        categorias = conexion.execute(text("select count(*) from app.categorias_licencia")).scalar_one()
    assert conteos == (0, 0, 0)
    assert (tipos, categorias) == (4, 8)  # catálogos globales: lectura para todos


def test_una_cuenta_no_escribe_catalogos(conexion: Connection) -> None:
    cuenta = _id(
        conexion, "insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta 0021b') returning id", {}
    )
    with _como(conexion, "cuenta", cuenta):
        _debe_fallar(
            conexion,
            "insert into app.tipos_vehiculo (codigo, nombre) values ('BUS', 'Bus')",
            {},
            "permission denied|row-level security",
        )
