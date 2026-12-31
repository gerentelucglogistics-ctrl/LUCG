"""Captura rápida: crear un envío en bodega sin archivo (D-01..D-05 de 2.4; R30, R01; ADR-027).

Un solo servicio (`_crear`) con dos puertas (D-01):

- `capturar` («Nuevo envío», D-03): el envío entra en la relación de captura abierta de la cuenta (origen
  CAPTURA, `nombre_archivo` «Captura en consola», `fecha_anunciada` = fecha de Bogotá). La crea la primera
  captura y la reutilizan las siguientes; si está CERRADA se crea otra (índice único parcial
  `relaciones_captura_abierta`). Con `caja_aqui` el envío se recibe en el mismo acto; si no, queda en
  GUIA_CREADA con custodia REMITENTE y se recibe después leyendo su etiqueta en la sesión de esa relación.
- `capturar_sobrante` (D-02): el sobrante de una sesión de recepción se vuelve un envío de esa relación con
  `relacion_bultos.anunciado = false` (no cambia esperados ni recibidos: sigue siendo un sobrante), se recibe
  en el mismo acto (todas las cajas declaradas, pregunta abierta 1) y la novedad apunta al envío una sola vez.

Eventos (D-05): ENVIO_CREADO (payload `relacion_id`, `origen`, `incluye_recogida = false`; nunca datos
personales) y, si se recibe, un RECEPCION_ESCANEO por bulto con custodia BODEGA en la bodega principal; la
primera fija `fecha_limite` con la hora del servidor (ADR-026). Ningún tipo de evento ni estado nuevo: solo
`registrar_evento` escribe en app.eventos, app.envios y app.bultos (regla 3).

Validación (D-04): `plantilla.validar_datos` y `relaciones.armar_datos_envio`, las mismas de la relación por
archivo; un motivo es `DatoCapturaInvalido` (422) con el código de la plantilla. La referencia es opcional:
sin ella, la referencia es sintética de tipo `captura` (el id del evento ENVIO_CREADO). Una cuenta OCASIONAL
exige remitente. Las cuentas con conector (IMILE) no capturan (409 CUENTA_CON_CONECTOR).

Idempotencia (regla 4): `idempotente_sin_datos` guarda solo el id del envío; un reenvío lo relee. Un doble
toque con claves distintas sobre el mismo sobrante crea un solo envío: candado de la relación, novedad
`FOR UPDATE` y `update ... where envio_id is null` (el trigger de 0019 impide reescribirlo).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente_sin_datos
from app.modules.conectores.imile.errores import CuentaSinContrato, ErrorFila
from app.modules.cuentas.servicio import usa_conector
from app.modules.envios.esquemas import DatosEnvioNuevo, EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import contrato_vigente, exigir_cuenta_activa, registrar_evento
from app.modules.etiquetas.codigo import codigo_etiqueta
from app.modules.recepcion import lecturas, plantilla, relaciones
from app.modules.recepcion.errores import (
    CuentaConConector,
    DatoCapturaInvalido,
    EnvioYaAnunciado,
    RelacionNoAbierta,
    SobranteEnActa,
    SobranteNoEncontrado,
    SobranteYaCapturado,
)
from app.modules.recepcion.esquemas import (
    CapturaIn,
    CapturaOut,
    DatosCapturaIn,
    EnvioDeSobranteIn,
    EtiquetaBultoOut,
)

_AMBITO_CAPTURAS = "recepcion.capturas"
#: Tipo de la referencia sintética de un envío capturado sin referencia de la cuenta (= id de ENVIO_CREADO).
TIPO_REFERENCIA_CAPTURA = "captura"
#: Nombre de la relación de captura en la consola (no hay archivo).
NOMBRE_CAPTURA = "Captura en consola"

OrigenCaptura = Literal["FORMULARIO", "SOBRANTE"]


@dataclass(frozen=True)
class _Preparada:
    """Envío validado y listo para registrar (D-04)."""

    evento_id: uuid.UUID
    envio: DatosEnvioNuevo
    codigos: list[tuple[str, bool]]


# --- guardas y validación --------------------------------------------------------------------------


def _exigir_capturable(s: Session, cuenta_id: uuid.UUID) -> None:
    """Las guardas de `crear_relacion`, en su orden: cuenta ACTIVA, contrato vigente y sin conector IMILE."""
    exigir_cuenta_activa(s, cuenta_id)
    if contrato_vigente(s, cuenta_id) is None:
        raise CuentaSinContrato()
    if usa_conector(s, cuenta_id, relaciones.CONECTOR_IMILE):
        raise CuentaConConector()


_REFERENCIA_EXISTE = text(
    "select exists (select 1 from app.referencias_externas where cuenta_id = :c and tipo = :t and valor = :v)"
)


def _preparar(s: Session, cuenta_id: uuid.UUID, datos: DatosCapturaIn) -> _Preparada:
    """Valida los datos con las reglas de la plantilla y arma el envío; DatoCapturaInvalido con el motivo."""
    evento_id = uuid.uuid4()
    try:
        referencia = plantilla.validar_referencia_opcional(datos.referencia)
        tipo_referencia = relaciones.TIPO_REFERENCIA
        if referencia is None:
            referencia, tipo_referencia = str(evento_id), TIPO_REFERENCIA_CAPTURA
        fila = plantilla.validar_datos(
            {
                "bultos": datos.bultos,
                "destinatario": datos.destinatario,
                "telefono": datos.telefono,
                "direccion": datos.direccion,
                "municipio": datos.municipio,
                "valor_declarado": datos.valor_declarado,
                "recaudo": datos.recaudo,
                "observaciones": datos.observaciones,
                "peso_kg": datos.peso,
            },
            referencia=referencia,
        )
        remitente: dict[str, str] | None = None
        if relaciones.exige_remitente(s, cuenta_id) or datos.remitente_nombre or datos.remitente_telefono:
            remitente = plantilla.validar_remitente(datos.remitente_nombre, datos.remitente_telefono)
        municipios, recaudo_permitido = relaciones.contexto_cuenta(s, cuenta_id)
        envio, codigos = relaciones.armar_datos_envio(
            cuenta_id=cuenta_id,
            fila=fila,
            tipo_referencia=tipo_referencia,
            municipios=municipios,
            recaudo_permitido=recaudo_permitido,
            remitente=remitente,
        )
    except ErrorFila as e:
        raise DatoCapturaInvalido(e.motivo) from None
    if s.execute(_REFERENCIA_EXISTE, {"c": cuenta_id, "t": tipo_referencia, "v": referencia}).scalar_one():
        raise EnvioYaAnunciado()
    return _Preparada(evento_id=evento_id, envio=envio, codigos=codigos)


# --- núcleo ----------------------------------------------------------------------------------------

_BULTOS_DEL_ENVIO = text(
    "select bulto_id from app.relacion_bultos where envio_id = :e and relacion_id = :r order by posicion"
)


def _crear(
    s: Session,
    *,
    actor: uuid.UUID,
    relacion_id: uuid.UUID,
    preparada: _Preparada,
    hora_dispositivo: datetime | None,
    origen: OrigenCaptura,
    recibir: bool,
    anunciado: bool,
    ahora: datetime,
) -> uuid.UUID:
    """ENVIO_CREADO, bultos de la relación y, si `recibir`, un RECEPCION_ESCANEO por bulto (D-05)."""
    hora = hora_dispositivo or ahora
    r = registrar_evento(
        s,
        EventoNuevo(
            id=preparada.evento_id,
            tipo=TipoEvento.ENVIO_CREADO,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=actor,
            hora_dispositivo=hora,
            payload={"relacion_id": str(relacion_id), "origen": origen, "incluye_recogida": False},
        ),
        envio_nuevo=preparada.envio,
    )
    if not r.envio_creado:  # carrera con otra captura de la misma referencia
        raise EnvioYaAnunciado()
    envio_id = r.envio_id
    relaciones.insertar_bultos(
        s,
        relacion_id=relacion_id,
        cuenta_id=preparada.envio.cuenta_id,
        envio_id=envio_id,
        codigos=preparada.codigos,
        anunciado=anunciado,
    )
    s.execute(
        text("update app.relaciones set envios_creados = envios_creados + 1 where id = :r"),
        {"r": relacion_id},
    )
    if recibir:
        s.execute(text("select id from app.envios where id = :e for update"), {"e": envio_id})
        bodega = lecturas.bodega_principal(s)
        for bulto_id in s.execute(_BULTOS_DEL_ENVIO, {"e": envio_id, "r": relacion_id}).scalars():
            registrar_evento(
                s,
                EventoNuevo(
                    id=uuid.uuid4(),
                    envio_id=envio_id,
                    bulto_id=bulto_id,
                    tipo=TipoEvento.RECEPCION_ESCANEO,
                    actor_tipo=ActorTipo.USUARIO,
                    actor_id=actor,
                    hora_dispositivo=hora,
                    ubicacion_id=bodega,
                    payload={"relacion_id": str(relacion_id)},
                ),
            )
        lecturas.abrir_recepcion(s, relacion_id)
    return envio_id


_INSERTAR_CAPTURA = text(
    "insert into app.relaciones"
    " (cuenta_id, origen, nombre_archivo, fecha_anunciada, estado, creado_por)"
    " values (:c, 'CAPTURA', :nombre, :fecha, 'ABIERTA', :u)"
    " on conflict (cuenta_id) where origen = 'CAPTURA' and estado <> 'CERRADA' do nothing"
)
_CAPTURA_ABIERTA = text(
    "select id from app.relaciones where cuenta_id = :c and origen = 'CAPTURA' and estado <> 'CERRADA'"
    " for update"
)


def _relacion_de_captura(s: Session, *, cuenta_id: uuid.UUID, actor: uuid.UUID, ahora: datetime) -> uuid.UUID:
    """La relación de captura no CERRADA de la cuenta, creada si no hay (D-03); queda bloqueada.

    Dos capturas concurrentes no crean dos: el índice único parcial hace que la segunda no inserte nada y
    espere el candado de la primera. Si entre el insert y el candado otra transacción cierra la relación
    (acta sin faltantes o `cerrar_relacion`), el `select … for update` no devuelve nada: se intenta una vez
    más, ya sin conflicto, y se crea la siguiente (ME-02).
    """
    params = {"c": cuenta_id, "nombre": NOMBRE_CAPTURA, "fecha": ahora.astimezone(BOGOTA).date(), "u": actor}
    for _ in range(2):
        s.execute(_INSERTAR_CAPTURA, params)
        fila = s.execute(_CAPTURA_ABIERTA, {"c": cuenta_id}).scalar_one_or_none()
        if fila is not None:
            return uuid.UUID(str(fila))
    raise RelacionNoAbierta()


_SALIDA = text(
    "select rb.relacion_id, rb.bulto_id, rb.posicion, e.guia_lucg,"
    " e.estado_operativo::text as estado_operativo, b.estado::text as estado_bulto"
    " from app.relacion_bultos rb join app.envios e on e.id = rb.envio_id"
    " join app.bultos b on b.id = rb.bulto_id"
    " where rb.envio_id = :e order by rb.posicion"
)


def leer_captura(s: Session, envio_id: uuid.UUID) -> CapturaOut:
    """El envío capturado con las etiquetas de sus bultos (sin datos del destinatario ni precio: lo agrega la
    ruta de «Nuevo envío» según quién lo pide)."""
    filas = s.execute(_SALIDA, {"e": envio_id}).mappings().all()
    primera = filas[0]
    return CapturaOut(
        id=envio_id,
        guia_lucg=primera["guia_lucg"],
        relacion_id=primera["relacion_id"],
        estado_operativo=primera["estado_operativo"],
        recibido=all(f["estado_bulto"] != "GUIA_CREADA" for f in filas),
        bultos=[
            EtiquetaBultoOut(
                bulto_id=f["bulto_id"],
                posicion=f["posicion"],
                total=len(filas),
                codigo_etiqueta=codigo_etiqueta(f["guia_lucg"], f["posicion"]),
            )
            for f in filas
        ],
    )


def _cuerpo(datos: DatosCapturaIn) -> dict[str, Any]:
    """Lo que se compara al reenviar la misma clave. Sin peso, igual que antes de que existiera el campo: una
    captura enviada a la API anterior se reconoce durante un despliegue."""
    cuerpo = datos.model_dump(mode="json", exclude={"hora_dispositivo"})
    if datos.peso is None:
        del cuerpo["peso"]
    return cuerpo


def _idempotente(
    s: Session, *, clave: str | None, cuerpo: dict[str, object], ejecutar: Callable[[], CapturaOut]
) -> CapturaOut:
    if clave is None:
        return ejecutar()
    captura, _ = idempotente_sin_datos(
        s,
        ambito=_AMBITO_CAPTURAS,
        clave=clave,
        cuerpo=cuerpo,
        ejecutar=ejecutar,
        releer=lambda i: leer_captura(s, i),
    )
    return captura


# --- puertas ---------------------------------------------------------------------------------------


def capturar(
    s: Session, *, principal: Principal, datos: CapturaIn, ahora: datetime, clave: str | None
) -> CapturaOut:
    """«Nuevo envío» (D-03): el envío en la relación de captura de la cuenta; con `caja_aqui`, recibido.

    Con `clave`, reenviar devuelve la misma salida sin otro envío (`hora_dispositivo` no entra en la
    comparación: un reintento trae otra hora y es la misma captura).
    """
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)

    def ejecutar() -> CapturaOut:
        _exigir_capturable(s, datos.cuenta_id)
        preparada = _preparar(s, datos.cuenta_id, datos)
        relacion_id = _relacion_de_captura(s, cuenta_id=datos.cuenta_id, actor=actor, ahora=ahora)
        envio_id = _crear(
            s,
            actor=actor,
            relacion_id=relacion_id,
            preparada=preparada,
            hora_dispositivo=datos.hora_dispositivo,
            origen="FORMULARIO",
            recibir=datos.caja_aqui,
            anunciado=True,
            ahora=ahora,
        )
        return leer_captura(s, envio_id)

    return _idempotente(s, clave=clave, cuerpo=_cuerpo(datos), ejecutar=ejecutar)


_NOVEDAD = text(
    "select id, envio_id, acta_id from app.recepcion_novedades"
    " where id = :n and relacion_id = :r and tipo = 'SOBRANTE' for update"
)
_FIJAR_ENVIO = text(
    "update app.recepcion_novedades set envio_id = :e where id = :n and envio_id is null and acta_id is null"
)


def _exigir_sobrante_libre(novedad: RowMapping | None) -> None:
    """El sobrante existe en la relación, no está en un acta y aún no tiene envío (D-02)."""
    if novedad is None:
        raise SobranteNoEncontrado()
    if novedad["acta_id"] is not None:
        raise SobranteEnActa()
    if novedad["envio_id"] is not None:
        raise SobranteYaCapturado()


def capturar_sobrante(
    s: Session,
    *,
    principal: Principal,
    relacion_id: uuid.UUID,
    novedad_id: uuid.UUID,
    datos: EnvioDeSobranteIn,
    ahora: datetime,
    clave: str | None,
) -> CapturaOut:
    """Sobrante con envío (D-02): crea el envío en la relación de la sesión y lo recibe en el mismo acto.

    Los bultos son las cajas presentes (todas se reciben) con `anunciado = false`: esperados y recibidos de
    la relación no cambian. La cuenta es la de la relación, nunca del cuerpo (T-2.4-25). Candados en orden:
    relación → novedad → envío nuevo (Pitfall 9). Una relación que no recibe (`lecturas.recibe`; una captura
    CERRADA, ADR-027 §4) da RELACION_NO_ABIERTA antes de leer la novedad o escribir.
    """
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)

    def ejecutar() -> CapturaOut:
        rel = lecturas.relacion_de_sesion(s, relacion_id)
        cuenta_id = uuid.UUID(str(rel["cuenta_id"]))
        _exigir_capturable(s, cuenta_id)
        if not lecturas.bloquear_relaciones(s, {relacion_id}).get(relacion_id):
            raise RelacionNoAbierta()
        parametros = {"n": novedad_id, "r": relacion_id}
        _exigir_sobrante_libre(s.execute(_NOVEDAD, parametros).mappings().one_or_none())
        preparada = _preparar(s, cuenta_id, datos)
        envio_id = _crear(
            s,
            actor=actor,
            relacion_id=relacion_id,
            preparada=preparada,
            hora_dispositivo=datos.hora_dispositivo,
            origen="SOBRANTE",
            recibir=True,
            anunciado=False,
            ahora=ahora,
        )
        if s.execute(_FIJAR_ENVIO, {"e": envio_id, "n": novedad_id}).rowcount == 0:  # type: ignore[attr-defined]
            # Defensa ante una carrera que el candado no cubrió: el error que corresponda, sin escribir.
            _exigir_sobrante_libre(s.execute(_NOVEDAD, parametros).mappings().one_or_none())
            raise SobranteYaCapturado()
        return leer_captura(s, envio_id)

    cuerpo = {
        "relacion_id": str(relacion_id),
        "novedad_id": str(novedad_id),
        **_cuerpo(datos),
    }
    return _idempotente(s, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
