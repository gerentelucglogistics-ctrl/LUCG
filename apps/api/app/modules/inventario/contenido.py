"""Contenido congelado del conteo de inventario (D-08, D-13; ADR-028 §5) y su orden canónico.

El conteo cerrado guarda `ContenidoConteo.model_dump(mode="json")` y la huella de ese mismo dict
(`app.modules.recepcion.contenido.huella`, criterio de ADR-018). Sin datos de la persona que recibe el envío:
`extra="forbid"` rechaza cualquier campo no declarado, y los renglones solo llevan guía, código, cuenta,
estado, custodia y zona.
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, field_validator

GrupoConteo = Literal[
    "PRESENTE", "NO_ENCONTRADO", "FUERA_DE_INVENTARIO", "NO_IDENTIFICADO", "MOVIDO", "FUERA_DEL_FILTRO"
]
#: Orden de presentación de los grupos (totales y PDF).
GRUPOS: tuple[GrupoConteo, ...] = (
    "PRESENTE",
    "NO_ENCONTRADO",
    "FUERA_DE_INVENTARIO",
    "MOVIDO",
    "NO_IDENTIFICADO",
    "FUERA_DEL_FILTRO",
)


class _Cerrado(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DatosConteo(_Cerrado):
    numero: int
    bodega_id: uuid.UUID
    bodega_nombre: str
    filtro_cuenta_id: uuid.UUID | None = None
    filtro_cuenta: str | None = None
    filtro_zona_id: uuid.UUID | None = None
    filtro_zona: str | None = None
    abierto_en: AwareDatetime
    abierto_por: uuid.UUID
    abierto_por_nombre: str | None = None
    cerrado_en: AwareDatetime
    cerrado_por: uuid.UUID
    cerrado_por_nombre: str | None = None


class RenglonConteo(_Cerrado):
    """Un bulto del reporte (o, en NO_IDENTIFICADO, un código leído con las veces que se leyó)."""

    grupo: GrupoConteo
    bulto_id: uuid.UUID | None = None
    envio_id: uuid.UUID | None = None
    cuenta_id: uuid.UUID | None = None
    cuenta: str | None = None
    guia_lucg: str | None = None
    codigo_mostrado: str | None = None
    estado: str | None = None
    custodia_tipo: str | None = None
    custodia_id: uuid.UUID | None = None
    zona: str | None = None
    codigo_leido: str | None = None
    veces: int | None = None

    @property
    def orden(self) -> tuple[str, str, str, str, str]:
        return (
            self.grupo,
            self.cuenta or "",
            self.guia_lucg or "",
            self.codigo_mostrado or "",
            self.codigo_leido or "",
        )


class ContenidoConteo(_Cerrado):
    version: Literal[1] = 1
    conteo: DatosConteo
    totales: dict[str, int]
    renglones: list[RenglonConteo]

    @field_validator("renglones")
    @classmethod
    def _ordenar(cls, renglones: list[RenglonConteo]) -> list[RenglonConteo]:
        """Orden canónico: la huella no depende del orden de lectura."""
        return sorted(renglones, key=lambda r: r.orden)
