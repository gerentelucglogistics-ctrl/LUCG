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


class AtencionOperacionOut(BaseModel):
    """«Pide atención». `novedades_sin_decidir` no incluye los agotados, que van en su cifra."""

    vencidos: int
    vencidos_sin_asignar: int
    por_vencer: int
    por_vencer_sin_asignar: int
    novedades_sin_decidir: int
    agotados: int
    agotados_por_devolver: int
    pqr_por_vencer_o_vencidas: int
    pqr_vencidas: int


class EstadoOperacionOut(BaseModel):
    en_bodega: int
    asignados: int
    en_ruta: int
    entregados_hoy: int
    devueltos_bodega: int


class AparteOperacionOut(BaseModel):
    """Los dos grupos que no se mezclan con los vencidos."""

    vencidos_en_devolucion: int
    sin_plazo: int


class CuentaOperacionOut(BaseModel):
    cuenta_id: uuid.UUID
    nombre: str
    pendientes: int
    vencidos: int
    por_vencer_sin_asignar: int
    novedades_sin_decidir: int
    agotados: int
    pqr_por_vencer_o_vencidas: int


class ResumenOperacionOut(BaseModel):
    """Las cifras cuentan envíos (las de PQR, PQR). `por_cuenta` solo sale sin filtro, con las cuentas que
    tienen algo que mostrar, en orden alfabético; `pqr_sin_cuenta` son las que no son de ninguna."""

    calculado_en: HoraUTC
    cuenta_id: uuid.UUID | None
    cuenta_nombre: str | None
    hay_envios: bool
    atencion: AtencionOperacionOut
    estado: EstadoOperacionOut
    aparte: AparteOperacionOut
    por_cuenta: list[CuentaOperacionOut]
    pqr_sin_cuenta: int
