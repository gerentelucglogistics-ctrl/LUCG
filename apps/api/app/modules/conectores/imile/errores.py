"""Errores de dominio del conector IMILE: códigos estables para la interfaz.

Son subclases de `ErrorDominio`; el manejador de `app.core.errors` ya las convierte en problem+json.
Ningún mensaje incluye valores de celdas (datos personales).
"""

import uuid
from collections.abc import Sequence

from app.core.errors import ErrorDominio


class ArchivoNoReconocido(ErrorDominio):
    """Ninguna hoja tiene la cabecera de llegada ni la de entregas. 422."""

    def __init__(self) -> None:
        super().__init__(
            "ARCHIVO_NO_RECONOCIDO",
            "El archivo no tiene la cabecera de llegada ni la de entregas de IMILE",
            status=422,
        )


class ArchivoInvalido(ErrorDominio):
    """El archivo no es un .xlsx válido o supera los topes de contenido. 422."""

    def __init__(self, detalle: str) -> None:
        super().__init__("ARCHIVO_INVALIDO", detalle, status=422)


class ArchivoDemasiadoGrande(ErrorDominio):
    """El archivo supera el tamaño máximo permitido. 413."""

    def __init__(self, maximo: int) -> None:
        megas = maximo // (1024 * 1024)
        super().__init__(
            "ARCHIVO_DEMASIADO_GRANDE",
            f"El archivo supera el máximo de {megas} MB",
            status=413,
        )


class CuentaSinContrato(ErrorDominio):
    """La cuenta IMILE no tiene contrato vigente para calcular el plazo. 409."""

    def __init__(self) -> None:
        super().__init__(
            "CUENTA_SIN_CONTRATO",
            "La cuenta no tiene un contrato vigente para importar",
            status=409,
        )


class ImportacionNoEncontrada(ErrorDominio):
    """La importación no existe o no es visible en el contexto actual. 404."""

    def __init__(self) -> None:
        super().__init__("IMPORTACION_NO_ENCONTRADA", "No se encontró la importación", status=404)


class StorageNoConfigurado(ErrorDominio):
    """Falta la configuración de Storage para guardar el original. 503."""

    def __init__(self) -> None:
        super().__init__(
            "STORAGE_NO_CONFIGURADO",
            "El almacenamiento de archivos no está configurado",
            status=503,
        )


class StorageNoDisponible(ErrorDominio):
    """Storage no respondió al guardar o leer el original. 503."""

    def __init__(self) -> None:
        super().__init__(
            "STORAGE_NO_DISPONIBLE",
            "El almacenamiento de archivos no está disponible",
            status=503,
        )


class OriginalNoEncontrado(ErrorDominio):
    """El archivo original de la importación no está en Storage. 404."""

    def __init__(self) -> None:
        super().__init__(
            "ORIGINAL_NO_ENCONTRADO",
            "No se encontró el archivo original de la importación",
            status=404,
        )


class ErrorFila(Exception):
    """Problema de una fila al importar; no es ErrorDominio (se cuenta, no corta la importación).

    `motivo` describe el problema (columna, formato) sin copiar valores de celdas (datos personales).
    """

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


class IntegridadReporte(ErrorDominio):
    """La huella del reporte IMILE congelado no cuadra con lo guardado (fase 1.5, D-06). 500."""

    def __init__(self) -> None:
        super().__init__("INTEGRIDAD_REPORTE", "El reporte congelado no cuadra con su huella", status=500)


class CierreBloqueado(ErrorDominio):
    """Algún ítem bloqueante de la verificación previa no se cumple en alguna cuenta del cierre (D-09). 409.

    `extra.bloqueos` lleva solo códigos, cuenta_id y conteos: nunca nombres, DA ni guías (T-01.5-19).
    """

    def __init__(self, bloqueos: Sequence[tuple[str, uuid.UUID | None, int]]) -> None:
        super().__init__(
            "CIERRE_BLOQUEADO",
            "El cierre del mes tiene bloqueos pendientes; revisa la verificación previa",
            status=409,
            extra={
                "bloqueos": [
                    {"codigo": codigo, "cuenta_id": None if cuenta is None else str(cuenta), "conteo": conteo}
                    for codigo, cuenta, conteo in bloqueos
                ]
            },
        )


class ReporteNoExiste(ErrorDominio):
    """El periodo está cerrado y la cuenta no tiene reporte IMILE congelado. 404."""

    def __init__(self) -> None:
        super().__init__(
            "REPORTE_NO_EXISTE", "No hay reporte IMILE congelado de la cuenta en el periodo", status=404
        )
