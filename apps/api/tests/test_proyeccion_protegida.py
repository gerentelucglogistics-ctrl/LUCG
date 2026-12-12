"""Proyección protegida (D-02, ADR-011) e inmutabilidad de `app.eventos` para todos los roles.

Se conectan como `postgres` y cambian de rol dentro de una transacción que siempre termina en rollback.
Cada intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga usable.
"""

import os
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.fabricas import BODEGA_PRINCIPAL, crear_actor

SIN_EVENTO_ENVIO = "solo cambia con registrar_evento"
ENVIO_NUEVO = "La proyección de un envío nuevo solo la fija registrar_evento"
BULTO_NUEVO = "La proyección de un bulto nuevo solo la fija registrar_evento"
SIN_EVENTO_BULTO = "La proyección del bulto .* solo cambia con registrar_evento"
UNA_ZONA = "(select id from app.zonas order by codigo limit 1)"

Sembrado = tuple[uuid.UUID, uuid.UUID, uuid.UUID]  # cuenta, envío, bulto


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
        text("insert into app.cuentas (tipo, nombre) values ('ALIADO', 'Cuenta proyección') returning id")
    ).scalar_one()
    return uuid.UUID(str(fila))


def _envio(con: Connection, cuenta: uuid.UUID) -> uuid.UUID:
    fila = con.execute(text("insert into app.envios (cuenta_id) values (:c) returning id"), {"c": cuenta})
    return uuid.UUID(str(fila.scalar_one()))


def _bulto(con: Connection, envio: uuid.UUID, cuenta: uuid.UUID) -> uuid.UUID:
    fila = con.execute(
        text("insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :cod) returning id"),
        {"e": envio, "c": cuenta, "cod": f"B-{uuid.uuid4().hex[:10]}"},
    ).scalar_one()
    return uuid.UUID(str(fila))


def _bodeguero(con: Connection) -> uuid.UUID:
    """Usuario real con rol `bodega` (tiene `envios.recibir`), creado en la transacción de la prueba."""
    with Session(bind=con, join_transaction_mode="create_savepoint") as s:
        actor = crear_actor(s, "bodega")
        s.commit()  # libera el savepoint; la transacción externa sigue y termina en rollback
    return actor


def _evento(con: Connection, envio: uuid.UUID, cuenta: uuid.UUID, *, previo: bool = False) -> uuid.UUID:
    """Inserta como `postgres` una RECEPCION_ESCANEO de un bodeguero real en la bodega principal, con
    `clock_timestamp()` (orden determinista) o, con `previo`, con una hora anterior al inicio de la
    transacción."""
    evento = uuid.uuid4()
    con.execute(
        text(
            "insert into app.eventos (id, envio_id, cuenta_id, tipo, actor_tipo, actor_id, ubicacion_id,"
            " hora_servidor) values (:id, :e, :c, 'RECEPCION_ESCANEO', 'USUARIO', :a, :u,"
            " case when :previo then now() - interval '1 hour' else clock_timestamp() end)"
        ),
        {
            "id": evento,
            "e": envio,
            "c": cuenta,
            "a": _bodeguero(con),
            "u": BODEGA_PRINCIPAL,
            "previo": previo,
        },
    )
    return evento


def _anunciar(con: Connection, evento: uuid.UUID | str) -> None:
    con.execute(text("select set_config('app.evento_en_curso', :id, true)"), {"id": str(evento)})


def _como_interno(con: Connection) -> None:
    con.execute(text("set local role lucg_api"))
    con.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))


def _debe_fallar(con: Connection, sql: str, params: dict[str, Any], patron: str) -> None:
    with pytest.raises(DBAPIError, match=patron), con.begin_nested():
        con.execute(text(sql), params)


@pytest.fixture
def sembrado(conexion: Connection) -> Sembrado:
    cuenta = _cuenta(conexion)
    envio = _envio(conexion, cuenta)
    bulto = _bulto(conexion, envio, cuenta)
    return cuenta, envio, bulto


UPDATE_ESTADO = "update app.envios set estado_operativo = 'RECIBIDO_BODEGA' where id = :id"
UPDATE_BULTO = (
    "update app.bultos set estado = 'RECIBIDO_BODEGA', custodia_tipo = 'BODEGA', custodia_id = :u"
    " where id = :id"
)


def _bulto_en_bodega(bulto: uuid.UUID) -> dict[str, Any]:
    """Parámetros de UPDATE_BULTO: el bulto pasa a custodia de la bodega principal del catálogo."""
    return {"id": bulto, "u": BODEGA_PRINCIPAL}


# Envíos: UPDATE sin evento -------------------------------------------------


def test_update_estado_sin_evento_falla_como_lucg_api(conexion: Connection, sembrado: Sembrado) -> None:
    _, envio, _ = sembrado
    _como_interno(conexion)
    _debe_fallar(conexion, UPDATE_ESTADO, {"id": envio}, SIN_EVENTO_ENVIO)


def test_update_estado_sin_evento_falla_como_postgres(conexion: Connection, sembrado: Sembrado) -> None:
    _, envio, _ = sembrado
    _debe_fallar(conexion, UPDATE_ESTADO, {"id": envio}, SIN_EVENTO_ENVIO)


@pytest.mark.parametrize(
    "asignacion",
    [
        "marcas = array['REVISAR']",
        "custodia_tipo = 'BODEGA'",
        f"custodia_id = '{BODEGA_PRINCIPAL}'",
        "estado_recaudo = 'PENDIENTE'",
        "estado_facturacion = 'FACTURABLE'",
        f"zona_id = {UNA_ZONA}",
    ],
)
def test_update_columna_protegida_sin_evento_falla(
    conexion: Connection, sembrado: Sembrado, asignacion: str
) -> None:
    _, envio, _ = sembrado
    _como_interno(conexion)
    sql = f"update app.envios set {asignacion} where id = :id"  # noqa: S608 - lista constante del módulo
    _debe_fallar(conexion, sql, {"id": envio}, SIN_EVENTO_ENVIO)


def test_update_direccion_sin_evento_pasa(conexion: Connection, sembrado: Sembrado) -> None:
    _, envio, _ = sembrado
    _como_interno(conexion)
    sql = "update app.envios set direccion = 'Calle 1 # 2-3' where id = :id"
    filas = conexion.execute(text(sql), {"id": envio})
    assert filas.rowcount == 1


# Envíos: INSERT ------------------------------------------------------------


def test_insert_envio_con_estado_no_inicial_falla(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    _debe_fallar(
        conexion,
        "insert into app.envios (cuenta_id, estado_operativo) values (:c, 'RECIBIDO_BODEGA')",
        {"c": cuenta},
        ENVIO_NUEVO,
    )


def test_insert_envio_con_marcas_falla(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    sql = "insert into app.envios (cuenta_id, marcas) values (:c, array['X'])"
    _debe_fallar(conexion, sql, {"c": cuenta}, ENVIO_NUEVO)


def test_insert_envio_con_zona_falla(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    sql = f"insert into app.envios (cuenta_id, zona_id) values (:c, {UNA_ZONA})"  # noqa: S608 - constante
    _debe_fallar(conexion, sql, {"c": cuenta}, ENVIO_NUEVO)


def test_insert_envio_con_recaudo_pendiente_pasa(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    fila = conexion.execute(
        text(
            "insert into app.envios (cuenta_id, monto_recaudo, estado_recaudo) values (:c, 1000, 'PENDIENTE')"
            " returning estado_recaudo"
        ),
        {"c": cuenta},
    ).scalar_one()
    assert fila == "PENDIENTE"


def test_insert_envio_con_recaudo_y_no_aplica_falla(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    _debe_fallar(
        conexion,
        "insert into app.envios (cuenta_id, monto_recaudo, estado_recaudo) values (:c, 1000, 'NO_APLICA')",
        {"c": cuenta},
        ENVIO_NUEVO,
    )


# Envíos: UPDATE con evento -------------------------------------------------


def test_update_con_evento_en_curso_pasa(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, _ = sembrado
    evento = _evento(conexion, envio, cuenta)
    _como_interno(conexion)
    _anunciar(conexion, evento)
    sql = (
        "update app.envios set estado_operativo = 'RECIBIDO_BODEGA', custodia_tipo = 'BODEGA',"
        " custodia_id = :u where id = :id"
    )
    conexion.execute(text(sql), {"id": envio, "u": BODEGA_PRINCIPAL})
    estado = conexion.execute(text("select estado_operativo from app.envios where id = :id"), {"id": envio})
    assert estado.scalar_one() == "RECIBIDO_BODEGA"


def test_update_zona_con_evento_en_curso_pasa(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, _ = sembrado
    zona = conexion.execute(text(f"select {UNA_ZONA}")).scalar_one()
    evento = _evento(conexion, envio, cuenta)
    _como_interno(conexion)
    _anunciar(conexion, evento)
    conexion.execute(text("update app.envios set zona_id = :z where id = :id"), {"z": zona, "id": envio})
    fila = conexion.execute(text("select zona_id from app.envios where id = :id"), {"id": envio})
    assert fila.scalar_one() == zona


def test_update_con_evento_de_otro_envio_falla(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, _ = sembrado
    otro = _envio(conexion, cuenta)
    evento_ajeno = _evento(conexion, otro, cuenta)
    _como_interno(conexion)
    _anunciar(conexion, evento_ajeno)
    _debe_fallar(conexion, UPDATE_ESTADO, {"id": envio}, SIN_EVENTO_ENVIO)


def test_update_con_evento_inexistente_falla(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, _ = sembrado
    _evento(conexion, envio, cuenta)
    _como_interno(conexion)
    _anunciar(conexion, uuid.uuid4())
    _debe_fallar(conexion, UPDATE_ESTADO, {"id": envio}, SIN_EVENTO_ENVIO)


def test_update_con_evento_viejo_del_mismo_envio_falla(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, _ = sembrado
    viejo = _evento(conexion, envio, cuenta)
    _evento(conexion, envio, cuenta)  # más reciente
    _como_interno(conexion)
    _anunciar(conexion, viejo)
    _debe_fallar(conexion, UPDATE_ESTADO, {"id": envio}, SIN_EVENTO_ENVIO)


def test_update_con_evento_anterior_a_la_transaccion_falla(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, _ = sembrado
    evento = _evento(conexion, envio, cuenta, previo=True)
    _como_interno(conexion)
    _anunciar(conexion, evento)
    _debe_fallar(conexion, UPDATE_ESTADO, {"id": envio}, SIN_EVENTO_ENVIO)


def test_update_como_cuenta_no_afecta_filas(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, _ = sembrado
    evento = _evento(conexion, envio, cuenta)
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto('cuenta', :c, '{}')"), {"c": cuenta})
    _anunciar(conexion, evento)
    resultado = conexion.execute(text(UPDATE_ESTADO), {"id": envio})
    assert resultado.rowcount == 0  # la cuenta no tiene política UPDATE (RLS)
    estado = conexion.execute(text("select estado_operativo from app.envios where id = :id"), {"id": envio})
    assert estado.scalar_one() == "GUIA_CREADA"


# Bultos --------------------------------------------------------------------


def test_bulto_update_sin_evento_falla(conexion: Connection, sembrado: Sembrado) -> None:
    _, _, bulto = sembrado
    _como_interno(conexion)
    _debe_fallar(conexion, UPDATE_BULTO, _bulto_en_bodega(bulto), SIN_EVENTO_BULTO)


def test_bulto_update_sin_evento_falla_como_postgres(conexion: Connection, sembrado: Sembrado) -> None:
    _, _, bulto = sembrado
    _debe_fallar(conexion, UPDATE_BULTO, _bulto_en_bodega(bulto), SIN_EVENTO_ENVIO)


def test_bulto_update_con_evento_en_curso_pasa(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, bulto = sembrado
    evento = _evento(conexion, envio, cuenta)
    _como_interno(conexion)
    _anunciar(conexion, evento)
    assert conexion.execute(text(UPDATE_BULTO), _bulto_en_bodega(bulto)).rowcount == 1


def test_bulto_update_con_evento_viejo_falla(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, bulto = sembrado
    viejo = _evento(conexion, envio, cuenta)
    _evento(conexion, envio, cuenta)
    _como_interno(conexion)
    _anunciar(conexion, viejo)
    _debe_fallar(conexion, UPDATE_BULTO, _bulto_en_bodega(bulto), SIN_EVENTO_ENVIO)


def test_bulto_update_con_evento_anterior_a_la_transaccion_falla(
    conexion: Connection, sembrado: Sembrado
) -> None:
    cuenta, envio, bulto = sembrado
    evento = _evento(conexion, envio, cuenta, previo=True)
    _como_interno(conexion)
    _anunciar(conexion, evento)
    _debe_fallar(conexion, UPDATE_BULTO, _bulto_en_bodega(bulto), SIN_EVENTO_ENVIO)


def test_bulto_insert_no_inicial_falla(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, _ = sembrado
    _debe_fallar(
        conexion,
        "insert into app.bultos (envio_id, cuenta_id, codigo, estado)"
        " values (:e, :c, 'B-NO-INICIAL', 'EN_RUTA')",
        {"e": envio, "c": cuenta},
        BULTO_NUEVO,
    )


# Bultos: hoja vigente (ADR-029 §2) -------------------------------------------

UPDATE_HOJA = "update app.bultos set hoja_ruta_id = :h where id = :id"


def _hoja(con: Connection) -> uuid.UUID:
    """Hoja ABIERTA sembrada como `postgres` (repartidor y vehículo sintéticos)."""
    fila = con.execute(
        text(
            "with r as (insert into app.repartidores (nombre) values ('Repartidor hoja') returning id),"
            " v as (insert into app.vehiculos (placa, tipo, capacidad, propietario_tipo,"
            " categoria_licencia_requerida) values (:p, 'MOTO', 10, 'LUCG', 'A2') returning id)"
            " insert into app.hojas_ruta (repartidor_id, fecha, vehiculo_id, creada_por)"
            " select r.id, current_date, v.id, gen_random_uuid() from r, v returning id"
        ),
        {"p": f"H{uuid.uuid4().hex[:5].upper()}"},
    ).scalar_one()
    return uuid.UUID(str(fila))


def test_bulto_hoja_sin_evento_falla(conexion: Connection, sembrado: Sembrado) -> None:
    _, _, bulto = sembrado
    hoja = _hoja(conexion)
    _como_interno(conexion)
    _debe_fallar(conexion, UPDATE_HOJA, {"h": hoja, "id": bulto}, SIN_EVENTO_BULTO)


def test_bulto_hoja_con_evento_en_curso_pasa(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, bulto = sembrado
    hoja = _hoja(conexion)
    evento = _evento(conexion, envio, cuenta)
    _como_interno(conexion)
    _anunciar(conexion, evento)
    assert conexion.execute(text(UPDATE_HOJA), {"h": hoja, "id": bulto}).rowcount == 1


def test_bulto_insert_con_hoja_falla(conexion: Connection, sembrado: Sembrado) -> None:
    cuenta, envio, _ = sembrado
    _debe_fallar(
        conexion,
        "insert into app.bultos (envio_id, cuenta_id, codigo, hoja_ruta_id)"
        " values (:e, :c, 'B-CON-HOJA', :h)",
        {"e": envio, "c": cuenta, "h": _hoja(conexion)},
        BULTO_NUEVO,
    )


# Inmutabilidad de eventos ---------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "update app.eventos set payload = '{\"x\": 1}'::jsonb where id = :id",
        "delete from app.eventos where id = :id",
    ],
)
def test_eventos_inmutables_para_postgres(conexion: Connection, sembrado: Sembrado, sql: str) -> None:
    cuenta, envio, _ = sembrado
    evento = _evento(conexion, envio, cuenta)
    _debe_fallar(conexion, sql, {"id": evento}, "inmutable")
