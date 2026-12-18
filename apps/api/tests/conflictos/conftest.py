"""Fixtures del módulo `conflictos` (fase 3.5; ADR-034).

Reexporta las de `tests/entregas/conftest.py`, `tests/sync/conftest.py`, `tests/novedades/conftest.py`,
`tests/dispositivos/conftest.py` y `tests/vehiculos/conftest.py` (`sesion_lucg` que se revierte, `actores`,
`entrega_lista`, `hoja_cerrada`, `contexto`, `api`, `telefono_registrado`, ...). Agrega:

- `item_entrega(lista, ...)`: un ítem ENTREGA de todos los bultos de `lista`, con receptor con documento,
  evidencias (cuyos bytes JPEG se devuelven para subirlas) y recaudo; no lo procesa.
- `item_entrega_cerrada`: el caso guía de la fase. Envío con recaudo de 2 bultos EN_RUTA del repartidor A, el
  coordinador confirma el FALTANTE de los dos y cierra la hoja; el ítem ENTREGA que el teléfono traía guardado
  (2 fotos y el recaudo) y el `ContextoLote` del repartidor A (sin hoja de hoy: está CERRADA).
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from app.modules.sync.comun import ContextoLote
from app.modules.sync.esquemas import ItemSyncIn
from tests.dispositivos.conftest import (  # noqa: F401 (fixtures de pytest)
    actores,
    cabeceras_telefono,
    principal_de,
    telefono_registrado,
)
from tests.entregas.conftest import (  # noqa: F401 (fixtures de pytest)
    EntregaLista,
    FabricaEntrega,
    en_poder,
    entrega_lista,
    jpeg,
    registrar_salida,
)
from tests.novedades.conftest import CerrarHoja, hoja_cerrada  # noqa: F401 (fixtures de pytest)
from tests.sync.conftest import (  # noqa: F401 (fixtures de pytest)
    DISPOSITIVO,
    Contexto,
    asignados,
    contexto,
    contexto_coordinador,
    cuenta_directo,
    hoja_a,
    hoja_ayer_a,
    hoja_b,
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

__all__ = ["DISPOSITIVO", "Cabeceras", "Contexto", "EntregaLista"]

#: Documento del receptor de los ítems de prueba (D-07: nunca en el jsonb del conflicto).
DOCUMENTO = "10203040"
RECAUDO = Decimal("85000.00")


@dataclass(frozen=True)
class ItemConArchivos:
    """Ítem de la cola sin procesar y los bytes de cada evidencia declarada, por id."""

    item: ItemSyncIn
    archivos: dict[uuid.UUID, bytes]


def item_entrega(
    lista: EntregaLista, *, fotos: int = 2, id: uuid.UUID | None = None, **payload: Any
) -> ItemConArchivos:
    """Ítem ENTREGA de todos los bultos de `lista`; `payload` reemplaza claves (None las quita)."""
    archivos = {uuid.uuid4(): jpeg() for _ in range(fotos)}
    p: dict[str, Any] = {
        "envio_id": str(lista.envio_id),
        "bultos": [str(b) for b in lista.bultos],
        "receptor": {
            "tipo": "DESTINATARIO",
            "nombre": "Ana Pérez",
            "documento_tipo": "CC",
            "documento": DOCUMENTO,
        },
        "evidencias": [
            {"id": str(i), "clase": "FOTO", "sha256": hashlib.sha256(d).hexdigest(), "bytes": len(d)}
            for i, d in archivos.items()
        ],
        "ubicacion": {
            "lat": 7.8839,
            "lon": -76.6273,
            "precision_m": 12,
            "hora": datetime.now(UTC).isoformat(),
        },
        "recaudo": str(RECAUDO),
    }
    p.update(payload)
    i = ItemSyncIn(
        id=id or uuid.uuid4(),
        tipo="ENTREGA",
        hora_dispositivo=datetime.now(UTC),
        payload={k: v for k, v in p.items() if v is not None},
    )
    return ItemConArchivos(i, archivos)


@dataclass(frozen=True)
class EntregaCerrada:
    """El caso guía: la entrega que llegó después de cerrar la hoja con los bultos en FALTANTE."""

    lista: EntregaLista
    item: ItemSyncIn
    archivos: dict[uuid.UUID, bytes]
    ctx: ContextoLote


@pytest.fixture
def item_entrega_cerrada(
    entrega_lista: FabricaEntrega,  # noqa: F811
    hoja_cerrada: CerrarHoja,  # noqa: F811
    contexto: Contexto,  # noqa: F811
) -> EntregaCerrada:
    lista = entrega_lista(bultos=2, reglas={"recaudo_permitido": True}, monto_recaudo=RECAUDO)
    hoja_cerrada(lista, lista.bultos)
    con = item_entrega(lista)
    return EntregaCerrada(lista, con.item, con.archivos, contexto("repartidor_a", hoja=None))
