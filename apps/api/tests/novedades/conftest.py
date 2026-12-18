"""Fixtures del módulo `novedades` (fase 3.4; ADR-033).

Reexporta las de `tests/entregas/conftest.py` (y por ellas las de `/sync/eventos`): `entrega_lista` ya deja
N bultos EN_RUTA del repartidor A en su hoja EN_CURSO de hoy y sirve tal cual como «novedad lista». Agrega:

- `novedad(s, ctx, lista, ...)`: el ítem NOVEDAD aceptado, con fotos declaradas cuyos bytes JPEG se devuelven
  para subirlos después.
- `con_novedad(s, ctx, lista, ...)`: lo mismo, para dejar los bultos CON_NOVEDAD antes de otra prueba.
- `hoja_cerrada(lista, faltantes)`: el coordinador confirma el FALTANTE (con observación, por
  `registrar_evento`) de los bultos dados y la hoja se cierra con SQL de prueba (regreso del vehículo y
  CERRADA, lo que admite el trigger de 0026 desde EN_CURSO), sin depender del regreso del plan 10.
"""

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.novedades.servicio import registrar_novedad
from app.modules.sync.comun import ContextoLote
from app.modules.sync.esquemas import ItemSyncIn
from tests.dispositivos.conftest import (  # noqa: F401 (fixtures de pytest)
    actores,
    cabeceras_telefono,
    principal_de,
    telefono_registrado,
)
from tests.entregas.conftest import (
    REGLAS_ENTREGA,
    EnPoder,
    EntregaLista,
    FabricaEntrega,
    Salida,
    asignar,
    en_poder,
    entrega_lista,
    entregar,
    jpeg,
    registrar_salida,
)
from tests.envios.conftest import Actores, de_usuario
from tests.sync.conftest import (  # noqa: F401 (fixtures de pytest)
    DISPOSITIVO,
    Asignados,
    Contexto,
    asignados,
    contexto,
    contexto_coordinador,
    cuenta_directo,
    hoja_a,
    hoja_ayer_a,
    hoja_b,
    item,
    operacion,
)
from tests.vehiculos.conftest import (  # noqa: F401 (fixtures de pytest)
    Cabeceras,
    api,
    cabeceras,
    sesion_lucg,
    sesiones_por_rol,
    vehiculo_a,
    vehiculo_b,
)

__all__ = [
    "DISPOSITIVO",
    "REGLAS_ENTREGA",
    "Asignados",
    "Cabeceras",
    "Contexto",
    "EnPoder",
    "EntregaLista",
    "FabricaEntrega",
    "Salida",
    "asignar",
    "en_poder",
    "entrega_lista",
    "entregar",
    "registrar_salida",
]

#: Punto GPS de las novedades de prueba (Apartadó).
PUNTO = {"lat": 7.8839, "lon": -76.6273, "precision_m": 12}


@dataclass(frozen=True)
class Novedad:
    """Ítem NOVEDAD aceptado: el ítem (su id es `novedad_id`) y los bytes de cada foto declarada, por id."""

    item: ItemSyncIn
    archivos: dict[uuid.UUID, bytes]

    @property
    def novedad_id(self) -> uuid.UUID:
        return self.item.id


def item_novedad(
    lista: EntregaLista,
    *,
    bultos: list[uuid.UUID] | None = None,
    causa: str = "AUSENTE",
    fotos: int = 1,
    id: uuid.UUID | None = None,
    hora: datetime | None = None,
    **payload: Any,
) -> tuple[ItemSyncIn, dict[uuid.UUID, bytes]]:
    """Ítem NOVEDAD con `fotos` fotos y el punto GPS; `payload` reemplaza claves (None las quita)."""
    archivos = {uuid.uuid4(): jpeg() for _ in range(fotos)}
    p: dict[str, Any] = {
        "envio_id": str(lista.envio_id),
        "bultos": [str(b) for b in (lista.bultos if bultos is None else bultos)],
        "causa": causa,
        "evidencias": [
            {"id": str(i), "clase": "FOTO", "sha256": hashlib.sha256(d).hexdigest(), "bytes": len(d)}
            for i, d in archivos.items()
        ],
        "ubicacion": {**PUNTO, "hora": datetime.now(UTC).isoformat()},
    }
    p.update(payload)
    i = ItemSyncIn(
        id=id or uuid.uuid4(),
        tipo="NOVEDAD",
        hora_dispositivo=hora or datetime.now(UTC),
        payload={k: v for k, v in p.items() if v is not None},
    )
    return i, archivos


def novedad(s: Session, ctx: ContextoLote, lista: EntregaLista, **kw: Any) -> Novedad:
    """La novedad aceptada (ver `item_novedad`)."""
    i, archivos = item_novedad(lista, **kw)
    out = registrar_novedad(s, ctx, i)
    assert out.resultado == "aceptado", out
    return Novedad(i, archivos)


def con_novedad(s: Session, ctx: ContextoLote, lista: EntregaLista, **kw: Any) -> EntregaLista:
    """Deja CON_NOVEDAD los bultos de `lista` (o los de `bultos`) y devuelve la misma lista."""
    novedad(s, ctx, lista, **kw)
    return lista


#: Observación del FALTANTE (D-11: el coordinador la escribe al confirmarlo).
OBSERVACION_FALTANTE = "No volvió al cerrar la ruta"

CerrarHoja = Callable[[EntregaLista, list[uuid.UUID]], None]


@pytest.fixture
def hoja_cerrada(sesion_lucg: Session, operacion: Actores) -> CerrarHoja:  # noqa: F811
    def _hoja_cerrada(lista: EntregaLista, faltantes: list[uuid.UUID]) -> None:
        """FALTANTE de USUARIO de cada bulto de `faltantes` y la hoja de `lista` CERRADA (solo pruebas). Deja
        el contexto RLS del coordinador: la prueba vuelve a pedir el `ContextoLote` del repartidor."""
        s = sesion_lucg
        contexto_coordinador(s)
        for b in faltantes:
            ev = de_usuario(
                operacion,
                TipoEvento.FALTANTE,
                envio_id=lista.envio_id,
                bulto_id=b,
                payload={"observacion": OBSERVACION_FALTANTE},
            )
            registrar_evento(s, ev)
        s.execute(
            text(
                "update app.hojas_ruta set estado = 'CERRADA', regreso_recibido_por = :u, regreso_en = now(),"
                " regreso_hora_dispositivo = now() where id = :h"
            ),
            {"u": operacion["coordinador"], "h": lista.hoja_id},
        )

    return _hoja_cerrada
