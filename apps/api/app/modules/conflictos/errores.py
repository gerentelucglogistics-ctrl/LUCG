"""Errores del módulo `conflictos` (ADR-034; regla 8: códigos estables).

`ConflictoNoEncontrado` (404): el conflicto no existe o no es visible. `ConflictoResolucion` (409): la
resolución pedida no aplica al conflicto en su estado actual: CONFLICTO_RESUELTO (ya se aplicó o descartó),
NO_APLICABLE (solo una entrega se puede aplicar) o NADA_QUE_APLICAR (todos sus bultos ya están entregados).
Los mensajes no llevan valores recibidos.
"""

from app.core.errors import ErrorDominio

CONFLICTO_NO_ENCONTRADO = "CONFLICTO_NO_ENCONTRADO"
CONFLICTO_RESUELTO = "CONFLICTO_RESUELTO"
NO_APLICABLE = "NO_APLICABLE"
NADA_QUE_APLICAR = "NADA_QUE_APLICAR"

_MENSAJES = {
    CONFLICTO_NO_ENCONTRADO: "No existe el conflicto",
    CONFLICTO_RESUELTO: "El conflicto ya se resolvió",
    NO_APLICABLE: "Solo una entrega se puede aplicar",
    NADA_QUE_APLICAR: "Todos los bultos ya están entregados",
}


class ConflictoNoEncontrado(ErrorDominio):
    """El conflicto no existe o no es visible en el contexto actual (404)."""

    def __init__(self) -> None:
        super().__init__(CONFLICTO_NO_ENCONTRADO, _MENSAJES[CONFLICTO_NO_ENCONTRADO], status=404)


class ConflictoResolucion(ErrorDominio):
    """La resolución no aplica al conflicto en su estado actual (409)."""

    def __init__(self, codigo: str) -> None:
        super().__init__(codigo, _MENSAJES[codigo], status=409)
