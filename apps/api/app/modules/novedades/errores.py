"""Errores del módulo `novedades` (ADR-033 §3; regla 8: códigos estables).

`RechazoNovedad`: motivo de rechazo de un ítem NOVEDAD o REPROGRAMADO de la cola (422); `sync.servicio` lo
devuelve como `motivo` y la app lo traduce a palabras simples. Los mensajes no llevan valores recibidos.
`EVIDENCIA_REQUERIDA` y `YA_ENTREGADO` son los de `entregas.errores` (mismo motivo, mismo texto en la app).
"""

from app.core.errors import ErrorDominio

CAUSA_INVALIDA = "CAUSA_INVALIDA"
NOTA_REQUERIDA = "NOTA_REQUERIDA"
YA_EN_BODEGA = "YA_EN_BODEGA"

_MENSAJES = {
    CAUSA_INVALIDA: "La causa de la novedad no está disponible",
    NOTA_REQUERIDA: "Falta escribir la nota que pide esta causa",
    YA_EN_BODEGA: "Este bulto ya volvió a bodega",
}


class RechazoNovedad(ErrorDominio):
    """Rechazo de un ítem de novedad con uno de los motivos de este módulo."""

    def __init__(self, codigo: str) -> None:
        super().__init__(codigo, _MENSAJES[codigo], status=422)
