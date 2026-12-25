"""Contenido congelado del acta de devolución (fase 4.1, D-10; ADR-035 §5) y su orden canónico.

El lote cerrado guarda `ContenidoActaDevolucion.model_dump(mode="json")` y la huella de ese mismo dict
(`app.modules.recepcion.contenido.huella`, criterio de ADR-018). Sin destinatario, teléfono, dirección ni la
observación de la decisión (ADR-024): `extra="forbid"` rechaza cualquier campo no declarado. La referencia de
devolución del aliado tampoco entra: se puede cambiar después del cierre (D-17).
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, field_validator


class _Cerrado(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CuentaDevolucion(_Cerrado):
    id: uuid.UUID
    nombre: str


class TotalesDevolucion(_Cerrado):
    envios: int
    bultos: int


class RenglonDevolucion(_Cerrado):
    """Un bulto del acta. `bulto` es el código que ve la operación; `motivo` y `motivo_crc` van separados."""

    guia: str
    referencia: str | None
    bulto: str
    motivo: str
    motivo_crc: str


class ContenidoActaDevolucion(_Cerrado):
    version: Literal[1] = 1
    numero: int
    cuenta: CuentaDevolucion
    cerrada_en: AwareDatetime
    totales: TotalesDevolucion
    renglones: list[RenglonDevolucion]

    @field_validator("renglones")
    @classmethod
    def _ordenar(cls, renglones: list[RenglonDevolucion]) -> list[RenglonDevolucion]:
        """Orden canónico (guía, bulto): la huella no depende del orden de lectura."""
        return sorted(renglones, key=lambda r: (r.guia, r.bulto))
