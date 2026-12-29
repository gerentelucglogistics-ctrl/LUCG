"""Errores de dominio de las tarifas de cuenta (fase 5.1): códigos estables, mensajes sin valores.

`TARIFA_NO_ENCONTRADA` y varios parecidos ya son de liquidación (la tarifa del repartidor).
"""

from datetime import date

from app.core.errors import ErrorDominio


class TarifasOcupadas(ErrorDominio):
    """No se obtuvo el candado exclusivo: hay envíos registrándose o listas confirmándose. 409."""

    def __init__(self) -> None:
        super().__init__(
            "TARIFAS_OCUPADAS", "Se están registrando envíos; vuelve a intentarlo en un momento", status=409
        )


class TarifaTraslapada(ErrorDominio):
    """La vigencia se cruzaría con otra tarifa de la cuenta. 409."""

    def __init__(self) -> None:
        super().__init__(
            "TARIFA_TRASLAPADA", "La vigencia de la tarifa se traslapa con otra de la cuenta", status=409
        )


class TarifaRetroactiva(ErrorDominio):
    """La tarifa empezaría antes de la fecha mínima de su cadena (D-08); la fecha y su razón van en `extra`.
    422."""

    def __init__(self, fecha_minima: date, razon: str) -> None:
        super().__init__(
            "TARIFA_RETROACTIVA",
            "La tarifa no puede empezar antes de la fecha mínima",
            status=422,
            extra={"campo": "vigente_desde", "fecha_minima": fecha_minima.isoformat(), "razon": razon},
        )


class TarifaNoEditable(ErrorDominio):
    """Solo se edita una tarifa programada; una vigente o cerrada se corrige (D-09). 409."""

    def __init__(self) -> None:
        super().__init__("TARIFA_NO_EDITABLE", "Solo se edita una tarifa que aún no empieza", status=409)


class TarifaCambio(ErrorDominio):
    """Alguien guardó otra revisión después de la que vio quien edita o corrige. 409."""

    def __init__(self) -> None:
        super().__init__("TARIFA_CAMBIO", "Otra persona cambió esta tarifa", status=409)


class TarifaDestinoInvalido(ErrorDominio):
    """Una excepción nombra un municipio o una zona inactivos o que no van juntos. 422."""

    def __init__(self) -> None:
        super().__init__(
            "TARIFA_DESTINO_INVALIDO",
            "Una excepción tiene un municipio o una zona que no está en los catálogos",
            status=422,
            extra={"campo": "excepciones"},
        )


class TarifaCuentaNoEncontrada(ErrorDominio):
    """La tarifa no existe o no es visible. 404."""

    def __init__(self) -> None:
        super().__init__("TARIFA_CUENTA_NO_ENCONTRADA", "La tarifa no existe", status=404)
