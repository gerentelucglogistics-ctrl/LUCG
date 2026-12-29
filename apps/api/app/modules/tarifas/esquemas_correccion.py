"""Entrada y salida de la corrección de una tarifa (D-09, ADR-040 §3)."""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.modules.tarifas.esquemas import (
    MAX_EXCEPCIONES,
    CambioDestinoOut,
    ExcepcionTarifaIn,
    ValoresTarifaIn,
)

#: Los topes son los de `app.tarifa_revisiones`.
MotivoTarifa = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)]


class EfectoCorreccionIn(BaseModel):
    """Todos los valores que tendrá la tarifa. Sin fecha: corregir no mueve la vigencia."""

    model_config = ConfigDict(extra="forbid")

    valores: ValoresTarifaIn
    excepciones: Annotated[list[ExcepcionTarifaIn], Field(max_length=MAX_EXCEPCIONES)] = []

    @model_validator(mode="after")
    def _destinos_distintos(self) -> Self:
        destinos = {(e.municipio_codigo, e.zona_id) for e in self.excepciones}
        if len(destinos) != len(self.excepciones):
            raise ValueError("hay dos excepciones para el mismo destino")
        return self


class CorreccionTarifaIn(EfectoCorreccionIn):
    motivo: MotivoTarifa
    #: La del efecto que revisó quien corrige.
    huella: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    #: La `revision_actual` que tenía a la vista.
    revision_vista: Annotated[int, Field(ge=1)]


class EfectoCorreccionOut(BaseModel):
    """Lo que haría la corrección. Un devuelto cuenta por su devolución; los demás, por su total."""

    #: Envíos cuyo cobro cambia.
    envios: int
    #: La suma de esos envíos; uno sin precio suma 0.
    total_antes: int
    total_despues: int
    #: Cambiarían, pero ya salieron en una lista de facturables confirmada.
    congelados: int
    cambios: list[CambioDestinoOut]
    huella: str
