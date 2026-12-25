"""Errores de dominio del módulo envios: códigos estables para la interfaz.

Son subclases de `ErrorDominio`; el manejador de `app.core.errors` ya las convierte en problem+json.
"""

import uuid
from datetime import date

from app.core.errors import ErrorDominio
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento


class TransicionInvalida(ErrorDominio):
    """La matriz no permite el evento desde el estado actual (D-05). 409."""

    def __init__(
        self,
        desde: EstadoOperativo | None,
        tipo: TipoEvento,
        actor: ActorTipo,
        motivo: str | None = None,
    ) -> None:
        origen = desde.value if desde is not None else "(nuevo)"
        detalle = f"Transición inválida: {tipo.value} registrado por {actor.value} desde {origen}"
        if motivo:
            detalle = f"{detalle} ({motivo})"
        super().__init__("TRANSICION_INVALIDA", detalle, status=409)
        self.desde, self.tipo, self.actor = desde, tipo, actor


class EventoIdReutilizado(ErrorDominio):
    """El id del evento ya existe con otro contenido (coherente con IDEMPOTENCY_KEY_REUTILIZADA). 422.

    `diferencias` (D-11 de 1.2): nombres de las columnas y claves del payload que difieren, ordenados y sin
    repetir; nunca valores. Vacía si no se pudo comparar (el id es de otra cuenta).
    """

    def __init__(self, evento_id: uuid.UUID, diferencias: list[str] | None = None) -> None:
        super().__init__(
            "EVENTO_ID_REUTILIZADO",
            f"El evento {evento_id} ya fue registrado con otro contenido",
            status=422,
        )
        self.evento_id = evento_id
        self.diferencias = sorted(set(diferencias or []))


class EnvioNoEncontrado(ErrorDominio):
    """El envío no existe o no es visible en el contexto actual. 404."""

    def __init__(self, envio_id: uuid.UUID) -> None:
        super().__init__("ENVIO_NO_ENCONTRADO", f"No se encontró el envío {envio_id}", status=404)


class CadenaNoDerivable(ErrorDominio):
    """Los eventos guardados del envío no se pueden re-derivar para la cadena de custodia (D-14). 409.

    No debería pasar (la proyección sale de la misma función); el mensaje no lleva valores.
    """

    def __init__(self) -> None:
        super().__init__(
            "CADENA_NO_DERIVABLE",
            "La cadena de custodia del envío no se puede derivar de sus eventos",
            status=409,
        )


class CorreccionSinPermiso(ErrorDominio):
    """El usuario no tiene un rol que pueda registrar correcciones. 403."""

    def __init__(self) -> None:
        super().__init__("CORRECCION_SIN_PERMISO", "Su rol no puede registrar correcciones", status=403)


class EventoSinPermiso(ErrorDominio):
    """El actor no tiene un rol con el permiso que exige el tipo de evento (D-06, ADR-023). 403.

    El mensaje no lleva valores; el tipo queda en el atributo para el registro.
    """

    def __init__(self, tipo: TipoEvento) -> None:
        super().__init__("EVENTO_SIN_PERMISO", "Su rol no puede registrar este tipo de evento", status=403)
        self.tipo = tipo


class CustodioInvalido(ErrorDominio):
    """El custodio que deja el evento no es válido: el repartidor no es el actor, o no existe o no está activo
    (D-11, D-12). 422. `detalle` explica la regla sin valores."""

    def __init__(self, detalle: str) -> None:
        super().__init__("CUSTODIO_INVALIDO", detalle, status=422)


class BultoNoEncontrado(ErrorDominio):
    """El `bulto_id` del evento no pertenece al envío (D-01). 422."""

    def __init__(self) -> None:
        super().__init__("BULTO_NO_ENCONTRADO", "El bulto indicado no pertenece al envío", status=422)


class CorreccionInvalida(ErrorDominio):
    """El payload de la CORRECCION está incompleto o mal formado (D-09). 422."""

    def __init__(self, detalle: str) -> None:
        super().__init__("CORRECCION_INVALIDA", detalle, status=422)


class PayloadInvalido(ErrorDominio):
    """Un campo del payload del evento está mal formado (por ejemplo, custodia_id no es un UUID). 422."""

    def __init__(self, detalle: str) -> None:
        super().__init__("PAYLOAD_INVALIDO", detalle, status=422)


class ReglasContratoInvalidas(ErrorDominio):
    """Las reglas del contrato vigente están mal tipadas (plazo, corte o evento facturable). 409.

    La solicitud es válida; lo que impide registrarla es la configuración actual del contrato, que debe
    corregir un coordinador. Por eso es 409 (como TRANSICION_INVALIDA) y no 422 ni 500.
    """

    def __init__(self, detalle: str) -> None:
        super().__init__(
            "REGLAS_CONTRATO_INVALIDAS", f"Reglas del contrato vigente inválidas: {detalle}", status=409
        )


class ReferenciaInvalida(ErrorDominio):
    """La referencia escaneada está vacía o excede la longitud máxima (D-08). 422."""

    def __init__(self, maximo: int) -> None:
        super().__init__(
            "REFERENCIA_INVALIDA", f"La referencia debe tener entre 1 y {maximo} caracteres", status=422
        )


class CodigoDeOtroEnvio(ErrorDominio):
    """Al crear un envío, su referencia externa ya pertenece a otro envío de la cuenta. 409.

    La solicitud está bien formada; choca con datos existentes (unicidad por cuenta), por eso 409 y no 422.
    """

    def __init__(self) -> None:
        super().__init__(
            "CODIGO_DE_OTRO_ENVIO",
            "La referencia del envío nuevo ya pertenece a otro envío de la cuenta",
            status=409,
        )


class ReferenciaNoEncontrada(ErrorDominio):
    """Ningún envío visible coincide con la referencia escaneada (D-08). 404."""

    def __init__(self) -> None:
        super().__init__("REFERENCIA_NO_ENCONTRADA", "No hay envíos con esa referencia.", status=404)


class ExportacionDemasiadoGrande(ErrorDominio):
    """La exportación supera el tope de filas del .xlsx (T-01.3-24): hay que filtrar. 422."""

    def __init__(self) -> None:
        super().__init__(
            "EXPORTACION_DEMASIADO_GRANDE",
            "La exportación tiene demasiadas filas: filtre por fechas o por tipo",
            status=422,
        )


class CuentaInactiva(ErrorDominio):
    """La cuenta está INACTIVA: no importa ni crea envíos nuevos (D-11). 409.

    Lo que ya está en operación sigue. El mensaje no lleva valores (ni nombre ni id de la cuenta).
    """

    def __init__(self) -> None:
        super().__init__(
            "CUENTA_INACTIVA", "La cuenta está inactiva: no admite importaciones ni envíos nuevos", status=409
        )


# --- payloads de bodega e invariante de zona (fase 2.5, ADR-028 §1, §3) ------------------------------
# Mensajes sin valores: ni el uuid de la zona ni el código del motivo recibidos (T-2.5-22).


class ZonaInvalida(ErrorDominio):
    """Falta la zona o no es una zona activa del catálogo (D-01, D-06, D-17). 422."""

    def __init__(self) -> None:
        super().__init__("ZONA_INVALIDA", "La zona debe ser una zona activa del catálogo", status=422)


class ZonaDistinta(ErrorDominio):
    """El envío ya tiene otra zona: solo una CORRECCION la cambia (D-01, ADR-028 §1). 409."""

    def __init__(self) -> None:
        super().__init__(
            "ZONA_DISTINTA",
            "El envío ya está clasificado en otra zona; para cambiarla se registra una corrección",
            status=409,
        )


class ZonaRequerida(ErrorDominio):
    """Un bulto quedaría DISPONIBLE_ASIGNACION en un envío sin zona (D-17, invariante de ADR-028 §1). 422."""

    def __init__(self) -> None:
        super().__init__(
            "ZONA_REQUERIDA",
            "El envío no tiene zona: indique la zona para dejarlo disponible para asignación",
            status=422,
        )


class DiferenciaSinConfirmar(ErrorDominio):
    """Clasificar un bulto con diferencia de recepción exige `confirma_diferencia = true` (D-05). 409."""

    def __init__(self) -> None:
        super().__init__(
            "DIFERENCIA_SIN_CONFIRMAR",
            "El bulto tiene una diferencia de recepción: confirme que la acepta para clasificarlo",
            status=409,
        )


class MotivoInvalido(ErrorDominio):
    """El motivo de bloqueo falta o no es un motivo activo del catálogo (D-16). 422."""

    def __init__(self) -> None:
        super().__init__(
            "MOTIVO_INVALIDO", "El motivo debe ser un motivo de bloqueo activo del catálogo", status=422
        )


# --- payloads de los eventos de ruta (fase 3.1, ADR-029 §3) -----------------------------------------
# Mensajes sin valores: ni la hoja, ni el vehículo, ni el repartidor recibidos (T-3.1-25).


class HojaInvalida(ErrorDominio):
    """La hoja de ruta, el vehículo, el repartidor o el custodio anterior del payload no corresponden a la
    hoja o al bulto; o el origen del bulto no admite hoja (ADR-029 §3, D-17). 422."""

    def __init__(
        self, detalle: str = "La hoja de ruta del evento no corresponde a la hoja ni al bulto"
    ) -> None:
        super().__init__("HOJA_INVALIDA", detalle, status=422)


class HojaDeOtroRepartidor(ErrorDominio):
    """La hoja del evento es de otro repartidor: solo el de la hoja recibe o se transfiere el bulto
    (ADR-029 §3, Pitfall 12). 409."""

    def __init__(self) -> None:
        super().__init__(
            "HOJA_DE_OTRO_REPARTIDOR",
            "La hoja de ruta es de otro repartidor: solo su repartidor puede recibir o transferirse el bulto",
            status=409,
        )


class HojaCerrada(ErrorDominio):
    """La hoja de ruta ya está CERRADA: no admite asignaciones ni transferencias (ADR-029 §3, §5). 409."""

    def __init__(self) -> None:
        super().__init__("HOJA_CERRADA", "La hoja de ruta está cerrada: no admite más bultos", status=409)


class HojaSinSalida(ErrorDominio):
    """La hoja vigente del bulto sigue ABIERTA: sin la salida que registra bodega (aptitud del vehículo y del
    conductor, ADR-029 §3) no se inicia ruta ni se entrega (D-02 de 3.3). 409."""

    def __init__(self) -> None:
        super().__init__("HOJA_SIN_SALIDA", "Falta que bodega registre la salida", status=409)


class NoLoTienes(ErrorDominio):
    """El bulto no está bajo la custodia del repartidor que registra el evento (D-02 de 3.3, ADR-031). 409."""

    def __init__(self) -> None:
        super().__init__("NO_LO_TIENES", "El bulto no está en tu poder", status=409)


# --- novedades y política de intentos (fase 3.4, ADR-033) -------------------------------------------
# Mensajes sin valores: ni la fecha ni el envío recibidos (T-3.1-25, T-3.4-18).


class IntentosAgotados(ErrorDominio):
    """El envío ya usó los intentos del contrato o su ventana pasó: no se asigna a una hoja hasta que el
    coordinador autorice un intento extra (D-06, ADR-033 §6). En toda puerta (asignar y mover). 409."""

    def __init__(self) -> None:
        super().__init__(
            "INTENTOS_AGOTADOS",
            "El envío agotó sus intentos de entrega; el coordinador debe decidir",
            status=409,
        )


class EnPoderRepartidor(ErrorDominio):
    """El bulto sigue bajo custodia de un repartidor (p. ej. REPROGRAMADO con él): no se asigna a otra hoja
    sin antes escanear su retorno a bodega (RETORNO_BODEGA en el cierre de ruta). Ningún bulto pasa de una
    hoja a otra sin volver (D-10, D-11; CR-02 de la revisión de 3.4, enmienda de ADR-033). 409."""

    def __init__(self) -> None:
        super().__init__(
            "EN_PODER_REPARTIDOR",
            "El bulto sigue en poder del repartidor: primero escanee su retorno a bodega",
            status=409,
        )


class PorDevolver(ErrorDominio):
    """El coordinador decidió devolver el envío: no se asigna a una hoja ni se decide otra cosa sobre su
    novedad hasta que cancele la devolución (D-01 de 4.1, ADR-035 §3). En toda puerta. 409."""

    def __init__(self) -> None:
        super().__init__(
            "POR_DEVOLVER",
            "El envío está por devolver: no se asigna a una hoja de ruta",
            status=409,
        )


class FechaAcordadaInvalida(ErrorDominio):
    """La fecha acordada no es una fecha YYYY-MM-DD entre el día del hecho (Bogotá) y los 7 días siguientes
    (D-08, A6). 422."""

    def __init__(self) -> None:
        super().__init__(
            "FECHA_ACORDADA_INVALIDA",
            "La fecha acordada debe estar entre hoy y los próximos 7 días",
            status=422,
        )


class FechaFueraDeVentana(ErrorDominio):
    """La fecha acordada cae en un día en que el envío tendría los intentos agotados (fuera de la ventana del
    contrato o sin intentos disponibles, sin un intento extra sin usar): asignarlo ese día lo rechazaría
    (WR-03 de la revisión de 3.4; D-07, ADR-033 §4). `extra.ventana_vence` lleva el último día de la ventana
    (o null). 422."""

    def __init__(self, ventana_vence: date | None) -> None:
        super().__init__(
            "FECHA_FUERA_DE_VENTANA",
            "La fecha acordada queda fuera de la ventana de intentos del contrato",
            status=422,
            extra={"ventana_vence": None if ventana_vence is None else ventana_vence.isoformat()},
        )
