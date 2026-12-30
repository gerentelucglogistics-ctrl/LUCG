"""Entrada y salida de la corrección de una tarifa (D-09, ADR-040 §3)."""

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.modules.tarifas.esquemas import CambioDestinoOut, RevisionVista, ValoresYExcepcionesIn

#: Los topes son los de `app.tarifa_revisiones`.
MotivoTarifa = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)]
#: La del efecto que revisó quien corrige o asigna.
HuellaVista = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class EfectoCorreccionIn(ValoresYExcepcionesIn):
    """Todos los valores que tendrá la tarifa. Sin fecha: corregir no mueve la vigencia."""


class CorreccionTarifaIn(EfectoCorreccionIn):
    motivo: MotivoTarifa
    huella: HuellaVista
    #: La `revision_actual` que tenía a la vista.
    revision_vista: RevisionVista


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
