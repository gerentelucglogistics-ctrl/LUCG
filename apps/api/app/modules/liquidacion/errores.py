"""Errores de dominio de liquidación (fase 1.4): códigos estables y mensajes en español sin valores."""

from app.core.errors import ErrorDominio


class EquivalenciaNoEncontrada(ErrorDominio):
    """La equivalencia no existe o no es visible. 404."""

    def __init__(self) -> None:
        super().__init__("EQUIVALENCIA_NO_ENCONTRADA", "La equivalencia no existe", status=404)


class RepartidorNoEncontrado(ErrorDominio):
    """El repartidor no existe. 404."""

    def __init__(self) -> None:
        super().__init__("REPARTIDOR_NO_ENCONTRADO", "El repartidor no existe", status=404)


class TarifaNoEncontrada(ErrorDominio):
    """La tarifa no existe. 404."""

    def __init__(self) -> None:
        super().__init__("TARIFA_NO_ENCONTRADA", "La tarifa no existe", status=404)


class EquivalenciaYaConfirmada(ErrorDominio):
    """La equivalencia ya está confirmada: para cambiarla se reasigna. 409."""

    def __init__(self) -> None:
        super().__init__(
            "EQUIVALENCIA_YA_CONFIRMADA", "La equivalencia ya está confirmada: use reasignar", status=409
        )


class EquivalenciaNoConfirmada(ErrorDominio):
    """La equivalencia aún no está confirmada. 409."""

    def __init__(self) -> None:
        super().__init__("EQUIVALENCIA_NO_CONFIRMADA", "La equivalencia aún no está confirmada", status=409)


class RepartidorInactivo(ErrorDominio):
    """El repartidor está inactivo y no puede recibir equivalencias. 409."""

    def __init__(self) -> None:
        super().__init__("REPARTIDOR_INACTIVO", "El repartidor está inactivo", status=409)


class RepartidorDuplicado(ErrorDominio):
    """Ya existe un repartidor con ese documento. 409."""

    def __init__(self) -> None:
        super().__init__("REPARTIDOR_DUPLICADO", "Ya existe un repartidor con ese documento", status=409)


class TarifaSolapada(ErrorDominio):
    """La tarifa se solapa con otra del mismo repartidor y municipio. 409."""

    def __init__(self) -> None:
        super().__init__(
            "TARIFA_SOLAPADA",
            "La tarifa se solapa con otra del mismo repartidor y municipio",
            status=409,
        )


class TarifaAfectaCargos(ErrorDominio):
    """El cambio de la tarifa afectaría cargos ya generados. 409."""

    def __init__(self) -> None:
        super().__init__(
            "TARIFA_AFECTA_CARGOS",
            "El cambio afecta cargos ya generados: corrija con motivo para reversarlos",
            status=409,
        )


class MotivoObligatorio(ErrorDominio):
    """La acción exige un motivo. 422."""

    def __init__(self) -> None:
        super().__init__("MOTIVO_OBLIGATORIO", "El motivo es obligatorio", status=422)


class PeriodoInvalido(ErrorDominio):
    """El periodo no tiene formato AAAA-MM. 422."""

    def __init__(self) -> None:
        super().__init__("PERIODO_INVALIDO", "El periodo debe tener formato AAAA-MM", status=422)


class PeriodoCerrado(ErrorDominio):
    """El periodo está cerrado y no admite cambios. 409."""

    def __init__(self) -> None:
        super().__init__("PERIODO_CERRADO", "El periodo está cerrado y no admite cambios", status=409)


class PeriodoNoTerminado(ErrorDominio):
    """El periodo aún no ha terminado en Bogotá. 409."""

    def __init__(self) -> None:
        super().__init__("PERIODO_NO_TERMINADO", "El periodo aún no ha terminado", status=409)


class PeriodoAnteriorAbierto(ErrorDominio):
    """Hay un periodo anterior sin cerrar. 409."""

    def __init__(self) -> None:
        super().__init__("PERIODO_ANTERIOR_ABIERTO", "Hay un periodo anterior sin cerrar", status=409)


class IntegridadPeriodo(ErrorDominio):
    """Los cargos del periodo no cuadran con lo calculado. 500."""

    def __init__(self) -> None:
        super().__init__("INTEGRIDAD_PERIODO", "Los cargos del periodo no cuadran", status=500)


class ActorSinPermiso(ErrorDominio):
    """El actor no puede cerrar periodos. 403."""

    def __init__(self) -> None:
        super().__init__("ACTOR_SIN_PERMISO", "El actor no tiene permiso para esta acción", status=403)


class TarifaVigenciaInvalida(ErrorDominio):
    """La vigencia de la tarifa termina antes de empezar. 422."""

    def __init__(self) -> None:
        super().__init__(
            "TARIFA_VIGENCIA_INVALIDA", "La tarifa no puede terminar antes de empezar", status=422
        )


class VinculacionNoValida(ErrorDominio):
    """La vinculación no está en el catálogo activo. 422."""

    def __init__(self) -> None:
        super().__init__("VINCULACION_NO_VALIDA", "La vinculación no es válida", status=422)


class DocumentoTipoNoValido(ErrorDominio):
    """El tipo de documento no está en el catálogo activo. 422."""

    def __init__(self) -> None:
        super().__init__("DOCUMENTO_TIPO_NO_VALIDO", "El tipo de documento no es válido", status=422)


class DocumentoRepetido(ErrorDominio):
    """Hay más de un documento del mismo tipo. 422."""

    def __init__(self) -> None:
        super().__init__("DOCUMENTO_REPETIDO", "Solo puede haber un documento por tipo", status=422)


class VencimientoRequerido(ErrorDominio):
    """El tipo de documento vence y falta la fecha. 422."""

    def __init__(self) -> None:
        super().__init__(
            "VENCIMIENTO_REQUERIDO", "Este tipo de documento exige fecha de vencimiento", status=422
        )


class CategoriaInvalida(ErrorDominio):
    """Categoría fuera del catálogo activo, o categoría en un documento que no es LICENCIA. 422."""

    def __init__(self) -> None:
        super().__init__("CATEGORIA_INVALIDA", "La categoría de la licencia no es válida", status=422)


class MunicipioInvalido(ErrorDominio):
    """Municipio fuera del catálogo app.municipios. 422."""

    def __init__(self) -> None:
        super().__init__("MUNICIPIO_INVALIDO", "El municipio no es válido", status=422)
