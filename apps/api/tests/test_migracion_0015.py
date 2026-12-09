# Los fragmentos SQL de los f-strings son literales de la propia prueba (parametrize), nunca una entrada externa.
# ruff: noqa: E501, S608
"""Migración 0015 (fase 2.3): relaciones, recepción, actas, notificaciones, buckets y destinatarios.

D-04, D-08, D-11, D-12, D-13. Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con
rollback al final). Cada intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga
usable; las escrituras como `lucg_api` van en `_como(...)`.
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
    Path(__file__).resolve().parents[3] / "supabase" / "migrations" / "20261211000000_0015_recepcion.sql"
)
HUELLA = "a" * 64
CONGELADA = "es inmutable"
YA_FIJADO = "valor ya fijado"
TRANSICION = "transición de acta inválida"


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


@contextmanager
def _como(con: Connection, org_tipo: str, org_id: uuid.UUID | None, rol: str) -> Iterator[None]:
    sp = con.begin_nested()
    try:
        con.execute(text("set local role lucg_api"))
        con.execute(
            text("select app.set_contexto(:t, :o, cast(:r as text[]))"),
            {"t": org_tipo, "o": org_id, "r": "{" + rol + "}"},
        )
        yield
    finally:
        sp.rollback()
        con.execute(text("reset role"))


def _cuenta(con: Connection, nombre: str = "Cuenta 0015") -> uuid.UUID:
    return uuid.UUID(
        str(
            con.execute(
                text("insert into app.cuentas (tipo, nombre) values ('ALIADO', :n) returning id"),
                {"n": nombre},
            ).scalar_one()
        )
    )


def _relacion(con: Connection, cuenta: uuid.UUID) -> uuid.UUID:
    return uuid.UUID(
        str(
            con.execute(
                text(
                    "insert into app.relaciones (cuenta_id, nombre_archivo, sha256, formato, ruta_original,"
                    " fecha_anunciada, estado, creado_por) values (:c, 'llegada.xlsx', :h, 'XLSX',"
                    " 'relaciones/x.xlsx', current_date, 'ABIERTA', gen_random_uuid()) returning id"
                ),
                {"c": cuenta, "h": HUELLA},
            ).scalar_one()
        )
    )


def _acta(
    con: Connection, cuenta: uuid.UUID, relacion: uuid.UUID, numero: int = 1, **extra: Any
) -> uuid.UUID:
    columnas = ", ".join(extra)
    valores = ", ".join(f":{k}" for k in extra)
    sql = (
        "insert into app.actas_recepcion (cuenta_id, relacion_id, numero, tipo, contenido, huella, cerrada_por,"
        f" cerrada_en{', ' + columnas if extra else ''}) values (:c, :r, :n, 'PRINCIPAL', cast('{{}}' as jsonb),"
        f" :h, gen_random_uuid(), now(){', ' + valores if extra else ''}) returning id"
    )
    return uuid.UUID(
        str(
            con.execute(
                text(sql), {"c": cuenta, "r": relacion, "n": numero, "h": HUELLA, **extra}
            ).scalar_one()
        )
    )


@pytest.fixture
def acta(conexion: Connection) -> tuple[uuid.UUID, uuid.UUID]:
    cuenta = _cuenta(conexion)
    return cuenta, _acta(conexion, cuenta, _relacion(conexion, cuenta))


def _actualizar_como_interno(
    con: Connection, acta_id: uuid.UUID, asignacion: str, patron: str | None
) -> None:
    sql = f"update app.actas_recepcion set {asignacion} where id = :i"
    with _como(con, "lucg", None, "coordinador"):
        if patron is None:
            assert con.execute(text(sql), {"i": acta_id}).rowcount == 1
        else:
            _debe_fallar(con, sql, {"i": acta_id}, patron)


# --- inmutabilidad del acta (D-11) ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "asignacion",
    [
        "contenido = cast('{\"x\": 1}' as jsonb)",
        "huella = repeat('b', 64)",
        "numero = 2",
        "tipo = 'COMPLEMENTARIA'",
        "relacion_id = gen_random_uuid()",
        "cuenta_id = gen_random_uuid()",
        "cerrada_por = gen_random_uuid()",
        "cerrada_en = now() - interval '1 day'",
    ],
)
def test_columnas_congeladas_no_cambian(
    conexion: Connection, acta: tuple[uuid.UUID, uuid.UUID], asignacion: str
) -> None:
    _actualizar_como_interno(conexion, acta[1], asignacion, CONGELADA)


def test_lucg_api_no_borra_actas(conexion: Connection, acta: tuple[uuid.UUID, uuid.UUID]) -> None:
    with _como(conexion, "lucg", None, "superadministrador"):
        _debe_fallar(
            conexion, "delete from app.actas_recepcion where id = :i", {"i": acta[1]}, "permission denied"
        )


@pytest.mark.parametrize(
    "tabla",
    [
        "relaciones",
        "relacion_filas",
        "relacion_bultos",
        "recepcion_novedades",
        "notificaciones",
        "acta_renglones",
    ],
)
def test_lucg_api_no_borra_nada_de_la_fase(conexion: Connection, tabla: str) -> None:
    with _como(conexion, "lucg", None, "superadministrador"):
        _debe_fallar(conexion, f"delete from app.{tabla}", {}, "permission denied")


# --- transiciones de estado (D-12) ---------------------------------------------------------------------


def test_emitida_a_aceptada_tacita(conexion: Connection, acta: tuple[uuid.UUID, uuid.UUID]) -> None:
    _actualizar_como_interno(conexion, acta[1], "estado = 'ACEPTADA_TACITA', aceptada_en = now()", None)


def test_emitida_a_objetada(conexion: Connection, acta: tuple[uuid.UUID, uuid.UUID]) -> None:
    _actualizar_como_interno(conexion, acta[1], "estado = 'OBJETADA', objecion_recibida_en = now()", None)


def test_emitida_a_resuelta_falla(conexion: Connection, acta: tuple[uuid.UUID, uuid.UUID]) -> None:
    _actualizar_como_interno(conexion, acta[1], "estado = 'RESUELTA'", TRANSICION)


def test_aceptada_a_objetada_solo_en_plazo(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    relacion = _relacion(conexion, cuenta)
    acta_id = _acta(
        conexion, cuenta, relacion, vence_en="2026-12-10T12:00:00+00:00", estado="ACEPTADA_TACITA"
    )
    _actualizar_como_interno(
        conexion,
        acta_id,
        "estado = 'OBJETADA', objecion_recibida_en = '2026-12-10T12:00:01+00:00'",
        TRANSICION,
    )
    _actualizar_como_interno(conexion, acta_id, "estado = 'OBJETADA'", TRANSICION)  # sin fecha de recibo
    _actualizar_como_interno(
        conexion, acta_id, "estado = 'OBJETADA', objecion_recibida_en = '2026-12-10T12:00:00+00:00'", None
    )


def test_objetada_a_resuelta_y_resuelta_es_final(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    acta_id = _acta(conexion, cuenta, _relacion(conexion, cuenta), estado="OBJETADA")
    _actualizar_como_interno(conexion, acta_id, "estado = 'RESUELTA', resuelta_en = now()", None)
    # `_como` revierte su savepoint: se deja RESUELTA como postgres (el trigger aplica igual).
    actualizar = text("update app.actas_recepcion set estado = 'RESUELTA' where id = :i")
    conexion.execute(actualizar, {"i": acta_id})
    conexion.execute(actualizar, {"i": acta_id})  # el mismo estado no es transición
    for destino in ("EMITIDA", "ACEPTADA_TACITA", "OBJETADA"):
        _debe_fallar(
            conexion,
            "update app.actas_recepcion set estado = :e where id = :i",
            {"e": destino, "i": acta_id},
            TRANSICION,
        )


def test_aceptada_no_vuelve_a_emitida(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    acta_id = _acta(conexion, cuenta, _relacion(conexion, cuenta), estado="ACEPTADA_TACITA")
    _actualizar_como_interno(conexion, acta_id, "estado = 'EMITIDA'", TRANSICION)


@pytest.mark.parametrize(
    ("columna", "valor", "otro"),
    [
        ("vence_en", "now()", "now() + interval '1 day'"),
        ("pdf_ruta", "'actas/a.pdf'", "'actas/b.pdf'"),
        ("pdf_sha256", "repeat('c', 64)", "repeat('d', 64)"),
        ("cierre_eventos_en", "now()", "now() + interval '1 hour'"),
    ],
)
def test_columnas_de_una_sola_vez(
    conexion: Connection, acta: tuple[uuid.UUID, uuid.UUID], columna: str, valor: str, otro: str
) -> None:
    _actualizar_como_interno(conexion, acta[1], f"{columna} = {valor}", None)
    conexion.execute(
        text(f"update app.actas_recepcion set {columna} = {valor} where id = :i"), {"i": acta[1]}
    )
    _debe_fallar(
        conexion,
        f"update app.actas_recepcion set {columna} = {otro} where id = :i",
        {"i": acta[1]},
        YA_FIJADO,
    )
    _debe_fallar(
        conexion, f"update app.actas_recepcion set {columna} = null where id = :i", {"i": acta[1]}, YA_FIJADO
    )


def test_postgres_tampoco_cambia_el_contenido(
    conexion: Connection, acta: tuple[uuid.UUID, uuid.UUID]
) -> None:
    _debe_fallar(
        conexion,
        "update app.actas_recepcion set huella = repeat('e', 64) where id = :i",
        {"i": acta[1]},
        CONGELADA,
    )


# --- renglones del acta ------------------------------------------------------------------------------


def test_renglones_no_admiten_update_ni_delete(
    conexion: Connection, acta: tuple[uuid.UUID, uuid.UUID]
) -> None:
    cuenta, acta_id = acta
    renglon = conexion.execute(
        text(
            "insert into app.acta_renglones (acta_id, cuenta_id, orden, tipo, referencia)"
            " values (:a, :c, 1, 'FALTANTE', 'REF-1') returning id"
        ),
        {"a": acta_id, "c": cuenta},
    ).scalar_one()
    # postgres: el trigger.
    _debe_fallar(
        conexion, "update app.acta_renglones set referencia = 'X' where id = :i", {"i": renglon}, CONGELADA
    )
    _debe_fallar(conexion, "delete from app.acta_renglones where id = :i", {"i": renglon}, CONGELADA)
    # lucg_api: ni siquiera tiene el privilegio.
    with _como(conexion, "lucg", None, "superadministrador"):
        _debe_fallar(
            conexion,
            "update app.acta_renglones set referencia = 'X' where id = :i",
            {"i": renglon},
            "permission denied",
        )


def test_renglon_tipo_fuera_de_catalogo_falla(
    conexion: Connection, acta: tuple[uuid.UUID, uuid.UUID]
) -> None:
    _debe_fallar(
        conexion,
        "insert into app.acta_renglones (acta_id, cuenta_id, orden, tipo) values (:a, :c, 1, 'PERDIDO')",
        {"a": acta[1], "c": acta[0]},
        "check constraint",
    )


# --- relaciones, filas, novedades, notificaciones -----------------------------------------------------


def test_estado_de_relacion_fuera_de_catalogo_falla(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    relacion = _relacion(conexion, cuenta)
    _debe_fallar(
        conexion,
        "update app.relaciones set estado = 'PERDIDA' where id = :i",
        {"i": relacion},
        "check constraint",
    )
    estado_inicial = conexion.execute(
        text(
            "insert into app.relaciones (cuenta_id, sha256, formato, ruta_original, fecha_anunciada, creado_por)"
            " values (:c, :h, 'CSV', 'r/x.csv', current_date, gen_random_uuid()) returning estado"
        ),
        {"c": cuenta, "h": HUELLA},
    ).scalar_one()
    assert estado_inicial == "IMPORTANDO"


def test_fila_de_relacion_unica(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    relacion = _relacion(conexion, cuenta)
    sql = (
        "insert into app.relacion_filas (relacion_id, cuenta_id, fila, resultado)"
        " values (:r, :c, 2, 'creada')"
    )
    conexion.execute(text(sql), {"r": relacion, "c": cuenta})
    _debe_fallar(conexion, sql, {"r": relacion, "c": cuenta}, "relacion_filas_relacion_id_fila_key")


def test_novedad_sobrante_sin_acta_y_notificacion_pendiente(
    conexion: Connection, acta: tuple[uuid.UUID, uuid.UUID]
) -> None:
    cuenta, acta_id = acta
    relacion = conexion.execute(
        text("select relacion_id from app.actas_recepcion where id = :i"), {"i": acta_id}
    ).scalar_one()
    novedad = (
        conexion.execute(
            text(
                "insert into app.recepcion_novedades (cuenta_id, relacion_id, tipo, codigo_leido, registrado_por,"
                " registrado_en) values (:c, :r, 'SOBRANTE', 'XYZ', gen_random_uuid(), now())"
                " returning acta_id, foto_sha256"
            ),
            {"c": cuenta, "r": relacion},
        )
        .mappings()
        .one()
    )
    assert novedad["acta_id"] is None
    assert novedad["foto_sha256"] is None
    _debe_fallar(
        conexion,
        "insert into app.recepcion_novedades (cuenta_id, relacion_id, tipo, codigo_leido, registrado_por,"
        " registrado_en) values (:c, :r, 'FALTANTE', 'XYZ', gen_random_uuid(), now())",
        {"c": cuenta, "r": relacion},
        "check constraint",
    )
    noti = (
        conexion.execute(
            text("insert into app.notificaciones (cuenta_id, acta_id) values (:c, :a) returning *"),
            {"c": cuenta, "a": acta_id},
        )
        .mappings()
        .one()
    )
    assert (noti["estado"], noti["canal"], noti["intentos"], noti["destinatarios"]) == (
        "PENDIENTE",
        "CORREO",
        0,
        [],
    )


def test_correos_notificacion_de_la_cuenta(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    assert (
        conexion.execute(
            text("select correos_notificacion from app.cuentas where id = :i"), {"i": cuenta}
        ).scalar_one()
        == []
    )
    _debe_fallar(
        conexion,
        "update app.cuentas set correos_notificacion = array(select 'c' || g || '@x.test' from generate_series(1, 11) g)"
        " where id = :i",
        {"i": cuenta},
        "check constraint",
    )


# --- buckets (regla 6) ---------------------------------------------------------------------------------


def test_buckets_privados_y_mime(conexion: Connection) -> None:
    buckets = {
        f.id: (f.public, list(f.allowed_mime_types or []))
        for f in conexion.execute(
            text(
                "select id, public, allowed_mime_types from storage.buckets"
                " where id in ('evidencias', 'actas', 'importaciones')"
            )
        )
    }
    assert buckets["evidencias"] == (False, ["image/jpeg"])
    assert buckets["actas"] == (False, ["application/pdf"])
    publico, mimes = buckets["importaciones"]
    assert publico is False
    assert {"text/csv", "application/vnd.ms-excel"} <= set(mimes)
    assert "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" in mimes


def test_sin_politicas_publicas_en_los_buckets_nuevos(conexion: Connection) -> None:
    n = conexion.execute(
        text(
            "select count(*) from pg_policies where schemaname = 'storage' and tablename = 'objects'"
            " and (coalesce(qual, '') ~ '(evidencias|actas)' or coalesce(with_check, '') ~ '(evidencias|actas)')"
        )
    ).scalar_one()
    assert n == 0


# --- destinatarios del acta (D-13) ---------------------------------------------------------------------


def _usuario_auth(con: Connection, cuenta: uuid.UUID, roles: list[str], estado: str = "ACTIVO") -> str:
    uid = uuid.uuid4()
    correo = f"admin.{uid.hex[:8]}@example.test"
    con.execute(
        text(
            "insert into auth.users (id, instance_id, aud, role, email, raw_app_meta_data, raw_user_meta_data,"
            " created_at, updated_at) values (:id, '00000000-0000-0000-0000-000000000000', 'authenticated',"
            " 'authenticated', :e, cast('{}' as jsonb), cast('{}' as jsonb), now(), now())"
        ),
        {"id": uid, "e": correo},
    )
    con.execute(
        text(
            "insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)"
            " values (:id, 'cuenta', :c, 'Prueba', :r, :e)"
        ),
        {"id": uid, "c": cuenta, "r": roles, "e": estado},
    )
    return correo


def test_correos_administradores(conexion: Connection) -> None:
    a = _cuenta(conexion, "A 0015")
    b = _cuenta(conexion, "B 0015")
    activo = _usuario_auth(conexion, a, ["administrador"])
    _usuario_auth(conexion, a, ["administrador"], estado="INACTIVO")
    _usuario_auth(conexion, a, ["operador"])
    _usuario_auth(conexion, b, ["administrador"])
    sql = text("select * from app.correos_administradores(:c)")
    with _como(conexion, "lucg", None, "coordinador"):
        assert conexion.execute(sql, {"c": a}).scalars().all() == [activo]
    with _como(conexion, "cuenta", a, "administrador"):
        assert conexion.execute(sql, {"c": a}).scalars().all() == []


def test_correos_administradores_solo_lucg_api(conexion: Connection) -> None:
    filas = conexion.execute(
        text(
            "select r.rolname, has_function_privilege(r.rolname, 'app.correos_administradores(uuid)', 'execute') as x"
            " from pg_roles r where r.rolname in ('anon', 'authenticated', 'lucg_api')"
        )
    ).all()
    assert {f.rolname: f.x for f in filas} == {"anon": False, "authenticated": False, "lucg_api": True}
    config = conexion.execute(
        text(
            "select p.prosecdef, array_to_string(p.proconfig, ',') from pg_proc p"
            " join pg_namespace n on n.oid = p.pronamespace"
            " where n.nspname = 'app' and p.proname = 'correos_administradores'"
        )
    ).one()
    assert config[0] is True
    assert config[1] == 'search_path=""'


# --- RLS: cuenta B no lee lo de A --------------------------------------------------------------------


def test_cuenta_ajena_no_lee_relaciones_actas_ni_notificaciones(
    conexion: Connection, acta: tuple[uuid.UUID, uuid.UUID]
) -> None:
    a, acta_id = acta
    conexion.execute(
        text("insert into app.notificaciones (cuenta_id, acta_id) values (:c, :a)"), {"c": a, "a": acta_id}
    )
    b = _cuenta(conexion, "B 0015")
    tablas = ("relaciones", "actas_recepcion", "notificaciones")
    for org, rol, esperado in ((b, "consulta", 0), (a, "consulta", 1)):
        with _como(conexion, "cuenta", org, rol):
            for t in tablas:
                n = conexion.execute(
                    text(f"select count(*) from app.{t} where cuenta_id = :a"), {"a": a}
                ).scalar_one()
                assert n == esperado, (t, org)
    with _como(conexion, "cuenta", a, "administrador"):
        _debe_fallar(
            conexion,
            "insert into app.relaciones (cuenta_id, sha256, formato, ruta_original, fecha_anunciada, creado_por)"
            " values (:c, :h, 'CSV', 'r/x.csv', current_date, gen_random_uuid())",
            {"c": a, "h": HUELLA},
            "row-level security",
        )


# --- idempotencia ------------------------------------------------------------------------------------


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    assert (
        conexion.execute(
            text("select count(*) from storage.buckets where id in ('evidencias', 'actas')")
        ).scalar_one()
        == 2
    )
    politicas = conexion.execute(
        text("select count(*) from pg_policies where schemaname = 'app' and tablename = 'actas_recepcion'")
    ).scalar_one()
    assert politicas == 4
