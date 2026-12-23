"""Errores de dominio de cuentas y contratos (fase 2.1): códigos estables, mensajes sin valores."""

from app.core.errors import ErrorDominio


class CuentaNoEncontrada(ErrorDominio):
    """La cuenta no existe o no es visible. 404."""

    def __init__(self) -> None:
        super().__init__("CUENTA_NO_ENCONTRADA", "La cuenta no existe", status=404)


class ContratoNoEncontrado(ErrorDominio):
    """El contrato no existe en la cuenta. 404."""

    def __init__(self) -> None:
        super().__init__("CONTRATO_NO_ENCONTRADO", "El contrato no existe", status=404)


class ContratoRetroactivo(ErrorDominio):
    """El contrato empezaría hoy o antes (el primero puede empezar hoy; los siguientes, desde mañana). 422."""

    def __init__(self) -> None:
        super().__init__(
            "CONTRATO_RETROACTIVO",
            "El contrato no puede empezar en el pasado: el primero desde hoy y los siguientes desde mañana",
            status=422,
        )


class ContratoTraslapado(ErrorDominio):
    """La vigencia se cruzaría con otro contrato de la cuenta. 409."""

    def __init__(self) -> None:
        super().__init__(
            "CONTRATO_TRASLAPADO", "La vigencia del contrato se traslapa con otro de la cuenta", status=409
        )


class ContratoConHueco(ErrorDominio):
    """La cuenta no tiene contrato abierto y el nuevo no empieza el día siguiente al último cierre. 409."""

    def __init__(self) -> None:
        super().__init__(
            "CONTRATO_CON_HUECO",
            "El contrato debe empezar el día siguiente al cierre del último contrato de la cuenta",
            status=409,
        )


class ContratoVigenteInmutable(ErrorDominio):
    """Solo los contratos futuros se editan; uno vigente o cerrado se reemplaza con uno nuevo. 409."""

    def __init__(self) -> None:
        super().__init__(
            "CONTRATO_VIGENTE_INMUTABLE",
            "Un contrato vigente o cerrado no se edita: se crea uno nuevo desde mañana",
            status=409,
        )


class HabilitacionPostalRequerida(ErrorDominio):
    """Servicio propio sin habilitación postal de LUCG (D-21). 422."""

    def __init__(self) -> None:
        super().__init__(
            "HABILITACION_POSTAL_REQUERIDA",
            "El servicio propio exige la habilitación postal de LUCG",
            status=422,
            extra={"campo": "modalidad_legal"},
        )


class OperadorResponsableRequerido(ErrorDominio):
    """Subcontratista sin operador responsable con razón social y NIT (D-21). 422."""

    def __init__(self) -> None:
        super().__init__(
            "OPERADOR_RESPONSABLE_REQUERIDO",
            "Un contrato de subcontratista exige el operador responsable con razón social y NIT",
            status=422,
            extra={"campo": "operador_responsable"},
        )


class ReceptorNoValido(ErrorDominio):
    """Algún receptor permitido no está en el catálogo de tipos de receptor activos. 422."""

    def __init__(self) -> None:
        super().__init__(
            "RECEPTOR_NO_VALIDO",
            "Algún receptor permitido no es un tipo de receptor activo",
            status=422,
            extra={"campo": "receptores_permitidos"},
        )


class ContratoInicialRequerido(ErrorDominio):
    """Una cuenta OCASIONAL o TIENDA nace con su contrato (de reglas por defecto si no trae otras). 422."""

    def __init__(self) -> None:
        super().__init__(
            "CONTRATO_INICIAL_REQUERIDO",
            "Una cuenta ocasional o tienda exige el contrato inicial",
            status=422,
            extra={"campo": "contrato_inicial"},
        )


class CuentaYaInactiva(ErrorDominio):
    """La cuenta ya está inactiva. 409."""

    def __init__(self) -> None:
        super().__init__("CUENTA_YA_INACTIVA", "La cuenta ya está inactiva", status=409)


class CuentaYaActiva(ErrorDominio):
    """La cuenta ya está activa. 409."""

    def __init__(self) -> None:
        super().__init__("CUENTA_YA_ACTIVA", "La cuenta ya está activa", status=409)


class ClausulaSoloAliado(ErrorDominio):
    """La cláusula de transmisión solo aplica a cuentas ALIADO (DP-09). 422."""

    def __init__(self) -> None:
        super().__init__(
            "CLAUSULA_SOLO_ALIADO", "La cláusula de transmisión solo aplica a cuentas aliadas", status=422
        )


class CuentaSinConector(ErrorDominio):
    """La cuenta existe y es visible, pero no usa el conector IMILE (D-06 de 3.5.1). 409."""

    def __init__(self) -> None:
        super().__init__("CUENTA_SIN_CONECTOR", "La cuenta no usa el conector IMILE", status=409)
