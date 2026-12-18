"""Errores del módulo `novedades` (ADR-033 §3; regla 8: códigos estables).

`RechazoNovedad`: motivo de rechazo de un ítem NOVEDAD o REPROGRAMADO de la cola (422); `sync.servicio` lo
devuelve como `motivo` y la app lo traduce a palabras simples. Los mensajes no llevan valores recibidos.
`EVIDENCIA_REQUERIDA` y `YA_ENTREGADO` son los de `entregas.errores` (mismo motivo, mismo texto en la app).

`ConflictoNovedad` (409): una decisión del coordinador (`POST /novedades/decisiones`, D-15) que no aplica al
envío: NO_REINTENTABLE (los bultos siguen en la calle, Hallazgo 3), SIN_NOVEDAD (nada que decidir) o
NO_AGOTADO (intento extra sobre un envío que no está agotado; WR-02 de la revisión de 3.4).
"""

from app.core.errors import ErrorDominio

CAUSA_INVALIDA = "CAUSA_INVALIDA"
NOTA_REQUERIDA = "NOTA_REQUERIDA"
YA_EN_BODEGA = "YA_EN_BODEGA"
NO_REINTENTABLE = "NO_REINTENTABLE"
SIN_NOVEDAD = "SIN_NOVEDAD"
NO_AGOTADO = "NO_AGOTADO"

_MENSAJES = {
    CAUSA_INVALIDA: "La causa de la novedad no está disponible",
    NOTA_REQUERIDA: "Falta escribir la nota que pide esta causa",
    YA_EN_BODEGA: "Este bulto ya volvió a bodega",
    NO_REINTENTABLE: "El envío sigue con el repartidor: se decide cuando vuelva a bodega",
    SIN_NOVEDAD: "El envío no tiene una novedad que decidir",
    NO_AGOTADO: "El envío no tiene los intentos agotados: no necesita un intento extra",
}


class RechazoNovedad(ErrorDominio):
    """Rechazo de un ítem de novedad con uno de los motivos de este módulo."""

    def __init__(self, codigo: str) -> None:
        super().__init__(codigo, _MENSAJES[codigo], status=422)


class ConflictoNovedad(ErrorDominio):
    """La decisión del coordinador no aplica al envío en su estado actual (409)."""

    def __init__(self, codigo: str) -> None:
        super().__init__(codigo, _MENSAJES[codigo], status=409)
