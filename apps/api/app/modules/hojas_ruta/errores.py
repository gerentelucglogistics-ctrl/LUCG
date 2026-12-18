"""Errores de dominio del módulo de hojas de ruta (fase 3.1; ADR-029): códigos estables para la interfaz.

Subclases de `ErrorDominio` (problem+json en `app.core.errors`). Ningún mensaje lleva valores recibidos,
placas ni nombres; los datos estructurados (id de la hoja existente, motivos de aptitud) van en `extra`.
Los errores de los payloads de los eventos de ruta (HOJA_INVALIDA, HOJA_DE_OTRO_REPARTIDOR,
HOJA_CERRADA) los lanza `registrar_evento` y viven en `app.modules.envios.errores`; BULTO_NO_ENCONTRADO se
importa de `app.modules.bodega.errores`.
"""

import uuid
from collections.abc import Sequence

from app.core.errors import ErrorDominio


class HojaNoEncontrada(ErrorDominio):
    """La hoja de ruta pedida no existe. 404."""

    def __init__(self) -> None:
        super().__init__("HOJA_NO_ENCONTRADA", "No se encontró la hoja de ruta", status=404)


class HojaYaExiste(ErrorDominio):
    """El repartidor ya tiene hoja en esa fecha (D-05; `hojas_ruta_unica`). `extra.hoja_ruta_id` lleva la
    existente para que la consola la abra. 409."""

    def __init__(self, hoja_ruta_id: uuid.UUID) -> None:
        super().__init__(
            "HOJA_YA_EXISTE",
            "El repartidor ya tiene hoja de ruta en esa fecha",
            extra={"hoja_ruta_id": str(hoja_ruta_id)},
        )


class FechaInvalida(ErrorDominio):
    """La fecha de la hoja es pasada o está más allá de hoy + 7 días en Bogotá (P6 de ADR-029): al crearla, y
    al asignarle bultos o registrar su salida si ya pasó su día (WR-04 de la revisión de 3.1). 422."""

    def __init__(self) -> None:
        super().__init__(
            "FECHA_INVALIDA", "La fecha de la hoja debe estar entre hoy y los próximos 7 días", status=422
        )


class RepartidorSinUsuario(ErrorDominio):
    """El repartidor no existe, está inactivo o no tiene usuario ACTIVO: no podría recibir bultos (Pitfall
    11). 409."""

    def __init__(self) -> None:
        super().__init__(
            "REPARTIDOR_SIN_USUARIO", "El repartidor debe estar activo y tener un usuario activo"
        )


class SinVehiculoPorDefecto(ErrorDominio):
    """Se pidió la hoja sin vehículo y el repartidor no tiene vehículo por defecto (D-14). 409."""

    def __init__(self) -> None:
        super().__init__("SIN_VEHICULO_POR_DEFECTO", "El repartidor no tiene vehículo por defecto; elija uno")


class VehiculoNoApto(ErrorDominio):
    """El vehículo o el conductor no cumplen los requisitos legales en la fecha de la hoja (D-15, PS-06,
    PR-13, PR-14). `extra.motivos` lleva los códigos (SOAT_VENCIDO, LICENCIA_CATEGORIA, ...); la consola los
    traduce. 409."""

    def __init__(self, motivos: Sequence[str]) -> None:
        super().__init__(
            "VEHICULO_NO_APTO",
            "El vehículo o el conductor no cumplen los requisitos legales en la fecha de la hoja",
            extra={"motivos": list(motivos)},
        )


class HojaNoAbierta(ErrorDominio):
    """La operación exige la hoja ABIERTA (cambiar el vehículo, D-06). 409."""

    def __init__(self) -> None:
        super().__init__("HOJA_NO_ABIERTA", "La hoja de ruta ya no está abierta")


class SalidaYaRegistrada(ErrorDominio):
    """La hoja ya tiene la salida registrada (EN_CURSO o CERRADA; D-17). 409."""

    def __init__(self) -> None:
        super().__init__("SALIDA_YA_REGISTRADA", "La salida de esta hoja ya está registrada")


class SalidaSinBultos(ErrorDominio):
    """La salida exige al menos un bulto EN_PODER_REPARTIDOR en la hoja (P3 de ADR-029). 409."""

    def __init__(self) -> None:
        super().__init__("SALIDA_SIN_BULTOS", "El repartidor no ha recibido ningún bulto de esta hoja")


class YaAsignado(ErrorDominio):
    """El bulto ya está asignado en otra hoja (D-12): `extra.hoja_ruta_id` es la hoja actual y `extra.movible`
    dice si se puede mover con confirmación. 409."""

    def __init__(self, hoja_ruta_id: uuid.UUID | None, *, movible: bool) -> None:
        super().__init__(
            "YA_ASIGNADO",
            "El bulto ya está asignado en otra hoja de ruta",
            extra={"hoja_ruta_id": None if hoja_ruta_id is None else str(hoja_ruta_id), "movible": movible},
        )


class NoTransferible(ErrorDominio):
    """El bulto no está en poder de otro repartidor: no se puede recibir por transferencia (D-03, Pitfall 5).
    409."""

    def __init__(self) -> None:
        super().__init__("NO_TRANSFERIBLE", "Este bulto no se puede recibir por transferencia")


class SinHojaHoy(ErrorDominio):
    """El repartidor no tiene hoja de ruta de hoy (Bogotá) sin cerrar (D-03). 409."""

    def __init__(self) -> None:
        super().__init__("SIN_HOJA_HOY", "Pide al coordinador que cree tu hoja de ruta de hoy")


class FechaYSinCerrar(ErrorDominio):
    """`GET /hojas-ruta` con `fecha` y `sin_cerrar=true`: son excluyentes (fase 3.4, Pitfall 5). 422."""

    def __init__(self) -> None:
        super().__init__("FECHA_Y_SIN_CERRAR", "Use fecha o sin_cerrar, no ambos", status=422)


class NoEsDeEstaHoja(ErrorDominio):
    """El bulto no tiene esta hoja vigente (de otra hoja, ya retornado o nunca asignado): no se confirma su
    FALTANTE en esta hoja (fase 3.4, D-11, T-3.4-31). 409."""

    def __init__(self) -> None:
        super().__init__("NO_ES_DE_ESTA_HOJA", "El bulto no está en esta hoja de ruta")


class HojaNoEnCurso(ErrorDominio):
    """La operación del cierre exige la hoja EN_CURSO (el regreso) o con la salida registrada (la
    legalización, D-14: EN_CURSO o CERRADA). 409."""

    def __init__(self) -> None:
        super().__init__("HOJA_NO_EN_CURSO", "La hoja de ruta no está en curso")


class CierreConPendientes(ErrorDominio):
    """El regreso exige ningún bulto sin resolver en la hoja (con el repartidor o en la calle; D-12,
    T-3.4-35). `extra.pendientes` lleva la cantidad. 409."""

    def __init__(self, pendientes: int) -> None:
        super().__init__(
            "CIERRE_CON_PENDIENTES",
            "La hoja tiene bultos sin resolver: retórnelos o confirme el faltante",
            extra={"pendientes": pendientes},
        )


class KmRegresoInvalido(ErrorDominio):
    """El kilometraje del regreso es menor que el de la salida (D-12). 422."""

    def __init__(self) -> None:
        super().__init__(
            "KM_REGRESO_INVALIDO",
            "El kilometraje del regreso no puede ser menor que el de la salida",
            status=422,
        )
