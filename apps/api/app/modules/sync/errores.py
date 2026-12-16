"""Motivos de rechazo por ítem de `/sync/eventos` (ADR-030 §3; regla 8: códigos estables).

La app traduce cada código a palabras simples (D-14) y tiene un texto por defecto para los que no conoce:
además de estos, un ítem puede llevar como motivo cualquier `ErrorDominio.codigo` que llegue de
`registrar_evento` (p. ej. HOJA_INVALIDA, HOJA_CERRADA, HOJA_DE_OTRO_REPARTIDOR). Los mensajes no llevan
valores recibidos.
"""

from app.core.errors import ErrorDominio

TIPO_NO_ADMITIDO = "TIPO_NO_ADMITIDO"
PAYLOAD_INVALIDO = "PAYLOAD_INVALIDO"
SIN_HOJA = "SIN_HOJA"
BULTO_NO_ENCONTRADO = "BULTO_NO_ENCONTRADO"
NO_EN_TU_HOJA = "NO_EN_TU_HOJA"
LO_TIENE_OTRO = "LO_TIENE_OTRO"
TELEFONO_DESACTIVADO = "TELEFONO_DESACTIVADO"
ITEM_REUTILIZADO = "ITEM_REUTILIZADO"

_MENSAJES = {
    TIPO_NO_ADMITIDO: "Este tipo de registro no se admite",
    PAYLOAD_INVALIDO: "Los datos del registro no son válidos",
    SIN_HOJA: "No tienes hoja de ruta hoy",
    BULTO_NO_ENCONTRADO: "No se encontró el bulto",
    NO_EN_TU_HOJA: "Este bulto no está en tu hoja",
    LO_TIENE_OTRO: "Este bulto lo tiene otro repartidor",
    TELEFONO_DESACTIVADO: "Este teléfono fue desactivado",
    ITEM_REUTILIZADO: "Este registro ya se envió con otro contenido",
}


class RechazoSync(ErrorDominio):
    """Rechazo de un ítem con uno de los motivos de este módulo; `servicio` lo devuelve como `motivo`."""

    def __init__(self, codigo: str) -> None:
        super().__init__(codigo, _MENSAJES[codigo], status=422)


class TipoNoAdmitido(RechazoSync):
    """El tipo del ítem no está en `MANEJADORES` (app más vieja o más nueva): solo ese ítem se rechaza."""

    def __init__(self) -> None:
        super().__init__(TIPO_NO_ADMITIDO)


class PayloadInvalidoSync(RechazoSync):
    """El payload del ítem no cumple el esquema de su tipo: solo ese ítem se rechaza."""

    def __init__(self) -> None:
        super().__init__(PAYLOAD_INVALIDO)
