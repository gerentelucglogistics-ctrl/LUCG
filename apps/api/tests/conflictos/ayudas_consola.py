"""Ayudas de las pruebas de la bandeja de conflictos (fase 3.5, plan 08).

Los conflictos se crean con `conflictos.registro.registrar` (el gancho real del lote), con el `ContextoLote`
del repartidor A; descartar uno es la actualización que permiten los grants de 0028 (la resolución es del
plan 09).
Todo se revierte con `sesion_lucg`.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.conflictos.registro import registrar
from app.modules.envios.estados import EstadoOperativo
from app.modules.sync.comun import ContextoLote, evento_id_sync
from app.modules.sync.esquemas import ItemSyncIn
from tests.conflictos.conftest import EntregaLista, item_entrega
from tests.envios.conftest import Actores
from tests.fabricas import crear_contrato, crear_cuenta
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.recepcion.conftest import REGLAS_RELACION
from tests.sync.conftest import contexto_coordinador


@dataclass(frozen=True)
class Registrado:
    """Conflicto registrado: su id, el ítem y los bytes de cada evidencia declarada, por id."""

    id: uuid.UUID
    item: ItemSyncIn
    archivos: dict[uuid.UUID, bytes]


def _registrar(s: Session, ctx: ContextoLote, item: ItemSyncIn, motivo: str) -> uuid.UUID:
    assert registrar(s, ctx, item, motivo) is True
    return evento_id_sync(ctx.actor, item.id)


def conflicto_entrega(
    s: Session, ctx: ContextoLote, lista: EntregaLista, *, motivo: str = "HOJA_CERRADA", **payload: Any
) -> Registrado:
    """Conflicto de un ítem ENTREGA (2 fotos, documento y recaudo) de todos los bultos de `lista`."""
    con = item_entrega(lista, **payload)
    return Registrado(_registrar(s, ctx, con.item, motivo), con.item, con.archivos)


def conflicto_novedad(
    s: Session, ctx: ContextoLote, envio: EnvioBultos, *, motivo: str = "NO_LO_TIENES"
) -> Registrado:
    """Conflicto de un ítem NOVEDAD (causa AUSENTE, nota, sin fotos) de los bultos de `envio`."""
    item = ItemSyncIn(
        id=uuid.uuid4(),
        tipo="NOVEDAD",
        hora_dispositivo=datetime.now(UTC),
        payload={
            "envio_id": str(envio.envio_id),
            "bultos": [str(b) for b in envio.bultos],
            "causa": "AUSENTE",
            "nota": "No abrió nadie",
        },
    )
    return Registrado(_registrar(s, ctx, item, motivo), item, {})


def envio_en_bodega(s: Session, operacion: Actores, n: int = 1) -> EnvioBultos:
    """Envío de `n` bultos DISPONIBLE_ASIGNACION sin hoja (deja el contexto del coordinador)."""
    contexto_coordinador(s)
    cuenta = crear_cuenta(s, tipo="DIRECTO")
    crear_contrato(s, cuenta, REGLAS_RELACION)
    return crear_envio_bultos(s, cuenta, n=n, estado=EstadoOperativo.DISPONIBLE_ASIGNACION, actores=operacion)


def descartar(s: Session, p: Principal, conflicto_id: uuid.UUID, motivo: str = "Duplicado") -> None:
    """Descarta el conflicto con la actualización de columnas que permite 0028 (sin pasar por la API)."""
    fijar_contexto(s, p)
    s.execute(
        text(
            "update app.conflictos_sync set estado = 'DESCARTADO', resuelto_por = :u, resuelto_en = now(),"
            " motivo_resolucion = :m, receptor_documento = null, receptor_documento_tipo = null"
            " where id = :id"
        ),
        {"u": uuid.UUID(p.user_id), "m": motivo, "id": conflicto_id},
    )
