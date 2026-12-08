"""Errores de dominio de los usuarios (fase 2.1): códigos estables, mensajes sin datos personales."""

from app.core.errors import ErrorDominio


class UsuarioNoInvitable(ErrorDominio):
    """El correo no se puede invitar aquí; no se dice por qué ni de quién es (T-2.1-48). 409."""

    def __init__(self) -> None:
        super().__init__("USUARIO_NO_INVITABLE", "Ese correo no se puede invitar", status=409)


class RolFueraDeAmbito(ErrorDominio):
    """Algún rol no existe, está inactivo o es del otro ámbito (interno o de cuenta, D-02). 422."""

    def __init__(self) -> None:
        super().__init__(
            "ROL_FUERA_DE_AMBITO",
            "Algún rol no corresponde a este tipo de usuario",
            status=422,
            extra={"campo": "roles"},
        )


class RolNoPermitido(ErrorDominio):
    """El administrador de una cuenta solo da los roles operador y consulta (D-14). 422."""

    def __init__(self) -> None:
        super().__init__(
            "ROL_NO_PERMITIDO",
            "Solo se pueden asignar los roles operador y consulta",
            status=422,
            extra={"campo": "roles"},
        )


class FichaRepartidorRequerida(ErrorDominio):
    """El rol repartidor exige la ficha de repartidor a la que se liga el usuario (D-17). 422."""

    def __init__(self) -> None:
        super().__init__(
            "FICHA_REPARTIDOR_REQUERIDA",
            "El rol repartidor exige la ficha de repartidor",
            status=422,
            extra={"campo": "repartidor_id"},
        )


class FichaSinRolRepartidor(ErrorDominio):
    """Se mandó una ficha de repartidor sin el rol repartidor. 422."""

    def __init__(self) -> None:
        super().__init__(
            "FICHA_SIN_ROL_REPARTIDOR",
            "La ficha de repartidor solo se liga con el rol repartidor",
            status=422,
            extra={"campo": "repartidor_id"},
        )


class FichaRepartidorNoEncontrada(ErrorDominio):
    """La ficha de repartidor no existe. 404."""

    def __init__(self) -> None:
        super().__init__("FICHA_REPARTIDOR_NO_ENCONTRADA", "La ficha de repartidor no existe", status=404)


class FichaRepartidorOcupada(ErrorDominio):
    """La ficha ya tiene otro usuario (una ficha, un usuario; D-17). 409."""

    def __init__(self) -> None:
        super().__init__("FICHA_REPARTIDOR_OCUPADA", "La ficha de repartidor ya tiene un usuario", status=409)


class UltimoSuperadministrador(ErrorDominio):
    """Nadie desactiva ni quita el rol al último superadministrador activo (D-16). 409."""

    def __init__(self) -> None:
        super().__init__(
            "ULTIMO_SUPERADMINISTRADOR", "Debe quedar al menos un superadministrador activo", status=409
        )


class UsuarioNoEncontrado(ErrorDominio):
    """El usuario no existe en este ámbito. 404."""

    def __init__(self) -> None:
        super().__init__("USUARIO_NO_ENCONTRADO", "El usuario no existe", status=404)


class UsuarioYaInactivo(ErrorDominio):
    """El usuario ya está inactivo. 409."""

    def __init__(self) -> None:
        super().__init__("USUARIO_YA_INACTIVO", "El usuario ya está inactivo", status=409)


class UsuarioYaActivo(ErrorDominio):
    """El usuario ya está activo. 409."""

    def __init__(self) -> None:
        super().__init__("USUARIO_YA_ACTIVO", "El usuario ya está activo", status=409)
