"""Errores de dominio del módulo devoluciones (fase 4.1): códigos estables para la interfaz.

Subclases de `ErrorDominio` (problem+json en `app.core.errors`); ningún mensaje lleva valores recibidos. Los
422 llevan en `extra.campo` el campo que la consola marca. Ninguno llega a la cola del teléfono.
"""

import uuid
from collections.abc import Sequence

from app.core.errors import ErrorDominio
from app.modules.devoluciones.esquemas import BultoImpedimentoOut


class YaPorDevolver(ErrorDominio):
    """El envío ya tiene una decisión de devolver vigente (`devoluciones_una_vigente`). 409."""

    def __init__(self) -> None:
        super().__init__("YA_POR_DEVOLVER", "El envío ya está por devolver")


class NoDevolvible(ErrorDominio):
    """Ningún bulto del envío está en un estado que la matriz permita devolver (D-02). 409."""

    def __init__(self) -> None:
        super().__init__("NO_DEVOLVIBLE", "El envío no tiene bultos que se puedan devolver")


class NoPorDevolver(ErrorDominio):
    """El envío no tiene una decisión por cancelar: no se decidió, ya se canceló o su lote se cerró. 409."""

    def __init__(self) -> None:
        super().__init__("NO_POR_DEVOLVER", "El envío no está por devolver")


class MotivoRequerido(ErrorDominio):
    """Sin intento fallido el motivo se elige del catálogo (D-04). 422."""

    def __init__(self) -> None:
        super().__init__(
            "MOTIVO_REQUERIDO",
            "Elige el motivo de la devolución",
            status=422,
            extra={"campo": "motivo_codigo"},
        )


class MotivoInvalido(ErrorDominio):
    """El motivo no está activo en el catálogo, o el envío tiene un intento fallido y el motivo sale de él
    (D-04). 422."""

    def __init__(self) -> None:
        super().__init__(
            "MOTIVO_INVALIDO",
            "El motivo no es válido para este envío",
            status=422,
            extra={"campo": "motivo_codigo"},
        )


class ObservacionRequerida(ErrorDominio):
    """El motivo elegido exige observación (D-04). 422."""

    def __init__(self) -> None:
        super().__init__(
            "OBSERVACION_REQUERIDA",
            "Este motivo exige una observación",
            status=422,
            extra={"campo": "observacion"},
        )


class LoteNoEncontrado(ErrorDominio):
    """El lote no existe o no es visible. 404."""

    def __init__(self) -> None:
        super().__init__("LOTE_NO_ENCONTRADO", "El lote de devolución no existe", status=404)


class LoteYaAbierto(ErrorDominio):
    """La cuenta ya tiene un lote abierto (`lotes_devolucion_uno_abierto`); va su id en `extra`. 409."""

    def __init__(self, lote_id: uuid.UUID, numero: int) -> None:
        super().__init__(
            "LOTE_YA_ABIERTO",
            "Ya hay un lote abierto de esta cuenta",
            extra={"lote_id": str(lote_id), "numero": numero},
        )


class LoteNoAbierto(ErrorDominio):
    """El lote ya se cerró o se anuló: sus bultos no cambian. 409."""

    def __init__(self) -> None:
        super().__init__("LOTE_NO_ABIERTO", "El lote ya no está abierto")


class LoteOcupado(ErrorDominio):
    """Otra operación tiene el lote y no terminó a tiempo (`candados.ESPERA_LOTE`): no se escribió nada y se
    puede repetir con la misma clave. 409."""

    def __init__(self) -> None:
        super().__init__("LOTE_OCUPADO", "Otra operación está usando el lote. Intenta de nuevo en un momento")


class LoteLleno(ErrorDominio):
    """El lote ya tiene el tope de bultos (`lotes.MAX_BULTOS_LOTE`); va en `extra.tope`. 409."""

    def __init__(self, tope: int) -> None:
        super().__init__("LOTE_LLENO", "El lote ya tiene el máximo de bultos", extra={"tope": tope})


class LoteVacio(ErrorDominio):
    """El lote no tiene bultos: no hay nada que cerrar. 409."""

    def __init__(self) -> None:
        super().__init__("LOTE_VACIO", "El lote no tiene bultos")


class LoteCambio(ErrorDominio):
    """Algo cambió desde el escaneo o falta un bulto de un envío: el cierre no escribe nada y dice cuáles en
    `extra.bultos` (D-08). 409."""

    def __init__(self, bultos: Sequence[BultoImpedimentoOut]) -> None:
        super().__init__(
            "LOTE_CAMBIO",
            "El lote cambió y no se cerró",
            extra={"bultos": [b.model_dump(mode="json") for b in bultos]},
        )


class IntegridadLote(ErrorDominio):
    """La huella del acta congelada no coincide con la guardada. 500."""

    def __init__(self) -> None:
        super().__init__("INTEGRIDAD_LOTE", "El acta del lote no coincide con su huella", status=500)


class LoteSinActa(ErrorDominio):
    """El lote está abierto o anulado: no tiene acta. 409."""

    def __init__(self) -> None:
        super().__init__("LOTE_SIN_ACTA", "El lote no tiene acta")


class PdfEnProceso(ErrorDominio):
    """El job del cierre aún no generó el PDF del acta. 409."""

    def __init__(self) -> None:
        super().__init__("PDF_EN_PROCESO", "El PDF del acta todavía se está generando")


class LoteTerminado(ErrorDominio):
    """El lote está RECIBIDO, SIN_RECIBO o ANULADO: ya no admite cambios. 409."""

    def __init__(self) -> None:
        super().__init__("LOTE_TERMINADO", "El lote ya terminó y no se modifica")


class CuentaSinDevoluciones(ErrorDominio):
    """La cuenta no tiene envíos por devolver con los que armar un lote. 409."""

    def __init__(self) -> None:
        super().__init__("CUENTA_SIN_DEVOLUCIONES", "La cuenta no tiene envíos por devolver")


class BultoNoEstaEnLote(ErrorDominio):
    """El bulto que se quiere quitar no está en el lote. 404."""

    def __init__(self) -> None:
        super().__init__("BULTO_NO_ESTA_EN_LOTE", "El bulto no está en este lote", status=404)


class SalidaNoPermitida(ErrorDominio):
    """El lote está abierto, anulado, ya salió, no le queda nada pendiente o se intenta cambiar su modalidad.
    409."""

    def __init__(self) -> None:
        super().__init__("SALIDA_NO_PERMITIDA", "No se puede registrar la salida de este lote")


class HoraSalidaInvalida(ErrorDominio):
    """La hora de salida falta o sobra para el momento del lote, es anterior al cierre (o a «listo para
    recoger») o está en el futuro. 422."""

    def __init__(self) -> None:
        super().__init__(
            "HORA_SALIDA_INVALIDA",
            "La hora de salida no es válida",
            status=422,
            extra={"campo": "salida_en"},
        )


class LoteSinSalida(ErrorDominio):
    """El lote no ha salido ni está listo para recoger: no hay correo que reenviar. 409."""

    def __init__(self) -> None:
        super().__init__("LOTE_SIN_SALIDA", "El lote todavía no tiene correo para la cuenta")


class ArchivoActaInvalido(ErrorDominio):
    """El contenido no es un JPEG ni un PDF, diga lo que diga su nombre o su tipo (T-4.1-35). 422."""

    def __init__(self) -> None:
        super().__init__(
            "ARCHIVO_INVALIDO",
            "El acta firmada debe ser una foto JPEG o un PDF",
            status=422,
            extra={"campo": "archivo"},
        )


class ArchivoActaDemasiadoGrande(ErrorDominio):
    """La foto o el PDF supera su tope. 413, con el mismo código del tope de la petición (`RutaConTope`)."""

    def __init__(self) -> None:
        super().__init__(
            "ARCHIVO_DEMASIADO_GRANDE",
            "El archivo supera el máximo: 512 KB para una foto y 5 MB para un PDF",
            status=413,
        )


class ActaFirmadaNoEncontrada(ErrorDominio):
    """El recibo nombra un archivo que no se subió para la cuenta del lote. 422."""

    def __init__(self) -> None:
        super().__init__(
            "ACTA_FIRMADA_NO_ENCONTRADA",
            "Sube el acta firmada antes de confirmar el recibo",
            status=422,
            extra={"campo": "archivo_sha256"},
        )


class FechaReciboInvalida(ErrorDominio):
    """La fecha del recibo es anterior a la salida del lote o futura, en días de Bogotá. 422."""

    def __init__(self) -> None:
        super().__init__(
            "FECHA_RECIBO_INVALIDA",
            "La fecha del recibo no es válida",
            status=422,
            extra={"campo": "fecha_recibo"},
        )


class ReciboNoPermitido(ErrorDominio):
    """El lote no ha salido. 409."""

    def __init__(self) -> None:
        super().__init__("RECIBO_NO_PERMITIDO", "No se puede confirmar el recibo de este lote")


class BultosCambiaron(ErrorDominio):
    """Algún bulto ya no está en devolución (IMILE lo entregó, ya se recibió o es un siniestro): el recibo no
    escribe nada y dice cuáles en `extra.bultos`. 409."""

    def __init__(self, bultos: Sequence[BultoImpedimentoOut]) -> None:
        super().__init__(
            "BULTOS_CAMBIARON",
            "Algunos bultos cambiaron y el recibo no se registró",
            extra={"bultos": [b.model_dump(mode="json") for b in bultos]},
        )


class ReciboNoEncontrado(ErrorDominio):
    """El recibo no existe o no es visible. 404."""

    def __init__(self) -> None:
        super().__init__("RECIBO_NO_ENCONTRADO", "El recibo no existe", status=404)


class SiniestroNoPermitido(ErrorDominio):
    """El lote no ha salido o el bulto ya no está en devolución. 409."""

    def __init__(self) -> None:
        super().__init__("SINIESTRO_NO_PERMITIDO", "El bulto ya no está pendiente en este lote")
