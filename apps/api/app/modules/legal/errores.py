"""Errores de dominio de las aceptaciones legales (fase 2.1): códigos estables, mensajes sin valores."""

from app.core.errors import ErrorDominio


class TextoLegalNoPublicado(ErrorDominio):
    """El par (código, versión) no está en el catálogo de textos publicados. 422."""

    def __init__(self) -> None:
        super().__init__("TEXTO_LEGAL_NO_PUBLICADO", "El texto legal indicado no está publicado", status=422)


class AceptacionDuplicada(ErrorDominio):
    """El usuario ya aceptó esa versión del texto. 409."""

    def __init__(self) -> None:
        super().__init__("ACEPTACION_DUPLICADA", "El usuario ya aceptó esta versión del texto", status=409)
