"""Contratos del tablero «Operación» y de la lista «Pendientes» (fase 4.3; D-06 a D-08, D-15; ADR-037 §9).

Los nombres llevan `Operacion`: `PendienteOut` y `ResumenOut` ya son del Tablero IMILE, y con dos clases
iguales FastAPI publicaría las dos con el módulo delante.
"""

import uuid
from typing import Literal

from pydantic import BaseModel

from app.modules.envios.esquemas import ConEstadoPresentado, HoraUTC
from app.modules.envios.vencimientos import Nivel

#: Filtro «Plazo». `por_atender` = vencidos y por vencer sin asignar. Los que están en devolución solo salen
#: en `todos` y `vencidos_en_devolucion`.
PlazoPendientes = Literal[
    "por_atender",
    "todos",
    "vencidos",
    "por_vencer",
    "dentro",
    "sin_plazo",
    "vencidos_en_devolucion",
]
#: Filtro «Estado»: los grupos del panel con estados no terminales.
GrupoPendiente = Literal[
    "por-recibir",
    "en-inventario",
    "asignados",
    "en-ruta",
    "con-novedades",
    "devueltos-bodega",
    "en-devolucion",
]
Asignacion = Literal["sin_asignar"]


class PendienteOperacionOut(ConEstadoPresentado):
    """Un envío sin terminar, de cualquier cuenta."""

    envio_id: uuid.UUID
    guia_lucg: str
    referencia: str | None
    cuenta_id: uuid.UUID
    cuenta_nombre: str
    por_devolver: bool
    fecha_limite: HoraUTC | None
    nivel: Nivel | None
    municipio: str | None
    repartidor: str | None
    sin_asignar: bool


class PaginaPendientesOperacionOut(BaseModel):
    total: int
    calculado_en: HoraUTC
    filas: list[PendienteOperacionOut]


class ContadorOperacionOut(BaseModel):
    por_atender: int
