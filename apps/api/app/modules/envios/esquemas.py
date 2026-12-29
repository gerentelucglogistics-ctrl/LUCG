"""Esquemas de `registrar_evento` y de la API de lectura de envíos (D-01, D-07, D-11, D-16; R10, R11).

Los enums de `estados.py` son los tipos de los campos, para que el OpenAPI los exponga tal cual.
"""

import json
import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

from app.modules.envios.devolucion import AccionDevolucion
from app.modules.envios.errores import CorreccionInvalida, PayloadInvalido
from app.modules.envios.estados import (
    GRUPO_PANEL,
    NOMBRE_ESTADO,
    NOMBRE_GRUPO,
    ActorTipo,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    GrupoPanel,
    TipoCustodia,
    TipoEvento,
)
from app.modules.envios.pesos import OrigenPeso
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.vencimientos import Nivel
from app.modules.tarifas.esquemas import PrecioEnvioOut

MAX_PAYLOAD_BYTES = 8192
# Clave del payload reservada para lo que agrega el servidor (motivo de un conflicto, D-12; Pitfall 4).
CLAVE_SERVIDOR = "_servidor"
# Clave del payload con la trazabilidad del origen (archivo, fila); no participa en la idempotencia
# (D-12 de 1.2).
CLAVE_ORIGEN = "_origen"
# Claves de metadatos del payload: no son contenido del evento (idempotencia, lectura pública).
CLAVES_METADATOS = (CLAVE_SERVIDOR, CLAVE_ORIGEN)
# Longitud máxima de una referencia o código de bulto; el resolvedor usa la misma (D-08).
MAX_REFERENCIA = 100


def serializar_json(valor: Mapping[str, Any]) -> str:
    """JSON tal como se guarda en una columna jsonb (payload, destinatario).

    Valores que no son JSON (fechas, Decimal, NaN, infinitos) → ValueError, para que el esquema los rechace
    como error de validación y no como un 500.
    """
    try:
        return json.dumps(valor, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as e:
        raise ValueError(f"Debe ser JSON: {e}") from None


def _sin_repetidos(valores: list[Any], que: str) -> None:
    if len(set(valores)) != len(valores):
        raise ValueError(f"Hay {que} repetidos en la entrada")


class EventoNuevo(BaseModel):
    """Un evento tal como lo envía el origen; `id` lo genera el origen (idempotencia natural, D-11)."""

    id: uuid.UUID
    envio_id: uuid.UUID | None = None
    bulto_id: uuid.UUID | None = None
    tipo: TipoEvento
    actor_tipo: ActorTipo
    actor_id: uuid.UUID | None = None
    hora_dispositivo: AwareDatetime | None = None
    ubicacion_id: uuid.UUID | None = None
    coordenadas: tuple[float, float] | None = None
    dispositivo_id: str | None = Field(default=None, max_length=200)
    payload: dict[str, Any] = Field(default_factory=dict)
    corrige_evento_id: uuid.UUID | None = None

    @field_validator("payload")
    @classmethod
    def _payload_valido(cls, v: dict[str, Any]) -> dict[str, Any]:
        if CLAVE_SERVIDOR in v:
            raise ValueError(f"La clave {CLAVE_SERVIDOR} del payload está reservada para el servidor")
        # Bytes UTF-8 tal como se guarda (ensure_ascii=False).
        if len(serializar_json(v).encode()) > MAX_PAYLOAD_BYTES:
            raise ValueError(f"El payload supera {MAX_PAYLOAD_BYTES} bytes")
        return v

    @model_validator(mode="after")
    def _origen_solo_de_conector(self) -> Self:
        """`_origen` lo agrega un conector del servidor; desde otro actor (usuario, PWA) es suplantación."""
        if CLAVE_ORIGEN in self.payload and self.actor_tipo is not ActorTipo.CONECTOR:
            raise ValueError(f"La clave {CLAVE_ORIGEN} del payload está reservada para los conectores")
        return self

    @model_validator(mode="after")
    def _corrige_evento_id(self) -> Self:
        """`corrige_evento_id` (D-09) se normaliza aquí una vez: llega en la columna o en el payload.

        - Fuera de una CORRECCION no se admite en ninguno de los dos: PayloadInvalido (422). Así nunca se
          guarda un enlace sin verificar a un evento de otro envío.
        - En una CORRECCION es opcional; el del payload se pliega a la columna y, si vienen ambos, deben
          coincidir (CorreccionInvalida, 422). Al normalizar al construir, un reenvío con el id solo en el
          payload compara igual en la idempotencia.

        Se lanzan los errores de dominio (no ValueError) para conservar sus códigos estables; Pydantic no
        envuelve otras excepciones y el manejador de `ErrorDominio` las convierte en problem+json.
        """
        if self.tipo is not TipoEvento.CORRECCION:
            if self.corrige_evento_id is not None or "corrige_evento_id" in self.payload:
                raise PayloadInvalido("corrige_evento_id solo se admite en una CORRECCION")
            return self
        valor = self.payload.get("corrige_evento_id")
        if valor is None:
            return self
        try:
            en_payload = uuid.UUID(str(valor))
        except ValueError:
            raise CorreccionInvalida("corrige_evento_id no es un UUID válido") from None
        if self.corrige_evento_id not in (None, en_payload):
            raise CorreccionInvalida("corrige_evento_id del evento y del payload no coinciden")
        self.corrige_evento_id = en_payload
        return self


class DatosEnvioNuevo(BaseModel):
    """Datos para crear el envío si no existe (D-07). La primera referencia lo identifica en la cuenta."""

    cuenta_id: uuid.UUID
    referencias: list[tuple[str, str]] = Field(min_length=1)
    bultos: list[str] = Field(min_length=1)
    municipio_codigo: str | None = None
    direccion: str | None = None
    destinatario: dict[str, Any] = Field(default_factory=dict)
    # D-04 de 2.4: quien envía (la cuenta OCASIONAL lo exige en la captura); vacío si no aplica.
    remitente: dict[str, Any] = Field(default_factory=dict)
    monto_recaudo: Decimal | None = None
    valor_declarado: Decimal | None = None
    #: Del envío completo, con todos sus bultos (D-10 de 5.1); los límites son los de `envios.peso_kg`.
    peso_kg: Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=3)] | None = None

    @field_validator("destinatario", "remitente")
    @classmethod
    def _json_valido(cls, v: dict[str, Any]) -> dict[str, Any]:
        serializar_json(v)
        return v

    @field_validator("referencias")
    @classmethod
    def _referencias_validas(cls, v: list[tuple[str, str]]) -> list[tuple[str, str]]:
        limpias = [(tipo.strip(), valor.strip()) for tipo, valor in v]
        for tipo, valor in limpias:
            if not tipo or not 1 <= len(valor) <= MAX_REFERENCIA:
                raise ValueError(f"Cada referencia lleva tipo y un valor de 1 a {MAX_REFERENCIA} caracteres")
        # Únicas por cuenta en la base: repetirlas en la entrada no debe llegar al INSERT (sería un 500).
        _sin_repetidos(limpias, "referencias")
        return limpias

    @field_validator("bultos")
    @classmethod
    def _bultos_validos(cls, v: list[str]) -> list[str]:
        # D-07: el código del bulto es el del origen (sin reetiquetar). Se normaliza como las referencias
        # (sin espacios en los extremos, 1..MAX_REFERENCIA) para que el resolvedor encuentre lo guardado.
        limpios = [codigo.strip() for codigo in v]
        if any(not 1 <= len(codigo) <= MAX_REFERENCIA for codigo in limpios):
            raise ValueError(f"Cada código de bulto lleva de 1 a {MAX_REFERENCIA} caracteres")
        _sin_repetidos(limpios, "códigos de bulto")
        return limpios


class EventoRegistrado(BaseModel):
    """Resultado de `registrar_evento`: el evento, la proyección resultante y si fue un reenvío.

    `envio_creado`: este registro creó el envío (D-06 de 1.2); en un reenvío siempre es False.
    """

    evento_id: uuid.UUID
    envio_id: uuid.UUID
    hora_servidor: datetime
    duplicado: bool
    envio_creado: bool = False
    conflicto: str | None
    estado_operativo: EstadoOperativo
    marcas: list[str]


# --- salida de la API de lectura (D-16, D-08; regla 7) ---------------------------------------------


def cabe_en_utc_y_bogota(hora: datetime) -> bool:
    """La hora se puede guardar y volver a leer. Postgres escribe los extremos del calendario con zona y
    después no los puede leer, y la derivación del día convierte a Bogotá."""
    try:
        hora.astimezone(UTC).astimezone(BOGOTA)
    except OverflowError:
        return False
    return True


def _legible(hora: datetime) -> datetime:
    """Devuelve la hora tal como llegó: se conserva la del dispositivo (regla 7)."""
    if not cabe_en_utc_y_bogota(hora):
        raise ValueError("La fecha y hora no son válidas.")
    return hora


def _a_utc(hora: datetime) -> datetime:
    """Regla 7: las horas salen en UTC con zona explícita (ISO 8601 con «Z»); la consola las pasa a Bogotá."""
    return _legible(hora).astimezone(UTC)


HoraUTC = Annotated[AwareDatetime, AfterValidator(_a_utc)]
#: Hora que envía un cliente: con zona y legible después de guardada, sin convertirla.
HoraDispositivo = Annotated[AwareDatetime, AfterValidator(_legible)]


class ConEstadoPresentado(BaseModel):
    """Salida con estado operativo, más nombre y grupo del panel calculados en la API (skill lucg-ui).

    El navegador solo muestra `estado_nombre`, `grupo_panel` y `grupo_nombre`; no los deriva del código.
    """

    estado_operativo: EstadoOperativo

    @computed_field  # type: ignore[prop-decorator]
    @property
    def estado_nombre(self) -> str:
        return NOMBRE_ESTADO[self.estado_operativo]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def grupo_panel(self) -> GrupoPanel:
        return GRUPO_PANEL[self.estado_operativo]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def grupo_nombre(self) -> str:
        return NOMBRE_GRUPO[GRUPO_PANEL[self.estado_operativo]]


class CandidatoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    envio_id: uuid.UUID
    cuenta_id: uuid.UUID
    guia_lucg: str
    estado_operativo: EstadoOperativo
    # Solo con nivel «etiqueta» (D-07 de 2.4): el bulto de la etiqueta y su posición en el envío.
    bulto_id: uuid.UUID | None = None
    posicion: int | None = None


class ResolucionOut(BaseModel):
    """Resultado del resolvedor por HTTP. NO_ENCONTRADO no llega aquí: es un 404 problem+json."""

    model_config = ConfigDict(from_attributes=True)

    resultado: Literal["ENCONTRADO", "AMBIGUO"]
    nivel: Literal["etiqueta", "guia_lucg", "bulto", "referencia"]
    candidatos: list[CandidatoOut]
    # Un AMBIGUO devuelve a lo sumo 50 candidatos; True si había más (afinar con `cuenta_id`).
    truncado: bool = False


class HojaVigenteOut(BaseModel):
    """Hoja de ruta vigente de un bulto (R34, ADR-029 §2): el historial conserva el vehículo de cada etapa.

    Solo para usuarios internos; para una cuenta siempre es null (T-3.1-16).
    """

    id: uuid.UUID
    numero: int
    fecha: date
    repartidor_nombre: str
    vehiculo_placa: str


class BultoEnvioOut(BaseModel):
    id: uuid.UUID
    codigo: str
    estado: EstadoOperativo
    custodia_tipo: TipoCustodia
    custodia_id: uuid.UUID | None
    hoja_ruta: HojaVigenteOut | None = None


class ReferenciaOut(BaseModel):
    tipo: str
    valor: str


class EventoOut(BaseModel):
    """Un evento de la historia del envío. Las coordenadas no se exponen (T-01.1-31)."""

    id: uuid.UUID
    tipo: TipoEvento
    actor_tipo: ActorTipo
    actor_id: uuid.UUID | None
    bulto_id: uuid.UUID | None
    hora_servidor: HoraUTC
    hora_dispositivo: HoraUTC | None
    ubicacion_id: uuid.UUID | None
    dispositivo_id: str | None
    payload: dict[str, Any]
    corrige_evento_id: uuid.UUID | None
    #: Solo en INTENTO_FALLIDO: nombre vigente de la causa del catálogo (`app.causas_novedad`), para que la
    #: consola no guarde una copia (WR-06 de la revisión de 3.4, reglas 5 y 8). Null en los demás eventos o
    #: si la causa no está en el catálogo.
    causa_nombre: str | None = None
    #: Solo en DEVUELTO y con `devoluciones.confirmar`: quién recibió, leído del recibo, no del payload (C8).
    recibio_nombre: str | None = None


class DevolucionDelEnvioOut(BaseModel):
    """Tarjeta «Devolución» del detalle (fase 4.1; ADR-035): la decisión más reciente no cancelada, con su
    lote, la salida y el último recibo de sus bultos. Lo que aún no existe va en null. `observacion` y
    `recibido_por` solo con `devoluciones.confirmar`."""

    estado: Literal["POR_DEVOLVER", "EN_LOTE"]
    motivo: str
    motivo_crc: str
    observacion: str | None
    decidido_por_nombre: str | None
    decidido_en: HoraUTC
    lote_id: uuid.UUID | None
    lote_numero: int | None
    salida_en: HoraUTC | None
    recibido_por: str | None = None
    fecha_recibo: date | None = None


class ZonaRef(BaseModel):
    """Zona del envío (ADR-028 §1): la fija CLASIFICADO, DESBLOQUEADO o una CORRECCION."""

    id: uuid.UUID
    codigo: str
    nombre: str


class ServicioRef(BaseModel):
    """Servicio del envío, del catálogo `app.servicios` (D-04 de 5.1)."""

    codigo: str
    nombre: str


class EnvioOut(ConEstadoPresentado):
    """Envío con su proyección, bultos, referencias y eventos en orden (hora_servidor, id) (D-03)."""

    id: uuid.UUID
    guia_lucg: str
    cuenta_id: uuid.UUID
    custodia_tipo: TipoCustodia
    custodia_id: uuid.UUID | None
    estado_recaudo: EstadoRecaudo
    estado_facturacion: EstadoFacturacion
    marcas: list[str]
    fecha_limite: HoraUTC | None
    municipio_codigo: str | None
    zona: ZonaRef | None = None
    creado_en: HoraUTC
    bultos: list[BultoEnvioOut]
    referencias: list[ReferenciaOut]
    eventos: list[EventoOut]
    #: D-05 de 4.1: solo con `devoluciones.ver`; sin él, false, vacío y null.
    por_devolver: bool = False
    acciones_devolucion: list[AccionDevolucion] = []
    devolucion: DevolucionDelEnvioOut | None = None
    #: D-14 de 4.3: semáforo de un envío pendiente con fecha límite, calculado a la hora `calculado_en`.
    nivel: Nivel | None = None
    calculado_en: HoraUTC | None = None
    #: Solo en ENTREGADO: la menor entre la entrega propia y la de IMILE; `entregado_a_tiempo` la compara
    #: con la fecha límite (null sin ella).
    entregado_en: HoraUTC | None = None
    entregado_a_tiempo: bool | None = None
    #: PQR abiertas o reabiertas del envío; null sin `pqr.ver`.
    pqr_sin_cerrar: int | None = None
    #: D-03 de 4.3: solo con `pqr.gestionar`; también null si no se declaró.
    valor_declarado: Decimal | None = None
    #: D-16 de 5.1: precio con su desglose; null sin `tarifas.ver`.
    precio: PrecioEnvioOut | None = None
    #: D-10 de 5.1: del envío completo. Peso, origen y servicio, solo para el personal de LUCG hasta la 5.2;
    #: `peso_kg` y `peso_origen` también son null sin peso registrado.
    peso_kg: Decimal | None = None
    peso_origen: OrigenPeso | None = None
    servicio: ServicioRef | None = None
    #: Si se ofrece «Corregir peso»: con `envios.corregir_peso` y el envío sin anular.
    puede_corregir_peso: bool = False


# --- cadena de custodia (D-14, D-15 de 2.2) ---------------------------------------------------------

# Texto de negocio de cada tipo de custodia; la consola lo muestra tal cual (skill lucg-ui).
NOMBRE_CUSTODIA: Mapping[TipoCustodia, str] = {
    TipoCustodia.ALIADO: "Aliado",
    TipoCustodia.VEHICULO_TRONCAL: "Vehículo del viaje troncal",
    TipoCustodia.BODEGA: "Bodega",
    TipoCustodia.REPARTIDOR: "Repartidor",
    TipoCustodia.DESTINATARIO: "Destinatario",
    TipoCustodia.REMITENTE: "Remitente",
    TipoCustodia.TRANSPORTADOR_TERCERO: "Transportador tercero",
    TipoCustodia.NINGUNA: "Sin custodia",
}


class TramoCustodiaOut(BaseModel):
    """Un tramo de la cadena: quién tuvo el envío o el bulto, desde y hasta cuándo (`hasta` null = vigente).

    `supuesto`: custodia BODEGA sin id guardado (eventos anteriores a 2.2) presentada como la bodega principal
    (D-15). En la vista de cuenta `custodio_id`, `actor_id` y el nombre del repartidor van en null.
    """

    custodia_tipo: TipoCustodia
    custodio_id: uuid.UUID | None
    custodio_nombre: str | None
    supuesto: bool
    desde: HoraUTC
    hasta: HoraUTC | None
    evento_id: uuid.UUID
    evento_tipo: TipoEvento
    actor_tipo: ActorTipo
    actor_id: uuid.UUID | None
    hora_dispositivo: HoraUTC | None
    #: Hora del hecho (D-17 de 3.3): `hora_dispositivo` salvo que el servidor la haya descartado; entonces
    #: la del servidor. `hora_dispositivo` se conserva cruda para mostrarla junto a la marca (regla 7).
    hora_efectiva: HoraUTC | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def custodia_nombre(self) -> str:
        return NOMBRE_CUSTODIA[self.custodia_tipo]


class CadenaBultoOut(BaseModel):
    bulto_id: uuid.UUID
    codigo: str
    tramos: list[TramoCustodiaOut]


class CadenaCustodiaOut(BaseModel):
    """Cadena de custodia del envío agregado y de cada bulto (o solo del pedido con `bulto_id`)."""

    envio_id: uuid.UUID
    envio: list[TramoCustodiaOut]
    bultos: list[CadenaBultoOut]
