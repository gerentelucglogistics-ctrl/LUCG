"""Migración 0034 (fase 5.1): tarifas de la cuenta, precio del envío, historial, peso y cobro único (ADR-040).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final). Cada
intento que debe fallar va en un SAVEPOINT (`begin_nested`); los intentos como `lucg_api` van en `_como(...)`.
La salida `app.tarifas_historia` se prueba además sobre `engine_lucg`, que entra como `lucg_api`.

La base local puede tener ya una tarifa general (no se borra): las pruebas que crean una la apartan antes con
`_sin_general`. Los montos son ficticios.
"""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.fabricas import _sembrar_tarifas, apartar_tarifa_general
from tests.test_migracion_0029 import _como, _debe_fallar, _id

MIGRACION = (
    Path(__file__).resolve().parents[3] / "supabase" / "migrations" / "20261229000000_0034_tarifas.sql"
)
INMUTABLES = ("tarifa_revisiones", "tarifa_valores", "precios_envio_historial", "pesos_envio")

SQL_TARIFA = (
    "insert into app.tarifas_cuenta (cuenta_id, vigente_desde, vigente_hasta, creado_por)"
    " values (:c, :desde, :hasta, :u) returning id"
)
SQL_REVISION = (
    "insert into app.tarifa_revisiones (tarifa_id, cuenta_id, numero, tipo, motivo, creado_por)"
    " values (:t, :c, :numero, :tipo, :motivo, :u) returning id"
)
SQL_VALORES = (
    "insert into app.tarifa_valores (revision_id, cuenta_id, municipio_codigo, zona_id, base,"
    " kilos_incluidos, kilo_adicional, bulto_adicional, devolucion) values (:r, :c, :mun, :zona, :base,"
    " :kilos, :kilo, :bulto, :devolucion) returning id"
)
SQL_PRECIO = (
    "insert into app.precios_envio (envio_id, cuenta_id, situacion_precio, motivo, fecha_aceptacion,"
    " tarifa_id, valores_id, total) values (:e, :c, :situacion, :motivo, :fecha, :t, :v, :total)"
    " returning envio_id"
)
SQL_HISTORIAL = (
    "insert into app.precios_envio_historial (envio_id, cuenta_id, causa, despues)"
    " values (:e, :c, :causa, cast('{}' as jsonb)) returning id"
)
SQL_PESO = (
    "insert into app.pesos_envio (envio_id, cuenta_id, nuevo, origen)"
    " values (:e, :c, 4.5, 'DECLARADO') returning id"
)
SQL_LISTA = (
    "insert into app.listas_facturables (cuenta_id, periodo, evento_facturable, contenido, huella,"
    " confirmada_por) values (:c, :per, 'ENTREGADO', cast('{}' as jsonb), repeat('b', 64), :u) returning id"
)
SQL_RENGLON = (
    "insert into app.lista_facturable_envios (lista_id, cuenta_id, envio_id, clase, hecho_en, valor)"
    " values (:l, :c, :e, :clase, now(), :valor) returning id"
)


def _hoy(con: Connection) -> date:
    return con.execute(text("select (now() at time zone 'America/Bogota')::date")).scalar_one()


def _usuario(con: Connection) -> uuid.UUID:
    usuario = uuid.uuid4()
    con.execute(
        text(
            "insert into app.usuarios (id, org_tipo, nombre, roles, estado)"
            " values (:u, 'lucg', 'Usuario de prueba', '{superadministrador}', 'ACTIVO')"
        ),
        {"u": usuario},
    )
    return usuario


def _cuenta(con: Connection, tipo: str = "ALIADO") -> uuid.UUID:
    return _id(
        con,
        "insert into app.cuentas (tipo, nombre) values (cast(:t as app.tipo_cuenta), :n) returning id",
        {"t": tipo, "n": f"Cuenta 0034 {uuid.uuid4().hex[:8]}"},
    )


def _envio(con: Connection, cuenta: uuid.UUID) -> uuid.UUID:
    return _id(con, "insert into app.envios (cuenta_id) values (:c) returning id", {"c": cuenta})


@contextmanager
def _historia(con: Connection) -> Iterator[None]:
    """Enciende la salida de las fábricas y la apaga enseguida."""
    con.execute(text("select set_config('app.tarifas_historia', 'on', true)"))
    yield
    con.execute(text("select set_config('app.tarifas_historia', 'off', true)"))


def _sin_general(con: Connection) -> None:
    """`apartar_tarifa_general` sobre la conexión de la fixture, que siempre se revierte."""
    with Session(bind=con, join_transaction_mode="create_savepoint") as s:
        apartar_tarifa_general(s)
        s.commit()


def _valores(revision: uuid.UUID, cuenta: uuid.UUID | None, **cambios: Any) -> dict[str, Any]:
    base = {"r": revision, "c": cuenta, "mun": None, "zona": None, "base": 8000, "kilos": 5}
    return base | {"kilo": 500, "bulto": 2000, "devolucion": None} | cambios


def _tarifa(
    con: Connection,
    cuenta: uuid.UUID | None,
    desde: date | None = None,
    hasta: date | None = None,
) -> dict[str, Any]:
    """Tarifa (`t`) con su revisión 1 (`r`) y la fila de todos los destinos (`v`). Admite historia pasada."""
    p: dict[str, Any] = {"c": cuenta, "desde": desde or _hoy(con), "hasta": hasta, "u": _usuario(con)}
    with _historia(con):
        p["t"] = _id(con, SQL_TARIFA, p)
    p["r"] = _id(con, SQL_REVISION, p | {"numero": 1, "tipo": "CREADA", "motivo": None})
    p["v"] = _id(con, SQL_VALORES, _valores(p["r"], cuenta))
    return p


def _precio(envio: uuid.UUID, cuenta: uuid.UUID, tarifa: dict[str, Any] | None = None) -> dict[str, Any]:
    p: dict[str, Any] = {"e": envio, "c": cuenta, "situacion": "SIN_TARIFA", "motivo": None}
    p |= {"fecha": "2026-12-20", "t": None, "v": None, "total": None}
    if tarifa is not None:
        p |= {"situacion": "CON_PRECIO", "t": tarifa["t"], "v": tarifa["v"], "total": 8000}
    return p


def _lista(con: Connection, cuenta: uuid.UUID, periodo: str, usuario: uuid.UUID) -> uuid.UUID:
    return _id(con, SQL_LISTA, {"c": cuenta, "per": periodo, "u": usuario})


def _renglon(
    lista: uuid.UUID, cuenta: uuid.UUID, envio: uuid.UUID, clase: str, valor: int | None
) -> dict[str, Any]:
    return {"l": lista, "c": cuenta, "e": envio, "clase": clase, "valor": valor}


def _sembrado(con: Connection) -> dict[str, Any]:
    """Una fila en cada tabla nueva para una cuenta aliada."""
    cuenta = _cuenta(con)
    p = _tarifa(con, cuenta)
    p["e"] = _envio(con, cuenta)
    con.execute(text(SQL_PRECIO), _precio(p["e"], cuenta, p))
    con.execute(text(SQL_HISTORIAL), {"e": p["e"], "c": cuenta, "causa": "INICIAL"})
    con.execute(text(SQL_PESO), {"e": p["e"], "c": cuenta})
    return p


def _correr_migracion(con: Connection) -> None:
    # Las filas sembradas dejan comprobaciones diferidas pendientes y así no se puede crear un índice.
    con.execute(text("set constraints all immediate"))
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    con.exec_driver_sql(sql)


# Migración y catálogo ----------------------------------------------------------


def test_cabecera_de_la_migracion() -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    for frase in (
        "0034 · Fase 5.1 · ADR-040",
        "Orden de operaciones",
        "Idempotente: se puede reejecutar",
        "Este archivo no se edita una vez aplicado",
    ):
        assert frase in sql


def test_el_archivo_corre_dos_veces_sin_error(conexion: Connection) -> None:
    _sembrado(conexion)
    _correr_migracion(conexion)
    _correr_migracion(conexion)


def test_catalogo_de_servicios(conexion: Connection) -> None:
    filas = conexion.execute(text("select codigo, nombre, activo from app.servicios")).all()
    assert [tuple(f) for f in filas] == [("ULTIMA_MILLA", "Última milla", True)]
    with _como(conexion):
        _debe_fallar(
            conexion, "insert into app.servicios (codigo, nombre) values ('X', 'X')", {}, "permission denied"
        )
        _debe_fallar(conexion, "update app.servicios set nombre = 'X'", {}, "permission denied")


def test_un_envio_con_servicio_nulo_se_sigue_insertando(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    with _como(conexion):
        envio = _id(
            conexion,
            "insert into app.envios (cuenta_id, servicio) values (:c, null) returning id",
            {"c": cuenta},
        )
    assert envio


@pytest.mark.parametrize(
    ("asignacion", "patron"),
    [("servicio = 'OTRO'", "envios_servicio_fk"), ("peso_kg = 0", "envios_peso_positivo")],
)
def test_servicio_y_peso_del_envio(conexion: Connection, asignacion: str, patron: str) -> None:
    envio = _envio(conexion, _cuenta(conexion))
    sql = f"update app.envios set {asignacion} where id = :e"  # noqa: S608 - lista constante
    _debe_fallar(conexion, sql, {"e": envio}, patron)


# Vigencias ---------------------------------------------------------------------


@pytest.mark.parametrize("general", [False, True], ids=["cuenta", "generales"])
def test_dos_vigencias_no_se_traslapan(conexion: Connection, general: bool) -> None:
    _sin_general(conexion)
    cuenta = None if general else _cuenta(conexion)
    p = _tarifa(conexion, cuenta)
    otra = p | {"desde": _hoy(conexion) + timedelta(days=10)}
    _debe_fallar(conexion, SQL_TARIFA, otra, "tarifas_cuenta_sin_traslape")


def test_la_general_y_la_de_una_cuenta_conviven(conexion: Connection) -> None:
    _sin_general(conexion)
    _tarifa(conexion, None)
    assert _tarifa(conexion, _cuenta(conexion))["t"]


def test_una_tarifa_nueva_no_es_retroactiva(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    p = {"c": cuenta, "desde": _hoy(conexion) - timedelta(days=1), "hasta": None, "u": _usuario(conexion)}
    _debe_fallar(conexion, SQL_TARIFA, p, "no puede ser retroactiva")


# Revisiones y valores ----------------------------------------------------------


def test_revision_sin_fila_de_todos_los_destinos_falla_al_confirmar(conexion: Connection) -> None:
    p = _tarifa(conexion, _cuenta(conexion))
    with pytest.raises(DBAPIError, match="todos los destinos"), conexion.begin_nested():
        _id(conexion, SQL_REVISION, p | {"numero": 2, "tipo": "EDITADA", "motivo": None})
        conexion.execute(text("set constraints all immediate"))


def test_revision_con_dos_filas_de_todos_los_destinos_falla(conexion: Connection) -> None:
    p = _tarifa(conexion, _cuenta(conexion))
    _debe_fallar(conexion, SQL_VALORES, _valores(p["r"], p["c"]), "tarifa_valores_un_destino")


def test_dos_filas_del_mismo_municipio_y_zona_fallan(conexion: Connection) -> None:
    p = _tarifa(conexion, _cuenta(conexion))
    zona = conexion.execute(text("select id, municipio_codigo from app.zonas order by codigo limit 1")).one()
    for extra in ({"mun": zona.municipio_codigo}, {"mun": zona.municipio_codigo, "zona": zona.id}):
        fila = _valores(p["r"], p["c"], **extra)
        _id(conexion, SQL_VALORES, fila)
        _debe_fallar(conexion, SQL_VALORES, fila, "tarifa_valores_un_destino")


@pytest.mark.parametrize(
    ("cambios", "patron"),
    [
        ({"base": 0}, "tarifa_valores_base"),
        ({"base": 1_000_000_001}, "tarifa_valores_base"),
        ({"devolucion": 0}, "tarifa_valores_devolucion"),
        ({"kilos": None}, "tarifa_valores_kilos"),
        ({"bulto": -1}, "tarifa_valores_bulto_adicional"),
    ],
)
def test_checks_de_los_valores(conexion: Connection, cambios: dict[str, Any], patron: str) -> None:
    p = _tarifa(conexion, _cuenta(conexion))
    municipio = conexion.execute(
        text("select codigo from app.municipios order by codigo limit 1")
    ).scalar_one()
    _debe_fallar(conexion, SQL_VALORES, _valores(p["r"], p["c"], mun=municipio, **cambios), patron)


def test_una_zona_exige_su_municipio(conexion: Connection) -> None:
    p = _tarifa(conexion, _cuenta(conexion))
    zona = conexion.execute(text("select id from app.zonas order by codigo limit 1")).scalar_one()
    _debe_fallar(conexion, SQL_VALORES, _valores(p["r"], p["c"], zona=zona), "tarifa_valores_zona")


@pytest.mark.parametrize("motivo", [None, "corto"], ids=["sin_motivo", "corto"])
def test_la_correccion_exige_motivo(conexion: Connection, motivo: str | None) -> None:
    p = _tarifa(conexion, _cuenta(conexion))
    fila = p | {"numero": 2, "tipo": "CORREGIDA", "motivo": motivo}
    _debe_fallar(conexion, SQL_REVISION, fila, "tarifa_revisiones_motivo")


def test_revision_y_valores_son_de_la_cuenta_de_su_tarifa(conexion: Connection) -> None:
    p = _tarifa(conexion, _cuenta(conexion))
    otra = _cuenta(conexion)
    fila = p | {"c": otra, "numero": 2, "tipo": "EDITADA", "motivo": None}
    _debe_fallar(conexion, SQL_REVISION, fila, "cuenta de su tarifa")
    _debe_fallar(conexion, SQL_VALORES, _valores(p["r"], otra), "cuenta de su revisión")


# Nada se borra ni se reescribe -------------------------------------------------


@pytest.mark.parametrize("tabla", INMUTABLES)
def test_revisiones_valores_historial_y_pesos_son_de_solo_agregar(conexion: Connection, tabla: str) -> None:
    p = _sembrado(conexion)
    for sql in (
        f"update app.{tabla} set cuenta_id = cuenta_id where cuenta_id = :c",  # noqa: S608 - lista constante
        f"delete from app.{tabla} where cuenta_id = :c",  # noqa: S608 - lista constante
    ):
        _debe_fallar(conexion, sql, p, f"app.{tabla} es inmutable")
        with _como(conexion):
            _debe_fallar(conexion, sql, p, "permission denied")


def test_una_tarifa_no_se_borra(conexion: Connection) -> None:
    p = _tarifa(conexion, _cuenta(conexion), _hoy(conexion) + timedelta(days=5))
    sql = "delete from app.tarifas_cuenta where id = :t"
    _debe_fallar(conexion, sql, p, "no se borra")
    with _como(conexion):
        _debe_fallar(conexion, sql, p, "permission denied")


@pytest.mark.parametrize("cobrado", [False, True], ids=["sin_cobrar", "cobrado"])
def test_una_fila_de_precio_no_se_borra(conexion: Connection, cobrado: bool) -> None:
    p = _sembrado(conexion)
    if cobrado:
        lista = _lista(conexion, p["c"], "2026-12", p["u"])
        conexion.execute(text(SQL_RENGLON), _renglon(lista, p["c"], p["e"], "FACTURABLE", 8000))
    # El historial apunta a la fila: se prueba con un envío sin historial para que lo impida el trigger.
    envio = _envio(conexion, p["c"])
    conexion.execute(text(SQL_PRECIO), _precio(envio, p["c"]))
    sql = "delete from app.precios_envio where envio_id = :e"
    _debe_fallar(conexion, sql, {"e": envio}, "no se borra")
    _debe_fallar(conexion, sql, p, "no se borra")
    with _como(conexion):
        _debe_fallar(conexion, sql, p, "permission denied")


@pytest.mark.parametrize(
    "asignacion",
    [
        "vigente_desde = vigente_desde - 1",
        "vigente_desde = vigente_desde + 1",
        "servicio = 'ULTIMA_MILLA', creado_en = creado_en - interval '1 hour'",
        "creado_por = gen_random_uuid()",
        "cuenta_id = null",
        "vigente_hasta = vigente_desde - 1",
        "revision_actual = revision_actual - 1",
    ],
)
def test_una_tarifa_vigente_no_se_reescribe(conexion: Connection, asignacion: str) -> None:
    p = _tarifa(conexion, _cuenta(conexion), _hoy(conexion) - timedelta(days=5))
    conexion.execute(text("update app.tarifas_cuenta set revision_actual = 2 where id = :t"), p)
    sql = f"update app.tarifas_cuenta set {asignacion} where id = :t"  # noqa: S608 - lista constante
    _debe_fallar(conexion, sql, p, "inmutable|vigencia_valida")


def test_una_tarifa_vigente_se_cierra_y_se_vuelve_a_cerrar(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    p = _tarifa(conexion, _cuenta(conexion), hoy - timedelta(days=5))
    cerrar = text("update app.tarifas_cuenta set vigente_hasta = :h where id = :t")
    with _como(conexion):
        for hasta in (hoy + timedelta(days=3), hoy + timedelta(days=9), hoy - timedelta(days=1)):
            conexion.execute(cerrar, p | {"h": hasta})
        conexion.execute(text("update app.tarifas_cuenta set revision_actual = 2 where id = :t"), p)


@pytest.mark.parametrize("dias", [-2, None], ids=["muy_atras", "reabrir"])
def test_una_tarifa_vigente_no_se_cierra_en_el_pasado_ni_se_reabre(
    conexion: Connection, dias: int | None
) -> None:
    hoy = _hoy(conexion)
    p = _tarifa(conexion, _cuenta(conexion), hoy - timedelta(days=9), hoy + timedelta(days=2))
    hasta = None if dias is None else hoy + timedelta(days=dias)
    sql = "update app.tarifas_cuenta set vigente_hasta = :h where id = :t"
    _debe_fallar(conexion, sql, p | {"h": hasta}, "inmutable")


def test_una_tarifa_cerrada_en_el_pasado_no_se_mueve(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    p = _tarifa(conexion, _cuenta(conexion), hoy - timedelta(days=20), hoy - timedelta(days=10))
    sql = "update app.tarifas_cuenta set vigente_hasta = :h where id = :t"
    _debe_fallar(conexion, sql, p | {"h": hoy + timedelta(days=1)}, "inmutable")


def test_una_tarifa_futura_cambia_de_fecha_desde_hoy(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    p = _tarifa(conexion, _cuenta(conexion), hoy + timedelta(days=5))
    mover = "update app.tarifas_cuenta set vigente_desde = :d where id = :t"
    _debe_fallar(conexion, mover, p | {"d": hoy - timedelta(days=1)}, "no se lleva al pasado")
    with _como(conexion):
        conexion.execute(text(mover), p | {"d": hoy + timedelta(days=8)})
        conexion.execute(text(mover), p | {"d": hoy})


@pytest.mark.parametrize("tabla", ["tarifas_cuenta", "precios_envio"])
def test_lucg_api_no_cambia_la_cuenta_de_una_tarifa_ni_de_un_precio(conexion: Connection, tabla: str) -> None:
    p = _sembrado(conexion)
    with _como(conexion):
        sql = f"update app.{tabla} set cuenta_id = cuenta_id where cuenta_id = :c"  # noqa: S608
        _debe_fallar(conexion, sql, p, "permission denied")


def test_la_salida_de_historia_no_sirve_con_lucg_api(engine_lucg: Engine) -> None:
    with engine_lucg.connect() as con:
        trans = con.begin()
        try:
            con.execute(text("select app.set_contexto('lucg', null, '{superadministrador}')"))
            cuenta = _cuenta(con, "DIRECTO")
            p = {"c": cuenta, "desde": _hoy(con), "hasta": None, "u": _usuario(con)}
            p["t"] = _id(con, SQL_TARIFA, p)
            con.execute(text("select set_config('app.tarifas_historia', 'on', true)"))
            atras = p | {"c": _cuenta(con), "desde": _hoy(con) - timedelta(days=30)}
            _debe_fallar(con, SQL_TARIFA, atras, "no puede ser retroactiva")
            _debe_fallar(
                con,
                "update app.tarifas_cuenta set vigente_desde = vigente_desde - 30 where id = :t",
                p,
                "inmutable",
            )
        finally:
            trans.rollback()


# Precio del envío --------------------------------------------------------------


def test_un_aliado_no_usa_la_general(conexion: Connection) -> None:
    _sin_general(conexion)
    general = _tarifa(conexion, None)
    aliado = _cuenta(conexion)
    sql_precio = _precio(_envio(conexion, aliado), aliado, general)
    _debe_fallar(conexion, SQL_PRECIO, sql_precio, "tarifa no es de la cuenta")
    directo = _cuenta(conexion, "DIRECTO")
    with _como(conexion):
        assert _id(conexion, SQL_PRECIO, _precio(_envio(conexion, directo), directo, general))


def test_una_cuenta_no_usa_la_tarifa_de_otra(conexion: Connection) -> None:
    ajena = _tarifa(conexion, _cuenta(conexion, "DIRECTO"))
    cuenta = _cuenta(conexion, "DIRECTO")
    envio = _envio(conexion, cuenta)
    _debe_fallar(conexion, SQL_PRECIO, _precio(envio, cuenta, ajena), "tarifa no es de la cuenta")
    conexion.execute(text(SQL_PRECIO), _precio(envio, cuenta))
    _debe_fallar(
        conexion,
        "update app.precios_envio set situacion_precio = 'CON_PRECIO', tarifa_id = :t, valores_id = :v,"
        " total = 8000 where envio_id = :e",
        ajena | {"e": envio},
        "tarifa no es de la cuenta",
    )


def test_los_valores_del_precio_son_de_su_tarifa(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    propia = _tarifa(conexion, cuenta)
    otra = _tarifa(conexion, _cuenta(conexion))
    fila = _precio(_envio(conexion, cuenta), cuenta, propia) | {"v": otra["v"]}
    _debe_fallar(conexion, SQL_PRECIO, fila, "valores no son de la tarifa")


def test_el_precio_es_de_la_cuenta_del_envio(conexion: Connection) -> None:
    envio = _envio(conexion, _cuenta(conexion))
    _debe_fallar(conexion, SQL_PRECIO, _precio(envio, _cuenta(conexion)), "cuenta del envío")


@pytest.mark.parametrize(
    ("cambios", "patron"),
    [
        ({"situacion": "CON_PRECIO"}, "precios_envio_con_precio"),
        ({"total": 100}, "precios_envio_sin_total"),
        ({"fecha": None}, "precios_envio_fecha"),
        ({"situacion": "PRECIO_AL_LLEGAR"}, "precios_envio_fecha"),
        ({"motivo": "SIN_DESTINO"}, "precios_envio_sin_destino"),
        ({"motivo": "OTRO"}, "precios_envio_motivo"),
        ({"situacion": "POR_ACEPTAR"}, "precios_envio_situacion"),
    ],
)
def test_checks_del_precio(conexion: Connection, cambios: dict[str, Any], patron: str) -> None:
    cuenta = _cuenta(conexion)
    fila = _precio(_envio(conexion, cuenta), cuenta) | cambios
    _debe_fallar(conexion, SQL_PRECIO, fila, patron)


def test_sin_destino_conserva_la_tarifa(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    tarifa = _tarifa(conexion, cuenta)
    fila = _precio(_envio(conexion, cuenta), cuenta) | {"motivo": "SIN_DESTINO", "t": tarifa["t"]}
    assert _id(conexion, SQL_PRECIO, fila)


def test_el_precio_de_un_envio_cobrado_no_cambia(conexion: Connection) -> None:
    p = _sembrado(conexion)
    cambiar = "update app.precios_envio set total = 9000 where envio_id = :e"
    with _como(conexion):
        conexion.execute(text(cambiar), p)
    lista = _lista(conexion, p["c"], "2026-12", p["u"])
    conexion.execute(text(SQL_RENGLON), _renglon(lista, p["c"], p["e"], "FACTURABLE", 9000))
    _debe_fallar(conexion, cambiar, p, "ya se cobró")
    with _como(conexion):
        _debe_fallar(conexion, cambiar, p, "ya se cobró")


def test_la_fila_que_falta_a_un_envio_cobrado_se_crea(conexion: Connection) -> None:
    cuenta, usuario = _cuenta(conexion), _usuario(conexion)
    envio = _envio(conexion, cuenta)
    lista = _lista(conexion, cuenta, "2026-12", usuario)
    conexion.execute(text(SQL_RENGLON), _renglon(lista, cuenta, envio, "FACTURABLE", None))
    with _como(conexion):
        assert _id(conexion, SQL_PRECIO, _precio(envio, cuenta)) == envio


# Cobro único -------------------------------------------------------------------


@pytest.mark.parametrize("primera", ["FACTURABLE", "DEVUELTO"])
def test_un_envio_no_se_cobra_en_dos_listas(conexion: Connection, primera: str) -> None:
    cuenta, usuario = _cuenta(conexion), _usuario(conexion)
    envio = _envio(conexion, cuenta)
    segunda = "DEVUELTO" if primera == "FACTURABLE" else "FACTURABLE"
    lista = _lista(conexion, cuenta, "2026-11", usuario)
    conexion.execute(text(SQL_RENGLON), _renglon(lista, cuenta, envio, primera, 3000))
    otra = _lista(conexion, cuenta, "2026-12", usuario)
    fila = _renglon(otra, cuenta, envio, segunda, 3000)
    _debe_fallar(conexion, SQL_RENGLON, fila, "lista_facturable_un_cobro")


def test_devuelto_sin_valor_y_despues_facturable_se_admite(conexion: Connection) -> None:
    cuenta, usuario = _cuenta(conexion), _usuario(conexion)
    envio = _envio(conexion, cuenta)
    lista = _lista(conexion, cuenta, "2026-11", usuario)
    conexion.execute(text(SQL_RENGLON), _renglon(lista, cuenta, envio, "DEVUELTO", None))
    otra = _lista(conexion, cuenta, "2026-12", usuario)
    assert _id(conexion, SQL_RENGLON, _renglon(otra, cuenta, envio, "FACTURABLE", 8000))


def test_una_lista_anterior_conserva_sus_filas_sin_valor(conexion: Connection) -> None:
    cuenta, usuario = _cuenta(conexion), _usuario(conexion)
    lista = _lista(conexion, cuenta, "2026-12", usuario)
    for clase in ("FACTURABLE", "DEVUELTO"):
        conexion.execute(  # como lo inserta la API anterior: sin `valor`
            text(
                "insert into app.lista_facturable_envios (lista_id, cuenta_id, envio_id, clase, hecho_en)"
                " values (:l, :c, :e, :clase, now())"
            ),
            {"l": lista, "c": cuenta, "e": _envio(conexion, cuenta), "clase": clase},
        )
    _correr_migracion(conexion)
    filas = conexion.execute(
        text(
            "select clase, valor, cobrado from app.lista_facturable_envios where lista_id = :l order by clase"
        ),
        {"l": lista},
    ).all()
    assert [tuple(f) for f in filas] == [("DEVUELTO", None, False), ("FACTURABLE", None, True)]


# Filas de los envíos existentes ------------------------------------------------


def _evento(con: Connection, envio: uuid.UUID, cuenta: uuid.UUID, tipo: str, **campos: Any) -> None:
    con.execute(
        text(
            "insert into app.eventos (id, envio_id, cuenta_id, tipo, actor_tipo, hora_servidor,"
            " hora_dispositivo, payload) values (gen_random_uuid(), :e, :c, cast(:t as app.tipo_evento),"
            " 'CONECTOR', :hs, :hd, cast(:p as jsonb))"
        ),
        {
            "e": envio,
            "c": cuenta,
            "t": tipo,
            "hs": campos.get("servidor", "2026-12-10T15:00:00Z"),
            "hd": campos.get("dispositivo"),
            "p": json.dumps(campos.get("payload", {})),
        },
    )


def test_cada_envio_existente_recibe_su_fila_de_precio(conexion: Connection) -> None:
    aliado, directo = _cuenta(conexion), _cuenta(conexion, "DIRECTO")
    casos = ("directo", "llegada", "llegada_futura", "escaneo", "sin_llegada", "anunciado", "conflicto")
    envios = {c: _envio(conexion, directo if c == "directo" else aliado) for c in casos}
    # La llegada usa el Scan Time (03:00 UTC del 9 es el 8 en Bogotá) sin pasar del día de registro.
    _evento(conexion, envios["llegada"], aliado, "IMILE_LLEGADA", dispositivo="2026-12-09T03:00:00Z")
    _evento(conexion, envios["llegada"], aliado, "IMILE_ENTREGA", servidor="2026-12-12T15:00:00Z")
    _evento(conexion, envios["llegada_futura"], aliado, "IMILE_LLEGADA", dispositivo="2026-12-30T15:00:00Z")
    _evento(
        conexion,
        envios["escaneo"],
        aliado,
        "RECEPCION_ESCANEO",
        dispositivo="2026-12-01T15:00:00Z",
    )
    _evento(conexion, envios["sin_llegada"], aliado, "IMILE_ENTREGA", dispositivo="2026-12-07T15:00:00Z")
    _evento(
        conexion,
        envios["conflicto"],
        aliado,
        "IMILE_LLEGADA",
        payload={"_servidor": {"conflicto": "de prueba"}},
    )
    _correr_migracion(conexion)
    filas = conexion.execute(
        text(
            "select envio_id, situacion_precio, fecha_aceptacion, fecha_provisional, total"
            " from app.precios_envio where envio_id = any(:ids)"
        ),
        {"ids": list(envios.values())},
    ).all()
    vistas = {f.envio_id: (f.situacion_precio, f.fecha_aceptacion, f.fecha_provisional) for f in filas}
    assert {caso: vistas[e] for caso, e in envios.items()} == {
        "directo": ("SIN_TARIFA", _hoy(conexion), False),
        "llegada": ("SIN_TARIFA", date(2026, 12, 8), False),
        "llegada_futura": ("SIN_TARIFA", date(2026, 12, 10), False),
        "escaneo": ("SIN_TARIFA", date(2026, 12, 10), False),
        "sin_llegada": ("SIN_TARIFA", date(2026, 12, 7), True),
        "anunciado": ("PRECIO_AL_LLEGAR", None, False),
        "conflicto": ("PRECIO_AL_LLEGAR", None, False),
    }
    assert all(f.total is None for f in filas)
    sin_fila = conexion.execute(
        text(
            "select count(*) from app.envios e where not exists"
            " (select 1 from app.precios_envio p where p.envio_id = e.id)"
        )
    ).scalar_one()
    assert sin_fila == 0
    servicios = conexion.execute(
        text("select distinct servicio from app.envios where id = any(:ids)"), {"ids": list(envios.values())}
    ).scalars()
    assert list(servicios) == ["ULTIMA_MILLA"]


# Fábricas de las pruebas -------------------------------------------------------


def _generales(con: Connection) -> int:
    return con.execute(text("select count(*) from app.tarifas_cuenta where cuenta_id is null")).scalar_one()


def test_apartar_la_general_la_devuelve_al_revertir(conexion: Connection) -> None:
    _sin_general(conexion)
    _tarifa(conexion, None)
    sp = conexion.begin_nested()
    conexion.execute(text("set local role lucg_api"))
    with Session(bind=conexion, join_transaction_mode="create_savepoint") as s:
        apartar_tarifa_general(s)
        assert s.execute(text("select current_user")).scalar_one() == "lucg_api"  # vuelve al rol que había
        s.commit()
    conexion.execute(text("reset role"))
    assert _generales(conexion) == 0
    sp.rollback()
    assert _generales(conexion) == 1


def test_apartar_la_general_falla_con_una_conexion_lucg_api(engine_lucg: Engine) -> None:
    with engine_lucg.connect() as con:
        trans = con.begin()
        try:
            con.execute(text("select app.set_contexto('lucg', null, '{superadministrador}')"))
            antes = _generales(con)
            with Session(bind=con, join_transaction_mode="create_savepoint") as s:
                with pytest.raises(RuntimeError, match="`sesion_lucg` sobre `conexion`"):
                    apartar_tarifa_general(s)
            assert _generales(con) == antes
        finally:
            trans.rollback()


@pytest.mark.parametrize("cobrado", [False, True], ids=["sin_cobrar", "cobrado"])
def test_la_siembra_conserva_la_fila_de_precio_que_ya_habia(conexion: Connection, cobrado: bool) -> None:
    cuenta, usuario = _cuenta(conexion), _usuario(conexion)
    envio = _envio(conexion, cuenta)
    conexion.execute(text(SQL_PRECIO), _precio(envio, cuenta))
    if cobrado:
        lista = _lista(conexion, cuenta, "2026-12", usuario)
        conexion.execute(text(SQL_RENGLON), _renglon(lista, cuenta, envio, "FACTURABLE", None))
    with Session(bind=conexion, join_transaction_mode="create_savepoint") as s:
        _sembrar_tarifas(s, cuenta, usuario, envio)
        s.commit()
    fila = conexion.execute(
        text("select situacion_precio, total from app.precios_envio where envio_id = :e"), {"e": envio}
    ).one()
    assert tuple(fila) == ("SIN_TARIFA", None)
    for tabla in ("tarifas_cuenta", *INMUTABLES):
        sql = text(f"select count(*) from app.{tabla} where cuenta_id = :c")  # noqa: S608 - lista constante
        assert conexion.execute(sql, {"c": cuenta}).scalar_one() == 1


# RLS ---------------------------------------------------------------------------


@pytest.mark.parametrize("tabla", ["tarifas_cuenta", "precios_envio", *INMUTABLES])
def test_una_cuenta_no_lee_ni_lo_suyo(conexion: Connection, tabla: str) -> None:
    p = _sembrado(conexion)
    sql = text(f"select count(*) from app.{tabla} where cuenta_id = :c")  # noqa: S608 - lista constante
    with _como(conexion):
        assert conexion.execute(sql, p).scalar_one() == 1
    with _como(conexion, "cuenta", p["c"]):
        assert conexion.execute(sql, p).scalar_one() == 0
        assert conexion.execute(text("select count(*) from app.servicios")).scalar_one() == 0
