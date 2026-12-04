"""Fixtures de envíos: sesión `lucg_api` en una transacción externa con savepoint (nada queda en la base).

`app.eventos` no admite DELETE: las pruebas limpian con el rollback de la transacción externa.
Las fábricas se importan con `from tests.envios.conftest import crear_cuenta, crear_contrato, fijar_contexto`;
`nuevo_evento` y `datos_envio` arman las entradas de `registrar_evento`. `eventos_aplicables`,
`proyeccion_guardada` y `bultos_guardados` leen lo guardado para compararlo con `derivar_estado`.
"""

import json
import os
import uuid
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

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


@pytest.fixture(scope="session")
def engine_lucg() -> Iterator[Engine]:
    engine = create_engine(os.environ["DATABASE_URL"])  # rol lucg_api, sin BYPASSRLS
    yield engine
    engine.dispose()


def fijar_contexto(s: Session, org_tipo: str, org_id: uuid.UUID | None, roles: list[str]) -> None:
    s.execute(text("select app.set_contexto(:t, :o, :r)"), {"t": org_tipo, "o": org_id, "r": roles})


@pytest.fixture
def sesion_lucg(engine_lucg: Engine) -> Iterator[Session]:
    with engine_lucg.connect() as con:
        trans = con.begin()
        # Contexto en la transacción externa: un s.rollback() dentro de la prueba no lo deshace.
        con.execute(
            text("select app.set_contexto(:t, :o, :r)"), {"t": "lucg", "o": None, "r": ["coordinador"]}
        )
        s = Session(bind=con, join_transaction_mode="create_savepoint")
        try:
            yield s
        finally:
            s.close()
            trans.rollback()


def crear_cuenta(s: Session, nombre: str | None = None, tipo: str = "ALIADO") -> uuid.UUID:
    nombre = nombre or f"Cuenta de prueba {uuid.uuid4().hex[:8]}"
    fila = s.execute(
        text("insert into app.cuentas (tipo, nombre) values (cast(:t as app.tipo_cuenta), :n) returning id"),
        {"t": tipo, "n": nombre},
    ).scalar_one()
    return uuid.UUID(str(fila))


def crear_contrato(
    s: Session,
    cuenta_id: uuid.UUID,
    reglas: Mapping[str, Any] | None = None,
    vigente_desde: date | None = None,
) -> uuid.UUID:
    """Contrato vigente. `vigente_desde` queda 30 días en el pasado por defecto, para que la diferencia entre
    la fecha UTC y la de Bogotá a medianoche no lo deje fuera de vigencia. Con `reglas` None usa el default
    de la columna."""
    desde = vigente_desde or date.today() - timedelta(days=30)
    params: dict[str, Any] = {"c": cuenta_id, "d": desde}
    if reglas is None:
        sql = "insert into app.contratos (cuenta_id, vigente_desde) values (:c, :d) returning id"
    else:
        sql = (
            "insert into app.contratos (cuenta_id, vigente_desde, reglas) "
            "values (:c, :d, cast(:r as jsonb)) returning id"
        )
        params["r"] = json.dumps(dict(reglas))
    return uuid.UUID(str(s.execute(text(sql), params).scalar_one()))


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
