"""Entradas y salidas de la API de hojas de ruta (fase 3.1; ADR-029; regla 7: horas en UTC con zona).

Contratos de todo el módulo: la vida de la hoja (este plan), la asignación por escaneo desde la consola y la
pantalla del repartidor (planes siguientes). Las entradas rechazan campos de más (`extra="forbid"`). Las
salidas van **sin datos del destinatario** (nombre, teléfono, dirección; Ley 1581, minimización): solo guía,
código del bulto, cuenta, municipio y estados (T-3.1-35). Los avisos y motivos son códigos estables que la
interfaz traduce.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.bodega.esquemas import CandidatoBultoOut, LecturaBodegaIn
from app.modules.cuentas.esquemas import ReceptorOpcionOut
from app.modules.envios.esquemas import HoraUTC
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.vencimientos import Nivel

EstadoHoja = Literal["ABIERTA", "EN_CURSO", "CERRADA"]
#: Avisos de la hoja: los de aptitud que no bloquean (D-16), el repartidor sin municipios (P5 de ADR-029) y
#: los bultos asignados que el repartidor aún no recibió (P3).
AvisoHoja = Literal[
    "SOAT_POR_VENCER",
    "RTM_POR_VENCER",
    "LICENCIA_POR_VENCER",
    "SIN_MUNICIPIOS",
    "ASIGNADOS_SIN_RECIBIR",
]
Kilometraje = Annotated[int, Field(ge=0, le=10_000_000)]


# --- la hoja (crear, cambiar vehículo, salida, lista, detalle) --------------------------------------------


class HojaIn(BaseModel):
    """Crear la hoja de un repartidor (ficha `repartidores.id`) en una fecha de Bogotá de hoy a hoy + 7 (por
    defecto hoy). Sin `vehiculo_id` toma el vehículo por defecto del repartidor (D-14). Sin datos del
    destinatario (Ley 1581)."""

    model_config = ConfigDict(extra="forbid")

    repartidor_id: uuid.UUID
    fecha: date | None = None
    vehiculo_id: uuid.UUID | None = None


class CambioVehiculoIn(BaseModel):
    """Cambiar el vehículo de una hoja ABIERTA (D-06). Sin datos del destinatario (Ley 1581)."""

    model_config = ConfigDict(extra="forbid")

    vehiculo_id: uuid.UUID


class SalidaIn(BaseModel):
    """Registrar la salida de la hoja (D-17): kilometraje opcional y la hora del dispositivo (regla 7). Quién
    autoriza y la hora del servidor los pone la API. Sin datos del destinatario (Ley 1581)."""

    model_config = ConfigDict(extra="forbid")

    km: Kilometraje | None = None
    hora_dispositivo: HoraUTC | None = None


class AvisoHojaOut(BaseModel):
    """Un aviso que no bloquea; `cantidad` solo en ASIGNADOS_SIN_RECIBIR."""

    codigo: AvisoHoja
    cantidad: int | None = None


class _CabeceraHoja(BaseModel):
    id: uuid.UUID
    numero: int
    fecha: date
    estado: EstadoHoja
    repartidor_id: uuid.UUID
    repartidor_nombre: str
    vehiculo_id: uuid.UUID
    vehiculo_placa: str
    capacidad: int
    salida_en: HoraUTC | None = None
    #: D-16, D-24: efectivo de recaudo cobrado y aún no legalizado en poder del repartidor de la hoja,
    #: derivado de los RECAUDO_COBRADO. Con `recaudo.ver` el valor (0 sin cobros); sin él, null (bodega ve
    #: la hoja pero no el dinero).
    recaudo_en_poder: Decimal | None = None


class HojaResumenOut(_CabeceraHoja):
    """Una hoja en la lista del día: `asignados` = bultos ASIGNADO (por recibir) y `recibidos` = el resto de
    los bultos con esta hoja vigente."""

    asignados: int
    recibidos: int


class BultoHojaOut(BaseModel):
    """Un bulto de la hoja, sin datos del destinatario: guía, código mostrado, «n de N», cuenta, municipio."""

    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    guia: str
    codigo_mostrado: str
    posicion: str
    cuenta: str
    municipio: str | None
    estado: EstadoOperativo
    #: D-14 de 4.3: plazo de entrega del envío y su nivel en el semáforo; `nivel` null si no hay plazo o si el
    #: bulto o el envío ya están en estado terminal. En «Mi hoja» del repartidor van los dos en null.
    fecha_limite: HoraUTC | None = None
    nivel: Nivel | None = None


class HojaOut(_CabeceraHoja):
    """Detalle de la hoja: bultos por recibir (`asignados`) y recibidos, con la salida, el regreso (R34, fase
    3.4: quién recibió el vehículo, hora del servidor y del dispositivo y kilometraje) y los avisos."""

    creado_en: HoraUTC
    salida_autorizada_por: uuid.UUID | None = None
    salida_hora_dispositivo: HoraUTC | None = None
    salida_km: int | None = None
    regreso_recibido_por: uuid.UUID | None = None
    regreso_recibido_por_nombre: str | None = None
    regreso_en: HoraUTC | None = None
    regreso_hora_dispositivo: HoraUTC | None = None
    regreso_km: int | None = None
    #: D-13, D-14: lo COBRADO sin legalizar de todas las hojas del repartidor (también de días anteriores).
    #: Con `recaudo.ver` el valor (0 sin cobros); sin él, null.
    recaudo_en_poder_repartidor: Decimal | None = None
    asignados: list[BultoHojaOut]
    recibidos: list[BultoHojaOut]
    avisos: list[AvisoHojaOut]
    #: Instante con el que se calculó el nivel de los bultos.
    calculado_en: HoraUTC | None = None


# --- asignación por escaneo desde la consola (D-09..D-13) -------------------------------------------------

ResultadoAsignacion = Literal[
    "ASIGNABLE",
    "EN_ESTA_HOJA",
    "EN_OTRA_HOJA",
    "RETENIDO",
    "NO_ASIGNABLE",
    "AMBIGUO",
    "LEER_CODIGO_BULTO",
    "NO_ENCONTRADO",
    "AGOTADO",
    "INTENTOS_AGOTADOS",
    "EN_PODER_REPARTIDOR",
    "POR_DEVOLVER",
]
AvisoAsignacion = Literal["ZONA_FUERA", "SIN_ZONA", "VENCIDO", "VENCE_HOY", "CAPACIDAD_SUPERADA", "OTRA_HOJA"]


class OtraHojaOut(BaseModel):
    """La hoja en la que ya está el bulto (EN_OTRA_HOJA) o la de otro bulto del mismo envío (OTRA_HOJA)."""

    hoja_ruta_id: uuid.UUID
    numero: int
    fecha: date
    repartidor_nombre: str


class LecturaAsignacionOut(BaseModel):
    """Lo leído en la pantalla de asignar, sin escribir nada (dos pasos como clasificar).

    - ASIGNABLE: se puede asignar a esta hoja, con sus `avisos` (no bloquean, D-10, D-11).
    - EN_ESTA_HOJA: ya está en esta hoja; EN_OTRA_HOJA: asignado en otra (`otra_hoja`, `movible`, D-12).
    - RETENIDO: BLOQUEADO_BODEGA con el motivo vigente; NO_ASIGNABLE: otro estado (`estado_bulto`).
    - AMBIGUO (`candidatos`), LEER_CODIGO_BULTO, NO_ENCONTRADO, AGOTADO: nada que asignar. AGOTADO (3.1) es
      «todos los bultos de la guía ya están en esta hoja»; no tiene que ver con los intentos.
    - INTENTOS_AGOTADOS (fase 3.4, D-06, D-07): el envío agotó los intentos del contrato (`intentos_usados`
      de `intentos_maximo`, o la ventana venció el `ventana_vence`); no se asigna hasta que el coordinador
      decida (intento extra). Es la excepción a «los avisos no bloquean»: la API lo rechaza también al
      escribir (409 INTENTOS_AGOTADOS); la lectura solo informa.
    - EN_PODER_REPARTIDOR (CR-02 de la revisión de 3.4): el bulto (REPROGRAMADO) sigue con el repartidor de
      `otra_hoja`; vuelve primero a bodega con el retorno del cierre de esa hoja. La API rechaza el ASIGNADO
      (409 EN_PODER_REPARTIDOR).
    - POR_DEVOLVER (D-01 de 4.1, ADR-035 §3): el coordinador decidió devolver el envío; no se asigna ni se
      mueve (409 POR_DEVOLVER) mientras no cancele la decisión. Con `otra_hoja` si el bulto ya está en otra.
    - `fecha_acordada` (D-08, D-10): en ASIGNABLE y EN_PODER_REPARTIDOR, la fecha acordada vigente con el
      destinatario; solo de referencia, no bloquea ni crea la hoja de ese día.
    - `fecha_limite` y `nivel` (D-14 de 4.3): plazo de entrega del envío del bulto leído y su nivel, calculado
      en `calculado_en`; `nivel` null sin plazo o en estado terminal. Sin bulto, los tres en null.

    `posicion` es «n de N» del envío; `en_esta_hoja`, «N de M bultos del envío en esta hoja» (en ASIGNABLE
    cuenta el que se asignará); `ocupacion`, «N de M» bultos de la hoja contra la capacidad del vehículo (en
    ASIGNABLE cuenta el que se asignará: son las cifras de CAPACIDAD_SUPERADA).
    """

    resultado: ResultadoAsignacion
    bulto_id: uuid.UUID | None = None
    envio_id: uuid.UUID | None = None
    guia_lucg: str | None = None
    codigo_mostrado: str | None = None
    posicion: str | None = None
    cuenta_id: uuid.UUID | None = None
    cuenta: str | None = None
    municipio_codigo: str | None = None
    municipio: str | None = None
    estado_bulto: EstadoOperativo | None = None
    avisos: list[AvisoAsignacion] = []
    en_esta_hoja: str | None = None
    ocupacion: str | None = None
    otra_hoja: OtraHojaOut | None = None
    movible: bool = False
    motivo_retenido: str | None = None
    elegido_por_guia: bool = False
    candidatos: list[CandidatoBultoOut] = []
    intentos_usados: int | None = None
    intentos_maximo: int | None = None
    ventana_vence: date | None = None
    fecha_acordada: date | None = None
    fecha_limite: HoraUTC | None = None
    nivel: Nivel | None = None
    calculado_en: HoraUTC | None = None


class AsignacionIn(BaseModel):
    """Asignar un bulto a la hoja (ASIGNADO). La `Idempotency-Key` la genera la consola por lectura. Sin datos
    del destinatario (Ley 1581)."""

    model_config = ConfigDict(extra="forbid")

    bulto_id: uuid.UUID
    hora_dispositivo: HoraUTC


class AsignacionOut(BaseModel):
    """Resultado de asignar: ASIGNADO (con el evento) o EN_ESTA_HOJA (ya estaba, sin evento), con «N de M»."""

    resultado: Literal["ASIGNADO", "EN_ESTA_HOJA"]
    evento_id: uuid.UUID | None = None
    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    hoja_ruta_id: uuid.UUID
    estado_bulto: EstadoOperativo
    en_esta_hoja: int
    capacidad: int


class DesasignacionIn(BaseModel):
    """Quitar un bulto ASIGNADO de la hoja (DESASIGNADO, D-07). Sin datos del destinatario (Ley 1581)."""

    model_config = ConfigDict(extra="forbid")

    bulto_id: uuid.UUID
    hora_dispositivo: HoraUTC


class DesasignacionOut(BaseModel):
    """Resultado de desasignar: el bulto vuelve a DISPONIBLE_ASIGNACION sin hoja."""

    evento_id: uuid.UUID
    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    estado_bulto: EstadoOperativo
    en_esta_hoja: int


class MovimientoIn(BaseModel):
    """Mover un bulto ASIGNADO de otra hoja a esta (D-12): DESASIGNADO y ASIGNADO en una transacción.
    `confirma` debe ser `true`. Sin datos del destinatario (Ley 1581)."""

    model_config = ConfigDict(extra="forbid")

    bulto_id: uuid.UUID
    confirma: Literal[True]
    hora_dispositivo: HoraUTC


class MovimientoOut(BaseModel):
    """Resultado de mover: los dos eventos y la hoja de origen."""

    desasignado_id: uuid.UUID
    asignado_id: uuid.UUID
    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    hoja_origen_id: uuid.UUID
    hoja_ruta_id: uuid.UUID
    en_esta_hoja: int
    capacidad: int


# --- pantalla del repartidor (D-01..D-04) -----------------------------------------------------------------

ResultadoRepartidor = Literal[
    "RECIBIDO",
    "YA_RECIBIDO",
    "TRANSFERIBLE",
    "NO_EN_TU_HOJA",
    "AMBIGUO",
    "LEER_CODIGO_BULTO",
    "NO_ENCONTRADO",
    "SIN_HOJA",
]


class HojaRepartidorOut(BaseModel):
    """La hoja del repartidor de la sesión con sus bultos por recibir y recibidos."""

    id: uuid.UUID
    numero: int
    fecha: date
    estado: EstadoHoja
    vehiculo_placa: str
    por_recibir: list[BultoHojaOut]
    recibidos: list[BultoHojaOut]


class MiHojaOut(BaseModel):
    """«Mi hoja» de una fecha (por defecto hoy en Bogotá); `hoja` es null si el repartidor no tiene hoja."""

    fecha: date
    hoja: HojaRepartidorOut | None


#: Lectura del driver: código leído y hora del dispositivo (misma forma que la lectura de bodega).
RecepcionIn = LecturaBodegaIn


class RecepcionOut(BaseModel):
    """Resultado de leer un bulto en el driver (D-02): RECIBIDO registra CUSTODIA_REPARTIDOR en la misma
    llamada; TRANSFERIBLE lleva el nombre de quien lo tiene; lo demás no escribe nada."""

    resultado: ResultadoRepartidor
    evento_id: uuid.UUID | None = None
    bulto_id: uuid.UUID | None = None
    envio_id: uuid.UUID | None = None
    guia_lucg: str | None = None
    codigo_mostrado: str | None = None
    posicion: str | None = None
    municipio: str | None = None
    estado_bulto: EstadoOperativo | None = None
    entrega_repartidor_nombre: str | None = None
    recibidos: int | None = None
    total: int | None = None
    candidatos: list[CandidatoBultoOut] = []


class TransferenciaIn(BaseModel):
    """Recibir un bulto que tiene otro repartidor (D-03), después de una lectura TRANSFERIBLE. Sin datos del
    destinatario (Ley 1581)."""

    model_config = ConfigDict(extra="forbid")

    bulto_id: uuid.UUID
    hora_dispositivo: HoraUTC


class TransferenciaOut(BaseModel):
    """Resultado de la transferencia: el bulto queda en poder de quien recibe y en su hoja de hoy."""

    evento_id: uuid.UUID
    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    hoja_ruta_id: uuid.UUID
    estado_bulto: EstadoOperativo


# --- ruta descargada al teléfono (fase 3.2; D-06, D-07, D-12; ADR-030 §5) ----------------------------------
#
# Excepción explícita a T-3.1-47: solo con teléfono activo (ADR-030 §5). La parada lleva los datos mínimos del
# destinatario para entregar (nombre, teléfono, dirección, indicaciones, recaudo) y nada más del envío.

ResultadoLectura = Literal["BULTO", "LEER_CODIGO_BULTO", "AMBIGUO"]


class BultoParadaOut(BaseModel):
    """Un bulto de la parada: código que ve la operación, «n de N» del envío y estado."""

    bulto_id: uuid.UUID
    codigo_mostrado: str
    posicion: str
    estado: EstadoOperativo


class ReglasEntregaOut(BaseModel):
    """Reglas del contrato vigente de la cuenta para entregar sin red (fase 3.3; D-09, D-12; regla 5).

    `receptores` = `receptores_permitidos` ∩ catálogo activo, ya filtrado por `firma_delegada_permitida` (sin
    ella, solo DESTINATARIO). El servidor las revalida al sincronizar la ENTREGA (T-3.3-44). Cada receptor es
    el `ReceptorOpcionOut` de `cuentas.esquemas` (código y nombre): un solo esquema en el OpenAPI."""

    evidencias_requeridas: list[Literal["foto", "firma"]]
    receptores: list[ReceptorOpcionOut]
    firma_requerida: bool
    recaudo_permitido: bool


EstadoRecaudo = Literal["NO_APLICA", "PENDIENTE", "COBRADO", "LEGALIZADO", "GIRADO"]


#: Docstring de los campos de intentos que solo guían a la app (D-15, regla 5).
_SOLO_PARA_MOSTRAR = (
    "Solo para mostrar y limitar el selector: la app no decide con ellos; la API valida"
    " FECHA_FUERA_DE_VENTANA (D-15, ADR-034 §11)."
)


class ParadaRutaOut(BaseModel):
    """Un envío de la hoja con los datos mínimos para entregarlo (D-06). Teléfono, WhatsApp y mapa los calcula
    la API (D-10, regla 5). Un envío IMILE llega sin destinatario: esos campos van en null.

    `reglas_entrega` son las del contrato de la cuenta (D-09); `recaudo` solo con `recaudo_permitido` y monto
    > 0, y `estado_recaudo` dice si ya se cobró (D-16). Nunca lleva datos de un receptor (D-10).

    Fase 3.4 (D-05..D-08): `intentos_usados` / `intentos_maximo` / `intentos_agotados` y `fecha_acordada` los
    calcula `envios.intentos.politicas_de` a la hora de la descarga. Solo para mostrar: la app no decide con
    ellos; la API aplica la política al registrar (regla 5).

    Fase 3.5 (D-15, ADR-034 §11): `ventana_vence` (último día de la ventana, solo para mostrarlo) y
    `reprogramar_hasta` (`envios.intentos.reprogramar_hasta_de` simulando el INTENTO_FALLIDO de hoy: la fecha
    acordada más lejana que la API aceptaría; null = ninguna, decide el coordinador).

    Fase 4.3 (D-14, ADR-037 §8): `fecha_limite` del envío y `amarillo_desde` (el límite menos las horas de
    amarillo del contrato de su cuenta); sin plazo, los dos en null. Van instantes y nunca un nivel: la app
    los compara sin red y la versión de la ruta no cambia con el reloj."""

    envio_id: uuid.UUID
    guia_lucg: str
    cuenta: str
    destinatario: str | None
    telefono: str | None
    whatsapp: str | None
    direccion: str | None
    municipio: str | None
    zona: str | None
    indicaciones: str | None
    recaudo: Decimal | None
    estado_recaudo: EstadoRecaudo
    reglas_entrega: ReglasEntregaOut
    mapa: str | None
    bultos: list[BultoParadaOut]
    intentos_usados: int
    intentos_maximo: int
    intentos_agotados: bool
    fecha_acordada: date | None
    ventana_vence: date | None = Field(default=None, description=_SOLO_PARA_MOSTRAR)
    reprogramar_hasta: date | None = Field(default=None, description=_SOLO_PARA_MOSTRAR)
    fecha_limite: HoraUTC | None = Field(default=None, description=_SOLO_PARA_MOSTRAR)
    amarillo_desde: HoraUTC | None = Field(default=None, description=_SOLO_PARA_MOSTRAR)


class LecturaRutaOut(BaseModel):
    """Lo que respondería el servidor a un código leído (`identificar_bulto(elegir_por_guia=False)`): el bulto
    de esta hoja, leer la etiqueta del bulto o ambiguo (D-12, D-16). El teléfono solo busca aquí."""

    codigo: str
    resultado: ResultadoLectura
    bulto_id: uuid.UUID | None = None


class CausaRutaOut(BaseModel):
    """Causa activa del catálogo `app.causas_novedad` con la evidencia que exige (fase 3.4, D-02, D-04). La
    app la muestra sin red y pide la foto o la nota; la API lo revalida al sincronizar (regla 5)."""

    codigo: str
    nombre: str
    categoria: str
    exige_foto: bool
    exige_nota: bool


class HojaDescargadaOut(BaseModel):
    """Cabecera de la hoja de hoy en la ruta descargada."""

    id: uuid.UUID
    numero: int
    estado: EstadoHoja
    vehiculo_placa: str


class RutaDescargadaOut(BaseModel):
    """La ruta de hoy para trabajar sin red (D-06, D-07). `version` es la huella del contenido sin
    `generada_en`: misma ruta ⇒ misma versión. Sin hoja hoy: `hoja` null y listas vacías. `causas` (fase 3.4,
    D-02) son las activas del catálogo ordenadas por código, una vez por ruta, también sin hoja; entran en la
    huella (cambiar el catálogo cambia `version`)."""

    fecha: date
    generada_en: HoraUTC
    version: str
    hoja: HojaDescargadaOut | None
    paradas: list[ParadaRutaOut]
    lecturas: list[LecturaRutaOut]
    causas: list[CausaRutaOut]
