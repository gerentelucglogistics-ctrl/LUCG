"""Errores de dominio del módulo etiquetas (fase 2.4): códigos estables, mensajes sin valores recibidos."""

from app.core.errors import ErrorDominio


class EtiquetaCrcNoDisponible(ErrorDominio):
    """La guía de servicio propio (CRC, HP-05) no está habilitada: faltan campos (ADR-027 §10). 409."""

    def __init__(self) -> None:
        super().__init__(
            "ETIQUETA_CRC_NO_DISPONIBLE", "La etiqueta de servicio propio aún no está habilitada"
        )
