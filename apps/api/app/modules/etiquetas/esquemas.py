"""Esquemas de la impresión de etiquetas LUCG (D-08)."""

from __future__ import annotations

import uuid
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

#: Tope de etiquetas de un PDF y de `bulto_ids` (T-2.4-31).
MAX_ETIQUETAS_POR_PDF = 500


class EtiquetasIn(BaseModel):
    """Qué etiquetar: un envío o una relación; `bulto_ids` restringe la selección y `a_pedido` permite
    bultos con código propio de una cuenta sin conector (D-08)."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID | None = None
    relacion_id: uuid.UUID | None = None
    bulto_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=MAX_ETIQUETAS_POR_PDF)
    a_pedido: bool = False

    @model_validator(mode="after")
    def _uno_y_solo_uno(self) -> Self:
        if (self.envio_id is None) == (self.relacion_id is None):
            raise ValueError("Indique el envío o la relación, uno solo")
        if self.a_pedido and not self.bulto_ids:
            raise ValueError("A pedido exige los bultos que se etiquetan")
        return self
