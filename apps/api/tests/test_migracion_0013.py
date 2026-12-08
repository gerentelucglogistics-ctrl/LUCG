# ruff: noqa: E501, S608
"""Migración 0013 (fase 2.1): catálogos del repartidor, unicidad ficha-usuario y aceptaciones legales.

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final).
Cada intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga usable.
"""

import re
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
    / "20261209000200_0013_repartidores_legal.sql"
)
HASH = "a" * 64


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


def _cuenta(con: Connection) -> uuid.UUID:
    return uuid.UUID(
        str(
            con.execute(
                text(
                    "insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta migración 0013') returning id"
                )
            ).scalar_one()
        )
    )


def _usuario(con: Connection, cuenta: uuid.UUID | None) -> uuid.UUID:
    usuario = uuid.uuid4()
    con.execute(
        text(
            "insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)"
            " values (:i, :o, :c, 'Usuario 0013', :r, 'ACTIVO')"
        ),
        {
            "i": usuario,
            "o": "cuenta" if cuenta else "lucg",
            "c": cuenta,
            "r": ["consulta"] if cuenta else ["coordinador"],
        },
    )
    return usuario


def _texto(con: Connection, codigo: str = "TEXTO_PRUEBA", version: str = "v1") -> None:
    con.execute(
        text("insert into app.textos_legales (codigo, version, hash_texto) values (:c, :v, :h)"),
        {"c": codigo, "v": version, "h": HASH},
    )


def _aceptar(
    con: Connection, cuenta: uuid.UUID | None, usuario: uuid.UUID, version: str = "v1", hash_texto: str = HASH
) -> None:
    con.execute(
        text(
            "insert into app.aceptaciones_legales (cuenta_id, usuario_id, texto_codigo, version, hash_texto)"
            " values (:c, :u, 'TEXTO_PRUEBA', :v, :h)"
        ),
        {"c": cuenta, "u": usuario, "v": version, "h": hash_texto},
    )


def _repartidor(
    con: Connection, vinculacion: str = "POR_ENTREGA", usuario: uuid.UUID | None = None
) -> uuid.UUID:
    return uuid.UUID(
        str(
            con.execute(
                text(
                    "insert into app.repartidores (nombre, vinculacion, usuario_id)"
                    " values ('Repartidor 0013', :v, :u) returning id"
                ),
                {"v": vinculacion, "u": usuario},
            ).scalar_one()
        )
    )


@contextmanager
def _como(
    con: Connection, org_tipo: str, org_id: uuid.UUID | None, rol: str, usuario: uuid.UUID | None
) -> Iterator[None]:
    sp = con.begin_nested()
    try:
        con.execute(text("set local role lucg_api"))
        con.execute(
            text("select app.set_contexto(:t, :o, cast(:r as text[]), :u)"),
            {"t": org_tipo, "o": org_id, "r": "{" + rol + "}", "u": usuario},
        )
        yield
    finally:
        sp.rollback()
        con.execute(text("reset role"))


# --- catálogos ---------------------------------------------------------------------------------------


def test_vinculacion_fuera_de_catalogo_falla_y_nomina_pasa(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "insert into app.repartidores (nombre, vinculacion) values ('X', 'OTRA')",
        {},
        "repartidores_vinculacion_fk",
    )
    _repartidor(conexion, "NOMINA")


def test_catalogos_sembrados_con_contexto_y_vacios_sin_el(conexion: Connection) -> None:
    with _como(conexion, "lucg", None, "coordinador", None):
        vinc = conexion.execute(text("select codigo from app.vinculaciones order by codigo")).scalars().all()
        tipos = (
            conexion.execute(text("select codigo from app.tipos_documento_repartidor order by codigo"))
            .scalars()
            .all()
        )
    assert vinc == ["MIXTO", "NOMINA", "POR_ENTREGA"]
    assert tipos == ["ARL", "CONTRATO", "LICENCIA", "PILA"]
    sp = conexion.begin_nested()
    try:
        conexion.execute(text("set local role lucg_api"))
        conexion.execute(text("select app.set_contexto('', null, '{}')"))
        for tabla in ("vinculaciones", "tipos_documento_repartidor", "textos_legales"):
            assert conexion.execute(text(f"select count(*) from app.{tabla}")).scalar_one() == 0
    finally:
        sp.rollback()
        conexion.execute(text("reset role"))


def test_parametro_documentos_aviso_dias(conexion: Connection) -> None:
    valor = conexion.execute(
        text("select valor from app.parametros where clave = 'documentos_aviso_dias'")
    ).scalar_one()
    assert valor == 30


def test_documentos_debe_ser_lista(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "insert into app.repartidores (nombre, documentos) values ('X', cast('{}' as jsonb))",
        {},
        "repartidores_documentos_lista",
    )


def test_textos_legales_hash_hexadecimal(conexion: Connection) -> None:
    _debe_fallar(
        conexion,
        "insert into app.textos_legales (codigo, version, hash_texto) values ('T', 'v1', 'no-es-hash')",
        {},
        "textos_legales_hash_texto_check",
    )


# --- normalización (D-10, T-2.1-96) ---------------------------------------------------------------------


def _bloque_normalizar() -> str:
    lineas = MIGRACION.read_text(encoding="utf-8").splitlines()
    inicio = lineas.index("-- normalizar:inicio")
    fin = lineas.index("-- normalizar:fin")
    return "\n".join(lineas[inicio + 1 : fin]).replace("%", "%%")


def test_normalizacion_vinculacion(conexion: Connection) -> None:
    conexion.execute(text("alter table app.repartidores drop constraint repartidores_vinculacion_fk"))
    a = _repartidor(conexion, " nomina ")
    b = _repartidor(conexion, "mixto")
    c = _repartidor(conexion, "RARA")
    d = _repartidor(conexion, "NOMINA")
    conexion.exec_driver_sql(_bloque_normalizar())
    vinculaciones = dict(
        conexion.execute(
            text("select id, vinculacion from app.repartidores where id in (:a, :b, :c, :d)"),
            {"a": a, "b": b, "c": c, "d": d},
        ).all()
    )
    assert vinculaciones == {a: "NOMINA", b: "MIXTO", c: "POR_ENTREGA", d: "NOMINA"}


def test_normalizacion_avisa_solo_el_conteo() -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    avisos = re.findall(r"raise warning '0013:[^;]*;", sql)
    assert len(avisos) == 1
    assert avisos[0] == "raise warning '0013: % repartidores con vinculación normalizada', n_normalizadas;"


# --- unicidad ficha-usuario (D-17) ---------------------------------------------------------------------


def test_dos_fichas_con_el_mismo_usuario_fallan(conexion: Connection) -> None:
    usuario = _usuario(conexion, None)
    _repartidor(conexion, usuario=usuario)
    with pytest.raises(DBAPIError, match="repartidores_usuario_unico"), conexion.begin_nested():
        _repartidor(conexion, usuario=usuario)


def test_dos_fichas_sin_usuario_pasan(conexion: Connection) -> None:
    _repartidor(conexion)
    _repartidor(conexion)


# --- aceptaciones legales --------------------------------------------------------------------------------


def test_aceptacion_de_texto_inexistente_falla(conexion: Connection) -> None:
    usuario = _usuario(conexion, None)
    with pytest.raises(DBAPIError, match="foreign key"), conexion.begin_nested():
        _aceptar(conexion, None, usuario)


def test_aceptacion_coherencia_de_cuenta(conexion: Connection) -> None:
    _texto(conexion)
    a, b = _cuenta(conexion), _cuenta(conexion)
    de_a = _usuario(conexion, a)
    interno = _usuario(conexion, None)
    _aceptar(conexion, a, de_a)  # cuenta del usuario: pasa
    _aceptar(conexion, None, interno)  # interno con cuenta nula: pasa
    for cuenta in (None, b):
        with pytest.raises(DBAPIError, match="cuenta del usuario"), conexion.begin_nested():
            _aceptar(conexion, cuenta, _usuario(conexion, a))
    with pytest.raises(DBAPIError, match="cuenta del usuario"), conexion.begin_nested():
        _aceptar(conexion, a, _usuario(conexion, None))


def test_aceptacion_con_hash_distinto_al_catalogo_falla(conexion: Connection) -> None:
    _texto(conexion)
    with pytest.raises(DBAPIError, match="hash"), conexion.begin_nested():
        _aceptar(conexion, None, _usuario(conexion, None), hash_texto="b" * 64)


def test_aceptacion_repetida_falla(conexion: Connection) -> None:
    _texto(conexion)
    usuario = _usuario(conexion, None)
    _aceptar(conexion, None, usuario)
    with pytest.raises(DBAPIError, match="aceptaciones_legales_unica"), conexion.begin_nested():
        _aceptar(conexion, None, usuario)


def test_aceptacion_no_se_actualiza_ni_se_borra(conexion: Connection) -> None:
    _texto(conexion)
    _aceptar(conexion, None, _usuario(conexion, None))
    with _como(conexion, "lucg", None, "superadministrador", None):
        for sql in (
            "update app.aceptaciones_legales set hash_texto = hash_texto",
            "delete from app.aceptaciones_legales",
        ):
            with pytest.raises(DBAPIError, match="permission denied"), conexion.begin_nested():
                conexion.execute(text(sql))


def test_aceptacion_rls_propia_y_ajena(conexion: Connection) -> None:
    _texto(conexion)
    a, b = _cuenta(conexion), _cuenta(conexion)
    yo, otro_de_a, de_b = _usuario(conexion, a), _usuario(conexion, a), _usuario(conexion, b)
    _aceptar(conexion, b, de_b)
    with _como(conexion, "cuenta", a, "consulta", yo):
        conexion.execute(
            text(
                "insert into app.aceptaciones_legales (cuenta_id, usuario_id, texto_codigo, version, hash_texto)"
                " values (:c, :u, 'TEXTO_PRUEBA', 'v1', :h)"
            ),
            {"c": a, "u": yo, "h": HASH},
        )
        with pytest.raises(DBAPIError, match="row-level security"), conexion.begin_nested():
            conexion.execute(
                text(
                    "insert into app.aceptaciones_legales (cuenta_id, usuario_id, texto_codigo, version, hash_texto)"
                    " values (:c, :u, 'TEXTO_PRUEBA', 'v1', :h)"
                ),
                {"c": a, "u": otro_de_a, "h": HASH},
            )
        cuentas = set(conexion.execute(text("select cuenta_id from app.aceptaciones_legales")).scalars())
    assert cuentas == {a}
