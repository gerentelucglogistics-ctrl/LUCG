"""registrar_evento: único escritor de eventos y de la proyección (regla 3; D-01, D-03..D-07, D-11, D-12).

Contrato de transacción: todo ocurre dentro de la transacción de la sesión recibida; no hace commit propio.
La sesión trae el contexto RLS (`app.set_contexto`); sin contexto interno el envío no es visible para
`FOR UPDATE` y el resultado es EnvioNoEncontrado (404); un evento de actor USUARIO con contexto no interno
(p. ej. de cuenta) es EventoSinPermiso (403) antes de tocar nada (WR-03: la RLS no lo dejaría escribir).

Orden (RESEARCH, Patrón 4):
1. Sin `envio_id` ni `envio_nuevo` → PayloadInvalido; `bulto_id` con `envio_nuevo` → PayloadInvalido (el
   primer evento crea todos los bultos). Los eventos por bulto se admiten (D-01 de 2.2; D-06 de 1.1
   enmendada por ADR-023).
   Permiso del actor (D-06 de 2.2, ADR-023) ANTES de la idempotencia: todo evento de actor USUARIO exige
   `actor_id` (CORRECCION → CorreccionInvalida; el resto → PayloadInvalido); el actor se lee con
   `app.usuario_sesion` (no del contexto): debe existir, estar ACTIVO, si no es de LUCG (externo, D-08)
   tener su cuenta ACTIVA, ser el usuario de la sesión si la sesión trae uno y tener entre los permisos de
   sus roles el `PERMISO_EVENTO` del tipo; si no, EventoSinPermiso (403; CorreccionSinPermiso para
   CORRECCION). Así reenviar el evento de otro sin permiso es 403 y no duplicado. CONECTOR y SISTEMA no
   pasan por roles. SINIESTRO de usuario exige `valor_cobrado` y `soporte` (D-09). `corrige_evento_id` ya
   llega normalizado por `EventoNuevo`.
2. Idempotencia temprana (D-11): si el id ya existe, duplicado o EventoIdReutilizado ANTES de crear o validar
   nada, así un reenvío nunca crea un envío ni falla como transición inválida.
3. En un SAVEPOINT (cualquier error lo revierte: no queda envío, bulto, referencia ni evento; D-05):
   creación serializada por `pg_advisory_xact_lock` (cuenta, tipo y valor de la primera referencia), bloqueo
   `FOR UPDATE` del envío (D-04; único candado: los bultos solo se escriben con él tomado), lectura de sus
   bultos en orden (codigo, id), idempotencia otra vez (red ante carreras), reglas del contrato vigente,
   un actor externo (todo `org_tipo` distinto de `lucg`) solo sobre envíos de su cuenta (EventoSinPermiso,
   D-08),
   `aplicar_envio` (un `bulto_id` ajeno al envío → BultoNoEncontrado; D-01, D-03), payloads de bodega e
   invariante de zona (`_validar_bodega`, fase 2.5, ADR-028 §3), verificación de cada
   custodio que el evento fija (bodega activa del catálogo o repartidor ACTIVO con ficha activa, aunque el
   custodio no cambie; CustodioInvalido, D-11, D-12), responsables del FALTANTE en `_servidor` (D-13),
   INSERT del evento con
   su `bulto_id` y UPDATE del envío con el estado y la custodia agregados y de cada bulto cuyo estado o
   custodia cambió (D-05), anunciando el evento en `app.evento_en_curso` (D-02) y limpiándolo al terminar.
   Enseguida, el precio (`precios.al_registrar`, fase 5.1, ADR-040): su fila nace con el envío.
   CORRECCION: payload validado (`leer_correccion`), el evento corregido debe ser del mismo envío
   (CorreccionInvalida) y una fila en `app.auditoria` con el actor, la proyección agregada antes y después,
   el motivo y el enlace al evento (`evento_id`, `corrige_evento_id` y, si es por bulto, `bulto_id` en
   `valor_nuevo`).
4. Carreras: si el id aparece con el envío bloqueado o el INSERT choca con la PK de eventos, el savepoint se
   revierte (no queda el envío recién creado) y se resuelve como en el paso 2; si el id no es visible (otra
   cuenta), EventoIdReutilizado. Si al crear el envío una referencia externa ya es de otro envío de la
   cuenta (unicidad por cuenta), CodigoDeOtroEnvio (409); se detecta por la restricción, sin consulta previa,
   así no hay ventana de carrera ni depende de lo que la RLS deje ver. Los códigos de bulto son únicos por
   envío (0018, ADR-026): repetir uno de otro envío de la cuenta se admite.
   Crear un envío de una cuenta INACTIVA → CuentaInactiva (409, D-11 de 2.1); los eventos sobre envíos
   existentes de esa cuenta siguen.

Decisiones:
- `hora_servidor` = greatest(clock_timestamp(), última del envío + 1 µs), calculada con el envío bloqueado:
  estrictamente creciente por envío aunque haya varios eventos en una transacción (D-03, Pitfall 2).
- Contrato vigente: el de la fecha de Bogotá del registro para `evento_facturable`; para `fecha_limite`, el
  vigente el día de llegada en Bogotá (D-09 de 2.1, Pitfall 4): para RECEPCION_ESCANEO la `hora_servidor`
  (`LLEGADA_CON_HORA_DEL_SERVIDOR`, D-06 de 2.3.1); para IMILE_LLEGADA el Scan Time (`hora_dispositivo`) o,
  si falta o el servidor la descartó (hora efectiva, D-17 de 3.3), la `hora_servidor`. El evento guarda las
  dos horas (regla 7). Sin contrato ese día, el vigente
  hoy (pregunta 7 de RESEARCH, ADR-021). Un contrato nuevo o cerrado después nunca mueve una `fecha_limite`
  ya fijada: no se recalcula. Reglas mal tipadas (las rechaza `calcular_fecha_limite` o `evento_facturable`
  fuera del catálogo) → ReglasContratoInvalidas (409): la solicitud es válida y lo que falla es la
  configuración del contrato; nunca un 500.
- `fecha_limite` se fija cuando la llegada fija el plazo (`AplicacionEnvio.completa_llegada`):
  IMILE_LLEGADA crea el envío (A6) o completa una entrega sin llegada (D-09 de 1.2), o es la primera
  RECEPCION_ESCANEO del envío (D-14 de 2.3; las siguientes no la mueven); desde la hora de llegada de arriba
  (la del servidor en la recepción por escaneo). Un reingreso no la mueve.
  Ninguna condición depende del nombre de la cuenta (D-07 de 0.4).
- Lo que agrega el servidor al payload va bajo `_servidor` y no participa en la comparación de idempotencia
  (Pitfall 4); tampoco `hora_servidor` ni la trazabilidad `_origen` (D-12 de 1.2: gana la primera versión).
  El payload se compara clave por clave en Postgres (los números se normalizan) y, si llega `envio_nuevo`, su
  primera referencia debe ser del envío del evento guardado. Lo que difiere viaja en
  `EventoIdReutilizado.diferencias` (D-11 de 1.2), solo nombres, nunca valores. Un evento del conector
  guardado sin `ubicacion_id` (antes de 0014) se compara como si fuera la bodega principal (D-15 de 2.2).
- `EventoRegistrado.envio_creado` (D-06 de 1.2): True solo si este registro creó el envío.
- Anotaciones del servidor (D-15 de 3.2, ADR-030 §4): `anotaciones` es un kwarg del servidor (nunca del
  cliente, que no puede mandar `_servidor`) con la lista cerrada `ANOTACIONES_SERVIDOR`; se validan antes del
  permiso (PayloadInvalido, sin valores en el mensaje) y se mezclan en `_servidor` junto a `conflicto` y
  `responsables`. La columna `hora_dispositivo` conserva siempre la del teléfono (regla 7): la marca
  `hora_dispositivo_descartada` va aparte. Como `_servidor` no participa en la idempotencia, un reenvío con
  otras anotaciones o sin ellas es duplicado y gana la primera versión. La presencia de `_servidor` ya no
  significa conflicto: las consultas que excluyen conflictos miran la clave `conflicto`.
"""

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Final

from sqlalchemy import RowMapping, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.permisos import permisos_de
from app.modules.envios.derivacion import (
    EVENTO_FACTURABLE_DEFECTO,
    AplicacionEnvio,
    EstadoBulto,
    EventoAplicable,
    Proyeccion,
    ProyeccionEnvio,
    aplicar_envio,
    inicial,
    inicial_envio,
    leer_correccion,
)
from app.modules.envios.devolucion import por_devolver
from app.modules.envios.errores import (
    BultoNoEncontrado,
    CodigoDeOtroEnvio,
    CorreccionInvalida,
    CorreccionSinPermiso,
    CuentaInactiva,
    CustodioInvalido,
    DiferenciaSinConfirmar,
    EnPoderRepartidor,
    EnvioNoEncontrado,
    EventoIdReutilizado,
    EventoSinPermiso,
    FechaAcordadaInvalida,
    FechaFueraDeVentana,
    HojaCerrada,
    HojaDeOtroRepartidor,
    HojaInvalida,
    HojaSinSalida,
    IntentosAgotados,
    MotivoInvalido,
    NoLoTienes,
    PayloadInvalido,
    PorDevolver,
    ReglasContratoInvalidas,
    ZonaDistinta,
    ZonaInvalida,
    ZonaRequerida,
)
from app.modules.envios.esquemas import (
    CLAVE_SERVIDOR,
    CLAVES_METADATOS,
    DatosEnvioNuevo,
    EventoNuevo,
    EventoRegistrado,
    cabe_en_utc_y_bogota,
    serializar_json,
)
from app.modules.envios.estados import (
    IGUAL,
    LLEGADA_CON_HORA_DEL_SERVIDOR,
    MATRIZ,
    ActorTipo,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
    devuelto_completo,
)
from app.modules.envios.horas import hora_efectiva
from app.modules.envios.intentos import (
    INTENTO_EXTRA,
    momento_del_dia,
    politica_del_envio,
    validar_fecha_acordada,
)
from app.modules.envios.permisos_evento import PERMISO_EVENTO
from app.modules.envios.plazos import BOGOTA, calcular_fecha_limite
from app.modules.tarifas import precios


@dataclass(frozen=True)
class _EnvioBloqueado:
    id: uuid.UUID
    cuenta_id: uuid.UUID
    proyeccion: ProyeccionEnvio
    #: El precio espera una fecha de aceptación (`precios.al_registrar`).
    precio_abierto: bool


#: Anotaciones que el servidor deja en `_servidor` (D-15 de 3.2, ADR-030 §4): clave → valores admitidos.
ANOTACIONES_SERVIDOR: Final[Mapping[str, frozenset[Any]]] = {
    "hora_dispositivo_descartada": frozenset({"FUTURA", "ANTERIOR_A_ASIGNACION"}),
    "dispositivo_revocado": frozenset({True}),
}


def _devuelto(p: ProyeccionEnvio) -> bool:
    return devuelto_completo([b.estado for b in p.bultos])


def _validar_anotaciones(anotaciones: Mapping[str, Any]) -> None:
    """Lista cerrada de `ANOTACIONES_SERVIDOR`; el mensaje nombra la clave, nunca el valor."""
    for clave, valor in anotaciones.items():
        admitidos = ANOTACIONES_SERVIDOR.get(clave)
        # `type(valor) is bool` evita que 1 pase por True (1 == True y hash(1) == hash(True)).
        if admitidos is None or not any(valor == a and type(valor) is type(a) for a in admitidos):
            raise PayloadInvalido(f"Anotación del servidor no admitida: {clave}")


def registrar_evento(
    s: Session,
    ev: EventoNuevo,
    *,
    envio_nuevo: DatosEnvioNuevo | None = None,
    anotaciones: Mapping[str, Any] | None = None,
) -> EventoRegistrado:
    """Registra un evento y actualiza la proyección del envío y sus bultos en la transacción de `s`.

    `anotaciones` (D-15 de 3.2, ADR-030 §4): marcas del servidor de `ANOTACIONES_SERVIDOR` que van en
    `payload._servidor`; no cambian la idempotencia ni la columna `hora_dispositivo`.
    """
    # Antes de tocar la base: `app.eventos` es inmutable y una hora ilegible ahí no se podría corregir.
    if ev.hora_dispositivo is not None and not cabe_en_utc_y_bogota(ev.hora_dispositivo):
        raise PayloadInvalido("La hora del dispositivo no es válida")
    if ev.envio_id is None and envio_nuevo is None:
        raise PayloadInvalido("El evento necesita envio_id o los datos del envío nuevo")
    if ev.bulto_id is not None and envio_nuevo is not None:
        raise PayloadInvalido("Un evento por bulto va sobre un envío existente, sin datos de envío nuevo")
    if ev.tipo is TipoEvento.INTENTO_PARCIAL and ev.actor_tipo is ActorTipo.USUARIO and ev.bulto_id is None:
        # D-05 de 3.3: la entrega parcial es INTENTO_EXITOSO por bulto (A2). Del servicio, no de la matriz ni
        # de la derivación: re-derivar lo guardado no cambia (WR-02).
        raise PayloadInvalido(
            "INTENTO_PARCIAL exige bulto_id; la entrega parcial se registra con INTENTO_EXITOSO por bulto"
        )
    if ev.actor_tipo is ActorTipo.USUARIO:
        _validar_payload_novedad(ev)  # D-11, D-15, D-16: forma del payload; la fecha, en _registrar
    anotaciones = dict(anotaciones or {})
    _validar_anotaciones(anotaciones)
    actor = _exigir_permiso(s, ev)

    existente = _evento_existente(s, ev.id)
    if existente is not None:
        return _duplicado(s, existente, ev, envio_nuevo)

    try:
        return _registrar(s, ev, envio_nuevo, actor, anotaciones)
    except _YaRegistrado:
        pass
    except IntegrityError as e:
        if _restriccion(e) in _UNICAS_DE_CODIGO:
            raise CodigoDeOtroEnvio() from None
        if _restriccion(e) != _PK_EVENTOS:
            raise
    # Carrera: otra transacción registró el id entre la idempotencia temprana y el INSERT. El savepoint ya
    # se revirtió (no queda el envío que se hubiera creado); se resuelve como reenvío con lo guardado.
    existente = _evento_existente(s, ev.id)
    if existente is None:  # el id existe pero la RLS no lo deja ver: es de otra cuenta
        raise EventoIdReutilizado(ev.id)
    return _duplicado(s, existente, ev, envio_nuevo)


class _YaRegistrado(Exception):
    """Interna: el id del evento apareció con el envío bloqueado; revierte el savepoint al propagarse."""


_PK_EVENTOS = "eventos_pkey"
# Unicidad por cuenta de las referencias externas: chocar al crear el envío es un error de dominio.
# Los códigos de bulto son únicos por envío (0018, ADR-026); Pydantic ya rechaza códigos repetidos
# dentro del envío.
_UNICAS_DE_CODIGO = frozenset({"referencias_externas_cuenta_id_tipo_valor_key"})


def _restriccion(e: IntegrityError) -> str | None:
    diag = getattr(e.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


def _registrar(
    s: Session,
    ev: EventoNuevo,
    envio_nuevo: DatosEnvioNuevo | None,
    actor: "_Actor | None",
    anotaciones: Mapping[str, Any],
) -> EventoRegistrado:
    """Paso 3: todo en un SAVEPOINT; cualquier excepción (incluida _YaRegistrado) lo revierte (D-05)."""
    with s.begin_nested():
        if envio_nuevo is not None and _ajena(actor, envio_nuevo.cuenta_id):
            raise EventoSinPermiso(ev.tipo)  # D-08 antes de crear: no revela el estado de otra cuenta (IN-05)
        envio_id, envio_creado = (
            _resolver_o_crear(s, ev, envio_nuevo) if envio_nuevo is not None else (ev.envio_id, False)
        )
        assert envio_id is not None  # garantizado por la validación de registrar_evento
        envio = _bloquear(s, envio_id)
        if _evento_existente(s, ev.id) is not None:  # con el envío bloqueado: otra transacción pudo ganarnos
            raise _YaRegistrado()
        if _ajena(actor, envio.cuenta_id):
            raise EventoSinPermiso(ev.tipo)  # D-08: un externo (todo lo que no es lucg) solo en su cuenta
        if ev.bulto_id is not None and all(b.id != ev.bulto_id for b in envio.proyeccion.bultos):
            raise BultoNoEncontrado()  # de otro envío, de otra cuenta o inexistente (D-01, T-2.2-21)

        reglas = reglas_vigentes(s, envio.cuenta_id)
        hora = _hora_servidor(s, envio.id)
        # Día de Bogotá del hecho (hora efectiva, D-17 de 3.3): el de la fecha acordada (D-08, A6).
        hecho = hora_efectiva(ev.hora_dispositivo, hora, {CLAVE_SERVIDOR: anotaciones}) or hora
        dia_del_hecho = hecho.astimezone(BOGOTA).date()
        motivo = _validar_correccion(s, ev, envio.id)
        resultado = aplicar_envio(
            envio.proyeccion, _aplicable(ev, hora), evento_facturable=_facturable(reglas)
        )
        _validar_bodega(s, ev, envio, resultado)  # después de la matriz y antes del custodio (ADR-028 §3)
        # Después de bodega y antes del custodio (ADR-029 §3).
        _validar_rutas(s, ev, envio, resultado, _Contexto(actor, hora, dia_del_hecho))
        if ev.tipo in _CON_FECHA_ACORDADA and "fecha_acordada" in ev.payload:
            # A6 (el rango) y WR-03 de la revisión de 3.4: la política no la bloquearía ese día.
            fecha = validar_fecha_acordada(ev.payload["fecha_acordada"], dia_del_hecho=dia_del_hecho)
            _exigir_fecha_en_ventana(s, envio.id, fecha, hecho)
        nueva = resultado.proyeccion
        estado = nueva.estado
        assert estado is not None  # aplicar_envio siempre deja un estado o lanza
        # La llegada fija el plazo al crear el envío, al completar una entrega sin llegada (D-09 de 1.2) o en
        # la primera recepción por escaneo (D-14 de 2.3),
        # con las reglas del contrato vigente el día de llegada en Bogotá (D-09 de 2.1, Pitfall 4).
        # La recepción por escaneo llega a la hora del servidor (D-06 de 2.3.1): el reloj de bodega no
        # mueve el plazo ni elige contrato; IMILE_LLEGADA conserva su Scan Time.
        # D-17 (ADR-030 §4): si el servidor descartó la hora del teléfono (`hora_dispositivo_descartada` en
        # `anotaciones`), la llegada es la hora efectiva, es decir la del servidor.
        fecha_limite = None
        fecha_llegada = None
        if resultado.completa_llegada:
            efectiva = hora_efectiva(ev.hora_dispositivo, hora, {CLAVE_SERVIDOR: anotaciones})
            llegada = hora if ev.tipo in LLEGADA_CON_HORA_DEL_SERVIDOR else (efectiva or hora)
            fecha_llegada = llegada.astimezone(BOGOTA).date()
            reglas_llegada = reglas_vigentes(s, envio.cuenta_id, en=fecha_llegada, o_hoy=True)
            fecha_limite = _fecha_limite(llegada, reglas_llegada)

        _verificar_custodios(s, ev, resultado)
        payload = dict(ev.payload)
        servidor: dict[str, Any] = {}
        if resultado.conflicto is not None:
            servidor = {"conflicto": resultado.conflicto, "estado_actual": estado.value}
        if ev.tipo is TipoEvento.FALTANTE:
            servidor["responsables"] = _responsables(resultado)
        servidor.update(anotaciones)  # D-15 de 3.2: claves ajenas a conflicto y responsables (lista cerrada)
        if servidor:
            payload[CLAVE_SERVIDOR] = servidor
        _insertar_evento(s, ev, envio, hora, payload)
        _actualizar_proyeccion(s, envio, nueva, fecha_limite, ev.id)
        # D-06 y D-21 de 5.1: el día de la llegada o, sin ella, el del hecho terminal, provisional. Nunca
        # después del día de registro (T-5.1-12).
        terminal = fecha_llegada is None and precios.es_hecho_terminal(envio.proyeccion.estado, estado)
        aceptado = dia_del_hecho if terminal else fecha_llegada
        precios.al_registrar(
            s,
            envio_id=envio.id,
            cuenta_id=envio.cuenta_id,
            creado=envio_creado,
            abierto=envio.precio_abierto,
            aceptado=aceptado and min(aceptado, hora.astimezone(BOGOTA).date()),
            provisional=terminal,
            zona_cambio=nueva.zona_id != envio.proyeccion.zona_id,
            deja_devuelto=_devuelto(envio.proyeccion) and not _devuelto(nueva),
            actor_id=ev.actor_id,
        )
        if motivo is not None:  # la auditoría va después del INSERT del evento
            _auditar_correccion(s, ev, envio, nueva, motivo)

    return EventoRegistrado(
        evento_id=ev.id,
        envio_id=envio.id,
        hora_servidor=hora,
        duplicado=False,
        envio_creado=envio_creado,
        conflicto=resultado.conflicto,
        estado_operativo=estado,
        marcas=sorted(nueva.marcas),
    )


# --- permiso del actor (D-06, D-08, D-09 de 2.2) ---------------------------------------------------


@dataclass(frozen=True)
class _Actor:
    """Organización del actor USUARIO ya autorizado: la cuenta acota a los externos (D-08)."""

    org_tipo: str
    cuenta_id: uuid.UUID | None
    roles: frozenset[str] = frozenset()


def _ajena(actor: _Actor | None, cuenta_id: uuid.UUID) -> bool:
    """D-08: el actor es externo (todo `org_tipo` distinto de `lucg`) y la cuenta no es la suya."""
    return actor is not None and actor.org_tipo != "lucg" and actor.cuenta_id != cuenta_id


def _exigir_permiso(s: Session, ev: EventoNuevo) -> _Actor | None:
    """D-06: el actor USUARIO, leído de `app.usuario_sesion` (no del contexto), puede registrar el tipo.

    None para CONECTOR y SISTEMA (no tienen roles). Va antes de la idempotencia (D-10 de 1.1).
    """
    if ev.actor_tipo is not ActorTipo.USUARIO:
        return None
    if ev.actor_id is None:
        if ev.tipo is TipoEvento.CORRECCION:
            raise CorreccionInvalida("La corrección exige actor_id (quien la registra)")
        raise PayloadInvalido("Un evento de usuario exige actor_id (quien lo registra)")
    fila = (
        s.execute(
            text("select org_tipo, cuenta_id, roles, estado, estado_cuenta from app.usuario_sesion(:u)"),
            {"u": ev.actor_id},
        )
        .mappings()
        .one_or_none()
    )
    en_sesion, interno = s.execute(text("select app.usuario_id(), coalesce(app.es_interno(), false)")).one()
    # Los tipos solo de CONECTOR o SISTEMA (IMILE_*, CARGO_GENERADO) no tienen permiso: ningún usuario.
    permiso = PERMISO_EVENTO.get(ev.tipo)
    if (
        # WR-03: con un contexto de cuenta la RLS no deja escribir eventos ni envíos (solo `interno_inserta`)
        # y el envío no se bloquea; antes que un 404 o un 500 de la base, 403. D-08 para externos necesita,
        # hasta la fase 5.2, un endpoint que registre con contexto interno (riesgos-abiertos.md).
        not interno
        or fila is None
        or fila["estado"] != "ACTIVO"
        # D-08, cerrado por defecto (WR-04): todo actor que no es de LUCG es externo y su cuenta debe estar
        # ACTIVA, aunque el contexto sea de sistema (worker, CLI).
        or (fila["org_tipo"] != "lucg" and fila["estado_cuenta"] != "ACTIVA")
        or (en_sesion is not None and en_sesion != ev.actor_id)
        or permiso is None
        or permiso not in permisos_de(fila["roles"] or ())
    ):
        raise CorreccionSinPermiso() if ev.tipo is TipoEvento.CORRECCION else EventoSinPermiso(ev.tipo)
    if ev.tipo is TipoEvento.SINIESTRO:
        _validar_siniestro(ev.payload)
    cuenta = fila["cuenta_id"]
    return _Actor(
        fila["org_tipo"], None if cuenta is None else uuid.UUID(str(cuenta)), frozenset(fila["roles"] or ())
    )


def _validar_siniestro(payload: Mapping[str, Any]) -> None:
    """D-09: valor cobrado (texto decimal ≥ 0) y soporte (texto no vacío). Mensajes sin valores.

    Es del servicio y no de la derivación: re-derivar eventos guardados no la vuelve a exigir.
    """
    valor = payload.get("valor_cobrado")
    try:
        cobrado = Decimal(valor) if isinstance(valor, str) else None
    except ArithmeticError:
        cobrado = None
    if cobrado is None or not cobrado.is_finite() or cobrado < 0:
        raise PayloadInvalido("El siniestro exige valor_cobrado: un decimal mayor o igual a cero, en texto")
    soporte = payload.get("soporte")
    if not isinstance(soporte, str) or not soporte.strip():
        raise PayloadInvalido("El siniestro exige soporte (texto no vacío)")


# --- payloads de faltante y decisión (fase 3.4, ADR-033 §7-8) ----------------------------------------

#: Largo máximo de la observación del FALTANTE y del motivo del intento extra (D-11, D-16).
MAX_TEXTO_NOVEDAD: Final = 500
#: Decisiones del coordinador o de bodega sobre una novedad (D-15, D-16, ADR-033 §7).
DECISIONES_NOVEDAD: Final = frozenset({"REINTENTAR", INTENTO_EXTRA, "REPROGRAMAR"})


def _texto_corto(valor: Any) -> bool:
    return _con_texto(valor) and len(valor) <= MAX_TEXTO_NOVEDAD


def _validar_payload_novedad(ev: EventoNuevo) -> None:
    """Forma del payload de FALTANTE y NOVEDAD_DECISION de USUARIO (antes de la matriz, como INTENTO_PARCIAL).
    Del servicio, no de la derivación: re-derivar lo guardado no lo exige (WR-02). Mensajes sin valores.

    - FALTANTE (D-11): `observacion` no vacía (≤ 500); los responsables siguen en `_servidor` (2.2).
    - NOVEDAD_DECISION (D-15, D-16): `decision` ∈ DECISIONES_NOVEDAD; INTENTO_EXTRA exige `motivo` (≤ 500);
      REPROGRAMAR exige `fecha_acordada` (FechaAcordadaInvalida). El rango de la fecha se valida en
      `_registrar`, con el día del hecho.
    """
    payload = ev.payload
    if ev.tipo is TipoEvento.FALTANTE and not _texto_corto(payload.get("observacion")):
        raise PayloadInvalido("El faltante exige una observación de hasta 500 caracteres")
    if ev.tipo is not TipoEvento.NOVEDAD_DECISION:
        return
    decision = payload.get("decision")
    if decision not in DECISIONES_NOVEDAD:
        raise PayloadInvalido("La decisión debe ser REINTENTAR, INTENTO_EXTRA o REPROGRAMAR")
    if decision == INTENTO_EXTRA and not _texto_corto(payload.get("motivo")):
        raise PayloadInvalido("El intento extra exige un motivo de hasta 500 caracteres")
    if decision == "REPROGRAMAR" and payload.get("fecha_acordada") is None:
        raise FechaAcordadaInvalida()


#: Eventos que pueden traer la fecha acordada con el destinatario (D-08, ADR-033 §4 y §7).
_CON_FECHA_ACORDADA = frozenset({TipoEvento.REPROGRAMADO, TipoEvento.NOVEDAD_DECISION})


def _exigir_fecha_en_ventana(s: Session, envio_id: uuid.UUID, fecha: date, hecho: datetime) -> None:
    """WR-03 de la revisión de 3.4: una fecha acordada que la política de intentos bloquearía (fuera de la
    ventana o sin intentos, salvo un intento extra sin usar) se rechaza al registrarla, en toda puerta
    (decisión de la consola, REPROGRAMADO de la cola o del coordinador), no después en la asignación. La
    política se evalúa como la evaluará la asignación de una hoja de ese día (`momento_del_dia`, CR-01)."""
    p = politica_del_envio(s, envio_id, momento_del_dia(fecha, hecho))
    if p.agotado:
        raise FechaFueraDeVentana(p.ventana_vence)


# --- payloads de bodega e invariante de zona (fase 2.5, ADR-028 §1, §3) ---------------------------

_ZONA_ACTIVA = text("select exists (select 1 from app.zonas where id = :z and activo)")
_MOTIVO_ACTIVO = text("select exists (select 1 from app.motivos_bloqueo where codigo = :m and activo)")
#: Eventos que pueden traer `zona_id` opcional (CLASIFICADO la exige siempre).
_ZONA_OPCIONAL = frozenset({TipoEvento.DESBLOQUEADO, TipoEvento.CORRECCION})


def _validar_bodega(s: Session, ev: EventoNuevo, envio: _EnvioBloqueado, resultado: AplicacionEnvio) -> None:
    """Payloads de bodega (fase 2.5, ADR-028 §3). Del servicio y no de la derivación: re-derivar no los
    exige (WR-02).

    - Zona: CLASIFICADO la exige; DESBLOQUEADO y CORRECCION, si la traen. Debe ser una zona activa
      (ZonaInvalida, 422). CLASIFICADO y DESBLOQUEADO no cambian la zona de un envío que ya la tiene
      (ZonaDistinta, 409): eso es de la CORRECCION (D-06).
    - CLASIFICADO de un bulto en CON_DIFERENCIA_RECEPCION: `confirma_diferencia` exactamente `true` (D-05,
      DiferenciaSinConfirmar 409); solo cuenta el bulto que el evento clasifica (P3 de ADR-028).
    - BLOQUEADO: `motivo` activo de `motivos_bloqueo` (MotivoInvalido, 422) y `observacion` con OTRO;
      DESBLOQUEADO: `observacion` (PayloadInvalido, 422; D-16).
    - Invariante (D-17): salvo CORRECCION (no se revalida, D-09 de 1.1), ningún evento deja un bulto en
      DISPONIBLE_ASIGNACION de un envío sin zona (ZonaRequerida, 422).
    Mensajes sin el uuid ni el código recibidos (T-2.5-22).
    """
    tipo, payload = ev.tipo, ev.payload
    pedida = payload.get("zona_id")
    if tipo is TipoEvento.CLASIFICADO or (tipo in _ZONA_OPCIONAL and pedida is not None):
        zona = _zona_activa(s, pedida)
        if tipo is not TipoEvento.CORRECCION and envio.proyeccion.zona_id not in (None, zona):
            raise ZonaDistinta()
    if tipo is TipoEvento.CLASIFICADO and payload.get("confirma_diferencia") is not True:
        if any(
            resultado.previos[i].estado is EstadoOperativo.CON_DIFERENCIA_RECEPCION
            for i in resultado.afectados
        ):
            raise DiferenciaSinConfirmar()
    if tipo is TipoEvento.BLOQUEADO:
        motivo = payload.get("motivo")
        if not isinstance(motivo, str) or not s.execute(_MOTIVO_ACTIVO, {"m": motivo}).scalar_one():
            raise MotivoInvalido()
        if motivo == "OTRO" and not _con_texto(payload.get("observacion")):
            raise PayloadInvalido("El bloqueo con motivo OTRO exige una observación")
    if tipo is TipoEvento.DESBLOQUEADO and not _con_texto(payload.get("observacion")):
        raise PayloadInvalido("El desbloqueo exige una observación")
    if tipo is not TipoEvento.CORRECCION and resultado.proyeccion.zona_id is None:
        nuevos = {b.id: b for b in resultado.proyeccion.bultos}
        if any(nuevos[i].estado is EstadoOperativo.DISPONIBLE_ASIGNACION for i in resultado.afectados):
            raise ZonaRequerida()


def _zona_activa(s: Session, valor: Any) -> uuid.UUID:
    """El uuid de una zona activa del catálogo; si falta, está mal formado o no es activa → ZonaInvalida."""
    try:
        zona = valor if isinstance(valor, uuid.UUID) else uuid.UUID(valor) if isinstance(valor, str) else None
    except ValueError:
        zona = None
    if zona is None or not s.execute(_ZONA_ACTIVA, {"z": zona}).scalar_one():
        raise ZonaInvalida()
    return zona


def _con_texto(valor: Any) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


# --- payloads de los eventos de ruta (fase 3.1, ADR-029 §3, D-17) ----------------------------------

_HOJA = text(
    "select h.repartidor_id, h.vehiculo_id, h.estado, h.fecha, r.usuario_id"
    " from app.hojas_ruta h join app.repartidores r on r.id = h.repartidor_id where h.id = :h"
)


@dataclass(frozen=True)
class _Hoja:
    id: uuid.UUID
    repartidor_id: uuid.UUID  # repartidores.id (la ficha)
    vehiculo_id: uuid.UUID
    cerrada: bool
    usuario_id: uuid.UUID | None  # usuarios.id del repartidor: el de la custodia (Pitfall 12)
    de_hoy: bool  # su fecha es hoy en Bogotá (recepción y transferencia, ADR-029 §3 y §7)
    en_curso: bool  # bodega registró la salida y no se ha cerrado (ruta y entrega, D-02 de 3.3)
    fecha: date  # día de Bogotá de la hoja: la política de intentos del ASIGNADO se evalúa en él (CR-01)


@dataclass(frozen=True)
class _Contexto:
    """Lo que `_validar_rutas` necesita del registro: el actor (sus roles), la hora del servidor de la
    transacción (la política de intentos, D-06) y el día de Bogotá del hecho (la fecha acordada, D-08)."""

    actor: _Actor | None
    hora: datetime
    dia_del_hecho: date


def _validar_rutas(
    s: Session, ev: EventoNuevo, envio: _EnvioBloqueado, resultado: AplicacionEnvio, ctx: _Contexto
) -> None:
    """Payloads de los eventos de ruta (ADR-029 §3, D-17). Del servicio y no de la derivación: re-derivar lo
    guardado no los exige (WR-02). Va después de `_validar_bodega` (un envío sin zona es ZONA_REQUERIDA) y
    antes del custodio, dentro del SAVEPOINT; aplica a toda puerta y a todo actor.

    - ASIGNADO: `{hoja_ruta_id, vehiculo_id, repartidor_id}` de una hoja existente no CERRADA,
      ningún bulto afectado bajo custodia de un repartidor (EnPoderRepartidor 409, CR-02: un REPROGRAMADO
      vuelve primero a bodega), el envío no está por devolver (PorDevolver 409; D-01 de 4.1, ADR-035 §3)
      ni tiene los intentos agotados en el día de la hoja (IntentosAgotados 409; D-06;
      `envios.intentos.politica_del_envio` con `momento_del_dia(hoja.fecha, hora del servidor)`, CR-01).
      Un intento extra posterior al último fallido lo deja asignar (A5).
    - DESASIGNADO: `hoja_ruta_id` = la hoja vigente de cada bulto; sin hoja vigente (ASIGNADO por
      CORRECCION o sembrado sin payload) se libera sin `hoja_ruta_id`.
    - CUSTODIA_REPARTIDOR desde ASIGNADO: `{hoja_ruta_id, vehiculo_id}` de la hoja vigente del bulto (sin
      hoja vigente → HojaInvalida), cuyo repartidor es el actor (si no, HojaDeOtroRepartidor 409), no
      CERRADA (HojaCerrada) y de hoy en Bogotá (si no, HojaInvalida; WR-05).
    - TRANSFERENCIA desde EN_PODER_REPARTIDOR: `{hoja_ruta_id, vehiculo_id, entrega_repartidor_id}` con la
      hoja de hoy (Bogotá; WR-05) del actor no CERRADA y `entrega_repartidor_id` = `custodia_id` previo del
      bulto (`usuarios.id`, Pitfall 12); nunca `custodia_id` (Pitfall 6).
    - Recogida desde PENDIENTE_RECOGIDA y troncal desde GUIA_CREADA (H5): sin hoja (Pitfall 5).
    - RUTA_INICIADA, INTENTO_EXITOSO e INTENTO_FALLIDO (D-02, D-22 de 3.3, ADR-031; D-01, D-17 de 3.4):
      `{hoja_ruta_id, vehiculo_id}` de la hoja vigente del bulto (si no, HojaInvalida), del actor
      (HojaDeOtroRepartidor 409), no CERRADA (HojaCerrada), EN_CURSO (HojaSinSalida 409: falta la salida de
      bodega) y el bulto bajo custodia REPARTIDOR del actor (NoLoTienes 409). Sin exigir la hoja de hoy: una
      hoja EN_CURSO de ayer sigue valiendo (D-22).
    - REPROGRAMADO (D-08 de 3.4): `hoja_ruta_id` = la hoja vigente del bulto para todo actor (si falta o
      difiere, HojaInvalida; `vehiculo_id` no se exige), no CERRADA; el repartidor de la hoja necesita la
      custodia (NoLoTienes), otro repartidor no reprograma (HojaDeOtroRepartidor) y el coordinador o el
      superadministrador reprograma sin custodia. `fecha_acordada`, si viene: YYYY-MM-DD entre el día de
      Bogotá del hecho y 7 días después (FechaAcordadaInvalida 422, A6).
    - FALTANTE y NOVEDAD_DECISION de USUARIO: forma del payload en `_validar_payload_novedad` (D-11, D-15).
    - INTENTO_PARCIAL de USUARIO sin `bulto_id` se rechaza antes, en `registrar_evento` (D-05 de 3.3).
    Mensajes sin el uuid recibido (T-3.1-25): HojaInvalida 422, HojaCerrada 409.
    """
    payload = ev.payload
    if ev.tipo is TipoEvento.ASIGNADO:
        hoja = _hoja(s, _uuid_del_payload(payload, "hoja_ruta_id"))
        if (
            _uuid_del_payload(payload, "vehiculo_id") != hoja.vehiculo_id
            or _uuid_del_payload(payload, "repartidor_id") != hoja.repartidor_id
        ):
            raise HojaInvalida("El vehículo y el repartidor deben ser los de la hoja de ruta")
        if hoja.cerrada:
            raise HojaCerrada()
        # CR-02: nunca desde la custodia de un repartidor (el REPROGRAMADO que sigue con él vuelve primero a
        # bodega por RETORNO_BODEGA; si no, la hoja de origen cerraría sin resolverlo).
        if any(resultado.previos[i].custodia_tipo is TipoCustodia.REPARTIDOR for i in resultado.afectados):
            raise EnPoderRepartidor()
        # D-01 de 4.1, T-4.1-07: toda puerta. El envío ya está bloqueado, y quien decide devolver o cancela
        # también lo bloquea. Antes que los intentos: el intento extra no saca de una devolución.
        if por_devolver(s, envio.id):
            raise PorDevolver()
        # D-06, T-3.4-16: toda puerta; CR-01: en el día de la hoja, no «ahora» (la de mañana se llena hoy).
        if politica_del_envio(s, envio.id, momento_del_dia(hoja.fecha, ctx.hora)).agotado:
            raise IntentosAgotados()
        return
    if ev.tipo not in _RUTAS_POR_BULTO:
        return
    # Reglas por origen, ADR-029 §3: cada bulto afectado según su estado antes del evento.
    for i in resultado.afectados:
        previo = resultado.previos[i]
        if ev.tipo is TipoEvento.DESASIGNADO:
            _validar_desasignado(payload, previo.hoja_ruta_id)
        elif previo.estado in _ORIGENES_SIN_HOJA:
            if payload.get("hoja_ruta_id") is not None:
                raise HojaInvalida("La recogida y el viaje troncal no llevan hoja de ruta")
        elif ev.tipo in _EN_RUTA:
            _validar_en_ruta(s, ev, previo)
        elif ev.tipo is TipoEvento.REPROGRAMADO:
            _validar_reprogramado(s, ev, previo, ctx)
        elif ev.tipo is TipoEvento.CUSTODIA_REPARTIDOR:  # desde ASIGNADO
            _validar_recepcion(s, ev, previo.hoja_ruta_id)
        else:  # TRANSFERENCIA desde EN_PODER_REPARTIDOR
            _validar_transferencia(s, ev, previo.custodia_id)


#: Eventos de ruta que se validan bulto por bulto según el origen (ASIGNADO no depende del origen).
#: Iniciar ruta, entregar y registrar la novedad: hoja vigente EN_CURSO del actor y bulto en su poder (D-02,
#: D-22 de 3.3; D-01, D-17 de 3.4).
_EN_RUTA = frozenset({TipoEvento.RUTA_INICIADA, TipoEvento.INTENTO_EXITOSO, TipoEvento.INTENTO_FALLIDO})
_RUTAS_POR_BULTO = (
    frozenset(
        {
            TipoEvento.DESASIGNADO,
            TipoEvento.CUSTODIA_REPARTIDOR,
            TipoEvento.TRANSFERENCIA,
            TipoEvento.REPROGRAMADO,
        }
    )
    | _EN_RUTA
)
#: Roles que reprograman sin la custodia del bulto (D-08 de 3.4: la decisión del coordinador).
_REPROGRAMAN_SIN_CUSTODIA = frozenset({"coordinador", "superadministrador"})
#: Orígenes H5 sin hoja: acta de recogida (CUSTODIA_REPARTIDOR) y viaje troncal (TRANSFERENCIA).
_ORIGENES_SIN_HOJA = frozenset({EstadoOperativo.PENDIENTE_RECOGIDA, EstadoOperativo.GUIA_CREADA})


def _validar_desasignado(payload: Mapping[str, Any], vigente: uuid.UUID | None) -> None:
    if vigente is None:
        if payload.get("hoja_ruta_id") is not None:
            raise HojaInvalida("El bulto no está en una hoja de ruta: se desasigna sin hoja")
    elif _uuid_del_payload(payload, "hoja_ruta_id") != vigente:
        raise HojaInvalida("La hoja de ruta debe ser la hoja en la que está el bulto")


def _validar_recepcion(s: Session, ev: EventoNuevo, vigente: uuid.UUID | None) -> None:
    """CUSTODIA_REPARTIDOR desde ASIGNADO: la hoja vigente del bulto, de su repartidor, de hoy (Bogotá), no
    CERRADA y con su vehículo."""
    if vigente is None:
        raise HojaInvalida("El bulto no está en una hoja de ruta: primero se asigna a una hoja")
    hoja = _hoja(s, vigente)
    if hoja.usuario_id != ev.actor_id:
        raise HojaDeOtroRepartidor()
    if hoja.cerrada:
        raise HojaCerrada()
    if not hoja.de_hoy:  # WR-05: la regla de la pantalla del repartidor, para toda puerta
        raise HojaInvalida("Se recibe solo en la hoja de ruta de hoy")
    if (
        _uuid_del_payload(ev.payload, "hoja_ruta_id") != vigente
        or _uuid_del_payload(ev.payload, "vehiculo_id") != hoja.vehiculo_id
    ):
        raise HojaInvalida("La hoja de ruta y el vehículo deben ser los de la hoja en la que está el bulto")


def _validar_en_ruta(s: Session, ev: EventoNuevo, previo: EstadoBulto) -> None:
    """RUTA_INICIADA, INTENTO_EXITOSO e INTENTO_FALLIDO: la hoja vigente del bulto, del actor, no CERRADA,
    EN_CURSO, con su vehículo, y el bulto bajo custodia del actor. Sin `de_hoy` (D-22)."""
    if previo.hoja_ruta_id is None:
        raise HojaInvalida("El bulto no está en una hoja de ruta")
    hoja = _hoja(s, previo.hoja_ruta_id)
    if hoja.usuario_id != ev.actor_id:
        raise HojaDeOtroRepartidor()
    if hoja.cerrada:
        raise HojaCerrada()
    if not hoja.en_curso:
        raise HojaSinSalida()
    if (
        _uuid_del_payload(ev.payload, "hoja_ruta_id") != previo.hoja_ruta_id
        or _uuid_del_payload(ev.payload, "vehiculo_id") != hoja.vehiculo_id
    ):
        raise HojaInvalida("La hoja de ruta y el vehículo deben ser los de la hoja en la que está el bulto")
    if previo.custodia_tipo is not TipoCustodia.REPARTIDOR or previo.custodia_id != ev.actor_id:
        raise NoLoTienes()


def _validar_reprogramado(s: Session, ev: EventoNuevo, previo: EstadoBulto, ctx: _Contexto) -> None:
    """REPROGRAMADO (D-08 de 3.4): la hoja vigente del bulto en el payload, no CERRADA; su repartidor con la
    custodia o un coordinador; la fecha acordada en el horizonte si viene."""
    if previo.hoja_ruta_id is None:
        raise HojaInvalida("El bulto no está en una hoja de ruta")
    if _uuid_del_payload(ev.payload, "hoja_ruta_id") != previo.hoja_ruta_id:
        raise HojaInvalida("La hoja de ruta debe ser la hoja en la que está el bulto")
    hoja = _hoja(s, previo.hoja_ruta_id)
    if hoja.cerrada:
        raise HojaCerrada()
    if hoja.usuario_id == ev.actor_id:
        if previo.custodia_tipo is not TipoCustodia.REPARTIDOR or previo.custodia_id != ev.actor_id:
            raise NoLoTienes()
    elif ctx.actor is None or not ctx.actor.roles & _REPROGRAMAN_SIN_CUSTODIA:
        raise HojaDeOtroRepartidor()
    if "fecha_acordada" in ev.payload:
        validar_fecha_acordada(ev.payload["fecha_acordada"], dia_del_hecho=ctx.dia_del_hecho)


def _validar_transferencia(s: Session, ev: EventoNuevo, custodio_anterior: uuid.UUID | None) -> None:
    """TRANSFERENCIA desde EN_PODER_REPARTIDOR: hoja de hoy (Bogotá) del actor, no CERRADA, con su vehículo
    y el custodio anterior del bulto como `entrega_repartidor_id`; sin `custodia_id` (lo leería la
    derivación)."""
    payload = ev.payload
    if "custodia_id" in payload:
        raise HojaInvalida("La transferencia no lleva custodia_id: queda con quien la registra")
    hoja = _hoja(s, _uuid_del_payload(payload, "hoja_ruta_id"))
    if hoja.usuario_id != ev.actor_id:
        raise HojaDeOtroRepartidor()
    if hoja.cerrada:
        raise HojaCerrada()
    if not hoja.de_hoy:  # WR-05: la hoja de hoy de quien recibe (ADR-029 §7), para toda puerta
        raise HojaInvalida("Quien recibe lo hace en su hoja de ruta de hoy")
    if _uuid_del_payload(payload, "vehiculo_id") != hoja.vehiculo_id:
        raise HojaInvalida("El vehículo debe ser el de la hoja de ruta")
    if _uuid_del_payload(payload, "entrega_repartidor_id") != custodio_anterior:
        raise HojaInvalida("Quien entrega debe ser el repartidor que tiene el bulto")


def _uuid_del_payload(payload: Mapping[str, Any], clave: str) -> uuid.UUID:
    """Lector tolerante: el uuid de `clave`; si falta o está mal formado → HojaInvalida (sin el valor)."""
    valor = payload.get(clave)
    if isinstance(valor, str):
        try:
            return uuid.UUID(valor)
        except ValueError:
            pass
    raise HojaInvalida(f"El evento exige {clave}: un identificador válido")


def _hoja(s: Session, hoja_id: uuid.UUID) -> _Hoja:
    """La hoja de ruta; si no existe → HojaInvalida."""
    fila = s.execute(_HOJA, {"h": hoja_id}).one_or_none()
    if fila is None:
        raise HojaInvalida("La hoja de ruta no existe")
    hoy = datetime.now(UTC).astimezone(BOGOTA).date()
    return _Hoja(
        hoja_id,
        fila.repartidor_id,
        fila.vehiculo_id,
        fila.estado == "CERRADA",
        fila.usuario_id,
        fila.fecha == hoy,
        fila.estado == "EN_CURSO",
        fila.fecha,
    )


# --- custodio (D-11, D-12, D-13 de 2.2) ------------------------------------------------------------


def _fija_custodia(ev: EventoNuevo, previo: EstadoBulto, nuevo: EstadoBulto) -> bool:
    """El evento fija la custodia del bulto explícitamente, cambie o no el custodio.

    Fila aplicada de la matriz con custodia distinta de «(igual)», TRANSFERENCIA (deja siempre al repartidor
    que recibe), CORRECCION que trae `custodia` o, como red, toda terna de custodia que cambió.
    """
    destinos = MATRIZ.get((previo.estado, ev.tipo, ev.actor_tipo), ())
    if any(d.hacia is nuevo.estado and d.custodia is not IGUAL for d in destinos):
        return True
    if ev.tipo is TipoEvento.TRANSFERENCIA:
        return True
    if ev.tipo is TipoEvento.CORRECCION and ev.payload.get("custodia") is not None:
        return True
    return (previo.custodia_tipo, previo.custodia_id) != (nuevo.custodia_tipo, nuevo.custodia_id)


def _verificar_custodios(s: Session, ev: EventoNuevo, aplicacion: AplicacionEnvio) -> None:
    """D-11: con el envío bloqueado y antes de insertar, cada custodio fijado por el evento es válido.

    BODEGA → una bodega activa de `app.bodegas`; REPARTIDOR → el actor (D-12: un `custodia_id` del payload
    distinto del actor no se acepta; la CORRECCION queda fuera, el coordinador fija la custodia que corrige)
    y usuario ACTIVO con ficha activa en `app.repartidores`. D-12 vive aquí y no en la derivación, para que
    re-derivar eventos guardados antes de 2.2 no la vuelva a exigir (WR-02). Una consulta por tipo aunque
    haya varios bultos. Si no → CustodioInvalido (422), con mensaje sin ids; el SAVEPOINT revierte todo.
    """
    nuevos = {b.id: b for b in aplicacion.proyeccion.bultos}
    fijados = [
        nuevos[i] for i in aplicacion.afectados if _fija_custodia(ev, aplicacion.previos[i], nuevos[i])
    ]
    bodegas = {b.custodia_id for b in fijados if b.custodia_tipo is TipoCustodia.BODEGA}
    repartidores = {b.custodia_id for b in fijados if b.custodia_tipo is TipoCustodia.REPARTIDOR}
    if ev.tipo is not TipoEvento.CORRECCION and repartidores - {ev.actor_id}:
        raise CustodioInvalido("El repartidor que queda con el envío debe ser quien registra el evento")
    if bodegas and not _todos_existen(s, _BODEGAS_ACTIVAS, bodegas):
        raise CustodioInvalido("La bodega donde queda el envío debe ser una bodega activa del catálogo")
    if repartidores and not _todos_existen(s, _REPARTIDORES_ACTIVOS, repartidores):
        raise CustodioInvalido("El repartidor que queda con el envío debe estar activo y tener ficha activa")


_BODEGAS_ACTIVAS = text("select count(*) from app.bodegas where id = any(:ids) and activo")
_REPARTIDORES_ACTIVOS = text(
    "select count(*) from app.repartidores r join app.usuarios u on u.id = r.usuario_id"
    " where r.usuario_id = any(:ids) and r.activo and u.estado = 'ACTIVO'"
)


def _todos_existen(s: Session, consulta: Any, ids: set[uuid.UUID | None]) -> bool:
    """Cada id (ninguno nulo) cumple `consulta`, que cuenta las filas válidas entre `:ids`."""
    if None in ids:
        return False
    return bool(s.execute(consulta, {"ids": list(ids)}).scalar_one() == len(ids))


def _responsables(aplicacion: AplicacionEnvio) -> list[dict[str, str | None]]:
    """D-13: el custodio anterior de cada bulto que pasa a FALTANTE, aunque la custodia quede NINGUNA."""
    previos = [aplicacion.previos[i] for i in aplicacion.afectados]
    return [
        {
            "bulto_id": str(b.id),
            "custodia_tipo": b.custodia_tipo.value,
            "custodia_id": None if b.custodia_id is None else str(b.custodia_id),
        }
        for b in previos
    ]


# --- CORRECCION (D-09, D-10) -----------------------------------------------------------------------


def _validar_correccion(s: Session, ev: EventoNuevo, envio_id: uuid.UUID) -> str | None:
    """Motivo de la CORRECCION ya validada (None si el evento no es una corrección).

    Payload con `leer_correccion`; el evento corregido, si viene, debe ser del mismo envío (T-01.1-25):
    otro envío o inexistente → CorreccionInvalida (422).
    """
    if ev.tipo is not TipoEvento.CORRECCION:
        return None
    motivo = leer_correccion(ev.payload).motivo
    if ev.corrige_evento_id is not None:
        existe = s.execute(
            text("select exists (select 1 from app.eventos where id = :id and envio_id = :e)"),
            {"id": ev.corrige_evento_id, "e": envio_id},
        ).scalar_one()
        if not existe:
            raise CorreccionInvalida(f"El evento corregido {ev.corrige_evento_id} no es de este envío")
    return motivo


def _proyeccion_dict(p: Proyeccion) -> dict[str, Any]:
    return {
        "estado": p.estado.value if p.estado is not None else None,
        "custodia_tipo": p.custodia_tipo.value,
        "custodia_id": p.custodia_id,
        "estado_recaudo": p.estado_recaudo.value,
        "estado_facturacion": p.estado_facturacion.value,
        "marcas": sorted(p.marcas),
    }


def _auditar_correccion(
    s: Session, ev: EventoNuevo, envio: _EnvioBloqueado, nueva: ProyeccionEnvio, motivo: str
) -> None:
    """D-09: rastro con la proyección agregada antes y después (con la zona del envío, D-06 de 2.5), en la
    misma transacción del evento.

    `valor_nuevo` lleva además el id de la CORRECCION y el del evento corregido, para enlazar la fila con el
    evento (la tabla no tiene otra columna para eso), y el `bulto_id` si la corrección es por bulto
    (T-2.2-24). `actor_id` no es None: registrar_evento lo exige.
    """
    despues = {
        **_proyeccion_dict(nueva.como_proyeccion()),
        "zona_id": nueva.zona_id,
        "evento_id": ev.id,
        "corrige_evento_id": ev.corrige_evento_id,
    }
    if ev.bulto_id is not None:
        despues["bulto_id"] = ev.bulto_id
    s.execute(
        text(
            "insert into app.auditoria"
            " (actor_id, accion, objeto, objeto_id, valor_anterior, valor_nuevo, motivo)"
            " values (:actor, 'CORRECCION', 'envios', :envio, cast(:antes as jsonb),"
            " cast(:despues as jsonb), :motivo)"
        ),
        {
            "actor": ev.actor_id,
            "envio": envio.id,
            "antes": json.dumps(
                {**_proyeccion_dict(envio.proyeccion.como_proyeccion()), "zona_id": envio.proyeccion.zona_id},
                default=str,
            ),
            "despues": json.dumps(despues, default=str),
            "motivo": motivo,
        },
    )


# --- idempotencia (D-11) ---------------------------------------------------------------------------


def _evento_existente(s: Session, evento_id: uuid.UUID) -> Any:
    return (
        s.execute(
            text(
                "select envio_id, bulto_id, tipo::text as tipo, actor_tipo::text as actor_tipo, actor_id,"
                " hora_dispositivo, hora_servidor, ubicacion_id, coordenadas[0] as cx, coordenadas[1] as cy,"
                " dispositivo_id, payload, corrige_evento_id"
                " from app.eventos where id = :id"
            ),
            {"id": evento_id},
        )
        .mappings()
        .one_or_none()
    )


def _iso(hora: datetime | None) -> str | None:
    return hora.astimezone(UTC).isoformat() if hora is not None else None


def _huella(contenido: Mapping[str, Any]) -> str:
    """JSON canónico (mismo criterio que core/idempotency.py)."""
    return json.dumps(contenido, sort_keys=True, separators=(",", ":"), default=str)


def _contenido_guardado(fila: Any) -> dict[str, Any]:
    coordenadas = [fila["cx"], fila["cy"]] if fila["cx"] is not None else None
    return {
        "envio_id": fila["envio_id"],
        "bulto_id": fila["bulto_id"],
        "tipo": fila["tipo"],
        "actor_tipo": fila["actor_tipo"],
        "actor_id": fila["actor_id"],
        "hora_dispositivo": _iso(fila["hora_dispositivo"]),
        "ubicacion_id": fila["ubicacion_id"],
        "coordenadas": coordenadas,
        "dispositivo_id": fila["dispositivo_id"],
        "corrige_evento_id": fila["corrige_evento_id"],
    }


def _contenido_entrada(ev: EventoNuevo, envio_guardado: uuid.UUID) -> dict[str, Any]:
    # Sin envio_id (el conector reenvía con envio_nuevo) el envío lo identifica la primera referencia, que
    # `_diferencias` compara aparte contra las referencias del envío guardado.
    return {
        "envio_id": ev.envio_id or envio_guardado,
        "bulto_id": ev.bulto_id,
        "tipo": ev.tipo.value,
        "actor_tipo": ev.actor_tipo.value,
        "actor_id": ev.actor_id,
        "hora_dispositivo": _iso(ev.hora_dispositivo),
        "ubicacion_id": ev.ubicacion_id,
        "coordenadas": list(ev.coordenadas) if ev.coordenadas is not None else None,
        "dispositivo_id": ev.dispositivo_id,
        "corrige_evento_id": ev.corrige_evento_id,
    }


def _diferencias(s: Session, fila: Any, ev: EventoNuevo, d: DatosEnvioNuevo | None) -> list[str]:
    """Nombres de lo que difiere entre el evento guardado y el reenviado (D-11 de 1.2); vacía = mismo evento.

    Columnas por nombre (`hora_dispositivo`, `dispositivo_id`, ...), «envio» si `envio_nuevo` identifica otro
    envío y las claves del payload. Nunca valores.
    """
    guardado, entrada = _contenido_guardado(fila), _contenido_entrada(ev, fila["envio_id"])
    if (
        fila["actor_tipo"] == ActorTipo.CONECTOR.value
        and guardado["ubicacion_id"] is None
        and entrada["ubicacion_id"] is not None
    ):
        # D-15 de 2.2 (ADR-023, Pitfall 5): los eventos del conector anteriores a 0014 se guardaron sin
        # bodega y se presentan como la principal; reenviarlos con la principal es el mismo evento.
        guardado["ubicacion_id"] = s.execute(
            text("select id from app.bodegas where principal")
        ).scalar_one_or_none()
    distintas = [k for k in guardado if _huella({k: guardado[k]}) != _huella({k: entrada[k]})]
    if d is not None:
        # El envío que identifica envio_nuevo (cuenta + primera referencia) debe ser el del evento guardado.
        tipo, valor = d.referencias[0]
        mismo_envio = s.execute(
            text(
                "select exists (select 1 from app.referencias_externas"
                " where envio_id = :e and cuenta_id = :c and tipo = :t and valor = :v)"
            ),
            {"e": fila["envio_id"], "c": d.cuenta_id, "t": tipo, "v": valor},
        ).scalar_one()
        if not mismo_envio:
            distintas.append("envio")
    # El payload se compara en Postgres: JSONB normaliza los números (1e20 vuelve como
    # 100000000000000000000) y el texto no coincidiría. `_servidor` (Pitfall 4) y `_origen` (D-12 de 1.2)
    # no participan.
    claves = s.execute(
        text(
            "select coalesce(a.key, b.key) from jsonb_each("
            "(select payload - cast(:meta as text[]) from app.eventos where id = :id)) a"
            " full join jsonb_each(cast(:p as jsonb) - cast(:meta as text[])) b on a.key = b.key"
            " where a.value is distinct from b.value"
        ),
        {
            "meta": list(CLAVES_METADATOS),
            "p": serializar_json(ev.payload),
            "id": ev.id,
        },
    ).scalars()
    return distintas + list(claves)


def _duplicado(s: Session, fila: Any, ev: EventoNuevo, d: DatosEnvioNuevo | None) -> EventoRegistrado:
    diferencias = _diferencias(s, fila, ev, d)
    if diferencias:
        raise EventoIdReutilizado(ev.id, diferencias)
    envio = (
        s.execute(
            text("select estado_operativo::text as estado, marcas from app.envios where id = :id"),
            {"id": fila["envio_id"]},
        )
        .mappings()
        .one()
    )
    servidor = fila["payload"].get(CLAVE_SERVIDOR) or {}
    return EventoRegistrado(
        evento_id=ev.id,
        envio_id=fila["envio_id"],
        hora_servidor=fila["hora_servidor"],
        duplicado=True,
        conflicto=servidor.get("conflicto"),
        estado_operativo=EstadoOperativo(envio["estado"]),
        marcas=sorted(envio["marcas"]),
    )


# --- envío: creación y bloqueo (D-04, D-07) --------------------------------------------------------


def _resolver_o_crear(s: Session, ev: EventoNuevo, d: DatosEnvioNuevo) -> tuple[uuid.UUID, bool]:
    """(envío, creado): el envío de la cuenta con la primera referencia; si no existe, lo crea con la
    proyección inicial y `creado` es True (D-06 de 1.2).

    `envio_nuevo` solo se aplica al crear: si el envío ya existe, sus demás referencias, bultos y datos
    se ignoran (no se concilian; eso lo decide el conector de la fase 1.2).
    """
    tipo, valor = d.referencias[0]
    s.execute(
        text("select pg_advisory_xact_lock(hashtextextended(:clave, 0))"),
        {"clave": f"{d.cuenta_id}:{tipo}:{valor}"},
    )
    encontrado = s.execute(
        text(
            "select envio_id from app.referencias_externas where cuenta_id = :c and tipo = :t and valor = :v"
        ),
        {"c": d.cuenta_id, "t": tipo, "v": valor},
    ).scalar_one_or_none()
    creado = encontrado is None
    if creado:
        exigir_cuenta_activa(s, d.cuenta_id)
    envio_id = _crear_envio(s, d, ev.actor_id) if creado else uuid.UUID(str(encontrado))
    if ev.envio_id is not None and ev.envio_id != envio_id:
        raise PayloadInvalido("envio_id no corresponde al envío de la referencia")
    return envio_id, creado


def exigir_cuenta_activa(s: Session, cuenta_id: uuid.UUID) -> None:
    """D-11 de 2.1: una cuenta INACTIVA no crea envíos nuevos → CuentaInactiva (409).

    Solo se exige al crear: los eventos sobre envíos existentes (entregas de lo que ya está en bodega o en
    ruta) siguen. Una cuenta que la RLS no deja ver no se bloquea aquí: crear su envío ya lo impide la RLS.
    """
    inactiva: bool = s.execute(
        text("select exists (select 1 from app.cuentas where id = :c and estado <> 'ACTIVA')"),
        {"c": cuenta_id},
    ).scalar_one()
    if inactiva:
        raise CuentaInactiva()


def _crear_envio(s: Session, d: DatosEnvioNuevo, actor_id: uuid.UUID | None) -> uuid.UUID:
    """INSERT con la proyección por defecto (el trigger de D-02 lo exige); el primer evento la fija.

    Siempre es última milla (D-04 de 5.1). El peso, si viene, abre su historial como DECLARADO."""
    envio_id = uuid.UUID(
        str(
            s.execute(
                text(
                    "insert into app.envios (cuenta_id, destinatario, remitente, direccion, municipio_codigo,"
                    " servicio, monto_recaudo, valor_declarado, peso_kg, estado_recaudo)"
                    " values (:c, cast(:dest as jsonb), cast(:rem as jsonb), :dir, :mun, :serv, :monto,"
                    " :valor, :peso, cast(:recaudo as app.estado_recaudo)) returning id"
                ),
                {
                    "c": d.cuenta_id,
                    "dest": serializar_json(d.destinatario),
                    "rem": serializar_json(d.remitente),
                    "dir": d.direccion,
                    "mun": d.municipio_codigo,
                    "serv": precios.ULTIMA_MILLA,
                    "monto": d.monto_recaudo,
                    "valor": d.valor_declarado,
                    "peso": d.peso_kg,
                    # El trigger de D-02 exige el recaudo inicial que corresponde al monto.
                    "recaudo": inicial(d.monto_recaudo).estado_recaudo.value,
                },
            ).scalar_one()
        )
    )
    s.execute(
        text(
            "insert into app.referencias_externas (envio_id, cuenta_id, tipo, valor) values (:e, :c, :t, :v)"
        ),
        [{"e": envio_id, "c": d.cuenta_id, "t": t, "v": v} for t, v in d.referencias],
    )
    # D-07: el código del bulto es el del origen tal cual; nunca se reetiqueta.
    s.execute(
        text("insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :cod)"),
        [{"e": envio_id, "c": d.cuenta_id, "cod": codigo} for codigo in d.bultos],
    )
    if d.peso_kg is not None:
        s.execute(
            text(
                "insert into app.pesos_envio (envio_id, cuenta_id, nuevo, origen, actor_id)"
                " values (:e, :c, :p, 'DECLARADO', :a)"
            ),
            {"e": envio_id, "c": d.cuenta_id, "p": d.peso_kg, "a": actor_id},
        )
    return envio_id


def _bloquear(s: Session, envio_id: uuid.UUID) -> _EnvioBloqueado:
    fila = (
        s.execute(
            text(
                "select e.cuenta_id, e.monto_recaudo,"  # noqa: S608 (constantes)
                " e.estado_recaudo::text as estado_recaudo, e.estado_facturacion::text as estado_facturacion,"
                " e.marcas, e.zona_id,"
                f" coalesce((select {precios.ABIERTO}"
                "   from app.precios_envio p where p.envio_id = e.id), false) as precio_abierto,"
                " exists (select 1 from app.eventos v where v.envio_id = e.id) as tiene_eventos"
                " from app.envios e where e.id = :id for update of e"
            ),
            {"id": envio_id},
        )
        .mappings()
        .one_or_none()
    )
    if fila is None:  # no existe o la RLS no lo deja ver ni bloquear
        raise EnvioNoEncontrado(envio_id)
    cuenta_id = uuid.UUID(str(fila["cuenta_id"]))
    # Los bultos se leen con el envío ya bloqueado: ese candado es el único que protege su proyección.
    bultos = (
        s.execute(
            text(
                "select id, codigo, estado::text as estado, custodia_tipo::text as custodia_tipo,"
                " custodia_id, hoja_ruta_id from app.bultos where envio_id = :id order by codigo, id"
            ),
            {"id": envio_id},
        )
        .mappings()
        .all()
    )
    if not fila["tiene_eventos"]:
        # Antes del primer evento el estado es None, aunque la columna diga GUIA_CREADA.
        monto: Decimal | None = fila["monto_recaudo"]
        return _EnvioBloqueado(
            envio_id,
            cuenta_id,
            inicial_envio([(b["id"], b["codigo"]) for b in bultos], monto),
            fila["precio_abierto"],
        )
    proyeccion = ProyeccionEnvio(
        tuple(
            EstadoBulto(
                b["id"],
                b["codigo"],
                EstadoOperativo(b["estado"]),
                TipoCustodia(b["custodia_tipo"]),
                b["custodia_id"],
                b["hoja_ruta_id"],
            )
            for b in bultos
        ),
        EstadoRecaudo(fila["estado_recaudo"]),
        EstadoFacturacion(fila["estado_facturacion"]),
        frozenset(fila["marcas"]),
        zona_id=fila["zona_id"],
    )
    return _EnvioBloqueado(envio_id, cuenta_id, proyeccion, fila["precio_abierto"])


# --- reglas del contrato ---------------------------------------------------------------------------


# El más reciente por cuenta entre los vigentes en una fecha de Bogotá: `:en` o, sin ella, la de hoy.
_CONTRATOS_VIGENTES = text(
    "select distinct on (cuenta_id) * from app.contratos where cuenta_id = any(:ids)"
    " and vigente_desde <= coalesce(cast(:en as date), (now() at time zone 'America/Bogota')::date)"
    " and (vigente_hasta is null"
    "  or vigente_hasta >= coalesce(cast(:en as date), (now() at time zone 'America/Bogota')::date))"
    " order by cuenta_id, vigente_desde desc"
)


def contratos_vigentes(
    s: Session, cuenta_ids: Sequence[uuid.UUID], *, en: date | None = None
) -> dict[uuid.UUID, RowMapping]:
    """Contrato vigente en la fecha de Bogotá `en` (hoy si falta), el más reciente, por cuenta; sin contrato,
    no aparece. El reporte de cierre de mes pasa la fecha del corte (Pitfall 2 de 1.5)."""
    if not cuenta_ids:
        return {}
    filas = s.execute(_CONTRATOS_VIGENTES, {"ids": list(cuenta_ids), "en": en}).mappings()
    return {f["cuenta_id"]: f for f in filas}


def contrato_vigente(s: Session, cuenta_id: uuid.UUID, *, en: date | None = None) -> RowMapping | None:
    """Contrato de la cuenta vigente en la fecha de Bogotá `en` (hoy si falta); None si no hay."""
    return contratos_vigentes(s, [cuenta_id], en=en).get(cuenta_id)


def reglas_del_contrato(contrato: RowMapping | None) -> Mapping[str, Any]:
    """Reglas de un contrato leído (`contrato_vigente`); sin contrato o reglas null, {} (defaults).

    Reglas que no son un objeto JSON → ReglasContratoInvalidas, con un mensaje sin valores.
    """
    reglas = None if contrato is None else contrato["reglas"]
    if reglas is None:
        return {}
    if not isinstance(reglas, Mapping):
        raise ReglasContratoInvalidas("las reglas deben ser un objeto JSON")
    return reglas


def reglas_vigentes(
    s: Session, cuenta_id: uuid.UUID, *, en: date | None = None, o_hoy: bool = False
) -> Mapping[str, Any]:
    """Reglas del contrato vigente en la fecha de Bogotá `en` (hoy si falta); sin contrato, {} (defaults).

    Con `o_hoy`, si no hay contrato en `en` se usan las del vigente hoy (pregunta 7 de RESEARCH de 2.1,
    ADR-021): una llegada fechada antes del primer contrato conserva el comportamiento previo.
    """
    contrato = contrato_vigente(s, cuenta_id, en=en)
    if contrato is None and o_hoy and en is not None:
        contrato = contrato_vigente(s, cuenta_id)
    return reglas_del_contrato(contrato)


def _facturable(reglas: Mapping[str, Any]) -> str:
    valor = reglas.get("evento_facturable", EVENTO_FACTURABLE_DEFECTO)
    if not isinstance(valor, str) or valor not in EstadoOperativo.__members__:
        raise ReglasContratoInvalidas(f"evento_facturable no es un estado operativo: {valor!r}")
    return str(valor)


def _fecha_limite(llegada: datetime, reglas: Mapping[str, Any]) -> datetime | None:
    try:
        return calcular_fecha_limite(llegada, reglas)
    except ValueError as e:
        raise ReglasContratoInvalidas(str(e)) from None


# --- escritura -------------------------------------------------------------------------------------


def _hora_servidor(s: Session, envio_id: uuid.UUID) -> datetime:
    """Estrictamente creciente por envío (D-03, Pitfall 2); segura porque el envío está bloqueado."""
    hora: datetime = s.execute(
        text(
            "select greatest(clock_timestamp(),"
            " (select max(hora_servidor) from app.eventos where envio_id = :e) + interval '1 microsecond')"
        ),
        {"e": envio_id},
    ).scalar_one()
    return hora


def _aplicable(ev: EventoNuevo, hora: datetime) -> EventoAplicable:
    return EventoAplicable(
        id=ev.id,
        tipo=ev.tipo,
        actor_tipo=ev.actor_tipo,
        hora_servidor=hora,
        actor_id=ev.actor_id,
        ubicacion_id=ev.ubicacion_id,
        payload=ev.payload,
        bulto_id=ev.bulto_id,
    )


def _insertar_evento(
    s: Session, ev: EventoNuevo, envio: _EnvioBloqueado, hora: datetime, payload: Mapping[str, Any]
) -> None:
    cx, cy = ev.coordenadas if ev.coordenadas is not None else (None, None)
    s.execute(
        text(
            "insert into app.eventos (id, envio_id, bulto_id, cuenta_id, tipo, hora_servidor,"
            " hora_dispositivo, actor_tipo, actor_id, ubicacion_id, coordenadas, dispositivo_id, payload,"
            " corrige_evento_id)"
            " values (:id, :envio, :bulto, :cuenta, cast(:tipo as app.tipo_evento), :hora, :hd,"
            " cast(:actor as app.actor_tipo), :actor_id, :ubicacion,"
            " point(cast(:cx as float8), cast(:cy as float8)), :disp, cast(:payload as jsonb), :corrige)"
        ),
        {
            "id": ev.id,
            "envio": envio.id,
            "bulto": ev.bulto_id,
            "cuenta": envio.cuenta_id,
            "tipo": ev.tipo.value,
            "hora": hora,
            "hd": ev.hora_dispositivo,
            "actor": ev.actor_tipo.value,
            "actor_id": ev.actor_id,
            "ubicacion": ev.ubicacion_id,
            "cx": cx,
            "cy": cy,
            "disp": ev.dispositivo_id,
            "payload": serializar_json(payload),
            "corrige": ev.corrige_evento_id,
        },
    )


def _actualizar_proyeccion(
    s: Session,
    envio: _EnvioBloqueado,
    nueva: ProyeccionEnvio,
    fecha_limite: datetime | None,
    evento_id: uuid.UUID,
) -> None:
    """D-01 y D-05 de 2.2: el envío con el estado y la custodia agregados (y la zona, ADR-028 §1) y, por id,
    cada bulto cuyo estado, custodia u hoja vigente (ADR-029 §2) cambió, con el evento anunciado (D-02)."""
    p = nueva.como_proyeccion()
    assert p.estado is not None
    antes = {b.id: b for b in envio.proyeccion.bultos}
    cambiados = [
        {
            "id": b.id,
            "estado": b.estado.value,
            "ct": b.custodia_tipo.value,
            "cid": b.custodia_id,
            "hoja": b.hoja_ruta_id,
        }
        for b in nueva.bultos
        if b.estado is not None and b != antes[b.id]
    ]
    s.execute(text("select set_config('app.evento_en_curso', :id, true)"), {"id": str(evento_id)})
    try:
        s.execute(
            text(
                "update app.envios set estado_operativo = cast(:estado as app.estado_operativo),"
                " custodia_tipo = cast(:ct as app.tipo_custodia), custodia_id = :cid,"
                " estado_recaudo = cast(:recaudo as app.estado_recaudo),"
                " estado_facturacion = cast(:facturacion as app.estado_facturacion), marcas = :marcas,"
                " zona_id = :zona,"
                " fecha_limite = coalesce(cast(:fl as timestamptz), fecha_limite)"
                " where id = :id"
            ),
            {
                "id": envio.id,
                "estado": p.estado.value,
                "ct": p.custodia_tipo.value,
                "cid": p.custodia_id,
                "recaudo": p.estado_recaudo.value,
                "facturacion": p.estado_facturacion.value,
                "marcas": sorted(p.marcas),
                "zona": nueva.zona_id,
                "fl": fecha_limite,
            },
        )
        if cambiados:
            s.execute(
                text(
                    "update app.bultos set estado = cast(:estado as app.estado_operativo),"
                    " custodia_tipo = cast(:ct as app.tipo_custodia), custodia_id = :cid,"
                    " hoja_ruta_id = :hoja where id = :id"
                ),
                cambiados,
            )
    finally:
        # Sin esto, otro UPDATE de la proyección en la misma transacción pasaría el trigger (D-02).
        s.execute(text("select set_config('app.evento_en_curso', '', true)"))
