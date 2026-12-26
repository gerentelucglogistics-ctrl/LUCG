# ruff: noqa: E501, S608
"""Migración 0011 (fase 2.1): roles, usuario_sesion, contexto con usuario_id y RLS de catálogos (ADR-020).

Se conectan como `postgres` con la fixture `conexion` de conftest (rollback al final); `_como_api` cambia a `lucg_api`.
"""

import json
import os
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

MIGRACION = os.path.join(
    os.path.dirname(__file__),
    "..",
    "..",
    "..",
    "supabase",
    "migrations",
    "20261209000000_0011_roles_y_rls.sql",
)


def _alta(con: Connection, app_meta: Any, user_meta: Any = None) -> uuid.UUID:
    uid = uuid.uuid4()
    con.execute(
        text(
            "insert into auth.users (id, instance_id, aud, role, email, raw_app_meta_data, raw_user_meta_data,"
            " created_at, updated_at) values (:id, '00000000-0000-0000-0000-000000000000', 'authenticated',"
            " 'authenticated', :e, cast(:a as jsonb), cast(:u as jsonb), now(), now())"
        ),
        {
            "id": uid,
            "e": f"prueba.{uid.hex[:8]}@example.test",
            "a": json.dumps(app_meta),
            "u": json.dumps(user_meta if user_meta is not None else {}),
        },
    )
    return uid


def _fila(con: Connection, uid: uuid.UUID) -> Any:
    return con.execute(
        text("select org_tipo, cuenta_id, roles, estado from app.usuarios where id = :id"), {"id": uid}
    ).one_or_none()


def _cuenta(con: Connection, nombre: str = "Cuenta de prueba") -> uuid.UUID:
    return con.execute(
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', :n) returning id"), {"n": nombre}
    ).scalar_one()


def _usuario(
    con: Connection,
    org_tipo: str,
    roles: list[str],
    cuenta_id: uuid.UUID | None = None,
    estado: str = "ACTIVO",
) -> uuid.UUID:
    uid = uuid.uuid4()
    con.execute(
        text(
            "insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)"
            " values (:id, :o, :c, 'Prueba', :r, :e)"
        ),
        {"id": uid, "o": org_tipo, "c": cuenta_id, "r": roles, "e": estado},
    )
    return uid


def _como_api(
    con: Connection,
    org_tipo: str | None = None,
    org_id: uuid.UUID | None = None,
    roles: list[str] | None = None,
    usuario_id: uuid.UUID | None = None,
) -> None:
    con.execute(text("set local role lucg_api"))
    if org_tipo is not None:
        con.execute(
            text("select app.set_contexto(:t, :i, :r, :u)"),
            {"t": org_tipo, "i": org_id, "r": roles or [], "u": usuario_id},
        )


def _sin_otros_superadministradores(con: Connection) -> None:
    """Deja a la base sin superadministradores previos (los del e2e local) para probar el trigger del último.

    Les quita el rol en vez de borrarlos: otras tablas (`pqr`, desde la 0031) pueden apuntar a ellos.
    """
    con.execute(text("alter table app.usuarios disable trigger t_ultimo_superadministrador"))
    con.execute(
        text("update app.usuarios set roles = '{coordinador}' where 'superadministrador' = any(roles)")
    )
    con.execute(text("alter table app.usuarios enable trigger t_ultimo_superadministrador"))


# --- usuario_sesion -----------------------------------------------------------------------------------------------


def test_usuario_sesion_devuelve_la_fila(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    uid = _usuario(conexion, "cuenta", ["operador"], cuenta)
    _como_api(conexion)
    fila = conexion.execute(text("select * from app.usuario_sesion(:id)"), {"id": uid}).one()
    assert (fila.org_tipo, fila.cuenta_id, fila.roles, fila.estado, fila.estado_cuenta) == (
        "cuenta",
        cuenta,
        ["operador"],
        "ACTIVO",
        "ACTIVA",
    )


def test_usuario_sesion_sin_fila_no_devuelve_nada(conexion: Connection) -> None:
    _como_api(conexion)
    assert (
        conexion.execute(
            text("select count(*) from app.usuario_sesion(:id)"), {"id": uuid.uuid4()}
        ).scalar_one()
        == 0
    )


@pytest.mark.parametrize("rol", ["anon", "authenticated"])
def test_usuario_sesion_denegada_a_clientes(conexion: Connection, rol: str) -> None:
    for firma in ("app.usuario_sesion(uuid)", "app.id_auth_por_correo(text)"):
        assert (
            conexion.execute(
                text("select has_function_privilege(:r, :f, 'execute')"), {"r": rol, "f": firma}
            ).scalar_one()
            is False
        )
    assert conexion.execute(
        text("select has_function_privilege('lucg_api', 'app.usuario_sesion(uuid)', 'execute')")
    ).scalar_one()
    definidor, config = conexion.execute(
        text("select prosecdef, proconfig from pg_proc where oid = 'app.usuario_sesion(uuid)'::regprocedure")
    ).one()
    assert definidor is True
    assert config == ['search_path=""']


def test_usuario_sesion_permission_denied_como_anon(conexion: Connection) -> None:
    conexion.execute(text("grant anon to postgres"))
    conexion.execute(text("set local role anon"))
    with pytest.raises(DBAPIError, match="permission denied"):
        conexion.execute(text("select * from app.usuario_sesion(:id)"), {"id": uuid.uuid4()})


def test_id_auth_por_correo_solo_para_interno_o_administrador(conexion: Connection) -> None:
    uid = _alta(conexion, {})
    correo = conexion.execute(text("select email from auth.users where id = :i"), {"i": uid}).scalar_one()
    _como_api(conexion, "lucg", None, ["coordinador"])
    assert (
        conexion.execute(text("select app.id_auth_por_correo(upper(:c))"), {"c": correo}).scalar_one() == uid
    )
    conexion.execute(text("select app.set_contexto('cuenta', :i, array['operador'])"), {"i": uuid.uuid4()})
    assert conexion.execute(text("select app.id_auth_por_correo(:c)"), {"c": correo}).scalar_one() is None
    conexion.execute(
        text("select app.set_contexto('cuenta', :i, array['administrador'])"), {"i": uuid.uuid4()}
    )
    assert conexion.execute(text("select app.id_auth_por_correo(:c)"), {"c": correo}).scalar_one() == uid


# --- set_contexto -------------------------------------------------------------------------------------------------


def test_set_contexto_fija_usuario_id_y_acepta_tres_argumentos(conexion: Connection) -> None:
    assert (
        conexion.execute(text("select count(*) from pg_proc where proname = 'set_contexto'")).scalar_one()
        == 1
    )
    uid = uuid.uuid4()
    _como_api(conexion, "lucg", None, ["coordinador"], uid)
    assert conexion.execute(text("select app.usuario_id()")).scalar_one() == uid
    conexion.execute(text("select app.set_contexto('lucg', null, array['coordinador'])"))
    assert conexion.execute(text("select app.usuario_id()")).scalar_one() is None
    assert conexion.execute(text("select app.org_tipo()")).scalar_one() == "lucg"


# --- roles por ámbito ---------------------------------------------------------------------------------------------


def test_roles_catalogo_tiene_los_siete(conexion: Connection) -> None:
    filas = conexion.execute(text("select codigo, ambito from app.roles order by codigo")).all()
    assert {(f.codigo, f.ambito) for f in filas} == {
        ("superadministrador", "lucg"),
        ("coordinador", "lucg"),
        ("bodega", "lucg"),
        ("repartidor", "lucg"),
        ("administrador", "cuenta"),
        ("operador", "cuenta"),
        ("consulta", "cuenta"),
    }


@pytest.mark.parametrize(
    ("org_tipo", "roles"),
    [
        ("lucg", ["administrador"]),
        ("cuenta", ["coordinador"]),
        ("lucg", ["inventado"]),
        ("cuenta", ["operador", "bodega"]),
    ],
)
def test_roles_invalidos_se_rechazan(conexion: Connection, org_tipo: str, roles: list[str]) -> None:
    cuenta = _cuenta(conexion) if org_tipo == "cuenta" else None
    with pytest.raises(DBAPIError, match="Rol no válido"):
        _usuario(conexion, org_tipo, roles, cuenta)


def test_roles_inactivo_se_rechaza(conexion: Connection) -> None:
    conexion.execute(text("update app.roles set activo = false where codigo = 'bodega'"))
    with pytest.raises(DBAPIError, match="Rol no válido"):
        _usuario(conexion, "lucg", ["bodega"])


@pytest.mark.parametrize(
    ("org_tipo", "roles"), [("lucg", ["coordinador", "bodega"]), ("cuenta", ["administrador"]), ("lucg", [])]
)
def test_roles_validos_pasan(conexion: Connection, org_tipo: str, roles: list[str]) -> None:
    cuenta = _cuenta(conexion) if org_tipo == "cuenta" else None
    _usuario(conexion, org_tipo, roles, cuenta)


def test_roles_cambiar_ambito_o_roles_revalida(conexion: Connection) -> None:
    uid = _usuario(conexion, "lucg", ["coordinador"])
    with pytest.raises(DBAPIError, match="Rol no válido"):
        conexion.execute(text("update app.usuarios set roles = '{administrador}' where id = :i"), {"i": uid})


# --- último superadministrador --------------------------------------------------------------------------------------


def test_ultimo_superadministrador_no_se_desactiva_ni_pierde_el_rol(conexion: Connection) -> None:
    _sin_otros_superadministradores(conexion)
    uid = _usuario(conexion, "lucg", ["superadministrador"])
    with pytest.raises(DBAPIError, match="al menos un superadministrador"):
        conexion.execute(text("update app.usuarios set estado = 'INACTIVO' where id = :i"), {"i": uid})


def test_ultimo_superadministrador_sin_rol_se_rechaza(conexion: Connection) -> None:
    _sin_otros_superadministradores(conexion)
    uid = _usuario(conexion, "lucg", ["superadministrador"])
    with pytest.raises(DBAPIError, match="al menos un superadministrador"):
        conexion.execute(text("update app.usuarios set roles = '{coordinador}' where id = :i"), {"i": uid})


def test_ultimo_superadministrador_con_dos_se_puede_desactivar_uno(conexion: Connection) -> None:
    _sin_otros_superadministradores(conexion)
    a = _usuario(conexion, "lucg", ["superadministrador"])
    _usuario(conexion, "lucg", ["superadministrador"])
    conexion.execute(text("update app.usuarios set estado = 'INACTIVO' where id = :i"), {"i": a})
    assert _fila(conexion, a).estado == "INACTIVO"


def test_ultimo_superadministrador_sin_ninguno_previo_no_bloquea(conexion: Connection) -> None:
    _sin_otros_superadministradores(conexion)
    uid = _usuario(conexion, "lucg", ["coordinador"])
    conexion.execute(text("update app.usuarios set estado = 'INACTIVO' where id = :i"), {"i": uid})


# --- trigger de auth.users ------------------------------------------------------------------------------------------


def test_trigger_alta_lucg_sin_fila_la_crea(conexion: Connection) -> None:
    uid = _alta(conexion, {"org_tipo": "lucg", "roles": ["coordinador"]}, {"nombre": "Coord"})
    assert _fila(conexion, uid).roles == ["coordinador"]


def test_trigger_actualizar_metadatos_no_pisa_roles_ni_estado(conexion: Connection) -> None:
    uid = _alta(conexion, {"org_tipo": "lucg", "roles": ["coordinador"]})
    conexion.execute(
        text("update app.usuarios set roles = '{bodega}', estado = 'INACTIVO' where id = :i"), {"i": uid}
    )
    conexion.execute(
        text("update auth.users set raw_app_meta_data = cast(:a as jsonb) where id = :i"),
        {"i": uid, "a": json.dumps({"org_tipo": "lucg", "roles": ["superadministrador"]})},
    )
    fila = _fila(conexion, uid)
    assert (fila.roles, fila.estado) == (["bodega"], "INACTIVO")


def test_trigger_alta_cuenta_valida_crea_fila(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    uid = _alta(conexion, {"org_tipo": "cuenta", "org_id": str(cuenta), "roles": ["consulta"]})
    fila = _fila(conexion, uid)
    assert (fila.org_tipo, fila.cuenta_id, fila.roles) == ("cuenta", cuenta, ["consulta"])


def test_trigger_alta_cuenta_invalida_no_crea_fila_ni_bloquea_auth(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    casos = [
        {"org_tipo": "cuenta", "org_id": str(uuid.uuid4()), "roles": ["consulta"]},
        {"org_tipo": "cuenta", "org_id": "no-es-uuid", "roles": ["consulta"]},
        {"org_tipo": "cuenta", "org_id": str(cuenta), "roles": ["coordinador"]},
        {"org_tipo": "cuenta", "org_id": str(cuenta), "roles": []},
    ]
    for meta in casos:
        uid = _alta(conexion, meta)
        assert (
            conexion.execute(text("select count(*) from auth.users where id = :i"), {"i": uid}).scalar_one()
            == 1
        )
        assert _fila(conexion, uid) is None


# --- catálogos con RLS ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "tabla", ["municipios", "zonas", "causas_novedad", "tipos_receptor", "conceptos_cargo"]
)
def test_catalogos_sin_contexto_no_se_leen(conexion: Connection, tabla: str) -> None:
    _como_api(conexion)
    assert conexion.execute(text(f"select count(*) from app.{tabla}")).scalar_one() == 0
    conexion.execute(text("select app.set_contexto('cuenta', :i, array['consulta'])"), {"i": uuid.uuid4()})
    assert conexion.execute(text(f"select count(*) from app.{tabla}")).scalar_one() > 0


def test_catalogos_cuenta_no_escribe(conexion: Connection) -> None:
    _como_api(conexion, "cuenta", uuid.uuid4(), ["administrador"])
    with pytest.raises(DBAPIError, match="row-level security"):
        conexion.execute(text("insert into app.tipos_receptor (codigo, nombre) values ('X_PRUEBA', 'x')"))


def test_catalogos_interno_escribe(conexion: Connection) -> None:
    _como_api(conexion, "lucg", None, ["coordinador"])
    conexion.execute(text("insert into app.tipos_receptor (codigo, nombre) values ('X_PRUEBA', 'x')"))


def test_rls_activa_en_todas_las_tablas_de_app(conexion: Connection) -> None:
    sin_rls = (
        conexion.execute(
            text(
                "select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace"
                " where n.nspname = 'app' and c.relkind in ('r', 'p') and not c.relrowsecurity"
            )
        )
        .scalars()
        .all()
    )
    assert sin_rls == []


# --- administrador de cuenta sobre usuarios -------------------------------------------------------------------------


def _insertar_usuario_api(con: Connection, cuenta: uuid.UUID, roles: list[str]) -> None:
    con.execute(
        text(
            "insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles) values (:i, 'cuenta', :c, 'Nuevo', :r)"
        ),
        {"i": uuid.uuid4(), "c": cuenta, "r": roles},
    )


def test_cuenta_admin_crea_operador_en_su_cuenta(conexion: Connection) -> None:
    a = _cuenta(conexion, "A")
    admin = _usuario(conexion, "cuenta", ["administrador"], a)
    _como_api(conexion, "cuenta", a, ["administrador"], admin)
    _insertar_usuario_api(conexion, a, ["operador"])


def test_cuenta_admin_no_crea_administrador_ni_en_otra_cuenta(conexion: Connection) -> None:
    a, b = _cuenta(conexion, "A"), _cuenta(conexion, "B")
    admin = _usuario(conexion, "cuenta", ["administrador"], a)
    _como_api(conexion, "cuenta", a, ["administrador"], admin)
    for cuenta, roles in ((a, ["administrador"]), (b, ["operador"])):
        conexion.execute(text("savepoint s"))
        with pytest.raises(DBAPIError, match="row-level security"):
            _insertar_usuario_api(conexion, cuenta, roles)
        conexion.execute(text("rollback to savepoint s"))


def test_cuenta_admin_consulta_no_inserta(conexion: Connection) -> None:
    a = _cuenta(conexion, "A")
    _usuario(conexion, "cuenta", ["administrador"], a)
    yo = _usuario(conexion, "cuenta", ["consulta"], a)
    _como_api(conexion, "cuenta", a, ["consulta"], yo)
    with pytest.raises(DBAPIError, match="row-level security"):
        _insertar_usuario_api(conexion, a, ["consulta"])


def test_cuenta_admin_consulta_solo_ve_su_fila(conexion: Connection) -> None:
    a = _cuenta(conexion, "A")
    _usuario(conexion, "cuenta", ["administrador"], a)
    yo = _usuario(conexion, "cuenta", ["consulta"], a)
    _como_api(conexion, "cuenta", a, ["consulta"], yo)
    ids = conexion.execute(text("select id from app.usuarios")).scalars().all()
    assert ids == [yo]


def test_cuenta_admin_ve_su_cuenta_y_no_la_ajena(conexion: Connection) -> None:
    a, b = _cuenta(conexion, "A"), _cuenta(conexion, "B")
    admin = _usuario(conexion, "cuenta", ["administrador"], a)
    _usuario(conexion, "cuenta", ["operador"], a)
    _usuario(conexion, "cuenta", ["operador"], b)
    _como_api(conexion, "cuenta", a, ["administrador"], admin)
    assert conexion.execute(text("select count(*) from app.usuarios")).scalar_one() == 2
    assert (
        conexion.execute(
            text("select count(*) from app.usuarios where cuenta_id = :b"), {"b": b}
        ).scalar_one()
        == 0
    )


def test_cuenta_admin_no_toca_administradores(conexion: Connection) -> None:
    a = _cuenta(conexion, "A")
    admin = _usuario(conexion, "cuenta", ["administrador"], a)
    op = _usuario(conexion, "cuenta", ["operador"], a)
    _como_api(conexion, "cuenta", a, ["administrador"], admin)
    assert (
        conexion.execute(
            text("update app.usuarios set estado = 'INACTIVO' where id = :i"), {"i": op}
        ).rowcount
        == 1
    )
    assert (
        conexion.execute(
            text("update app.usuarios set estado = 'INACTIVO' where id = :i"), {"i": admin}
        ).rowcount
        == 0
    )
    with pytest.raises(DBAPIError, match="row-level security"):
        conexion.execute(text("update app.usuarios set roles = '{administrador}' where id = :i"), {"i": op})


# --- idempotencia y auditoría ---------------------------------------------------------------------------------------


def test_idempotencia_toma_la_cuenta_por_defecto_y_aisla(conexion: Connection) -> None:
    a, b = _cuenta(conexion, "A"), _cuenta(conexion, "B")
    _como_api(conexion, "cuenta", a, ["operador"])
    conexion.execute(
        text(
            "insert into app.idempotencia (clave, hash_cuerpo, expira_en) values ('k-a', 'h', now() + interval '1 day')"
        )
    )
    assert (
        conexion.execute(text("select cuenta_id from app.idempotencia where clave = 'k-a'")).scalar_one() == a
    )
    conexion.execute(text("select app.set_contexto('cuenta', :b, array['operador'])"), {"b": b})
    assert conexion.execute(text("select count(*) from app.idempotencia")).scalar_one() == 0
    conexion.execute(text("select app.set_contexto('lucg', null, array['coordinador'])"))
    assert (
        conexion.execute(text("select count(*) from app.idempotencia where clave = 'k-a'")).scalar_one() == 1
    )


def test_auditoria_cuenta_solo_escribe(conexion: Connection) -> None:
    a = _cuenta(conexion, "A")
    _como_api(conexion, "cuenta", a, ["administrador"])
    conexion.execute(text("insert into app.auditoria (accion, objeto) values ('prueba', 'usuarios')"))
    assert conexion.execute(text("select count(*) from app.auditoria")).scalar_one() == 0
    conexion.execute(text("select app.set_contexto('lucg', null, array['coordinador'])"))
    fila = conexion.execute(text("select cuenta_id from app.auditoria where accion = 'prueba'")).one()
    assert fila.cuenta_id == a


def test_auditoria_cuenta_sin_rol_administrador_no_escribe(conexion: Connection) -> None:
    a = _cuenta(conexion, "A")
    _como_api(conexion, "cuenta", a, ["operador"])
    with pytest.raises(DBAPIError, match="row-level security"):
        conexion.execute(text("insert into app.auditoria (accion, objeto) values ('prueba', 'usuarios')"))


# --- normalización de estado ----------------------------------------------------------------------------------------


def test_estado_se_normaliza_a_activo_o_inactivo(conexion: Connection) -> None:
    with open(MIGRACION, encoding="utf-8") as f:
        sql = f.read()
    bloque = sql[sql.index("-- [normalizar-estado:inicio]") : sql.index("-- [normalizar-estado:fin]")]
    conexion.execute(text("alter table app.usuarios drop constraint usuarios_estado_check"))
    a = _usuario(conexion, "lucg", ["coordinador"], estado=" activo ")
    b = _usuario(conexion, "lucg", ["coordinador"], estado="RARO")
    c = _usuario(conexion, "lucg", ["coordinador"], estado="inactivo")
    conexion.exec_driver_sql(bloque.replace("%", "%%"))
    assert (_fila(conexion, a).estado, _fila(conexion, b).estado, _fila(conexion, c).estado) == (
        "ACTIVO",
        "ACTIVO",
        "INACTIVO",
    )
    with pytest.raises(DBAPIError, match="usuarios_estado_check"):
        _usuario(conexion, "lucg", ["coordinador"], estado="RARO")
