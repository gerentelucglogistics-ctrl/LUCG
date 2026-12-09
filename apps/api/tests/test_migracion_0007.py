"""Esquema de la migración 0007 (fase 1.3, D-08, D-11, D-12): hallazgos, cálculos, catálogo y reglas.

Se conectan como `postgres` dentro de una transacción que siempre termina en rollback.
"""

import json
import os
import uuid
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

MIGRACION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261206000000_0007_seguimiento_calidad.sql"
)
CONTROLES = [
    "FUERA_HORARIO",
    "MISMO_PUNTO",
    "MUNICIPIO_DISTINTO",
    "OFFLINE_TARDIO",
    "RAFAGA",
    "RECEPTOR_OTROS_SIN_NOMBRE",
    "SIN_COORDENADAS",
    "WEB_SIN_APP",
]
CONTROLES_POR_DEFECTO = {
    "WEB_SIN_APP": {"activo": True},
    "SIN_COORDENADAS": {"activo": True},
    "MISMO_PUNTO": {"activo": True, "max_por_dia": 5, "radio_m": 20},
    "RAFAGA": {"activo": True, "min_segundos": 60},
    "RECEPTOR_OTROS_SIN_NOMBRE": {"activo": True},
    "FUERA_HORARIO": {"activo": True, "desde": "06:00", "hasta": "21:00"},
    "OFFLINE_TARDIO": {"activo": True, "max_horas": 6},
    "MUNICIPIO_DISTINTO": {"activo": True},
}
CLAVES_0004 = {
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
            # `postgres` no es superusuario en Supabase: necesita pertenecer al rol para hacer SET ROLE.
            con.execute(text("grant lucg_api to postgres"))
            yield con
        finally:
            trans.rollback()
    engine.dispose()


def _cuenta(con: Connection) -> uuid.UUID:
    fila = con.execute(
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta migración 0007') returning id")
    ).scalar_one()
    return uuid.UUID(str(fila))


def _entrega(con: Connection, cuenta: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    """Como `postgres`: un envío y un evento IMILE_ENTREGA del conector (sin pasar por registrar_evento)."""
    envio = uuid.UUID(
        str(
            con.execute(
                text("insert into app.envios (cuenta_id) values (:c) returning id"), {"c": cuenta}
            ).scalar_one()
        )
    )
    evento = uuid.uuid4()
    con.execute(
        text(
            "insert into app.eventos (id, envio_id, cuenta_id, tipo, actor_tipo, hora_dispositivo)"
            " values (:id, :e, :c, 'IMILE_ENTREGA', 'CONECTOR', now())"
        ),
        {"id": evento, "e": envio, "c": cuenta},
    )
    return envio, evento


def _hallazgo(con: Connection, cuenta: uuid.UUID, envio: uuid.UUID, evento: uuid.UUID, control: str) -> None:
    con.execute(
        text(
            "insert into app.hallazgos_calidad (cuenta_id, envio_id, evento_id, dia, control, da_normalizado)"
            " values (:c, :e, :ev, :d, :ctl, 'da1')"
        ),
        {"c": cuenta, "e": envio, "ev": evento, "d": date(2026, 11, 4), "ctl": control},
    )


def _contrato(con: Connection, cuenta: uuid.UUID, reglas: dict[str, object]) -> uuid.UUID:
    fila = con.execute(
        text(
            "insert into app.contratos (cuenta_id, vigente_desde, reglas)"
            " values (:c, :d, cast(:r as jsonb)) returning id"
        ),
        {"c": cuenta, "d": date(2026, 12, 1), "r": json.dumps(reglas)},
    ).scalar_one()
    return uuid.UUID(str(fila))


def _bloque_relleno() -> str:
    """El bloque `do $$ … end $$;` final de la migración, tal como está en el archivo."""
    lineas = MIGRACION.read_text(encoding="utf-8").splitlines()
    inicio = max(i for i, linea in enumerate(lineas) if linea.startswith("do $$"))
    fin = next(i for i in range(inicio, len(lineas)) if lineas[i].startswith("end $$;"))
    # exec_driver_sql pasa por el formateo de psycopg: el %L de format() se escapa.
    return "\n".join(lineas[inicio : fin + 1]).replace("%", "%%")


@pytest.mark.parametrize("tabla", ["hallazgos_calidad", "calculos_calidad", "controles_calidad"])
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


def test_catalogo_tiene_los_8_controles_activos(conexion: Connection) -> None:
    filas = conexion.execute(
        text("select codigo, nombre, activo from app.controles_calidad order by codigo")
    ).all()
    assert [f.codigo for f in filas] == CONTROLES
    assert all(f.activo for f in filas)
    assert all(f.nombre for f in filas)


def test_rls_hallazgos_cuenta_ajena_ve_cero(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio, evento = _entrega(conexion, cuenta)
    _hallazgo(conexion, cuenta, envio, evento, "RAFAGA")
    conexion.execute(
        text(
            "insert into app.calculos_calidad"
            " (cuenta_id, dia, huella_umbrales, entregas, llegadas, hallazgos)"
            " values (:c, :d, 'h', 1, 0, 1)"
        ),
        {"c": cuenta, "d": date(2026, 11, 4)},
    )
    conexion.execute(text("set local role lucg_api"))
    for tabla in ("app.hallazgos_calidad", "app.calculos_calidad"):
        conexion.execute(text("select app.set_contexto('cuenta', :o, '{}')"), {"o": uuid.uuid4()})
        assert conexion.execute(text(f"select count(*) from {tabla}")).scalar_one() == 0  # noqa: S608
        # Ni la propia cuenta: en 1.3 no hay cuenta_propia (D-16).
        conexion.execute(text("select app.set_contexto('cuenta', :o, '{}')"), {"o": cuenta})
        assert conexion.execute(text(f"select count(*) from {tabla}")).scalar_one() == 0  # noqa: S608
        conexion.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))
        assert conexion.execute(text(f"select count(*) from {tabla}")).scalar_one() >= 1  # noqa: S608


def test_hallazgo_unico_por_evento_y_control(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio, evento = _entrega(conexion, cuenta)
    _hallazgo(conexion, cuenta, envio, evento, "RAFAGA")
    _hallazgo(conexion, cuenta, envio, evento, "FUERA_HORARIO")
    with pytest.raises(DBAPIError, match="hallazgos_calidad_evento_id_control_key"):
        _hallazgo(conexion, cuenta, envio, evento, "RAFAGA")


def test_hallazgo_control_fuera_del_catalogo_falla(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio, evento = _entrega(conexion, cuenta)
    with pytest.raises(DBAPIError, match="foreign key"):
        _hallazgo(conexion, cuenta, envio, evento, "INVENTADO")


def test_hallazgo_defaults(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    envio, evento = _entrega(conexion, cuenta)
    _hallazgo(conexion, cuenta, envio, evento, "WEB_SIN_APP")
    fila = conexion.execute(
        text("select detalle, calculado_en from app.hallazgos_calidad where evento_id = :e"), {"e": evento}
    ).one()
    assert fila.detalle == {}
    assert fila.calculado_en is not None


def test_calculo_unico_por_cuenta_y_dia(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    sql = text(
        "insert into app.calculos_calidad (cuenta_id, dia, huella_umbrales, entregas, llegadas, hallazgos)"
        " values (:c, :d, 'h', 3, 0, 0)"
    )
    conexion.execute(sql, {"c": cuenta, "d": date(2026, 11, 4)})
    with pytest.raises(DBAPIError, match="calculos_calidad_pkey"):
        conexion.execute(sql, {"c": cuenta, "d": date(2026, 11, 4)})


def test_default_reglas_trae_flete_y_controles(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    reglas = conexion.execute(
        text("insert into app.contratos (cuenta_id, vigente_desde) values (:c, :d) returning reglas"),
        {"c": cuenta, "d": date(2026, 12, 1)},
    ).scalar_one()
    assert reglas == {**CLAVES_0004, "flete_por_envio": None, "controles_calidad": CONTROLES_POR_DEFECTO}
    # D-09: ningún monto nuevo.
    assert reglas["multa"] == {"tipo": None, "valor": None}


def test_relleno_idempotente_conserva_lo_existente(conexion: Connection) -> None:
    """El bloque de 0007 es de antes de 0012 y toca TODOS los contratos de la base, incluidos los que otras
    pruebas confirmaron (no se borran) y a los que sí les cambia las reglas. Para reproducir aquel mundo se
    desactiva `t_contratos_inmutables` solo dentro de un savepoint que se revierte: es la única excepción
    de las pruebas a T-2.1-92 (D-07, D-08). Dos cuentas, una por contrato, para no chocar con
    `contratos_sin_traslape` (una restricción, sigue activa)."""
    propias = {
        "plazo_dias": 2,
        "flete_por_envio": 5000,
        "controles_calidad": {"RAFAGA": {"activo": True, "min_segundos": 90}},
    }
    contrato = _contrato(conexion, _cuenta(conexion), propias)
    sin_claves = _contrato(conexion, _cuenta(conexion), {"plazo_dias": 4})
    bloque = _bloque_relleno()
    leer = text("select reglas from app.contratos where id = :i")

    # Los inserts dejaron eventos pendientes del constraint trigger diferido: ALTER TABLE no corre con ellos.
    conexion.execute(text("set constraints all immediate"))
    sp = conexion.begin_nested()
    conexion.execute(text("alter table app.contratos disable trigger t_contratos_inmutables"))
    conexion.exec_driver_sql(bloque)
    primera = conexion.execute(leer, {"i": contrato}).scalar_one()
    rellenado = conexion.execute(leer, {"i": sin_claves}).scalar_one()
    conexion.exec_driver_sql(bloque)
    segunda = conexion.execute(leer, {"i": contrato}).scalar_one()
    relectura = conexion.execute(leer, {"i": sin_claves}).scalar_one()
    sp.rollback()

    assert _trigger_inmutables_habilitado(conexion)  # el rollback del savepoint lo dejó habilitado
    assert primera == propias  # lo existente gana; controles_calidad no se fusiona por control aquí (D-12)
    assert segunda == primera
    assert rellenado == {"plazo_dias": 4, "flete_por_envio": None, "controles_calidad": CONTROLES_POR_DEFECTO}
    assert relectura == rellenado


def _trigger_inmutables_habilitado(con: Connection) -> bool:
    estado = con.execute(
        text(
            "select tgenabled from pg_trigger"
            " where tgrelid = 'app.contratos'::regclass and tgname = 't_contratos_inmutables'"
        )
    ).scalar_one()
    return bool(estado == "O")


def test_trigger_contratos_inmutables_habilitado() -> None:
    """Con una conexión nueva, fuera de cualquier transacción de prueba: nada lo dejó desactivado."""
    engine = create_engine(os.environ["DATABASE_URL_ADMIN"])
    try:
        with engine.connect() as con:
            assert _trigger_inmutables_habilitado(con)
    finally:
        engine.dispose()


def test_indice_eventos_por_hora_dispositivo(conexion: Connection) -> None:
    definiciones = (
        conexion.execute(
            text("select indexdef from pg_indexes where schemaname = 'app' and tablename = 'eventos'")
        )
        .scalars()
        .all()
    )
    assert any(d.endswith("(cuenta_id, tipo, hora_dispositivo)") for d in definiciones), definiciones


@pytest.mark.parametrize(
    ("tabla", "sufijo"),
    [("hallazgos_calidad", "(cuenta_id, dia)"), ("hallazgos_calidad", "(cuenta_id, control, dia)")],
)
def test_indice_hallazgos(conexion: Connection, tabla: str, sufijo: str) -> None:
    definiciones = (
        conexion.execute(
            text("select indexdef from pg_indexes where schemaname = 'app' and tablename = :t"), {"t": tabla}
        )
        .scalars()
        .all()
    )
    assert any(d.endswith(sufijo) for d in definiciones), definiciones


def test_calculos_guardan_la_marca_de_agua(conexion: Connection) -> None:
    """ADR-015: llegadas evaluadas (obligatoria) y max(hora_servidor) de lo leído (null sin entregas)."""
    columnas = dict(
        conexion.execute(
            text(
                "select column_name, data_type || ':' || is_nullable from information_schema.columns"
                " where table_schema = 'app' and table_name = 'calculos_calidad'"
            )
        ).all()
    )
    assert columnas["llegadas"] == "integer:NO"
    assert columnas["marca_eventos"] == "timestamp with time zone:YES"
    cuenta = _cuenta(conexion)
    sql = (
        "insert into app.calculos_calidad (cuenta_id, dia, huella_umbrales, entregas, hallazgos)"
        " values (:c, :d, 'h', 0, 0)"
    )
    with pytest.raises(DBAPIError, match="llegadas"):
        conexion.execute(text(sql), {"c": cuenta, "d": date(2026, 11, 4)})
