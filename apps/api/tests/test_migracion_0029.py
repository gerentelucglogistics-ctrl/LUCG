"""Migración 0029 (fase 4.1): devoluciones, lote con acta, recibo y notificaciones de lote (ADR-035).

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final). Cada
intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga usable; los intentos
como `lucg_api` van en `_como(...)`.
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
    Path(__file__).resolve().parents[3] / "supabase" / "migrations" / "20261225000000_0029_devoluciones.sql"
)
LOTE_NO_ABIERTO = "el lote no está abierto"
TRANSICION_LOTE = "transición de lote de devolución inválida"
ACTA_CONGELADA = "el lote cerrado o anulado no se modifica"
FIJADO = "valor ya fijado"
RECIBO_INMUTABLE = "es inmutable: el recibo no cambia"
TABLAS = (
    "devoluciones",
    "lotes_devolucion",
    "lote_devolucion_bultos",
    "recibos_devolucion",
    "recibo_devolucion_bultos",
)

SQL_LOTE = "insert into app.lotes_devolucion (cuenta_id, abierto_por) values (:c, :u) returning id"
SQL_DEVOLUCION = (
    "insert into app.devoluciones (cuenta_id, envio_id, motivo_origen, motivo_codigo, decidido_por)"
    " values (:c, :e, 'CATALOGO', 'SOLICITADO_POR_CUENTA', :u) returning id"
)
SQL_BULTO_LOTE = (
    "insert into app.lote_devolucion_bultos (cuenta_id, lote_id, devolucion_id, envio_id, bulto_id,"
    " leido_por) values (:c, :l, :d, :e, :b, :u) returning id"
)
SQL_CERRAR = (
    "update app.lotes_devolucion set estado = 'CERRADO', cerrado_por = :u, cerrado_en = now(),"
    " contenido = cast('{}' as jsonb), huella = repeat('a', 64) where id = :l"
)
SQL_ANULAR = (
    "update app.lotes_devolucion set estado = 'ANULADO', anulado_por = :u, anulado_en = now(),"
    " motivo_anulacion = 'Abierto por error' where id = :l"
)
SQL_SALIDA = (
    "update app.lotes_devolucion set estado = 'CON_SALIDA', modalidad = 'LUCG_ENVIA', salida_en = now(),"
    " salida_registrada_por = :u where id = :l"
)
SQL_LISTO = (
    "update app.lotes_devolucion set estado = 'LISTO_PARA_RECOGER', modalidad = 'CUENTA_RECOGE',"
    " listo_en = now() where id = :l"
)
SQL_RECIBO = (
    "insert into app.recibos_devolucion (cuenta_id, lote_id, recibio_nombre, fecha_recibo, archivo_ruta,"
    " archivo_sha256, archivo_mime, registrado_por) values (:c, :l, 'Persona de prueba', current_date,"
    " 'devoluciones/acta.jpg', repeat('b', 64), 'image/jpeg', :u) returning id"
)
SQL_RECIBO_BULTO = (
    "insert into app.recibo_devolucion_bultos (cuenta_id, recibo_id, lote_id, bulto_id)"
    " values (:c, :r, :l, :b) returning id"
)


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


@contextmanager
def _como(con: Connection, org_tipo: str = "lucg", org_id: uuid.UUID | None = None) -> Iterator[None]:
    """`lucg_api` con contexto interno (coordinador) o de una cuenta; todo se deshace al salir."""
    roles = "{coordinador}" if org_tipo == "lucg" else "{administrador}"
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


def _cuenta(con: Connection) -> uuid.UUID:
    return _id(
        con,
        "insert into app.cuentas (tipo, nombre) values ('ALIADO', :n) returning id",
        {"n": f"Cuenta 0029 {uuid.uuid4().hex[:8]}"},
    )


def _params(con: Connection) -> dict[str, Any]:
    """Cuenta, envío y bulto propios de la prueba (como `postgres`, revertidos por la fixture)."""
    cuenta = _cuenta(con)
    envio = _id(con, "insert into app.envios (cuenta_id) values (:c) returning id", {"c": cuenta})
    bulto = _id(
        con,
        "insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :cod) returning id",
        {"e": envio, "c": cuenta, "cod": f"B0029-{uuid.uuid4().hex[:8]}"},
    )
    return {"c": cuenta, "e": envio, "b": bulto, "u": uuid.uuid4()}


def _armado(con: Connection) -> dict[str, Any]:
    """Lote ABIERTO (`l`) con la decisión (`d`) y el bulto ya leído (`lb`)."""
    p = _params(con)
    p["l"] = _id(con, SQL_LOTE, p)
    p["d"] = _id(con, SQL_DEVOLUCION, p)
    p["lb"] = _id(con, SQL_BULTO_LOTE, p)
    return p


def _cerrado(con: Connection) -> dict[str, Any]:
    p = _armado(con)
    con.execute(text(SQL_CERRAR), p)
    return p


def _recibido(con: Connection) -> dict[str, Any]:
    p = _cerrado(con)
    con.execute(text(SQL_SALIDA), p)
    p["r"] = _id(con, SQL_RECIBO, p)
    p["rb"] = _id(con, SQL_RECIBO_BULTO, p)
    return p


def _cambiar_lote(asignacion: str) -> str:
    return f"update app.lotes_devolucion set {asignacion} where id = :l"  # noqa: S608 - lista constante


def _estado_lote(con: Connection, lote: uuid.UUID) -> str:
    return str(
        con.execute(text("select estado from app.lotes_devolucion where id = :l"), {"l": lote}).scalar_one()
    )


# Migración y catálogo ----------------------------------------------------------


def test_cabecera_de_la_migracion() -> None:
    sql = MIGRACION.read_text(encoding="utf-8")
    for frase in (
        "0029 · Fase 4.1 · ADR-035",
        "Orden de operaciones",
        "Idempotente: se puede reejecutar",
        "Este archivo no se edita una vez aplicado",
    ):
        assert frase in sql


def test_migracion_idempotente(conexion: Connection) -> None:
    sql = MIGRACION.read_text(encoding="utf-8").replace("%", "%%")  # psycopg: % es marcador
    _notificacion_de_reporte(conexion)
    # La 0029 rehace `notificaciones_origen` sin la columna de la 0030: los correos de reporte no caben.
    # Se borran dentro de la transacción de la fixture, que siempre se revierte.
    conexion.execute(text("delete from app.notificaciones where reporte_diario_id is not null"))
    conexion.exec_driver_sql(sql)
    conexion.exec_driver_sql(sql)
    assert conexion.execute(text("select count(*) from app.motivos_devolucion")).scalar_one() == 4


def _notificacion_de_reporte(con: Connection) -> None:
    """Un correo que solo tiene `reporte_diario_id`, como los que deja la 4.2 confirmados en la base."""
    con.execute(
        text(
            "with r as (insert into app.reportes_diarios (cuenta_id, dia, contenido, huella, totales,"
            " con_contenido, datos_hasta, datos_incompletos) values (:c, current_date, cast('{}' as jsonb),"
            " repeat('a', 64), cast('{}' as jsonb), true, now(), false) returning id)"
            " insert into app.notificaciones (cuenta_id, reporte_diario_id) select :c, id from r"
        ),
        {"c": _cuenta(con)},
    )


def test_catalogo_de_motivos(conexion: Connection) -> None:
    filas = conexion.execute(
        text("select codigo, nombre, exige_observacion, activo from app.motivos_devolucion")
    ).all()
    assert {(f.codigo, f.nombre, f.exige_observacion, f.activo) for f in filas} == {
        ("SOLICITADO_POR_CUENTA", "Solicitado por la cuenta", False, True),
        ("DANADO", "Bulto dañado", False, True),
        ("FUERA_COBERTURA", "Fuera de cobertura", False, True),
        ("OTRO", "Otro motivo", True, True),
    }


@pytest.mark.parametrize(
    "sql",
    [
        "insert into app.motivos_devolucion (codigo, nombre) values ('X', 'X')",
        "update app.motivos_devolucion set nombre = 'X'",
        "delete from app.motivos_devolucion",
    ],
)
def test_lucg_api_solo_lee_el_catalogo(conexion: Connection, sql: str) -> None:
    with _como(conexion):
        assert conexion.execute(text("select count(*) from app.motivos_devolucion")).scalar_one() == 4
        _debe_fallar(conexion, sql, {}, "permission denied")


# Decisiones --------------------------------------------------------------------


def test_una_sola_decision_vigente_por_envio(conexion: Connection) -> None:
    p = _params(conexion)
    _id(conexion, SQL_DEVOLUCION, p)
    _debe_fallar(conexion, SQL_DEVOLUCION, p, "devoluciones_una_vigente")


@pytest.mark.parametrize(
    "cierre",
    [
        "estado = 'CANCELADA', cancelado_por = :u, cancelado_en = now(), motivo_cancelacion = 'Error'",
        "estado = 'EN_LOTE', lote_id = :l",
    ],
)
def test_otra_decision_entra_si_la_primera_ya_no_esta_vigente(conexion: Connection, cierre: str) -> None:
    p = _params(conexion)
    p["l"] = _id(conexion, SQL_LOTE, p)
    primera = _id(conexion, SQL_DEVOLUCION, p)
    sql = f"update app.devoluciones set {cierre} where id = :id"  # noqa: S608 - lista constante
    conexion.execute(text(sql), p | {"id": primera})
    assert _id(conexion, SQL_DEVOLUCION, p) != primera


@pytest.mark.parametrize(
    ("columnas", "valores", "patron"),
    [
        ("motivo_origen", "'INTENTO'", "devoluciones_motivo"),
        (
            "motivo_origen, causa_codigo, motivo_codigo",
            "'INTENTO', 'NO_CONTACTABLE', 'OTRO'",
            "devoluciones_motivo",
        ),
        ("motivo_origen", "'CATALOGO'", "devoluciones_motivo"),
        (
            "motivo_origen, causa_codigo, motivo_codigo",
            "'CATALOGO', 'NO_CONTACTABLE', 'OTRO'",
            "devoluciones_motivo",
        ),
        ("motivo_origen, motivo_codigo, estado", "'CATALOGO', 'OTRO', 'EN_LOTE'", "devoluciones_en_lote"),
        ("motivo_origen, motivo_codigo, estado", "'CATALOGO', 'OTRO', 'CANCELADA'", "devoluciones_cancelada"),
    ],
)
def test_checks_de_la_decision(conexion: Connection, columnas: str, valores: str, patron: str) -> None:
    p = _params(conexion)
    sql = (
        f"insert into app.devoluciones (cuenta_id, envio_id, decidido_por, {columnas})"  # noqa: S608
        f" values (:c, :e, :u, {valores})"
    )
    _debe_fallar(conexion, sql, p, patron)


@pytest.mark.parametrize(
    "asignacion",
    [
        "envio_id = gen_random_uuid()",
        "cuenta_id = gen_random_uuid()",
        "motivo_origen = 'INTENTO', causa_codigo = 'NO_CONTACTABLE', motivo_codigo = null",
        "motivo_codigo = 'DANADO'",
        "observacion = 'otra'",
        "decidido_por = gen_random_uuid()",
        "decidido_en = now() - interval '1 day'",
    ],
)
def test_identidad_y_motivo_de_la_decision_son_inmutables(conexion: Connection, asignacion: str) -> None:
    p = _params(conexion)
    p["d"] = _id(conexion, SQL_DEVOLUCION, p)
    sql = f"update app.devoluciones set {asignacion} where id = :d"  # noqa: S608 - lista constante
    _debe_fallar(conexion, sql, p, "la identidad y el motivo de la decisión son inmutables")


@pytest.mark.parametrize(
    "asignacion",
    [
        "estado = 'POR_DEVOLVER'",
        "estado = 'CANCELADA', cancelado_por = :u, cancelado_en = now(), motivo_cancelacion = 'Error'",
        "lote_id = null",
    ],
)
def test_la_decision_en_lote_no_cambia(conexion: Connection, asignacion: str) -> None:
    p = _armado(conexion)
    conexion.execute(text("update app.devoluciones set estado = 'EN_LOTE', lote_id = :l where id = :d"), p)
    sql = f"update app.devoluciones set {asignacion} where id = :d"  # noqa: S608 - lista constante
    _debe_fallar(conexion, sql, p, "la decisión ya no está por devolver")


# Lotes -------------------------------------------------------------------------


def test_un_solo_lote_abierto_por_cuenta(conexion: Connection) -> None:
    p = _params(conexion)
    _id(conexion, SQL_LOTE, p)
    _debe_fallar(conexion, SQL_LOTE, p, "lotes_devolucion_uno_abierto")
    assert _id(conexion, SQL_LOTE, _params(conexion))  # otra cuenta


def test_un_bulto_entra_una_vez_en_el_lote(conexion: Connection) -> None:
    p = _armado(conexion)
    _debe_fallar(conexion, SQL_BULTO_LOTE, p, "lote_devolucion_bultos_unico")


def test_con_el_lote_abierto_se_quitan_y_se_agregan_bultos(conexion: Connection) -> None:
    p = _armado(conexion)
    with _como(conexion):
        borrado = conexion.execute(
            text("delete from app.lote_devolucion_bultos where id = :lb returning id"), p
        ).all()
        assert len(borrado) == 1
        assert _id(conexion, SQL_BULTO_LOTE, p)


@pytest.mark.parametrize("sql", [SQL_CERRAR, SQL_ANULAR], ids=["cerrado", "anulado"])
def test_con_el_lote_cerrado_o_anulado_los_bultos_no_cambian(conexion: Connection, sql: str) -> None:
    p = _armado(conexion)
    conexion.execute(text(sql), p)
    otro = _params(conexion)
    nuevo = p | {"b": otro["b"], "e": otro["e"]}
    _debe_fallar(conexion, SQL_BULTO_LOTE, nuevo, LOTE_NO_ABIERTO)
    _debe_fallar(conexion, "delete from app.lote_devolucion_bultos where id = :lb", p, LOTE_NO_ABIERTO)
    with pytest.raises(DBAPIError) as error, conexion.begin_nested():
        conexion.execute(text(SQL_BULTO_LOTE), nuevo)
    assert getattr(error.value.orig, "sqlstate", None) == "P0001"


def test_un_bulto_del_lote_no_se_actualiza(conexion: Connection) -> None:
    p = _armado(conexion)
    _debe_fallar(
        conexion,
        "update app.lote_devolucion_bultos set leido_en = now() where id = :lb",
        p,
        "el bulto leído no se actualiza",
    )


@pytest.mark.parametrize(
    "asignacion",
    [
        "contenido = cast('{\"x\": 1}' as jsonb)",
        "huella = repeat('c', 64)",
        "cerrado_por = gen_random_uuid()",
        "cerrado_en = now() - interval '1 day'",
    ],
)
def test_el_acta_cerrada_no_cambia(conexion: Connection, asignacion: str) -> None:
    p = _cerrado(conexion)
    _debe_fallar(conexion, _cambiar_lote(asignacion), p, ACTA_CONGELADA)


@pytest.mark.parametrize(
    "asignacion",
    [
        "numero = default",
        "cuenta_id = gen_random_uuid()",
        "abierto_por = gen_random_uuid()",
        "abierto_en = now() - interval '1 day'",
    ],
)
def test_la_identidad_del_lote_es_inmutable(conexion: Connection, asignacion: str) -> None:
    p = _armado(conexion)
    _debe_fallar(conexion, _cambiar_lote(asignacion), p, "la identidad del lote es inmutable")


def test_el_pdf_se_fija_una_vez_y_la_referencia_del_aliado_cambia(conexion: Connection) -> None:
    p = _cerrado(conexion)
    with _como(conexion):
        conexion.execute(
            text(_cambiar_lote("pdf_ruta = 'devoluciones/1.pdf', pdf_sha256 = repeat('d', 64)")), p
        )
        _debe_fallar(conexion, _cambiar_lote("pdf_ruta = 'devoluciones/2.pdf'"), p, FIJADO)
        _debe_fallar(conexion, _cambiar_lote("pdf_sha256 = null"), p, FIJADO)
        for referencia in ("DEV-1", "DEV-2"):
            conexion.execute(text(_cambiar_lote("referencia_aliado = :ref")), p | {"ref": referencia})


@pytest.mark.parametrize(
    "camino",
    [
        [SQL_ANULAR],
        [SQL_CERRAR, SQL_SALIDA],
        [SQL_CERRAR, SQL_LISTO],
        [
            SQL_CERRAR,
            SQL_LISTO,
            _cambiar_lote("estado = 'CON_SALIDA', salida_en = now(), salida_registrada_por = :u"),
        ],
    ],
    ids=["anulado", "salida", "listo", "listo-y-salida"],
)
def test_transiciones_validas_del_lote(conexion: Connection, camino: list[str]) -> None:
    p = _armado(conexion)
    with _como(conexion):
        for sql in camino:
            conexion.execute(text(sql), p)
        assert _estado_lote(conexion, p["l"]) != "ABIERTO"


@pytest.mark.parametrize(
    ("previas", "destino"),
    [
        ([], "LISTO_PARA_RECOGER"),
        ([], "CON_SALIDA"),
        ([SQL_CERRAR], "ABIERTO"),
        ([SQL_CERRAR], "ANULADO"),
        ([SQL_CERRAR, SQL_LISTO], "CERRADO"),
        ([SQL_CERRAR, SQL_SALIDA], "CERRADO"),
        ([SQL_CERRAR, SQL_SALIDA], "LISTO_PARA_RECOGER"),
        ([SQL_ANULAR], "ABIERTO"),
        ([SQL_ANULAR], "CERRADO"),
    ],
)
def test_transiciones_invalidas_del_lote(conexion: Connection, previas: list[str], destino: str) -> None:
    p = _armado(conexion)
    for sql in previas:
        conexion.execute(text(sql), p)
    _debe_fallar(conexion, _cambiar_lote(f"estado = '{destino}'"), p, TRANSICION_LOTE)


@pytest.mark.parametrize(
    "asignacion",
    [
        "modalidad = 'CUENTA_RECOGE'",
        "listo_en = now()",
        "salida_en = now() - interval '1 day'",
        "salida_registrada_por = gen_random_uuid()",
        "transportador = 'Otro'",
        "placa = 'XYZ999'",
        "guia_transportador = 'G-2'",
    ],
)
def test_los_datos_de_la_salida_no_cambian_una_vez_fijados(conexion: Connection, asignacion: str) -> None:
    p = _cerrado(conexion)
    conexion.execute(text(SQL_SALIDA), p)
    conexion.execute(
        text(_cambiar_lote("transportador = 'Uno', placa = 'ABC123', guia_transportador = 'G-1'")), p
    )
    if asignacion == "listo_en = now()":  # nunca se fijó en este camino: primero se fija
        conexion.execute(text(_cambiar_lote("listo_en = now() - interval '1 day'")), p)
    _debe_fallar(conexion, _cambiar_lote(asignacion), p, FIJADO)


@pytest.mark.parametrize(
    ("asignacion", "patron"),
    [
        ("estado = 'CERRADO'", "lotes_devolucion_cerrado_completo"),
        ("contenido = cast('{}' as jsonb)", "lotes_devolucion_cerrado_completo"),
        ("estado = 'ANULADO'", "lotes_devolucion_anulado_completo"),
        ("pdf_ruta = 'x.pdf'", "lotes_devolucion_pdf"),
        ("referencia_aliado = repeat('x', 101)", "referencia_aliado"),
    ],
)
def test_checks_del_lote_abierto(conexion: Connection, asignacion: str, patron: str) -> None:
    p = _armado(conexion)
    _debe_fallar(conexion, _cambiar_lote(asignacion), p, patron)


@pytest.mark.parametrize(
    ("asignacion", "patron"),
    [
        ("estado = 'CON_SALIDA'", "lotes_devolucion_con_salida"),
        ("estado = 'CON_SALIDA', salida_en = now()", "lotes_devolucion_con_salida"),
        ("estado = 'LISTO_PARA_RECOGER', listo_en = now()", "lotes_devolucion_listo"),
        (
            "estado = 'LISTO_PARA_RECOGER', listo_en = now(), modalidad = 'LUCG_ENVIA'",
            "lotes_devolucion_listo",
        ),
        ("estado = 'LISTO_PARA_RECOGER', modalidad = 'CUENTA_RECOGE'", "lotes_devolucion_listo"),
    ],
)
def test_checks_de_la_salida(conexion: Connection, asignacion: str, patron: str) -> None:
    p = _cerrado(conexion)
    _debe_fallar(conexion, _cambiar_lote(asignacion), p, patron)


@pytest.mark.parametrize("tabla", ["devoluciones", "lotes_devolucion"])
def test_lucg_api_no_borra_decisiones_ni_lotes(conexion: Connection, tabla: str) -> None:
    p = _armado(conexion)
    with _como(conexion):
        sql = f"delete from app.{tabla} where cuenta_id = :c"  # noqa: S608 - lista constante
        _debe_fallar(conexion, sql, p, "permission denied")


@pytest.mark.parametrize(
    "sql",
    [
        "update app.devoluciones set observacion = observacion where id = :d",
        _cambiar_lote("cuenta_id = cuenta_id"),
        "update app.lote_devolucion_bultos set leido_en = now() where id = :lb",
    ],
)
def test_lucg_api_no_actualiza_la_identidad(conexion: Connection, sql: str) -> None:
    p = _armado(conexion)
    with _como(conexion):
        _debe_fallar(conexion, sql, p, "permission denied")


def test_lucg_api_arma_cierra_y_recibe(conexion: Connection) -> None:
    p = _params(conexion)
    with _como(conexion):
        p["l"] = _id(conexion, SQL_LOTE, p)
        p["d"] = _id(conexion, SQL_DEVOLUCION, p)
        conexion.execute(text("select 1 from app.lotes_devolucion where id = :l for update"), p)
        _id(conexion, SQL_BULTO_LOTE, p)
        conexion.execute(text(SQL_CERRAR), p)
        conexion.execute(
            text("update app.devoluciones set estado = 'EN_LOTE', lote_id = :l where id = :d"), p
        )
        conexion.execute(text(SQL_SALIDA), p)
        p["r"] = _id(conexion, SQL_RECIBO, p)
        _id(conexion, SQL_RECIBO_BULTO, p)


# Recibos -----------------------------------------------------------------------


@pytest.mark.parametrize("tabla", ["recibos_devolucion", "recibo_devolucion_bultos"])
def test_los_recibos_son_inmutables(conexion: Connection, tabla: str) -> None:
    p = _recibido(conexion)
    for sql in (
        f"update app.{tabla} set cuenta_id = cuenta_id where cuenta_id = :c",  # noqa: S608 - lista constante
        f"delete from app.{tabla} where cuenta_id = :c",  # noqa: S608 - lista constante
    ):
        _debe_fallar(conexion, sql, p, RECIBO_INMUTABLE)
        with _como(conexion):
            _debe_fallar(conexion, sql, p, "permission denied")


def test_un_bulto_se_recibe_una_vez_por_lote(conexion: Connection) -> None:
    p = _recibido(conexion)
    _debe_fallar(conexion, SQL_RECIBO_BULTO, p, "recibo_devolucion_bultos_unico")


@pytest.mark.parametrize(
    ("viejo", "nuevo", "patron"),
    [
        ("'Persona de prueba'", "''", "recibio_nombre"),
        ("'Persona de prueba'", "repeat('x', 121)", "recibio_nombre"),
        ("'image/jpeg'", "'image/png'", "archivo_mime"),
        ("repeat('b', 64)", "'corta'", "archivo_sha256"),
    ],
)
def test_checks_del_recibo(conexion: Connection, viejo: str, nuevo: str, patron: str) -> None:
    p = _cerrado(conexion)
    _debe_fallar(conexion, SQL_RECIBO.replace(viejo, nuevo), p, patron)


# Notificaciones ----------------------------------------------------------------


def _acta(con: Connection, p: dict[str, Any]) -> uuid.UUID:
    relacion = _id(
        con,
        "insert into app.relaciones (cuenta_id, nombre_archivo, sha256, formato, ruta_original,"
        " fecha_anunciada, estado, creado_por) values (:c, 'r.xlsx', repeat('0', 64), 'XLSX', 'r.xlsx',"
        " current_date, 'ABIERTA', :u) returning id",
        p,
    )
    return _id(
        con,
        "insert into app.actas_recepcion (cuenta_id, relacion_id, numero, tipo, contenido, huella,"
        " cerrada_por, cerrada_en) values (:c, :rel, 1, 'PRINCIPAL', cast('{}' as jsonb), repeat('0', 64),"
        " :u, now()) returning id",
        p | {"rel": relacion},
    )


SQL_NOTIFICACION = (
    "insert into app.notificaciones (cuenta_id, acta_id, lote_devolucion_id) values (:c, :a, :l) returning id"
)


def test_la_notificacion_es_de_un_acta_o_de_un_lote(conexion: Connection) -> None:
    p = _cerrado(conexion)
    acta = _acta(conexion, p)
    with _como(conexion):
        assert _id(conexion, SQL_NOTIFICACION, p | {"a": acta, "l": None})
        assert _id(conexion, SQL_NOTIFICACION, p | {"a": None})
        _debe_fallar(conexion, SQL_NOTIFICACION, p | {"a": acta}, "notificaciones_origen")
        _debe_fallar(conexion, SQL_NOTIFICACION, p | {"a": None, "l": None}, "notificaciones_origen")


# RLS ---------------------------------------------------------------------------


@pytest.mark.parametrize("tabla", TABLAS)
def test_una_cuenta_no_ve_las_tablas_de_devoluciones(conexion: Connection, tabla: str) -> None:
    p = _recibido(conexion)
    sql = text(f"select count(*) from app.{tabla} where cuenta_id = :c")  # noqa: S608 - lista constante
    with _como(conexion):
        assert conexion.execute(sql, p).scalar_one() == 1
    with _como(conexion, "cuenta", p["c"]):
        assert conexion.execute(sql, p).scalar_one() == 0


def test_una_cuenta_ve_las_notificaciones_de_acta_y_no_las_de_lote(conexion: Connection) -> None:
    p = _cerrado(conexion)
    acta = _acta(conexion, p)
    de_acta = _id(conexion, SQL_NOTIFICACION, p | {"a": acta, "l": None})
    _id(conexion, SQL_NOTIFICACION, p | {"a": None})
    with _como(conexion, "cuenta", p["c"]):
        visibles = conexion.execute(text("select id from app.notificaciones where cuenta_id = :c"), p).all()
    assert [uuid.UUID(str(f.id)) for f in visibles] == [de_acta]


def test_una_cuenta_no_escribe_devoluciones(conexion: Connection) -> None:
    p = _params(conexion)
    with _como(conexion, "cuenta", p["c"]):
        _debe_fallar(conexion, SQL_LOTE, p, "row-level security")
        _debe_fallar(conexion, SQL_DEVOLUCION, p, "row-level security")
