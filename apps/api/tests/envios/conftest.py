"""Fábricas de envíos; las fixtures de sesión (`engine_lucg`, `sesion_lucg`) viven en tests/conftest.py.

`app.eventos` no admite DELETE: las pruebas limpian con el rollback de la transacción de `sesion_lucg`.
`crear_cuenta`, `crear_contrato` y `fijar_contexto` viven en `tests/fabricas.py`; `nuevo_evento` y
`datos_envio` arman las entradas de `registrar_evento`; `actores`/`actor_para` dan el usuario real con el
permiso del tipo (D-06) y `UBICACION` la bodega del catálogo (D-11). `eventos_aplicables`,
`proyeccion_guardada` y `bultos_guardados` leen lo guardado para compararlo con `derivar_estado`.
`cuenta_todo` y `cuenta_dos` son cuentas con las fixtures IMILE importadas una vez por módulo (seguimiento).
"""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.core.permisos import PERMISOS
from app.modules.envios.derivacion import EventoAplicable, Proyeccion
from app.modules.envios.esquemas import DatosEnvioNuevo, EventoNuevo
from app.modules.envios.estados import (
    ActorTipo,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)
from app.modules.envios.permisos_evento import PERMISO_EVENTO
from tests.conectores.imile.conftest import ARCHIVOS_FIXTURES, importar_todas
from tests.fabricas import BODEGA_PRINCIPAL, crear_actor, crear_cuenta_imile, sesion_en

#: Bodega de los eventos que dejan custodia BODEGA (D-11): la principal del catálogo (0014).
UBICACION = BODEGA_PRINCIPAL
#: Roles internos con un actor en `actores`, en el orden en que `actor_para` los prefiere.
ROLES_ACTOR = ("bodega", "repartidor", "coordinador", "superadministrador")
#: Payload mínimo de un SINIESTRO de usuario (D-09): valor cobrado en texto decimal y soporte.
PAYLOAD_SINIESTRO: dict[str, Any] = {"valor_cobrado": "0", "soporte": "prueba"}

Actores = dict[str, uuid.UUID]


def crear_actores(s: Session) -> Actores:
    """Un usuario ACTIVO por rol interno de `ROLES_ACTOR` (el repartidor con ficha activa). No confirma."""
    return {rol: crear_actor(s, rol) for rol in ROLES_ACTOR}


@pytest.fixture
def actores(sesion_lucg: Session) -> Actores:
    """Actores reales (rol → id de app.usuarios) en la transacción de `sesion_lucg`."""
    return crear_actores(sesion_lucg)


@pytest.fixture
def coordinador(actores: Actores) -> uuid.UUID:
    """Actor real de las correcciones (`envios.corregir`), también del reverso de un cargo."""
    return actor_para(actores, TipoEvento.CORRECCION)


def actor_para(actores: Actores, tipo: TipoEvento) -> uuid.UUID:
    """Actor del primer rol de `ROLES_ACTOR` con `PERMISO_EVENTO[tipo]` (la misma fuente del servicio, D-06).

    `KeyError` si el tipo no es de USUARIO (IMILE_*, CARGO_GENERADO) o ningún rol interno lo tiene."""
    roles = PERMISOS[PERMISO_EVENTO[tipo]]
    for rol in ROLES_ACTOR:
        if rol in roles:
            return actores[rol]
    raise KeyError(f"ningún rol interno registra {tipo}")


def nuevo_evento(tipo: TipoEvento, actor: ActorTipo, **kw: Any) -> EventoNuevo:
    """EventoNuevo con id aleatorio y hora del dispositivo actual (aware); `kw` pisa cualquier campo."""
    datos: dict[str, Any] = {
        "id": uuid.uuid4(),
        "tipo": tipo,
        "actor_tipo": actor,
        "hora_dispositivo": datetime.now(UTC),
        **kw,
    }
    return EventoNuevo.model_validate(datos)


def datos_envio(cuenta_id: uuid.UUID, guia: str, **kw: Any) -> DatosEnvioNuevo:
    """Envío nuevo de un aliado: referencia guia_aliado y un bulto con la guía tal cual (D-07)."""
    datos: dict[str, Any] = {
        "cuenta_id": cuenta_id,
        "referencias": [("guia_aliado", guia)],
        "bultos": [guia],
        **kw,
    }
    return DatosEnvioNuevo.model_validate(datos)


# --- lectura de lo guardado ------------------------------------------------------------------------


def eventos_aplicables(s: Session, envio_id: uuid.UUID) -> list[EventoAplicable]:
    """Eventos guardados del envío en el orden de la derivación (hora_servidor, id)."""
    filas = s.execute(
        text(
            "select id, tipo, actor_tipo, hora_servidor, actor_id, ubicacion_id, payload from app.eventos"
            " where envio_id = :id order by hora_servidor, id"
        ),
        {"id": envio_id},
    ).mappings()
    return [
        EventoAplicable(
            id=f["id"],
            tipo=TipoEvento(f["tipo"]),
            actor_tipo=ActorTipo(f["actor_tipo"]),
            hora_servidor=f["hora_servidor"],
            actor_id=f["actor_id"],
            ubicacion_id=f["ubicacion_id"],
            payload=f["payload"],
        )
        for f in filas
    ]


def proyeccion_guardada(s: Session, envio_id: uuid.UUID) -> Proyeccion:
    """Proyección tal como quedó en la fila de `app.envios`."""
    e = s.execute(text("select * from app.envios where id = :id"), {"id": envio_id}).mappings().one()
    return Proyeccion(
        EstadoOperativo(e["estado_operativo"]),
        TipoCustodia(e["custodia_tipo"]),
        e["custodia_id"],
        EstadoRecaudo(e["estado_recaudo"]),
        EstadoFacturacion(e["estado_facturacion"]),
        frozenset(e["marcas"]),
    )


def bultos_guardados(s: Session, envio_id: uuid.UUID) -> list[tuple[Any, ...]]:
    """(estado, custodia_tipo, custodia_id) de cada bulto del envío, ordenados por código."""
    sql = "select estado, custodia_tipo, custodia_id from app.bultos where envio_id = :id order by codigo"
    return [tuple(b) for b in s.execute(text(sql), {"id": envio_id})]


# --- datos de seguimiento compartidos por módulo (ver `conexion_compartida` en tests/conftest.py) ---------


def _cuenta_con_fixtures(con: Connection, *nombres: str) -> uuid.UUID:
    with sesion_en(con) as s:
        cuenta = crear_cuenta_imile(s)
        importar_todas(s, cuenta, *nombres)
    return cuenta


@pytest.fixture(scope="module")
def cuenta_todo(conexion_compartida: Connection, storage_compartido: dict[str, bytes]) -> uuid.UUID:
    """Cuenta IMILE (`PLAZO_IMILE`) con llegada, entregas del día y entregas del mes importadas."""
    return _cuenta_con_fixtures(conexion_compartida, *ARCHIVOS_FIXTURES)


@pytest.fixture(scope="module")
def cuenta_dos(conexion_compartida: Connection, storage_compartido: dict[str, bytes]) -> uuid.UUID:
    """Cuenta IMILE (`PLAZO_IMILE`) con llegada y entregas del día importadas."""
    return _cuenta_con_fixtures(conexion_compartida, *ARCHIVOS_FIXTURES[:2])
