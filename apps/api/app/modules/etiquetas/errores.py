"""Errores de dominio del módulo etiquetas (fase 2.4): códigos estables, mensajes sin valores recibidos."""

from app.core.errors import ErrorDominio


class EtiquetaCrcNoDisponible(ErrorDominio):
    """La guía de servicio propio (CRC, HP-05) no está habilitada: faltan campos (ADR-027 §10). 409."""

    def __init__(self) -> None:
        super().__init__(
            "ETIQUETA_CRC_NO_DISPONIBLE", "La etiqueta de servicio propio aún no está habilitada"
        )


class SinBultosPorEtiquetar(ErrorDominio):
    """El envío o la relación no tiene bultos que etiquetar (sin relación o todos con código propio). 409."""

    def __init__(self) -> None:
        super().__init__("SIN_BULTOS_POR_ETIQUETAR", "No hay bultos por etiquetar")


class BultoConCodigoPropio(ErrorDominio):
    """Un bulto elegido trae el código de la cuenta y no se pidió etiquetarlo a pedido (D-08). 409."""

    def __init__(self) -> None:
        super().__init__(
            "BULTO_CON_CODIGO_PROPIO", "Ese bulto trae el código de la cuenta: etiquétalo a pedido"
        )


class DemasiadasEtiquetas(ErrorDominio):
    """Un PDF tiene a lo sumo `MAX_ETIQUETAS_POR_PDF` etiquetas (T-2.4-31). 422."""

    def __init__(self) -> None:
        super().__init__("DEMASIADAS_ETIQUETAS", "Son demasiadas etiquetas para un solo PDF", status=422)
