# ruff: noqa: E501, S608
"""Esquema de la migración 0008 (fase 1.4): cargos, periodos, equivalencias, repartidores y tarifas.

Se conectan como `postgres` dentro de una transacción que siempre termina en rollback.
Cada intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga usable.
"""

import os
import uuid
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.fabricas import crear_actor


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


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


def _cuenta(con: Connection) -> uuid.UUID:
    fila = con.execute(
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta migración 0008') returning id")
    ).scalar_one()
    return uuid.UUID(str(fila))


def _coordinador(con: Connection) -> uuid.UUID:
    """Usuario real con rol `coordinador` (tiene `envios.corregir`), creado en la transacción de la prueba."""
    with Session(bind=con, join_transaction_mode="create_savepoint") as s:
        actor = crear_actor(s, "coordinador")
        s.commit()  # libera el savepoint; la transacción externa sigue y termina en rollback
    return actor


def _evento(con: Connection, envio: uuid.UUID, cuenta: uuid.UUID, tipo: str) -> uuid.UUID:
    """Inserta como `postgres` un evento con el actor que lo registra en la app: la entrega IMILE es del
    conector, el reverso (CORRECCION) de un coordinador real y el CARGO_GENERADO del sistema."""
    actor_tipo, actor_id = "SISTEMA", None
    if tipo == "IMILE_ENTREGA":
        actor_tipo = "CONECTOR"
    elif tipo == "CORRECCION":
        actor_tipo, actor_id = "USUARIO", _coordinador(con)
    evento = uuid.uuid4()
    con.execute(
        text(
            "insert into app.eventos (id, envio_id, cuenta_id, tipo, actor_tipo, actor_id, hora_dispositivo)"
            " values (:id, :e, :c, :t, :at, :a, now())"
        ),
        {"id": evento, "e": envio, "c": cuenta, "t": tipo, "at": actor_tipo, "a": actor_id},
    )
    return evento


def _repartidor(con: Connection, nombre: str = "Repartidor Prueba", **extra: Any) -> uuid.UUID:
    cols = {"nombre": nombre, **extra}
    columnas = ", ".join(cols)
    marcas = ", ".join(f":{k}" for k in cols)
    fila = con.execute(
        text(f"insert into app.repartidores ({columnas}) values ({marcas}) returning id"), cols
    )
    return uuid.UUID(str(fila.scalar_one()))


def _periodo(con: Connection, periodo: str = "2026-10") -> None:
    con.execute(
        text("insert into app.periodos_liquidacion (periodo) values (:p) on conflict do nothing"),
        {"p": periodo},
    )


class Base:
    def __init__(self, con: Connection) -> None:
        self.con = con
        self.cuenta = _cuenta(con)
        self.envio = uuid.UUID(
            str(
                con.execute(
                    text("insert into app.envios (cuenta_id) values (:c) returning id"), {"c": self.cuenta}
                ).scalar_one()
            )
        )
        self.entrega = _evento(con, self.envio, self.cuenta, "IMILE_ENTREGA")
        self.repartidor = _repartidor(con)
        _periodo(con)

    def cargo(
        self,
        *,
        version: int = 1,
        cantidad: int = 1,
        valor: str | None = None,
        periodo: str = "2026-10",
        periodo_entrega: str = "2026-10",
        revierte: uuid.UUID | None = None,
        concepto: str = "ENTREGA",
        evento_tipo: str = "CARGO_GENERADO",
    ) -> uuid.UUID:
        cargo_id = _evento(self.con, self.envio, self.cuenta, evento_tipo)
        unitario = "1000.00"
        self.con.execute(
            text(
                "insert into app.cargos (id, cuenta_id, envio_id, evento_entrega_id, concepto, repartidor_id,"
                " cantidad, valor_unitario, valor, hora_entrega, fecha_entrega, semana_iso, periodo_entrega,"
                " periodo, version, revierte_cargo_id)"
                " values (:id, :c, :e, :ev, :con, :r, :q, :u, :v, now(), :f, '2026-W42', :pe, :p, :ver, :rev)"
            ),
            {
                "id": cargo_id,
                "c": self.cuenta,
                "e": self.envio,
                "ev": self.entrega,
                "con": concepto,
                "r": self.repartidor,
                "q": cantidad,
                "u": unitario,
                "v": valor or str(cantidad * 1000),
                "f": date(2026, 10, 15),
                "pe": periodo_entrega,
                "p": periodo,
                "ver": version,
                "rev": revierte,
            },
        )
        return cargo_id


@pytest.mark.parametrize("tabla", ["cargos", "periodos_liquidacion"])
def test_rls_habilitada_solo_interno(conexion: Connection, tabla: str) -> None:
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
    assert list(politicas) == ["interno_todo"]


def test_rls_cargos_cuenta_ajena_y_propia_ven_cero(conexion: Connection) -> None:
    base = Base(conexion)
    base.cargo()
    conexion.execute(text("set local role lucg_api"))
    for tabla in ("app.cargos", "app.periodos_liquidacion"):
        conexion.execute(text("select app.set_contexto('cuenta', :o, '{}')"), {"o": uuid.uuid4()})
        assert conexion.execute(text(f"select count(*) from {tabla}")).scalar_one() == 0
        conexion.execute(text("select app.set_contexto('cuenta', :o, '{}')"), {"o": base.cuenta})
        assert conexion.execute(text(f"select count(*) from {tabla}")).scalar_one() == 0
        conexion.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))
        assert conexion.execute(text(f"select count(*) from {tabla}")).scalar_one() >= 1


@pytest.mark.parametrize(
    "sentencia",
    ["update app.cargos set motivo = 'x' where id = :id", "delete from app.cargos where id = :id"],
)
def test_cargos_inmutable_como_lucg_api_y_postgres(conexion: Connection, sentencia: str) -> None:
    cargo = Base(conexion).cargo()
    _debe_fallar(conexion, sentencia, {"id": cargo}, "inmutable")  # postgres: trigger
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))
    _debe_fallar(conexion, sentencia, {"id": cargo}, "permission denied")  # lucg_api: revoke


def test_cargo_version_unica(conexion: Connection) -> None:
    base = Base(conexion)
    base.cargo(version=1)
    with pytest.raises(DBAPIError, match="cargos_version_unica"), conexion.begin_nested():
        base.cargo(version=1)
    base.cargo(version=2)  # otra versión sí


def test_cargo_id_debe_ser_un_evento(conexion: Connection) -> None:
    base = Base(conexion)
    _debe_fallar(
        conexion,
        "insert into app.cargos (id, cuenta_id, envio_id, evento_entrega_id, concepto, cantidad, valor_unitario,"
        " valor, hora_entrega, fecha_entrega, semana_iso, periodo_entrega, periodo, version)"
        " values (gen_random_uuid(), :c, :e, :ev, 'ENTREGA', 1, 1, 1, now(), '2026-10-15', '2026-W42',"
        " '2026-10', '2026-10', 1)",
        {"c": base.cuenta, "e": base.envio, "ev": base.entrega},
        "foreign key",
    )


def test_reverso_exige_revierte_cargo_id_y_es_unico(conexion: Connection) -> None:
    base = Base(conexion)
    cargo = base.cargo()
    with pytest.raises(DBAPIError, match="check"), conexion.begin_nested():
        base.cargo(cantidad=-1, version=1, evento_tipo="CORRECCION")  # reverso sin revierte_cargo_id
    with pytest.raises(DBAPIError, match="check"), conexion.begin_nested():
        base.cargo(cantidad=1, version=2, revierte=cargo)  # revierte con cantidad +1
    base.cargo(cantidad=-1, version=1, revierte=cargo, evento_tipo="CORRECCION")
    with pytest.raises(DBAPIError, match="revierte_cargo_id_key"), conexion.begin_nested():
        base.cargo(cantidad=-1, version=1, revierte=cargo, evento_tipo="CORRECCION")  # segundo reverso


def test_cargo_valor_distinto_de_cantidad_por_unitario_falla(conexion: Connection) -> None:
    with pytest.raises(DBAPIError, match="check"):
        Base(conexion).cargo(valor="999.00")


def test_cargo_periodo_menor_que_periodo_entrega_falla(conexion: Connection) -> None:
    base = Base(conexion)
    _periodo(conexion, "2026-09")
    with pytest.raises(DBAPIError, match="check"):
        base.cargo(periodo="2026-09", periodo_entrega="2026-10")


def test_cargo_periodo_inexistente_falla(conexion: Connection) -> None:
    with pytest.raises(DBAPIError, match="foreign key"):
        Base(conexion).cargo(periodo="2026-11", periodo_entrega="2026-10")


def _cerrar(con: Connection, periodo: str = "2026-10") -> None:
    con.execute(
        text(
            "update app.periodos_liquidacion set estado = 'CERRADO', cerrado_en = now(), huella = 'h',"
            " totales = '{}'::jsonb where periodo = :p"
        ),
        {"p": periodo},
    )


def test_cargo_en_periodo_cerrado_falla(conexion: Connection) -> None:
    base = Base(conexion)
    base.cargo()
    _cerrar(conexion)
    with pytest.raises(DBAPIError, match="cerrado"):
        base.cargo(version=2)


def test_periodo_cerrado_no_se_reabre_ni_se_borra(conexion: Connection) -> None:
    Base(conexion)
    _cerrar(conexion)
    _debe_fallar(
        conexion,
        "update app.periodos_liquidacion set estado = 'ABIERTO' where periodo = '2026-10'",
        {},
        "cerrado",
    )
    _debe_fallar(
        conexion,
        "update app.periodos_liquidacion set huella = 'otra' where periodo = '2026-10'",
        {},
        "cerrado",
    )
    _debe_fallar(conexion, "delete from app.periodos_liquidacion where periodo = '2026-10'", {}, "cerrado")


def test_periodo_cerrado_sin_huella_falla(conexion: Connection) -> None:
    Base(conexion)
    _debe_fallar(
        conexion,
        "update app.periodos_liquidacion set estado = 'CERRADO', cerrado_en = now() where periodo = '2026-10'",
        {},
        "check",
    )


@pytest.mark.parametrize("periodo", ["2026-13", "26-10", "2026-1"])
def test_periodo_formato_invalido_falla(conexion: Connection, periodo: str) -> None:
    _debe_fallar(
        conexion, "insert into app.periodos_liquidacion (periodo) values (:p)", {"p": periodo}, "check"
    )


def test_equivalencia_confirmada_sin_repartidor_exige_motivo(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    rep = _repartidor(conexion)
    insertar = (
        "insert into app.equivalencias_repartidor (cuenta_id, nombre_externo_normalizado, repartidor_id, confirmado, motivo)"
        " values (:c, :n, :r, :conf, :m)"
    )
    _debe_fallar(
        conexion,
        insertar,
        {"c": cuenta, "n": "a", "r": None, "conf": True, "m": None},
        "equivalencia_no_liquidable_con_motivo",
    )
    _debe_fallar(
        conexion,
        insertar,
        {"c": cuenta, "n": "b", "r": None, "conf": True, "m": "  "},
        "equivalencia_no_liquidable_con_motivo",
    )
    _debe_fallar(
        conexion,
        insertar,
        {"c": cuenta, "n": "c", "r": rep, "conf": False, "m": None},
        "equivalencia_pendiente_sin_repartidor",
    )
    conexion.execute(
        text(insertar), {"c": cuenta, "n": "d", "r": None, "conf": True, "m": "No es repartidor"}
    )
    conexion.execute(text(insertar), {"c": cuenta, "n": "e", "r": rep, "conf": True, "m": None})
    conexion.execute(text(insertar), {"c": cuenta, "n": "f", "r": None, "conf": False, "m": None})


def test_equivalencia_columnas_de_sugerencia(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    sug = _repartidor(conexion)
    conexion.execute(
        text(
            "insert into app.equivalencias_repartidor (cuenta_id, nombre_externo_normalizado, sugerido_repartidor_id, distancia)"
            " values (:c, 'x', :s, 2)"
        ),
        {"c": cuenta, "s": sug},
    )
    _debe_fallar(
        conexion,
        "update app.equivalencias_repartidor set distancia = -1 where nombre_externo_normalizado = 'x'",
        {},
        "check",
    )


def test_documento_tipo_invalido_falla(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "insert into app.repartidores (nombre, tipo_documento, documento) values ('A', 'XX', '1')",
        {},
        "check",
    )


def test_documento_unico_por_tipo_y_numero(conexion: Connection) -> None:
    _repartidor(conexion, "Uno", tipo_documento="CC", documento="123")
    _repartidor(conexion, "Dos", tipo_documento="CE", documento="123")  # otro tipo: permitido
    _repartidor(conexion, "Tres")  # sin documento: permitido (varios)
    _repartidor(conexion, "Cuatro")
    with pytest.raises(DBAPIError, match="repartidores_documento_unico"):
        _repartidor(conexion, "Cinco", tipo_documento="CC", documento="123")


def test_repartidores_ya_no_tiene_tarifa_por_entrega(conexion: Connection) -> None:
    n = conexion.execute(
        text(
            "select count(*) from information_schema.columns where table_schema = 'app'"
            " and table_name = 'repartidores' and column_name in ('tarifa_por_entrega', 'tipo_documento', 'nombre_normalizado')"
        )
    ).scalar_one()
    assert n == 2
    assert (
        conexion.execute(
            text(
                "select count(*) from information_schema.columns where table_schema = 'app'"
                " and table_name = 'repartidores' and column_name = 'tarifa_por_entrega'"
            )
        ).scalar_one()
        == 0
    )


def _tarifa(
    con: Connection, rep: uuid.UUID, desde: date, hasta: date | None, municipio: str | None = None
) -> None:
    con.execute(
        text(
            "insert into app.tarifas_repartidor (repartidor_id, municipio_codigo, valor, vigente_desde, vigente_hasta)"
            " values (:r, :m, 1000, :d, :h)"
        ),
        {"r": rep, "m": municipio, "d": desde, "h": hasta},
    )


def test_tarifas_solapadas_fallan_y_general_con_municipio_conviven(conexion: Connection) -> None:
    rep = _repartidor(conexion)
    _tarifa(conexion, rep, date(2026, 10, 1), None)
    with pytest.raises(DBAPIError, match="tarifas_sin_solape"), conexion.begin_nested():
        _tarifa(conexion, rep, date(2026, 10, 15), date(2026, 10, 31))
    _tarifa(
        conexion, rep, date(2026, 10, 15), date(2026, 10, 31), municipio="05045"
    )  # municipio distinto de general
    otro = _repartidor(conexion, "Otro")
    _tarifa(conexion, otro, date(2026, 10, 15), None)  # otro repartidor
