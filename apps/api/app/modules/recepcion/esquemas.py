"""Salida de la API de relaciones de llegada (D-01, D-04; regla 7: horas en UTC con zona).

Los motivos del reporte por fila son códigos fijos: nunca llevan valores de celdas (datos personales).
"""

import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.modules.envios.esquemas import CandidatoOut, HoraDispositivo, HoraUTC
from app.modules.recepcion.contenido import Renglon, TipoActa, TotalesActa
from app.modules.tarifas.esquemas import PrecioEnvioOut

EstadoRelacion = Literal["IMPORTANDO", "ABIERTA", "EN_RECEPCION", "CERRADA", "FALLIDA"]
FormatoRelacion = Literal["XLSX", "CSV"]
ResultadoFilaRelacion = Literal["creada", "repetida", "error"]


class RelacionOut(BaseModel):
    """Una relación de llegada con los contadores de su importación."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cuenta_id: uuid.UUID
    cuenta_nombre: str
    nombre_archivo: str | None
    #: Null en una relación de captura (no hay archivo, D-03 de 2.4).
    sha256: str | None
    formato: FormatoRelacion | None
    origen: Literal["ARCHIVO", "CAPTURA"]
    fecha_anunciada: date
    estado: EstadoRelacion
    filas_total: int | None
    envios_creados: int
    filas_repetidas: int
    filas_error: int
    codigo_error: str | None
    creado_por: uuid.UUID
    creado_en: HoraUTC
    actualizado_en: HoraUTC
    cerrada_en: HoraUTC | None


class PaginaRelacionesOut(BaseModel):
    """Página de relaciones, la más reciente primero (misma forma que importaciones)."""

    total: int
    posicion: int
    limite: int
    items: list[RelacionOut]


class FilaRelacionOut(BaseModel):
    """Resultado de una fila del archivo. `motivo` es un código fijo, sin valores."""

    model_config = ConfigDict(from_attributes=True)

    fila: int
    resultado: ResultadoFilaRelacion
    referencia: str | None
    envio_id: uuid.UUID | None
    motivo: str | None


class Avance(BaseModel):
    """Avance de la recepción, calculado en la API (regla 5: el navegador solo lo muestra).

    `esperados` es exactamente la lista de bultos de la relación (D-04).
    """

    esperados: int
    recibidos: int
    faltantes: int
    sobrantes: int
    danados: int


class DetalleRelacionOut(RelacionOut):
    """Relación con su avance y una página del reporte por fila; `siguiente_fila` abre la página siguiente."""

    avance: Avance
    filas: list[FilaRelacionOut]
    siguiente_fila: int | None


class CuentaRelacionOut(BaseModel):
    """Cuenta que puede subir relaciones: ACTIVA y sin conector IMILE (D-03)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nombre: str
    tipo: str


# --- recepción por escaneo (D-05, D-07, D-08, D-09; R31) -------------------------------------------

ResultadoLectura = Literal[
    "RECIBIDO",
    "RECIBIDO_OTRA_RELACION",
    "DANO_REGISTRADO",
    "YA_RECIBIDO",
    "NO_ENCONTRADO",
    "AMBIGUO",
    "LEER_CODIGO_BULTO",
]
#: Longitud máxima de lo leído por lector o cámara (tras quitar espacios en los extremos).
MAX_CODIGO_LEIDO = 200
MAX_OBSERVACION = 500


def _recortar(v: object) -> object:
    return v.strip() if isinstance(v, str) else v


CodigoLeido = Annotated[
    str, BeforeValidator(_recortar), StringConstraints(min_length=1, max_length=MAX_CODIGO_LEIDO)
]
Observacion = Annotated[str, BeforeValidator(_recortar), StringConstraints(max_length=MAX_OBSERVACION)]
#: Id de una foto subida (sha256 en hexadecimal); el formato lo valida el servicio (FOTO_NO_ENCONTRADA).
FotoId = Annotated[str, Field(max_length=64)]


class DanoIn(BaseModel):
    """Bulto dañado o con rótulo ilegible (D-09). Causa, origen y foto se validan en el servicio para
    responder con códigos estables (CAUSA_INVALIDA, ORIGEN_INVALIDO, FOTO_OBLIGATORIA, FOTO_NO_ENCONTRADA)."""

    model_config = ConfigDict(extra="forbid")

    causa: Annotated[str, Field(max_length=50)]
    origen: Annotated[str, Field(max_length=20)]
    foto_id: FotoId | None = None
    observacion: Observacion | None = None


class LecturaIn(BaseModel):
    """Una lectura del lector o la cámara; la `Idempotency-Key` la genera la consola por lectura."""

    model_config = ConfigDict(extra="forbid")

    codigo: CodigoLeido
    danado: DanoIn | None = None
    hora_dispositivo: HoraDispositivo


class CandidatoLecturaOut(CandidatoOut):
    """Candidato de una lectura AMBIGUO (D-03): el envío con la relación que lo anunció; la consola enlaza la
    relación para recibirlo desde su sesión."""

    relacion_id: uuid.UUID | None = None
    fecha_anunciada: date | None = None


class LecturaOut(BaseModel):
    """Resultado de una lectura (D-05, D-07, D-09).

    - RECIBIDO / RECIBIDO_OTRA_RELACION: se recibió un bulto (en esta relación o en `relacion_id`).
    - DANO_REGISTRADO: el bulto ya estaba recibido y solo se registró la diferencia (D-09).
    - YA_RECIBIDO: no queda bulto por recibir (sin evento).
    - NO_ENCONTRADO: nada de la cuenta coincide (sin escribir y sin detalles de otras cuentas).
    - AMBIGUO: el código está por recibir en varias relaciones de la cuenta (o señala varios envíos); cada
      candidato trae su relación.
    - LEER_CODIGO_BULTO: se leyó la referencia o la guía LUCG de un envío cuyos bultos traen código propio;
      no se recibe nada y hay que leer el rótulo de la caja (ME-01, ADR-026).

    `codigo_bulto` es el del bulto recibido (la consola lo reenvía al marcar un daño, T-2.3-85) y
    `posicion` es «2 de 3» dentro del envío. `avance` es el de la relación de la sesión.
    `admite_sobrante` dice si lo leído puede registrarse como sobrante: está fuera de toda relación abierta de
    la cuenta (D-08); un bulto anunciado, aunque ya recibido, no lo admite (ME-05).
    """

    resultado: ResultadoLectura
    relacion_id: uuid.UUID | None = None
    envio_id: uuid.UUID | None = None
    guia_lucg: str | None = None
    bulto_id: uuid.UUID | None = None
    codigo_bulto: str | None = None
    posicion: str | None = None
    avance: Avance
    candidatos: list[CandidatoLecturaOut] = []
    admite_sobrante: bool = False


class SobranteIn(BaseModel):
    """Sobrante confirmado por el operador (D-08): código leído, observación y foto opcional."""

    model_config = ConfigDict(extra="forbid")

    codigo: CodigoLeido
    observacion: Observacion | None = None
    foto_id: FotoId | None = None


class SobranteOut(BaseModel):
    """Novedad SOBRANTE de la relación (sin envío ni evento); `acta_id` null hasta que un acta la incluye."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    codigo_leido: str
    observacion: str | None
    foto_id: str | None
    registrado_por: uuid.UUID
    registrado_en: HoraUTC
    acta_id: uuid.UUID | None
    #: Envío capturado desde el sobrante (D-02 de 2.4); null mientras no se capture.
    envio_id: uuid.UUID | None = None
    guia_lucg: str | None = None


class SobranteCreadoOut(SobranteOut):
    """Sobrante recién registrado, con el avance de la relación.

    `ya_registrado`: el código ya era sobrante de la relación fuera de acta; se devuelve ese sin otra novedad.
    """

    avance: Avance
    ya_registrado: bool = False


# --- captura rápida (D-01..D-05 de 2.4; ADR-027) ---------------------------------------------------------

#: Tope de cada texto de la captura; las reglas finas (largos, formatos) son las de la plantilla (D-04).
MAX_TEXTO_CAPTURA = 500
TextoCaptura = Annotated[str, Field(max_length=MAX_TEXTO_CAPTURA)]


class DatosCapturaIn(BaseModel):
    """Los datos de un envío capturado en bodega, con las columnas de la plantilla (D-04).

    Se validan en el servicio con `plantilla.validar_datos` (mismos motivos que la relación por archivo); por
    eso `bultos` no lleva rango aquí: 0 o más de 99 dan BULTOS_FUERA_DE_RANGO, como en el archivo. Los montos
    son texto es-CO y el peso, texto con coma o punto decimal (`envios.pesos.leer_peso`), del envío completo.
    `hora_dispositivo` es la hora del navegador (regla 7).
    """

    model_config = ConfigDict(extra="forbid")

    referencia: TextoCaptura | None = None
    bultos: int
    destinatario: TextoCaptura
    telefono: TextoCaptura
    direccion: TextoCaptura
    municipio: TextoCaptura
    valor_declarado: TextoCaptura | None = None
    recaudo: TextoCaptura | None = None
    observaciones: TextoCaptura | None = None
    peso: TextoCaptura | None = None
    remitente_nombre: TextoCaptura | None = None
    remitente_telefono: TextoCaptura | None = None
    hora_dispositivo: HoraDispositivo | None = None


class CapturaIn(DatosCapturaIn):
    """«Nuevo envío» (D-03): la cuenta y si la caja está en bodega (se recibe en el mismo acto)."""

    cuenta_id: uuid.UUID
    caja_aqui: bool


class EnvioDeSobranteIn(DatosCapturaIn):
    """Envío creado desde un sobrante (D-02): `bultos` son las cajas presentes, que se reciben todas."""


class EtiquetaBultoOut(BaseModel):
    """Un bulto del envío capturado con el código de su etiqueta LUCG (`<guía>-NN`)."""

    bulto_id: uuid.UUID
    posicion: int
    total: int
    codigo_etiqueta: str


class CapturaOut(BaseModel):
    """Envío capturado (sin datos del destinatario): `id` es el envío; `recibido` si ningún bulto sigue en
    GUIA_CREADA."""

    id: uuid.UUID
    guia_lucg: str
    relacion_id: uuid.UUID
    estado_operativo: str
    recibido: bool
    bultos: list[EtiquetaBultoOut]
    #: D-16 de 5.1: solo en «Nuevo envío» y con `tarifas.ver`; null en el de un sobrante, que usa bodega.
    precio: PrecioEnvioOut | None = None


class FotoOut(BaseModel):
    """Foto subida: `foto_id` es el sha256 de los bytes (idempotente por contenido)."""

    foto_id: str


class UrlFotoOut(BaseModel):
    """URL firmada de solo lectura de una foto de la relación."""

    url: str
    expira_en_segundos: int


class AnulacionIn(BaseModel):
    """Deshacer una lectura errónea (D-10): CORRECCION del bulto a GUIA_CREADA con custodia de la cuenta."""

    model_config = ConfigDict(extra="forbid")

    bulto_id: uuid.UUID
    motivo: Annotated[str, BeforeValidator(_recortar), StringConstraints(min_length=1, max_length=500)]


class AnulacionOut(BaseModel):
    """La CORRECCION registrada y el avance de la relación después de ella."""

    evento_id: uuid.UUID
    bulto_id: uuid.UUID
    avance: Avance


class LecturaRecienteOut(BaseModel):
    """Una RECEPCION_ESCANEO de un bulto de la relación (sin datos del destinatario)."""

    model_config = ConfigDict(from_attributes=True)

    evento_id: uuid.UUID
    envio_id: uuid.UUID
    bulto_id: uuid.UUID
    codigo_bulto: str
    posicion: str
    estado_bulto: str
    actor_id: uuid.UUID | None
    hora_servidor: HoraUTC
    hora_dispositivo: HoraUTC | None


class EstadoRecepcionOut(BaseModel):
    """Sesión de recepción: avance, últimas 20 lecturas (la más reciente primero) y sobrantes."""

    relacion: RelacionOut
    avance: Avance
    lecturas: list[LecturaRecienteOut]
    sobrantes: list[SobranteOut]
    #: La cuenta exige el remitente al crear el envío de un sobrante (OCASIONAL, D-04 de 2.4): la bodega no ve
    #: el tipo de la cuenta y la consola muestra los campos desde el principio (ME-03).
    exige_remitente: bool


# --- acta de recepción (D-10, D-11, D-12; R31) ----------------------------------------------------------

EstadoActa = Literal["EMITIDA", "ACEPTADA_TACITA", "OBJETADA", "RESUELTA"]
EstadoNotificacion = Literal["PENDIENTE", "ENVIADA", "FALLIDA"]
MAX_TEXTO_ACTA = 1000
TextoActa = Annotated[
    str, BeforeValidator(_recortar), StringConstraints(min_length=1, max_length=MAX_TEXTO_ACTA)
]


class ActaOut(BaseModel):
    """Un acta emitida, sin renglones. `totales` son los de la relación al cerrar; `vence_en` es null hasta
    que la notificación sale (D-12)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cuenta_id: uuid.UUID
    relacion_id: uuid.UUID
    numero: int
    tipo: TipoActa
    estado: EstadoActa
    huella: str
    cerrada_por: uuid.UUID
    cerrada_en: HoraUTC
    vence_en: HoraUTC | None
    aceptada_en: HoraUTC | None
    pdf_listo: bool
    totales: TotalesActa


class PaginaActasOut(BaseModel):
    """Página de actas, la más reciente primero."""

    total: int
    posicion: int
    limite: int
    items: list[ActaOut]


class NotificacionActaOut(BaseModel):
    """La notificación más reciente del acta, sin destinatarios."""

    model_config = ConfigDict(from_attributes=True)

    estado: EstadoNotificacion
    enviada_en: HoraUTC | None
    #: Código estable del último fallo (p. ej. SIN_DESTINATARIOS); nunca el mensaje del proveedor.
    codigo_error: str | None = None


class RenglonActaOut(Renglon):
    """Renglón congelado más el id de su foto (sha256), que no entra en la huella: la consola pide su URL
    firmada por `/relaciones/{relacion_id}/fotos/{foto_id}/url` bajo demanda."""

    foto_id: str | None = None


class ActaDetalleOut(ActaOut):
    """Acta con sus renglones congelados (huella verificada al leer), objeción, resolución y notificación."""

    huella_verificada: Literal[True] = True
    renglones: list[RenglonActaOut]
    objecion_recibida_en: HoraUTC | None
    objecion_motivo: str | None
    resuelta_en: HoraUTC | None
    resolucion: str | None
    notificacion: NotificacionActaOut | None


class CierreRelacionIn(BaseModel):
    """El coordinador da por cerrada la relación (D-11): los faltantes siguen por recibir."""

    model_config = ConfigDict(extra="forbid")

    motivo: TextoActa


class ObjecionIn(BaseModel):
    """Objeción de la cuenta (respondió el correo), registrada por el coordinador (D-12)."""

    model_config = ConfigDict(extra="forbid")

    recibida_en: HoraDispositivo
    motivo: TextoActa


class ResolucionIn(BaseModel):
    """Resolución de una objeción (D-12)."""

    model_config = ConfigDict(extra="forbid")

    resolucion: TextoActa


class UrlPdfActaOut(BaseModel):
    """URL firmada de solo lectura del PDF del acta."""

    url: str
    expira_en_segundos: int


class ReenvioOut(BaseModel):
    """Notificación del acta en curso tras pedir el reenvío (la nueva o la PENDIENTE que ya había)."""

    id: uuid.UUID
    acta_id: uuid.UUID
