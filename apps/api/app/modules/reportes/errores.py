"""Errores de dominio del módulo reportes (fase 4.2, ADR-036): códigos estables para la interfaz.

Subclases de `ErrorDominio` (problem+json en `app.core.errors`); ningún mensaje lleva valores recibidos.
"""

from collections.abc import Sequence

from app.core.errors import ErrorDominio


class ReporteNoEncontrado(ErrorDominio):
    """El reporte no existe o no es visible. 404."""

    def __init__(self) -> None:
        super().__init__("REPORTE_NO_ENCONTRADO", "El reporte no existe", status=404)


class ReporteSinContenido(ErrorDominio):
    """El día no tuvo movimientos ni pendientes (D-08): no hay Excel ni correo. 409."""

    def __init__(self) -> None:
        super().__init__("REPORTE_SIN_CONTENIDO", "El reporte no tiene contenido")


class ExcelEnProceso(ErrorDominio):
    """El job aún no generó el Excel del reporte. 409."""

    def __init__(self) -> None:
        super().__init__("EXCEL_EN_PROCESO", "El Excel del reporte todavía se está generando")


class DiaNoTerminado(ErrorDominio):
    """El reporte cubre un día de Bogotá completo (D-06). 409."""

    def __init__(self) -> None:
        super().__init__("DIA_NO_TERMINADO", "El día todavía no ha terminado")


class ListaCambio(ErrorDominio):
    """La lista calculada ya no es la que se revisó (otra huella): no se confirma nada (D-14). 409."""

    def __init__(self) -> None:
        super().__init__("LISTA_CAMBIO", "La lista cambió y no se confirmó")


class ListaOcupada(ErrorDominio):
    """Otra operación tiene un envío de la lista: no se confirma nada y se puede repetir (ADR-040 §8). 409."""

    def __init__(self) -> None:
        super().__init__("LISTA_OCUPADA", "Hay envíos de la lista en uso y no se confirmó")


class ListaSinFacturables(ErrorDominio):
    """El mes no tiene entregas ni devoluciones que cobrar. 409."""

    def __init__(self) -> None:
        super().__init__("LISTA_SIN_FACTURABLES", "No hay envíos facturables para confirmar")


class ListaBloqueada(ErrorDominio):
    """La verificación previa tiene bloqueos; van como (código, conteo) en `extra.bloqueos`. 409."""

    def __init__(self, bloqueos: Sequence[tuple[str, int]]) -> None:
        super().__init__(
            "LISTA_BLOQUEADA",
            "La lista no se puede confirmar todavía",
            extra={"bloqueos": [{"codigo": codigo, "conteo": conteo} for codigo, conteo in bloqueos]},
        )


class ListaSinValores(ErrorDominio):
    """La lista se confirmó antes de la fase 5.1 y no guarda el valor de cada envío. 409."""

    def __init__(self) -> None:
        super().__init__("LISTA_SIN_VALORES", "Esta lista se confirmó sin valores")


class IntegridadReporte(ErrorDominio):
    """La huella de un reporte o de una lista congelada no coincide con su contenido. 500."""

    def __init__(self) -> None:
        super().__init__("INTEGRIDAD_REPORTE", "El documento no coincide con su huella", status=500)
