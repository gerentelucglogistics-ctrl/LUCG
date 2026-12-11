"""Errores de dominio del módulo recepcion (fase 2.3): códigos estables para la interfaz.

Son subclases de `ErrorDominio`; el manejador de `app.core.errors` las convierte en problem+json. Ningún
mensaje incluye valores recibidos (datos personales, docs/legal/datos-personales.md). Los errores de archivo
(`ArchivoInvalido`, `ArchivoDemasiadoGrande`, `ErrorFila`) se reutilizan del conector IMILE.
"""

from app.core.errors import ErrorDominio


class CuentaConConector(ErrorDominio):
    """La cuenta usa un conector (IMILE): sus envíos llegan por el conector, no por relación. 409."""

    def __init__(self) -> None:
        super().__init__(
            "CUENTA_CON_CONECTOR", "La cuenta usa un conector: sus envíos no se cargan por relación"
        )


class RelacionNoEncontrada(ErrorDominio):
    """La relación no existe o no es visible en el contexto actual. 404."""

    def __init__(self) -> None:
        super().__init__("RELACION_NO_ENCONTRADA", "No se encontró la relación de llegada", status=404)


class RelacionNoAbierta(ErrorDominio):
    """La relación aún se importa o falló (IMPORTANDO, FALLIDA), o es una relación de captura CERRADA
    (ADR-027 §4): no admite recepción ni actas. 409."""

    def __init__(self) -> None:
        super().__init__("RELACION_NO_ABIERTA", "La relación de llegada no está lista para recibir")


class RelacionCerrada(ErrorDominio):
    """La relación ya se cerró: no admite cambios. 409."""

    def __init__(self) -> None:
        super().__init__("RELACION_CERRADA", "La relación de llegada ya está cerrada")


class NadaQueCerrar(ErrorDominio):
    """Una nueva acta no tendría nada nuevo (recibidos, dañados o sobrantes fuera de acta). 409."""

    def __init__(self) -> None:
        super().__init__("NADA_QUE_CERRAR", "No hay recepciones nuevas para incluir en un acta")


class ActaPendiente(ErrorDominio):
    """Hay recibidos, dañados o sobrantes fuera de acta: se emite el acta antes de cerrar la relación. 409."""

    def __init__(self) -> None:
        super().__init__(
            "ACTA_PENDIENTE", "Hay recepciones sin acta: emita el acta antes de cerrar la relación"
        )


class IntegridadActa(ErrorDominio):
    """El contenido congelado del acta no cuadra con su huella (alteración fuera de la API). 500, como
    INTEGRIDAD_REPORTE (ADR-018 punto 4)."""

    def __init__(self) -> None:
        super().__init__("INTEGRIDAD_ACTA", "El acta no cuadra con su huella", status=500)


class TransicionActaInvalida(ErrorDominio):
    """El acta no admite ese cambio de estado. 409."""

    def __init__(self) -> None:
        super().__init__("TRANSICION_ACTA_INVALIDA", "El acta no admite ese cambio de estado")


class ObjecionTardia(ErrorDominio):
    """La respuesta de la cuenta llegó después del vencimiento del acta. 409."""

    def __init__(self) -> None:
        super().__init__("OBJECION_TARDIA", "La respuesta llegó después del plazo para objetar el acta")


class ObjecionFutura(ErrorDominio):
    """La hora en que se recibió la objeción es posterior a la hora actual. 422."""

    def __init__(self) -> None:
        super().__init__("OBJECION_FUTURA", "La objeción no puede haberse recibido en el futuro", status=422)


class FotoObligatoria(ErrorDominio):
    """La novedad de un bulto dañado exige foto. 422."""

    def __init__(self) -> None:
        super().__init__("FOTO_OBLIGATORIA", "La novedad exige una foto", status=422)


class FotoNoEncontrada(ErrorDominio):
    """La foto no está en Storage o no la referencia ninguna novedad de la relación. 404."""

    def __init__(self) -> None:
        super().__init__("FOTO_NO_ENCONTRADA", "No se encontró la foto indicada", status=404)


class CausaInvalida(ErrorDominio):
    """La causa no es una activa del catálogo de causas de novedad. 422."""

    def __init__(self) -> None:
        super().__init__("CAUSA_INVALIDA", "La causa no es una de las permitidas", status=422)


class OrigenInvalido(ErrorDominio):
    """El origen de la novedad no es DESTINATARIO, REMITENTE, EXTERNO, LUCG ni OTRO. 422."""

    def __init__(self) -> None:
        super().__init__("ORIGEN_INVALIDO", "El origen de la novedad no es uno de los permitidos", status=422)


class EnvioYaAnunciado(ErrorDominio):
    """La referencia ya fue anunciada para la cuenta en otra relación. 409."""

    def __init__(self) -> None:
        super().__init__("ENVIO_YA_ANUNCIADO", "El envío ya fue anunciado en otra relación de la cuenta")


class LecturaEnActa(ErrorDominio):
    """El bulto ya está en un renglón de un acta: su lectura no se puede deshacer. 409."""

    def __init__(self) -> None:
        super().__init__("LECTURA_EN_ACTA", "La lectura ya quedó en un acta y no se puede deshacer")


class LecturaNoAnulable(ErrorDominio):
    """El bulto no está recibido en bodega (por recibir o ya avanzó): no hay lectura que deshacer. 409."""

    def __init__(self) -> None:
        super().__init__("LECTURA_NO_ANULABLE", "El bulto no tiene una lectura que se pueda deshacer")


class CodigoEsperado(ErrorDominio):
    """El código es de un bulto que una relación de la cuenta espera (o ya recibió): no es un sobrante
    (D-08). 409."""

    def __init__(self) -> None:
        super().__init__(
            "CODIGO_ESPERADO", "El código es de un bulto anunciado en una relación: regístralo como lectura"
        )


class BultoFueraDeRelacion(ErrorDominio):
    """El bulto no es de la relación (o no es visible en el contexto actual). 404."""

    def __init__(self) -> None:
        super().__init__("BULTO_FUERA_DE_RELACION", "El bulto no es de esta relación de llegada", status=404)


class FotoInvalida(ErrorDominio):
    """La foto no es un JPEG (firma FF D8 FF). 422."""

    def __init__(self) -> None:
        super().__init__("FOTO_INVALIDA", "La foto debe ser una imagen JPEG", status=422)


class FotoDemasiadoGrande(ErrorDominio):
    """La foto supera el tamaño máximo (512 KB). 413."""

    def __init__(self) -> None:
        super().__init__("FOTO_DEMASIADO_GRANDE", "La foto supera el máximo de 512 KB", status=413)


class SinDestinatarios(ErrorDominio):
    """La cuenta no tiene correos de notificación ni administradores con correo. 409."""

    def __init__(self) -> None:
        super().__init__("SIN_DESTINATARIOS", "La cuenta no tiene a quién enviar la notificación")


class ActaNoEncontrada(ErrorDominio):
    """El acta no existe o no es visible en el contexto actual. 404."""

    def __init__(self) -> None:
        super().__init__("ACTA_NO_ENCONTRADA", "No se encontró el acta de recepción", status=404)


class NotificacionYaEnviada(ErrorDominio):
    """La notificación ya se envió: no se reenvía. 409."""

    def __init__(self) -> None:
        super().__init__("NOTIFICACION_YA_ENVIADA", "La notificación ya se envió")


class SobranteNoEncontrado(ErrorDominio):
    """El sobrante no existe en la relación de la sesión (o no es visible en el contexto actual). 404."""

    def __init__(self) -> None:
        super().__init__("SOBRANTE_NO_ENCONTRADO", "No se encontró el sobrante en esta relación", status=404)


class SobranteYaCapturado(ErrorDominio):
    """El sobrante ya tiene un envío creado (D-02): no se crea otro. 409."""

    def __init__(self) -> None:
        super().__init__("SOBRANTE_YA_CAPTURADO", "Ese sobrante ya tiene un envío creado")


class SobranteEnActa(ErrorDominio):
    """El sobrante ya quedó en un acta (D-02): su envío se crea con «Nuevo envío». 409."""

    def __init__(self) -> None:
        super().__init__("SOBRANTE_EN_ACTA", "El sobrante ya está en un acta: crea el envío con Nuevo envío")


class DatoCapturaInvalido(ErrorDominio):
    """Un dato de la captura no cumple las reglas de la plantilla (D-04). 422.

    El código es el motivo de `ErrorFila` (p. ej. TELEFONO_INVALIDO); el mensaje es fijo y nunca lleva el
    valor recibido.
    """

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo, "Revisa los datos del envío", status=422)


class CapturaConPendientes(ErrorDominio):
    """La relación de captura tiene envíos por recibir: no se da por cerrada (ADR-027 §4). 409."""

    def __init__(self) -> None:
        super().__init__(
            "CAPTURA_CON_PENDIENTES",
            "La relación de captura tiene envíos por recibir: recíbelos leyendo su etiqueta antes de darla"
            " por cerrada",
        )


class PdfActaNoListo(ErrorDominio):
    """El job del acta aún no generó su PDF. 409."""

    def __init__(self) -> None:
        super().__init__("PDF_ACTA_NO_LISTO", "El PDF del acta todavía no está listo")
