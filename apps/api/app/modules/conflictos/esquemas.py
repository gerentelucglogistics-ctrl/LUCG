"""Esquemas de la bandeja de conflictos (fase 3.5; D-02, D-04..D-09; ADR-034 §6, §7).

Regla 5: `acciones_permitidas` y `avisos` los calcula la API (`consulta.avisos_y_acciones`); la consola solo
ofrece lo que llega. D-07: ninguna salida trae el documento del receptor; el detalle solo lo trae enmascarado
(`documento`, «CC ••••5678»).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.entregas.esquemas import EvidenciaEntregaOut, MarcaUbicacion
from app.modules.envios.estados import EstadoOperativo

EstadoConflicto = Literal["ABIERTO", "APLICADO", "DESCARTADO"]
Accion = Literal["APLICAR", "DESCARTAR"]
#: Aviso por bulto según su estado actual (Pitfall 6, ADR-034 §7): YA_ENTREGADO se omite al aplicar;
#: TERMINAL (anulado, siniestrado, devuelto al remitente o a un tercero) es un aviso fuerte; EN_BODEGA
#: (devuelto a bodega o disponible); OTRA_HOJA (asignado o en ruta en otra hoja); EN_DEVOLUCION (en un lote de
#: devolución cerrado, ADR-035: no bloquea, aplicar es legítimo si se entregó). WR-05 (informativos, no
#: cambian las acciones): SIN_RELACION (el bulto nunca fue asignado, recibido ni transferido al repartidor del
#: conflicto) y TELEFONO_REVOCADO (motivo TELEFONO_DESACTIVADO; uno por conflicto, en su primer bulto).
CodigoAviso = Literal[
    "YA_ENTREGADO",
    "TERMINAL",
    "EN_BODEGA",
    "OTRA_HOJA",
    "EN_DEVOLUCION",
    "SIN_RELACION",
    "TELEFONO_REVOCADO",
]


class BultoConflictoOut(BaseModel):
    """Un bulto del ítem rechazado con su código mostrado y su estado de hoy."""

    bulto_id: uuid.UUID
    codigo_mostrado: str
    estado: EstadoOperativo


class AvisoBultoOut(BaseModel):
    """Aviso de un bulto cuyo estado cambió desde el rechazo (Pitfall 6), o informativo de WR-05."""

    bulto_id: uuid.UUID
    codigo: CodigoAviso
    estado: EstadoOperativo


class ConflictoOut(BaseModel):
    """Una fila de la bandeja (D-02): qué se rechazó, de quién, cuándo y qué se puede hacer con él."""

    id: uuid.UUID
    tipo: str
    motivo: str
    envio_id: uuid.UUID
    guia: str
    bultos: list[BultoConflictoOut]
    repartidor_nombre: str | None
    hoja_ruta_id: uuid.UUID | None
    hora_dispositivo: datetime  # la del teléfono, solo para mostrarla (regla 7)
    hora_servidor: datetime  # primera vez que llegó; orden de la bandeja
    ultimo_en: datetime
    veces: int
    estado: EstadoConflicto
    resuelto_en: datetime | None
    #: Lo que `POST /conflictos/{id}/resolucion` acepta hoy (D-06): APLICAR solo para una ENTREGA abierta
    #: con algún bulto sin entregar; nada si ya está resuelto.
    acciones_permitidas: list[Accion]


class ConflictoDetalleOut(ConflictoOut):
    """El detalle para decidir (D-06): lo que el teléfono reportó, las fotos firmadas (regla 6) y los avisos
    por bulto. El documento solo enmascarado (D-07)."""

    dispositivo_id: str
    receptor_tipo: str | None = None
    receptor_nombre: str | None = None
    documento: str | None = None  # enmascarado, p. ej. «CC ••••5678»; null al resolver (D-07)
    causa: str | None = None
    causa_nombre: str | None = None
    nota: str | None = None
    fecha_acordada: date | None = None
    recaudo: Decimal | None = None  # el valor que reportó el teléfono (D-08)
    observaciones: str | None = None
    mapa: str | None = None
    precision_m: float | None = None
    marca_ubicacion: MarcaUbicacion | None = None
    evidencias: list[EvidenciaEntregaOut]
    evidencias_pendientes: int
    avisos: list[AvisoBultoOut]
    resuelto_por_nombre: str | None = None
    motivo_resolucion: str | None = None


class ResumenConflictosOut(BaseModel):
    """Contador de abiertos (menú, hoja y envío)."""

    abiertos: int


class ResolucionConflictoIn(BaseModel):
    """Aplicar o descartar un conflicto, siempre con motivo (D-05)."""

    model_config = ConfigDict(extra="forbid")

    accion: Accion
    motivo: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _motivo(self) -> Self:
        self.motivo = self.motivo.strip()
        if not self.motivo:
            raise ValueError("la resolución exige un motivo")
        return self


class BultoResueltoOut(BaseModel):
    bulto_id: uuid.UUID
    estado: EstadoOperativo


class ResolucionConflictoOut(BaseModel):
    """Lo resuelto: el conflicto, la acción, el estado releído de cada bulto, los avisos y el recaudo
    (D-08)."""

    conflicto_id: uuid.UUID
    estado: EstadoConflicto
    accion: Accion
    bultos: list[BultoResueltoOut]
    avisos: list[AvisoBultoOut]
    recaudo_cobrado: bool
    aviso_recaudo: str | None = None
