"""Historias por bulto para los indicadores (fase 4.3), con días de 2040.

Las pruebas puras usan `historia(...)`; las de base, `sembrar(...)`, que inserta los mismos eventos tal cual
(sin `registrar_evento`: horas del futuro y estados sin recorrer la proyección). Los constructores
(`llegada`, `recepcion`, `transferencia`, `retorno`, `conflicto`, `imile_entrega`) devuelven listas de `Ev`
que se concatenan. Sesiones y fixtures vienen de `tests/conftest.py`.
"""

import itertools
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.derivacion import EventoAplicable
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.pasos import EventoHistoria, Historia
from app.modules.envios.plazos import BOGOTA

T = TipoEvento
A = ActorTipo

#: Día de referencia; lejos de los de `tests/reportes` (marzo de 2040), que confirman datos de verdad.
DIA = date(2040, 9, 10)
MUNICIPIO = "05045"

_orden = itertools.count(1)


def en(dia: date, hora: int = 12, minuto: int = 0) -> datetime:
    return datetime.combine(dia, time(hora, minuto), BOGOTA)


def mas(dias: int) -> date:
    return DIA + timedelta(days=dias)


@dataclass(frozen=True)
class Ev:
    """Un evento sembrado. `bulto` es el índice del bulto (None = del envío). `sin_hora` = la consola no mandó
    `hora_dispositivo` (vale la del servidor)."""

    tipo: TipoEvento
    hora: datetime
    actor: ActorTipo = A.USUARIO
    actor_id: uuid.UUID | None = None
    bulto: int | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    sin_hora: bool = False


def llegada(dia: date = DIA) -> list[Ev]:
    return [Ev(T.IMILE_LLEGADA, en(dia, 6), A.CONECTOR)]


def recepcion(
    dia: date,
    usuario: uuid.UUID,
    hoja: uuid.UUID,
    *,
    bulto: int | None = None,
    hora: int = 8,
) -> list[Ev]:
    """CLASIFICADO, ASIGNADO y CUSTODIA_REPARTIDOR de `usuario` con su hoja."""
    con_hoja = {"hoja_ruta_id": str(hoja)}
    return [
        Ev(T.CLASIFICADO, en(dia, hora - 1), actor_id=usuario, bulto=bulto),
        Ev(T.ASIGNADO, en(dia, hora - 1, 30), actor_id=usuario, bulto=bulto, payload=con_hoja),
        Ev(T.CUSTODIA_REPARTIDOR, en(dia, hora), actor_id=usuario, bulto=bulto, payload=con_hoja),
    ]


def transferencia(
    dia: date, usuario: uuid.UUID, hoja: uuid.UUID, *, bulto: int | None = None, hora: int = 10
) -> list[Ev]:
    payload = {"hoja_ruta_id": str(hoja)}
    return [Ev(T.TRANSFERENCIA, en(dia, hora), actor_id=usuario, bulto=bulto, payload=payload)]


def retorno(dia: date, usuario: uuid.UUID, *, bulto: int | None = None, hora: int = 18) -> list[Ev]:
    return [
        Ev(T.RUTA_INICIADA, en(dia, hora - 2), actor_id=usuario, bulto=bulto),
        Ev(T.INTENTO_FALLIDO, en(dia, hora - 1), actor_id=usuario, bulto=bulto),
        Ev(T.RETORNO_BODEGA, en(dia, hora), actor_id=usuario, bulto=bulto),
    ]


def imile_entrega(dia: date, da: str | None = None, *, bulto: int | None = None, hora: int = 15) -> list[Ev]:
    payload = {} if da is None else {"da_normalizado": da}
    return [Ev(T.IMILE_ENTREGA, en(dia, hora), A.CONECTOR, bulto=bulto, payload=payload)]


def conflicto(
    dia: date,
    coordinador: uuid.UUID,
    hoja: uuid.UUID | None,
    *,
    bulto: int | None = None,
    hora: int = 17,
    conflicto_id: uuid.UUID | None = None,
) -> list[Ev]:
    """La entrega aplicada desde la bandeja: la firma el coordinador y lleva la hoja de quien reportó, o null
    si al reportarla el bulto ya no estaba en una suya."""
    payload = {
        "estado_destino": EstadoOperativo.ENTREGADO.value,
        "motivo": "prueba",
        "conflicto_id": str(conflicto_id or uuid.uuid4()),
        "hoja_ruta_id": None if hoja is None else str(hoja),
    }
    return [Ev(T.CORRECCION, en(dia, hora), actor_id=coordinador, bulto=bulto, payload=payload)]


def _ids_bultos(bultos: int) -> list[tuple[uuid.UUID, str]]:
    return [(uuid.uuid4(), f"B{i}-{uuid.uuid4().hex[:8]}") for i in range(bultos)]


def historia(eventos: Sequence[Ev], *, bultos: int = 1, cuenta_id: uuid.UUID | None = None) -> Historia:
    codigos = _ids_bultos(bultos)
    return Historia(
        uuid.uuid4(),
        cuenta_id or uuid.uuid4(),
        None,
        tuple(codigos),
        tuple(
            EventoHistoria(
                EventoAplicable(
                    id=uuid.UUID(int=next(_orden)),
                    tipo=e.tipo,
                    actor_tipo=e.actor,
                    hora_servidor=e.hora,
                    actor_id=e.actor_id,
                    payload=e.payload,
                    bulto_id=None if e.bulto is None else codigos[e.bulto][0],
                ),
                e.hora,
            )
            for e in eventos
        ),
    )


def sembrar(
    s: Session,
    cuenta_id: uuid.UUID,
    eventos: Sequence[Ev] = (),
    *,
    bultos: int = 1,
    fecha_limite: datetime | None = None,
    municipio: str | None = MUNICIPIO,
) -> uuid.UUID:
    envio: uuid.UUID = s.execute(
        text(
            "insert into app.envios (cuenta_id, municipio_codigo, fecha_limite) values (:c, :m, :f)"
            " returning id"
        ),
        {"c": cuenta_id, "m": municipio, "f": fecha_limite},
    ).scalar_one()
    ids = [
        s.execute(
            text("insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :k) returning id"),
            {"e": envio, "c": cuenta_id, "k": codigo},
        ).scalar_one()
        for _, codigo in _ids_bultos(bultos)
    ]
    insertar = text(
        "insert into app.eventos (id, envio_id, cuenta_id, bulto_id, tipo, hora_servidor, hora_dispositivo,"
        " actor_tipo, actor_id, payload) values (gen_random_uuid(), :e, :c, :b, cast(:t as app.tipo_evento),"
        " :hs, :hd, cast(:a as app.actor_tipo), :u, cast(:p as jsonb))"
    )
    for e in eventos:
        s.execute(
            insertar,
            {
                "e": envio,
                "c": cuenta_id,
                "b": None if e.bulto is None else ids[e.bulto],
                "t": e.tipo.value,
                "hs": e.hora,
                "hd": None if e.sin_hora else e.hora,
                "a": e.actor.value,
                "u": e.actor_id,
                "p": json.dumps(e.payload),
            },
        )
    return envio
