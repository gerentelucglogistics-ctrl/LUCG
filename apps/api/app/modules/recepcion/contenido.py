"""Contenido canónico del acta de recepción (D-11) y su huella (criterio de ADR-018).

El acta congelada guarda `ContenidoActa.model_dump(mode="json")` y `huella(...)` de ese mismo dict; el PDF
imprime la huella para cotejarla. Sin campos de la persona que recibe el envío
(docs/legal/datos-personales.md): `extra="forbid"` rechaza cualquier campo no declarado.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping
from datetime import date
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, field_validator

TipoRenglon = Literal["RECIBIDO", "FALTANTE", "SOBRANTE", "DANADO"]
TipoActa = Literal["PRINCIPAL", "COMPLEMENTARIA"]


class _Cerrado(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CuentaActa(_Cerrado):
    id: uuid.UUID
    nombre: str


class RelacionActa(_Cerrado):
    id: uuid.UUID
    fecha_anunciada: date
    nombre_archivo: str


class DatosActa(_Cerrado):
    numero: int
    tipo: TipoActa
    cerrada_en: AwareDatetime


class TotalesActa(_Cerrado):
    esperados: int
    recibidos: int
    faltantes: int
    sobrantes: int
    danados: int


class Renglon(_Cerrado):
    tipo: TipoRenglon
    referencia: str | None = None
    codigo_bulto: str | None = None
    causa: str | None = None
    origen: str | None = None
    observacion: str | None = None
    foto: bool = False
    # Al final y opcional (Pitfall 3 de 2.4): un acta emitida sin la clave sigue verificando su huella, que se
    # calcula sobre el contenido guardado. Solo la lleva el SOBRANTE convertido en envío (D-02).
    guia_lucg: str | None = None

    @property
    def orden(self) -> tuple[str, str, str]:
        return (self.tipo, self.referencia or "", self.codigo_bulto or "")


class ContenidoActa(_Cerrado):
    version: Literal[1] = 1
    cuenta: CuentaActa
    relacion: RelacionActa
    acta: DatosActa
    totales: TotalesActa
    renglones: list[Renglon]

    @field_validator("renglones")
    @classmethod
    def _ordenar(cls, renglones: list[Renglon]) -> list[Renglon]:
        """Orden canónico (tipo, referencia, código de bulto): la huella no depende del orden de lectura."""
        return sorted(renglones, key=lambda r: r.orden)


def huella(contenido: Mapping[str, Any]) -> str:
    """sha256 del JSON canónico (sort_keys, sin espacios), mismo criterio que ADR-018."""
    canonico = json.dumps(contenido, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonico.encode()).hexdigest()
