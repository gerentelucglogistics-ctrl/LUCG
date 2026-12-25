# ruff: noqa: E501, S608
"""Migración 0012 (fase 2.1): contratos sin traslape, sin huecos e inmutables; estado de cuentas; normalización.

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final).
Cada intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga usable.
"""

import json
import re
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

from app.modules.cuentas.reglas import FormatoReporte, ReglasContrato

MIGRACION = (
    Path(__file__).resolve().parents[3] / "supabase" / "migrations" / "20261209000100_0012_contratos.sql"
)


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


def _hoy(con: Connection) -> date:
    return con.execute(text("select (now() at time zone 'America/Bogota')::date")).scalar_one()


def _cuenta(con: Connection) -> uuid.UUID:
    fila = con.execute(
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta migración 0012') returning id")
    ).scalar_one()
    return uuid.UUID(str(fila))


def _contrato(
    con: Connection,
    cuenta: uuid.UUID,
    desde: date,
    hasta: date | None = None,
    reglas: dict[str, object] | None = None,
    *,
    historia: bool = True,
) -> uuid.UUID:
    """Inserta un contrato; con `historia` (por defecto) puede ser retroactivo, como en una base con pasado."""
    con.execute(
        text("select set_config('app.contratos_historia', :v, true)"), {"v": "on" if historia else "off"}
    )
    fila = con.execute(
        text(
            "insert into app.contratos (cuenta_id, vigente_desde, vigente_hasta, reglas)"
            " values (:c, :d, :h, coalesce(cast(:r as jsonb), '{\"plazo_dias\": 3}'::jsonb)) returning id"
        ),
        {"c": cuenta, "d": desde, "h": hasta, "r": json.dumps(reglas) if reglas is not None else None},
    ).scalar_one()
    con.execute(text("select set_config('app.contratos_historia', 'off', true)"))
    return uuid.UUID(str(fila))


def _hasta(con: Connection, contrato: uuid.UUID) -> date | None:
    return con.execute(
        text("select vigente_hasta from app.contratos where id = :i"), {"i": contrato}
    ).scalar_one()


# --- traslape y vigencia -----------------------------------------------------------------------


def test_traslape_misma_cuenta_falla(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    _contrato(conexion, cuenta, hoy - timedelta(days=20), hoy - timedelta(days=5))
    with pytest.raises(DBAPIError, match="contratos_sin_traslape"), conexion.begin_nested():
        _contrato(conexion, cuenta, hoy - timedelta(days=10))


def test_traslape_cuentas_distintas_pasa(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    _contrato(conexion, _cuenta(conexion), hoy - timedelta(days=20))
    _contrato(conexion, _cuenta(conexion), hoy - timedelta(days=20))


def test_vigencia_invertida_falla(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    with pytest.raises(DBAPIError, match="contratos_vigencia_valida"), conexion.begin_nested():
        _contrato(conexion, _cuenta(conexion), hoy, hoy - timedelta(days=1))


# --- huecos (constraint trigger diferido) --------------------------------------------------------


def _huecos_inmediato(con: Connection) -> None:
    con.execute(text("set constraints all immediate"))


def test_huecos_con_hueco_falla(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    with pytest.raises(DBAPIError, match="huecos"), conexion.begin_nested():
        _contrato(conexion, cuenta, hoy - timedelta(days=20), hoy - timedelta(days=10))
        _contrato(conexion, cuenta, hoy - timedelta(days=5))
        _huecos_inmediato(conexion)


def test_huecos_cadena_continua_pasa(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    with conexion.begin_nested():
        _contrato(conexion, cuenta, hoy - timedelta(days=20), hoy - timedelta(days=10))
        _contrato(conexion, cuenta, hoy - timedelta(days=9))
        _huecos_inmediato(conexion)


def test_huecos_dos_abiertos_falla(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    # Dos contratos abiertos siempre se traslapan: la exclusión los rechaza al insertar (el trigger de huecos
    # es la segunda defensa de la misma regla).
    with pytest.raises(DBAPIError, match=r"contratos_sin_traslape|huecos"), conexion.begin_nested():
        _contrato(conexion, cuenta, hoy - timedelta(days=20))
        _contrato(conexion, cuenta, hoy + timedelta(days=5))
        _huecos_inmediato(conexion)


# --- inmutabilidad -----------------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["postgres", "lucg_api"])
def test_inmutable_delete_falla(conexion: Connection, rol: str) -> None:
    contrato = _contrato(conexion, _cuenta(conexion), _hoy(conexion) - timedelta(days=5))
    if rol == "lucg_api":
        conexion.execute(text("set local role lucg_api"))
        conexion.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))
        patron = "permission denied"
    else:
        patron = "no se borra"
    _debe_fallar(conexion, "delete from app.contratos where id = :i", {"i": contrato}, patron)


def test_inmutable_delete_de_contrato_futuro_tambien_falla(conexion: Connection) -> None:
    contrato = _contrato(conexion, _cuenta(conexion), _hoy(conexion) + timedelta(days=5))
    _debe_fallar(conexion, "delete from app.contratos where id = :i", {"i": contrato}, "no se borra")


def test_inmutable_reglas_de_contrato_vigente_falla(conexion: Connection) -> None:
    contrato = _contrato(conexion, _cuenta(conexion), _hoy(conexion) - timedelta(days=5))
    _debe_fallar(
        conexion,
        "update app.contratos set reglas = '{\"plazo_dias\": 9}'::jsonb where id = :i",
        {"i": contrato},
        "inmutable",
    )


def test_inmutable_vigente_desde_de_contrato_vigente_falla(conexion: Connection) -> None:
    contrato = _contrato(conexion, _cuenta(conexion), _hoy(conexion) - timedelta(days=5))
    _debe_fallar(
        conexion,
        "update app.contratos set vigente_desde = vigente_desde - 1 where id = :i",
        {"i": contrato},
        "inmutable",
    )


def test_inmutable_cerrar_contrato_vigente_pasa(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    contrato = _contrato(conexion, _cuenta(conexion), hoy - timedelta(days=5))
    conexion.execute(
        text("update app.contratos set vigente_hasta = :h where id = :i"),
        {"h": hoy - timedelta(days=1), "i": contrato},
    )
    assert _hasta(conexion, contrato) == hoy - timedelta(days=1)


def test_inmutable_cerrar_en_el_pasado_lejano_falla(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    contrato = _contrato(conexion, _cuenta(conexion), hoy - timedelta(days=5))
    _debe_fallar(
        conexion,
        "update app.contratos set vigente_hasta = :h where id = :i",
        {"h": hoy - timedelta(days=3), "i": contrato},
        "inmutable",
    )


def test_inmutable_cerrado_en_el_pasado_no_cambia(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    contrato = _contrato(conexion, _cuenta(conexion), hoy - timedelta(days=20), hoy - timedelta(days=10))
    _debe_fallar(
        conexion,
        "update app.contratos set reglas = '{\"plazo_dias\": 9}'::jsonb where id = :i",
        {"i": contrato},
        "inmutable",
    )


def test_inmutable_contrato_futuro_se_edita(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    contrato = _contrato(conexion, _cuenta(conexion), hoy + timedelta(days=5))
    conexion.execute(
        text(
            "update app.contratos set reglas = '{\"plazo_dias\": 9}'::jsonb,"
            " vigente_desde = vigente_desde + 3 where id = :i"
        ),
        {"i": contrato},
    )
    assert (
        conexion.execute(
            text("select reglas ->> 'plazo_dias' from app.contratos where id = :i"), {"i": contrato}
        ).scalar_one()
        == "9"
    )


# --- nada retroactivo (WR-03) ----------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["postgres", "lucg_api"])
def test_insertar_contrato_retroactivo_en_cuenta_con_contratos_falla(conexion: Connection, rol: str) -> None:
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    _contrato(conexion, cuenta, hoy - timedelta(days=20), hoy + timedelta(days=9))
    if rol == "lucg_api":
        conexion.execute(text("set local role lucg_api"))
        conexion.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))
    with pytest.raises(DBAPIError, match="retroactivo"), conexion.begin_nested():
        _contrato(conexion, cuenta, hoy - timedelta(days=1), historia=False)


def test_insertar_primer_contrato_en_el_pasado_y_siguiente_desde_hoy_pasa(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    anterior = _contrato(conexion, cuenta, hoy - timedelta(days=20), historia=False)
    conexion.execute(
        text("update app.contratos set vigente_hasta = :h where id = :i"),
        {"h": hoy - timedelta(days=1), "i": anterior},
    )
    _contrato(conexion, cuenta, hoy, historia=False)
    _huecos_inmediato(conexion)


@pytest.mark.parametrize(
    "asignacion",
    [
        "vigente_desde = (now() at time zone 'America/Bogota')::date - 1",
        "cuenta_id = (select id from app.cuentas where id <> cuenta_id limit 1)",
        "creado_en = creado_en - interval '30 days'",
    ],
)
def test_contrato_futuro_no_se_lleva_al_pasado_ni_cambia_de_cuenta(
    conexion: Connection, asignacion: str
) -> None:
    _cuenta(conexion)
    contrato = _contrato(conexion, _cuenta(conexion), _hoy(conexion) + timedelta(days=5))
    _debe_fallar(conexion, f"update app.contratos set {asignacion} where id = :i", {"i": contrato}, "futuro")


def test_la_puerta_de_historia_no_aparece_en_la_api() -> None:
    """`app.contratos_historia` solo existe para las fábricas de pruebas: ningún módulo de la API lo usa."""
    app = Path(__file__).resolve().parents[1] / "app"
    usos = [str(p) for p in app.rglob("*.py") if "contratos_historia" in p.read_text(encoding="utf-8")]
    assert usos == []


# --- reanudación tras un contrato cerrado sin siguiente (WR-02) -------------------------------------


def test_hueco_de_reanudacion_pasa(conexion: Connection) -> None:
    """Último contrato cerrado antes de hoy sin siguiente: el nuevo desde hoy o después deja un hueco pasado."""
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    with conexion.begin_nested():
        _contrato(conexion, cuenta, hoy - timedelta(days=30), hoy - timedelta(days=10))
        _contrato(conexion, cuenta, hoy + timedelta(days=2), historia=False)
        _huecos_inmediato(conexion)


def test_hueco_con_el_anterior_aun_vigente_falla(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    with pytest.raises(DBAPIError, match="huecos"), conexion.begin_nested():
        _contrato(conexion, cuenta, hoy - timedelta(days=30), hoy + timedelta(days=3))
        _contrato(conexion, cuenta, hoy + timedelta(days=6), historia=False)
        _huecos_inmediato(conexion)


# --- re-cierre del contrato vigente cuando su siguiente es programado ------------------------------


def _cadena_programada(con: Connection) -> tuple[uuid.UUID, uuid.UUID, date]:
    hoy = _hoy(con)
    cuenta = _cuenta(con)
    anterior = _contrato(con, cuenta, hoy - timedelta(days=20), hoy + timedelta(days=9))
    siguiente = _contrato(con, cuenta, hoy + timedelta(days=10))
    return anterior, siguiente, hoy


def test_inmutable_recierre_hacia_atras_pasa(conexion: Connection) -> None:
    anterior, _, hoy = _cadena_programada(conexion)
    conexion.execute(
        text("update app.contratos set vigente_hasta = :h where id = :i"),
        {"h": hoy + timedelta(days=4), "i": anterior},
    )
    assert _hasta(conexion, anterior) == hoy + timedelta(days=4)


def test_inmutable_recierre_hacia_adelante_pasa(conexion: Connection) -> None:
    anterior, siguiente, hoy = _cadena_programada(conexion)
    # Orden sin traslape: primero el programado se corre, después el vigente se alarga.
    conexion.execute(
        text("update app.contratos set vigente_desde = :d where id = :i"),
        {"d": hoy + timedelta(days=15), "i": siguiente},
    )
    conexion.execute(
        text("update app.contratos set vigente_hasta = :h where id = :i"),
        {"h": hoy + timedelta(days=14), "i": anterior},
    )
    assert _hasta(conexion, anterior) == hoy + timedelta(days=14)


def test_inmutable_recierre_al_pasado_falla(conexion: Connection) -> None:
    anterior, _, hoy = _cadena_programada(conexion)
    _debe_fallar(
        conexion,
        "update app.contratos set vigente_hasta = :h where id = :i",
        {"h": hoy - timedelta(days=3), "i": anterior},
        "inmutable",
    )


def test_inmutable_recierre_con_siguiente_ya_vigente_falla(conexion: Connection) -> None:
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    anterior = _contrato(conexion, cuenta, hoy - timedelta(days=20), hoy - timedelta(days=5))
    _contrato(conexion, cuenta, hoy - timedelta(days=4))
    for destino in (hoy - timedelta(days=6), hoy + timedelta(days=1)):
        _debe_fallar(
            conexion,
            "update app.contratos set vigente_hasta = :h where id = :i",
            {"h": destino, "i": anterior},
            "inmutable",
        )


def test_inmutable_recierre_reabrir_falla(conexion: Connection) -> None:
    anterior, _, _ = _cadena_programada(conexion)
    _debe_fallar(
        conexion, "update app.contratos set vigente_hasta = null where id = :i", {"i": anterior}, "inmutable"
    )


# --- UPDATE sin cambios ------------------------------------------------------------------------------


def _vigente_y_cerrado(con: Connection) -> list[uuid.UUID]:
    hoy = _hoy(con)
    reglas = {"plazo_dias": 3}
    return [
        _contrato(con, _cuenta(con), hoy - timedelta(days=5), reglas=reglas),
        _contrato(con, _cuenta(con), hoy - timedelta(days=20), hoy - timedelta(days=10), reglas=reglas),
    ]


@pytest.mark.parametrize("asignacion", ["reglas = reglas", "reglas = '{\"plazo_dias\": 3}'::jsonb || reglas"])
def test_inmutable_update_sin_cambios_pasa(conexion: Connection, asignacion: str) -> None:
    for contrato in _vigente_y_cerrado(conexion):
        antes = conexion.execute(
            text("select reglas::text from app.contratos where id = :i"), {"i": contrato}
        ).scalar_one()
        conexion.execute(text(f"update app.contratos set {asignacion} where id = :i"), {"i": contrato})
        despues = conexion.execute(
            text("select reglas::text from app.contratos where id = :i"), {"i": contrato}
        ).scalar_one()
        assert despues == antes


@pytest.mark.parametrize(
    "asignacion",
    [
        "reglas = reglas || '{\"plazo_dias\": 9}'::jsonb",
        "reglas = jsonb_set(reglas, '{plazo_dias}', '3.0'::jsonb)",
    ],
)
def test_inmutable_update_sin_cambios_rechaza_cambios(conexion: Connection, asignacion: str) -> None:
    contrato = _vigente_y_cerrado(conexion)[0]
    _debe_fallar(
        conexion, f"update app.contratos set {asignacion} where id = :i", {"i": contrato}, "inmutable"
    )


# --- privilegios de lucg_api -------------------------------------------------------------------------


@pytest.mark.parametrize("tabla", ["app.contratos", "app.cuentas", "app.usuarios"])
def test_delete_lucg_api_sin_privilegio(conexion: Connection, tabla: str) -> None:
    privilegio = conexion.execute(
        text("select has_table_privilege('lucg_api', :t, 'DELETE')"), {"t": tabla}
    ).scalar_one()
    assert privilegio is False


# --- cuentas -----------------------------------------------------------------------------------------


def test_estado_de_cuenta_solo_activa_o_inactiva(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    conexion.execute(text("update app.cuentas set estado = 'INACTIVA' where id = :i"), {"i": cuenta})
    _debe_fallar(
        conexion,
        "update app.cuentas set estado = 'BORRADA' where id = :i",
        {"i": cuenta},
        "cuentas_estado_valido",
    )


def test_clausula_transmision_es_nulable(conexion: Connection) -> None:
    columna = conexion.execute(
        text(
            "select data_type, is_nullable from information_schema.columns"
            " where table_schema = 'app' and table_name = 'cuentas' and column_name = 'clausula_transmision'"
        )
    ).one()
    assert (columna.data_type, columna.is_nullable) == ("jsonb", "YES")


# --- claves del esquema ------------------------------------------------------------------------------


def _claves_del_archivo(nombre: str) -> set[str]:
    patron = rf"^\s*{nombre} text\[\] := array\[(.*)\];"
    for linea in MIGRACION.read_text(encoding="utf-8").splitlines():
        coincide = re.match(patron, linea)
        if coincide:
            return set(re.findall(r"'([^']+)'", coincide.group(1)))
    raise AssertionError(f"no se encontró la línea {nombre}")


# Claves de `FormatoReporte` nacidas después de la 0012, que ya está en prod y no se edita.
CLAVES_POSTERIORES_A_0012 = {"envio_diario"}  # D-07 de 4.2


def test_claves_reglas_sql_igual_a_esquema() -> None:
    assert _claves_del_archivo("claves_reglas") == set(ReglasContrato.model_fields)
    assert _claves_del_archivo("claves_formato") | CLAVES_POSTERIORES_A_0012 == set(
        FormatoReporte.model_fields
    )


# --- normalización (D-10) ----------------------------------------------------------------------------


def _bloque_normalizar() -> str:
    lineas = MIGRACION.read_text(encoding="utf-8").splitlines()
    inicio = lineas.index("-- normalizar:inicio")
    fin = lineas.index("-- normalizar:fin")
    # exec_driver_sql pasa por el formateo de psycopg: el % de raise se escapa.
    return "\n".join(lineas[inicio + 1 : fin]).replace("%", "%%")


def _sin_restricciones(con: Connection) -> None:
    """Quita (DDL transaccional, se revierte) lo que 0012 agrega, para sembrar datos como estaban antes."""
    con.execute(
        text(
            "alter table app.contratos drop constraint contratos_sin_traslape,"
            " drop constraint contratos_vigencia_valida"
        )
    )
    con.execute(text("alter table app.cuentas drop constraint cuentas_estado_valido"))
    con.execute(text("drop trigger t_contratos_inmutables on app.contratos"))
    con.execute(text("drop trigger t_contratos_sin_huecos on app.contratos"))


def _normalizar(con: Connection) -> None:
    con.exec_driver_sql(_bloque_normalizar())


def test_normalizacion_estado_de_cuenta(conexion: Connection) -> None:
    _sin_restricciones(conexion)
    a, b, c = _cuenta(conexion), _cuenta(conexion), _cuenta(conexion)
    conexion.execute(text("update app.cuentas set estado = ' activa ' where id = :i"), {"i": a})
    conexion.execute(text("update app.cuentas set estado = 'RARO' where id = :i"), {"i": b})
    conexion.execute(text("update app.cuentas set estado = 'inactiva' where id = :i"), {"i": c})
    _normalizar(conexion)
    estados = dict(
        conexion.execute(
            text("select id, estado from app.cuentas where id in (:a, :b, :c)"), {"a": a, "b": b, "c": c}
        ).all()
    )
    assert estados == {a: "ACTIVA", b: "ACTIVA", c: "INACTIVA"}


def test_normalizacion_cadena_con_traslape(conexion: Connection) -> None:
    _sin_restricciones(conexion)
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    primero = _contrato(conexion, cuenta, hoy - timedelta(days=30))
    segundo = _contrato(conexion, cuenta, hoy - timedelta(days=20))
    _normalizar(conexion)
    assert _hasta(conexion, primero) == hoy - timedelta(days=21)
    assert _hasta(conexion, segundo) is None


def test_normalizacion_cadena_con_hueco(conexion: Connection) -> None:
    _sin_restricciones(conexion)
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    primero = _contrato(conexion, cuenta, hoy - timedelta(days=30), hoy - timedelta(days=25))
    _contrato(conexion, cuenta, hoy - timedelta(days=20))
    _normalizar(conexion)
    assert _hasta(conexion, primero) == hoy - timedelta(days=21)


def test_normalizacion_misma_fecha_de_inicio_aborta_solo_con_conteo(conexion: Connection) -> None:
    _sin_restricciones(conexion)
    cuenta = _cuenta(conexion)
    desde = _hoy(conexion) - timedelta(days=10)
    _contrato(conexion, cuenta, desde)
    _contrato(conexion, cuenta, desde)
    with pytest.raises(DBAPIError) as error, conexion.begin_nested():
        _normalizar(conexion)
    mensaje = str(error.value.orig).splitlines()[0]
    assert re.fullmatch(
        r".*0012: 1 cuentas con dos contratos del mismo inicio, 0 contratos con vigente_hasta < vigente_desde",
        mensaje,
    )
    assert str(cuenta) not in str(error.value.orig)


def test_normalizacion_vigencia_invertida_aborta(conexion: Connection) -> None:
    _sin_restricciones(conexion)
    hoy = _hoy(conexion)
    _contrato(conexion, _cuenta(conexion), hoy - timedelta(days=10), hoy - timedelta(days=20))
    with pytest.raises(DBAPIError) as error, conexion.begin_nested():
        _normalizar(conexion)
    mensaje = str(error.value.orig).splitlines()[0]
    assert re.fullmatch(
        r".*0012: 0 cuentas con dos contratos del mismo inicio, 1 contratos con vigente_hasta < vigente_desde",
        mensaje,
    )
    assert str(hoy.year) not in mensaje


def test_normalizacion_es_idempotente_y_no_toca_cadenas_validas(conexion: Connection) -> None:
    _sin_restricciones(conexion)
    hoy = _hoy(conexion)
    cuenta = _cuenta(conexion)
    primero = _contrato(conexion, cuenta, hoy - timedelta(days=30), hoy - timedelta(days=21))
    segundo = _contrato(conexion, cuenta, hoy - timedelta(days=20))
    _normalizar(conexion)
    _normalizar(conexion)
    assert _hasta(conexion, primero) == hoy - timedelta(days=21)
    assert _hasta(conexion, segundo) is None
