"""Entradas y salidas de la API de devoluciones (fase 4.1, D-01..D-06; ADR-035).

Las entradas rechazan campos de más (`extra="forbid"`) y recortan los textos. Las salidas no llevan datos del
destinatario ni la observación libre. `motivo` y `motivo_crc` van siempre en campos separados (ADR-035 §2).
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

from app.core.errors import ErrorDominio
from app.modules.envios.devolucion import AccionDevolucion
from app.modules.envios.esquemas import ConEstadoPresentado, HoraUTC
from app.modules.envios.estados import EstadoOperativo
from app.modules.recepcion.esquemas import CodigoLeido, EstadoNotificacion

#: Tope de códigos o envíos de un marcado (T-4.1-17).
MAX_CODIGOS = 200
#: Tope de bultos de un recibo. No baja aunque baje el de los lotes: los ya cerrados se tienen que recibir.
MAX_BULTOS_RECIBO = 500

EstadoDevolucion = Literal["POR_DEVOLVER", "EN_LOTE", "CANCELADA"]
ResultadoConsulta = Literal[
    "SE_PUEDE", "YA_POR_DEVOLVER", "EN_DEVOLUCION", "NO_DEVOLVIBLE", "AMBIGUO", "NO_ENCONTRADO"
]
ResultadoMarca = Literal["MARCADO", "YA_POR_DEVOLVER", "EN_DEVOLUCION", "NO_DEVOLVIBLE", "NO_ENCONTRADO"]
#: Estado del lote como se muestra: CON_DIFERENCIAS, RECIBIDO y SIN_RECIBO se derivan al leer (ADR-035 §4).
EstadoLote = Literal[
    "ABIERTO",
    "CERRADO",
    "LISTO_PARA_RECOGER",
    "CON_SALIDA",
    "CON_DIFERENCIAS",
    "RECIBIDO",
    "SIN_RECIBO",
    "ANULADO",
]
ResultadoLecturaLote = Literal[
    "AGREGADO",
    "YA_EN_LOTE",
    "OTRA_CUENTA",
    "NO_POR_DEVOLVER",
    "NO_DEVOLVIBLE",
    "AMBIGUO",
    "LEER_CODIGO_BULTO",
    "NO_ENCONTRADO",
]
#: Lo que la consola puede ofrecer sobre un lote, según su estado (regla 5).
AccionLote = Literal[
    "ESCANEAR",
    "CERRAR",
    "ANULAR",
    "REGISTRAR_SALIDA",
    "CONFIRMAR_RECIBO",
    "REENVIAR_CORREO",
    "EDITAR_REFERENCIA",
]
#: Lo que se puede hacer con un bulto del lote (D-12).
AccionBulto = Literal["DECLARAR_SINIESTRO"]
MimeActaFirmada = Literal["image/jpeg", "application/pdf"]
Modalidad = Literal["LUCG_ENVIA", "CUENTA_RECOGE"]
MarcaBulto = Literal["DIFERENCIA", "ENTREGADO_POR_IMILE"]
CodigoRazonCierre = Literal["VACIO", "INCOMPLETOS", "CAMBIARON"]
#: CAMBIO: está en el lote y ya no puede ir. POR_ESCANEAR: falta en el lote y su envío ya tiene otro bulto.
RazonImpedimento = Literal["CAMBIO", "POR_ESCANEAR"]


def _recortar(v: object) -> object:
    """Sin espacios alrededor. Un sustituto suelto es TEXTO_INVALIDO aquí, como el NUL que rechaza la base:
    más adentro da otro 422, si el campo es opcional, o un 500, si el texto va en un evento."""
    if not isinstance(v, str):
        return v
    try:
        v.encode()
    except UnicodeEncodeError:
        # Un `ValueError` lo envolvería Pydantic; este llega al manejador con su código.
        raise ErrorDominio(
            "TEXTO_INVALIDO", "El texto tiene caracteres que no se pueden guardar.", status=422
        ) from None
    return v.strip()


def _recortar_u_omitir(v: object) -> object:
    """Un texto en blanco cuenta como no enviado."""
    texto = _recortar(v)
    return None if texto == "" else texto


Observacion = Annotated[
    Annotated[str, StringConstraints(max_length=500)] | None, BeforeValidator(_recortar_u_omitir)
]
MotivoLargo = Annotated[str, BeforeValidator(_recortar), StringConstraints(min_length=10, max_length=500)]
ReferenciaAliado = Annotated[
    Annotated[str, StringConstraints(max_length=100)] | None, BeforeValidator(_recortar_u_omitir)
]


class DevolverIn(BaseModel):
    """Decisión de devolver. `motivo_codigo` solo sin intento fallido (D-04)."""

    model_config = ConfigDict(extra="forbid")

    motivo_codigo: Annotated[str, StringConstraints(max_length=60)] | None = None
    observacion: Observacion = None


class ConsultaDevolucionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codigos: Annotated[list[CodigoLeido], Field(min_length=1, max_length=MAX_CODIGOS)]


class MarcarIn(BaseModel):
    """Marcado de varios: `motivo_codigo` y `observacion` son para los envíos sin intento fallido (D-04)."""

    model_config = ConfigDict(extra="forbid")

    envios: Annotated[list[uuid.UUID], Field(min_length=1, max_length=MAX_CODIGOS)]
    motivo_codigo: Annotated[str, StringConstraints(max_length=60)] | None = None
    observacion: Observacion = None


class CancelarDevolucionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    motivo: MotivoLargo


class BultoDevolucionOut(BaseModel):
    bulto_id: uuid.UUID
    codigo_mostrado: str
    posicion: str
    estado: EstadoOperativo


class MotivoDerivadoOut(BaseModel):
    """Motivo que sale del último intento fallido; `texto` es solo para mostrar."""

    motivo: str
    motivo_crc: str
    texto: str


class MotivoDevolucionOut(BaseModel):
    """Motivo del catálogo para un envío sin intento fallido."""

    codigo: str
    nombre: str
    exige_observacion: bool


class LoteDevolucionAbiertoOut(BaseModel):
    """Lote abierto que ya tiene bultos del envío."""

    id: uuid.UUID
    numero: int


class PropuestaDevolucionOut(BaseModel):
    """Lo que pasaría al devolver el envío (D-03): no se eligen bultos sueltos."""

    envio_id: uuid.UUID
    guia: str
    cuenta: str
    total_bultos: int
    bultos_que_entran: list[BultoDevolucionOut]
    bultos_que_no: list[BultoDevolucionOut]
    motivo_derivado: MotivoDerivadoOut | None
    motivos: list[MotivoDevolucionOut]
    lote: LoteDevolucionAbiertoOut | None


class DevolucionOut(BaseModel):
    """La decisión de devolver un envío. Es lo que se guarda para la idempotencia: sin la observación."""

    id: uuid.UUID
    envio_id: uuid.UUID
    estado: EstadoDevolucion
    motivo: str
    motivo_crc: str
    decidido_en: HoraUTC
    cancelado_en: HoraUTC | None = None


class CodigoConsultadoOut(BaseModel):
    """Un código consultado. Sin envío (AMBIGUO o NO_ENCONTRADO) solo van `codigo` y `resultado`."""

    codigo: str
    resultado: ResultadoConsulta
    envio_id: uuid.UUID | None = None
    guia: str | None = None
    cuenta: str | None = None
    bultos: int | None = None  # los que entrarían
    motivo: str | None = None  # el derivado del último intento; null si hay que elegirlo
    estado_nombre: str | None = None
    lote_numero: int | None = None  # solo en EN_DEVOLUCION


class ConsultaDevolucionOut(BaseModel):
    """En el orden de los códigos recibidos."""

    resultados: list[CodigoConsultadoOut]


class MarcaOut(BaseModel):
    envio_id: uuid.UUID
    resultado: ResultadoMarca
    guia: str | None = None
    estado_nombre: str | None = None
    lote_numero: int | None = None


class MarcasOut(BaseModel):
    """Resultado por envío, sin repetidos. Es lo que se guarda para la idempotencia."""

    marcados: int
    envios: list[MarcaOut]


class PorDevolverOut(ConEstadoPresentado):
    """Un envío por devolver. `motivo` es solo el nombre."""

    envio_id: uuid.UUID
    guia: str
    referencia: str | None
    cuenta_id: uuid.UUID
    cuenta: str
    bultos: int  # los que entrarían
    motivo: str
    decidido_por_nombre: str | None
    decidido_en: HoraUTC
    lote: LoteDevolucionAbiertoOut | None  # el abierto que ya tiene bultos del envío
    acciones_devolucion: list[AccionDevolucion]


class PaginaPorDevolver(BaseModel):
    total: int
    posicion: int
    limite: int
    items: list[PorDevolverOut]


class MotivoFiltroOut(MotivoDevolucionOut):
    """`valor` («ORIGEN:CODIGO») es el del filtro de la lista: OTRO existe en los dos catálogos."""

    valor: str


class CuentaPorDevolverOut(BaseModel):
    id: uuid.UUID
    nombre: str
    envios_por_devolver: int


class AbrirLoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cuenta_id: uuid.UUID
    referencia_aliado: ReferenciaAliado = None


class AnularLoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    motivo: MotivoLargo


class ReferenciaLoteIn(BaseModel):
    """La referencia de devolución del aliado (D-17); `null` o en blanco la borra."""

    model_config = ConfigDict(extra="forbid")

    referencia_aliado: ReferenciaAliado


Transportador = Annotated[
    Annotated[str, StringConstraints(max_length=120)] | None, BeforeValidator(_recortar_u_omitir)
]
Placa = Annotated[
    Annotated[str, StringConstraints(max_length=10)] | None, BeforeValidator(_recortar_u_omitir)
]
GuiaTransportador = Annotated[
    Annotated[str, StringConstraints(max_length=60)] | None, BeforeValidator(_recortar_u_omitir)
]


class SalidaLoteIn(BaseModel):
    """Cómo vuelve el lote a la cuenta (D-09). Con LUCG_ENVIA va la hora de salida. Con CUENTA_RECOGE no hay
    transportador y la hora solo se manda cuando ya estaba listo y la cuenta lo recogió."""

    model_config = ConfigDict(extra="forbid")

    modalidad: Modalidad
    transportador: Transportador = None
    placa: Placa = None
    guia_transportador: GuiaTransportador = None
    salida_en: HoraUTC | None = None

    @model_validator(mode="after")
    def _segun_la_modalidad(self) -> "SalidaLoteIn":
        if self.modalidad == "LUCG_ENVIA" and self.salida_en is None:
            raise ValueError("Falta la hora de salida.")
        if self.modalidad == "CUENTA_RECOGE" and (
            self.transportador or self.placa or self.guia_transportador
        ):
            raise ValueError("Si la cuenta recoge no hay transportador, placa ni guía.")
        return self


class ActaFirmadaOut(BaseModel):
    """El archivo subido: los dos valores viajan después con el recibo."""

    archivo_sha256: str
    archivo_mime: MimeActaFirmada


class ReciboIn(BaseModel):
    """Lo que la cuenta firmó (D-11). Los bultos que falten siguen en devolución (D-12)."""

    model_config = ConfigDict(extra="forbid")

    archivo_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    archivo_mime: MimeActaFirmada
    recibio_nombre: Annotated[
        str, BeforeValidator(_recortar), StringConstraints(min_length=1, max_length=120)
    ]
    fecha_recibo: date
    bultos: Annotated[list[uuid.UUID], Field(min_length=1, max_length=MAX_BULTOS_RECIBO)]


class SiniestroIn(BaseModel):
    """El bulto que no llegó (D-12). El valor lo cobra la cuenta y admite 0; nunca se propone uno."""

    model_config = ConfigDict(extra="forbid")

    valor_cobrado: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
    motivo: MotivoLargo


class ReciboOut(BaseModel):
    """El recibo registrado, sin el nombre de quien recibió."""

    id: uuid.UUID
    lote_id: uuid.UUID
    fecha_recibo: date
    bultos: int


class ReciboLoteOut(BaseModel):
    """Un recibo en la ficha del lote. `recibio_nombre` y `fecha_recibo` solo con `devoluciones.confirmar`."""

    id: uuid.UUID
    registrado_en: HoraUTC
    bultos: int
    recibio_nombre: str | None
    fecha_recibo: date | None


class ReenvioLoteOut(BaseModel):
    """La notificación que queda por enviar."""

    id: uuid.UUID
    lote_id: uuid.UUID


class SalidaLoteOut(BaseModel):
    """La salida registrada; `salida_en` falta mientras está listo para recoger."""

    modalidad: Modalidad
    transportador: str | None
    placa: str | None
    guia_transportador: str | None
    listo_en: HoraUTC | None
    salida_en: HoraUTC | None
    registrada_por_nombre: str | None


class CorreoLoteOut(BaseModel):
    """El correo del lote, sin las direcciones (T-4.1-34). `sin_correos`: falló y la cuenta sigue sin a quién
    avisar."""

    estado: EstadoNotificacion
    enviada_en: HoraUTC | None
    codigo_error: str | None
    destinatarios: int
    sin_correos: bool


class LoteResumenOut(BaseModel):
    """Cabecera de un lote. Es lo que se guarda para la idempotencia."""

    id: uuid.UUID
    numero: int
    cuenta_id: uuid.UUID
    cuenta: str
    estado: EstadoLote
    referencia_aliado: str | None
    abierto_en: HoraUTC


class LecturaLoteIn(BaseModel):
    """Una lectura del lector o la cámara al armar el lote."""

    model_config = ConfigDict(extra="forbid")

    codigo: CodigoLeido
    hora_dispositivo: HoraUTC


class AvanceLoteOut(BaseModel):
    """Las tres cifras del lote abierto (D-07): bultos leídos, bultos por devolver de la cuenta que faltan y
    envíos con algún bulto leído y otro por leer (D-03)."""

    en_lote: int
    por_escanear: int
    envios_incompletos: int


class LecturaLoteDevolucionOut(AvanceLoteOut):
    """Resultado de una lectura. Sin un bulto único no van guía, código, cuenta ni estado."""

    resultado: ResultadoLecturaLote
    guia: str | None = None
    codigo_mostrado: str | None = None
    cuenta: str | None = None
    estado_nombre: str | None = None


class BultoLoteOut(ConEstadoPresentado):
    """Un bulto del lote con su situación de hoy (`estado_operativo` es el del bulto). Sin destinatario."""

    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    guia: str
    referencia: str | None
    codigo_mostrado: str
    motivo: str
    leido_por_nombre: str | None
    leido_en: HoraUTC
    marcas: list[MarcaBulto]
    acciones: list[AccionBulto]


class DiferenciaLoteOut(BultoLoteOut):
    """Un bulto que salió y no llegó con el recibo (D-12); `desde` es la hora del primer recibo del lote."""

    desde: HoraUTC


class PaginaBultosLote(BaseModel):
    total: int
    posicion: int
    limite: int
    items: list[BultoLoteOut]


class FaltanteLoteOut(BaseModel):
    """Un envío con bultos por escanear: `en_lote` de `bultos` cuenta solo los devolvibles (D-03)."""

    envio_id: uuid.UUID
    guia: str
    referencia: str | None
    motivo: str
    en_lote: int
    bultos: int
    incompleto: bool


class PaginaFaltantesLote(BaseModel):
    total: int
    posicion: int
    limite: int
    items: list[FaltanteLoteOut]


class RazonCierreOut(BaseModel):
    codigo: CodigoRazonCierre
    cantidad: int


class LoteFilaOut(LoteResumenOut):
    """Un renglón de la lista de lotes."""

    cerrado_en: HoraUTC | None
    salida_en: HoraUTC | None
    bultos: int
    diferencias: int  # solo en CON_DIFERENCIAS


class PaginaLotes(BaseModel):
    total: int
    posicion: int
    limite: int
    items: list[LoteFilaOut]


class BultoImpedimentoOut(BaseModel):
    """Un bulto por el que el lote no se cerró (`extra.bultos` de LOTE_CAMBIO)."""

    bulto_id: uuid.UUID
    guia: str
    codigo_mostrado: str
    razon: RazonImpedimento


class ActaLoteOut(BaseModel):
    """El acta emitida al cerrar, con la huella ya verificada."""

    numero: int
    cerrada_en: HoraUTC
    cerrada_por_nombre: str | None
    envios: int
    bultos: int
    huella: str


class LoteDetalleOut(LoteResumenOut):
    """La ficha del lote; `envios` son los que tienen algún bulto dentro. `cambiaron`,
    `envios_para_otro_lote` y `razones` son solo del lote abierto; `acta`,
    solo del que ya se cerró; `pdf_listo` dice si ya se puede pedir su PDF. `salida` y `correo` faltan
    mientras el lote no salga ni quede listo para recoger. `diferencias` es solo de CON_DIFERENCIAS;
    `entregados_por_imile`, los que IMILE reportó entregados después de cerrar (D-15): el acta no cambia."""

    abierto_por_nombre: str | None
    cerrado_en: HoraUTC | None
    anulado_en: HoraUTC | None
    motivo_anulacion: str | None
    envios: int
    avance: AvanceLoteOut
    puede_cerrar: bool
    razones: list[RazonCierreOut]
    cambiaron: list[BultoLoteOut]
    envios_para_otro_lote: int
    acta: ActaLoteOut | None
    pdf_listo: bool
    salida: SalidaLoteOut | None
    correo: CorreoLoteOut | None
    recibos: list[ReciboLoteOut]
    diferencias: list[DiferenciaLoteOut]
    entregados_por_imile: list[BultoLoteOut]
    acciones_permitidas: list[AccionLote]


class UrlActaFirmadaOut(BaseModel):
    """URL firmada de solo lectura de la foto o el PDF del acta firmada."""

    url: str
    expira_en_segundos: int
    archivo_mime: MimeActaFirmada


class UrlPdfLoteOut(BaseModel):
    """URL firmada de solo lectura del PDF del acta de devolución."""

    url: str
    expira_en_segundos: int
