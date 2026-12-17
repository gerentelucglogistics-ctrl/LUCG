"""Errores del módulo `entregas` (ADR-031 §2, §8; regla 8: códigos estables).

- `RechazoEntrega`: motivo de rechazo de un ítem de la cola (422); `sync.servicio` lo devuelve como
  `motivo` y la app lo traduce a palabras simples. Los mensajes no llevan valores recibidos (ni montos ni
  documentos).
- Errores HTTP de la subida de evidencias, con `status` explícito.
"""

from app.core.errors import ErrorDominio

RECEPTOR_NO_PERMITIDO = "RECEPTOR_NO_PERMITIDO"
FIRMA_DELEGADA_NO_PERMITIDA = "FIRMA_DELEGADA_NO_PERMITIDA"
EVIDENCIA_REQUERIDA = "EVIDENCIA_REQUERIDA"
RECAUDO_REQUERIDO = "RECAUDO_REQUERIDO"
RECAUDO_DISTINTO = "RECAUDO_DISTINTO"
RECAUDO_YA_COBRADO = "RECAUDO_YA_COBRADO"
RECAUDO_NO_PERMITIDO = "RECAUDO_NO_PERMITIDO"
YA_ENTREGADO = "YA_ENTREGADO"

_MENSAJES = {
    RECEPTOR_NO_PERMITIDO: "Este tipo de receptor no está permitido para el envío",
    FIRMA_DELEGADA_NO_PERMITIDA: "Solo el destinatario puede recibir este envío",
    EVIDENCIA_REQUERIDA: "Faltan las fotos o la firma que pide el envío",
    RECAUDO_REQUERIDO: "Falta registrar el dinero recibido",
    RECAUDO_DISTINTO: "El dinero recibido no es el valor a cobrar",
    RECAUDO_YA_COBRADO: "El dinero de este envío ya se cobró",
    RECAUDO_NO_PERMITIDO: "Este envío no tiene dinero por cobrar",
    YA_ENTREGADO: "Este bulto ya se entregó",
}


class RechazoEntrega(ErrorDominio):
    """Rechazo de un ítem de entrega con uno de los motivos de este módulo."""

    def __init__(self, codigo: str) -> None:
        super().__init__(codigo, _MENSAJES[codigo], status=422)


class EvidenciaNoDeclarada(ErrorDominio):
    """La evidencia no fue declarada por ninguna entrega aceptada (o no es visible). 404."""

    def __init__(self) -> None:
        super().__init__(
            "EVIDENCIA_NO_DECLARADA", "La evidencia no está registrada en una entrega", status=404
        )


class EvidenciaDeOtro(ErrorDominio):
    """La evidencia la declaró otro usuario. 403."""

    def __init__(self) -> None:
        super().__init__("EVIDENCIA_DE_OTRO", "La evidencia es de otra entrega", status=403)


class EvidenciaDistinta(ErrorDominio):
    """El contenido no coincide con el declarado (sha256 o clase). 422."""

    def __init__(self) -> None:
        super().__init__("EVIDENCIA_DISTINTA", "El archivo no coincide con el registrado", status=422)


class EvidenciaInvalida(ErrorDominio):
    """El archivo no es un JPEG. 422."""

    def __init__(self) -> None:
        super().__init__("EVIDENCIA_INVALIDA", "El archivo debe ser una imagen JPEG", status=422)


class EvidenciaDemasiadoGrande(ErrorDominio):
    """El archivo supera el tamaño máximo. 413."""

    def __init__(self) -> None:
        super().__init__("EVIDENCIA_DEMASIADO_GRANDE", "El archivo es demasiado grande", status=413)
