"""Errores de dominio de la PQR: códigos estables para la interfaz.

Subclases de `ErrorDominio`; ningún mensaje repite lo escrito. Los 422 llevan en `extra.campo` el campo que la
consola marca.
"""

from app.core.errors import ErrorDominio


class _CampoInvalido(ErrorDominio):
    """422 sobre un campo."""

    def __init__(self, codigo: str, detalle: str, campo: str) -> None:
        super().__init__(codigo, detalle, status=422, extra={"campo": campo})


class PqrNoEncontrada(ErrorDominio):
    """No existe o no es visible: la respuesta es la misma. 404."""

    def __init__(self) -> None:
        super().__init__("PQR_NO_ENCONTRADA", "La PQR no existe", status=404)


class PqrCambiada(ErrorDominio):
    """La versión que se quiso cambiar ya no es la vigente. 409."""

    def __init__(self) -> None:
        super().__init__("PQR_CAMBIADA", "Otra persona cambió esta PQR")


class PqrCerrada(ErrorDominio):
    """409."""

    def __init__(self) -> None:
        super().__init__("PQR_CERRADA", "La PQR ya está cerrada")


class PqrNoCerrada(ErrorDominio):
    """Solo se reabre una PQR cerrada. 409."""

    def __init__(self) -> None:
        super().__init__("PQR_NO_CERRADA", "La PQR no está cerrada")


class SiniestroNoAdmitido(ErrorDominio):
    """La PQR o el bulto no admiten declarar un siniestro. 409."""

    def __init__(self) -> None:
        super().__init__("SINIESTRO_NO_ADMITIDO", "No se puede declarar el siniestro desde esta PQR")


class PqrConSiniestro(ErrorDominio):
    """El evento del siniestro ya apunta a ese envío y no se borra. 409."""

    def __init__(self) -> None:
        super().__init__(
            "PQR_CON_SINIESTRO",
            "Esta PQR tiene un siniestro declarado: no puede cambiar de envío ni dejar de ser un reclamo"
            " por pérdida o daño",
        )


class AdjuntoNoEncontrado(ErrorDominio):
    """El movimiento no es de esta PQR o no tiene archivo. 404."""

    def __init__(self) -> None:
        super().__init__("ADJUNTO_NO_ENCONTRADO", "El adjunto no existe", status=404)


class ReclamoSinEnvio(_CampoInvalido):
    def __init__(self) -> None:
        super().__init__("RECLAMO_SIN_ENVIO", "Un reclamo necesita el envío", "envio_id")


class EnvioInvalido(_CampoInvalido):
    def __init__(self) -> None:
        super().__init__("ENVIO_INVALIDO", "El envío no existe", "envio_id")


class CuentaInvalida(_CampoInvalido):
    def __init__(self) -> None:
        super().__init__("CUENTA_INVALIDA", "La cuenta no existe", "cuenta_id")


class ResponsableInvalido(_CampoInvalido):
    def __init__(self) -> None:
        super().__init__(
            "RESPONSABLE_INVALIDO", "Esa persona no puede ser responsable de una PQR", "responsable_id"
        )


class FechaFutura(_CampoInvalido):
    def __init__(self, campo: str) -> None:
        super().__init__("FECHA_FUTURA", "La fecha no puede ser posterior a hoy", campo)


class FechaAnterior(_CampoInvalido):
    """Anterior a la fecha mínima que admite el campo."""

    def __init__(self, campo: str) -> None:
        super().__init__("FECHA_ANTERIOR", "La fecha es anterior a la permitida", campo)


class FiltroContradictorio(_CampoInvalido):
    def __init__(self) -> None:
        super().__init__("FILTRO_CONTRADICTORIO", "Elige una cuenta o «Sin cuenta», no las dos", "sin_cuenta")


class ArchivoNoEncontrado(_CampoInvalido):
    def __init__(self) -> None:
        super().__init__("ARCHIVO_NO_ENCONTRADO", "Sube el archivo antes de guardar", "archivo_sha256")
