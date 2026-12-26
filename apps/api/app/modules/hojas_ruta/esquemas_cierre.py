"""Entradas y salidas del cierre de ruta (fase 3.4, R44; D-09..D-11, D-16; ADR-033 §9).

Mismas reglas que `esquemas.py`: entradas con `extra="forbid"`, horas en UTC con zona (regla 7) y salidas
**sin datos del destinatario** (T-3.1-35): guía, código del bulto, «n de N», estado y la causa de la última
novedad. Los resultados, motivos y avisos son códigos estables que la consola traduce. Los nombres de las
clases son únicos en el OpenAPI.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.envios.esquemas import HoraUTC
from app.modules.envios.estados import EstadoOperativo
from app.modules.hojas_ruta.esquemas import EstadoHoja, Kilometraje

#: Qué pasó con lo leído en el escaneo de retorno (D-09, D-10). AMBIGUO, LEER_CODIGO_BULTO y NO_ENCONTRADO
#: vienen del resolvedor: no se escribe nada.
ResultadoRetorno = Literal[
    "RETORNADO",
    "YA_RETORNADO",
    "DE_OTRA_HOJA",
    "ENTREGADO",
    "NO_RETORNABLE",
    "AMBIGUO",
    "LEER_CODIGO_BULTO",
    "NO_ENCONTRADO",
]
#: Por qué el retorno no dejó el bulto disponible para otra hoja (D-16): intentos agotados, la última novedad
#: fue por daño, el envío no tiene zona (ZONA_REQUERIDA, invariante de ADR-028) o el coordinador decidió
#: devolverlo (ADR-035 §3): espera en bodega su lote.
MotivoSinDecision = Literal["AGOTADO", "DANO", "SIN_ZONA", "POR_DEVOLVER", "DEVUELTO_EN_PARTE"]
#: El teléfono activo del repartidor reportó ítems sin subir (`X-Cola-Restante`, D-11): avisa, no bloquea.
AvisoTelefono = Literal["ITEMS_SIN_SUBIR"]


class RetornoIn(BaseModel):
    """Lo leído por bodega al recibir un bulto que vuelve (D-09) y la hora del dispositivo (regla 7)."""

    model_config = ConfigDict(extra="forbid")

    codigo: str = Field(min_length=1, max_length=200)
    hora_dispositivo: HoraUTC


class RetornoOut(BaseModel):
    """Resultado del escaneo de retorno. Con RETORNADO, `decision_automatica` dice si el envío quedó
    disponible para otra hoja (NOVEDAD_DECISION REINTENTAR, D-16) y, si no, `motivo_sin_decision`."""

    resultado: ResultadoRetorno
    bulto_id: uuid.UUID | None = None
    codigo_mostrado: str | None = None
    estado_bulto: EstadoOperativo | None = None
    decision_automatica: bool = False
    motivo_sin_decision: MotivoSinDecision | None = None
    aviso_telefono: AvisoTelefono | None = None


class FaltanteIn(BaseModel):
    """El coordinador confirma el FALTANTE de un bulto de la hoja con una observación (D-11)."""

    model_config = ConfigDict(extra="forbid")

    bulto_id: uuid.UUID
    observacion: str = Field(min_length=1, max_length=500)


class FaltanteOut(BaseModel):
    """El bulto quedó FALTANTE; `responsable_id` es el último custodio que guarda el evento (D-13 de 2.2)."""

    bulto_id: uuid.UUID
    estado_bulto: EstadoOperativo
    responsable_id: uuid.UUID | None


class TelefonoCierreOut(BaseModel):
    """Teléfono activo del repartidor de la hoja: última sincronización y lo que reportó sin subir."""

    ultima_sincronizacion_en: HoraUTC | None
    pendientes_reportados: int | None
    aviso: AvisoTelefono | None = None


class BultoCierreOut(BaseModel):
    """Un bulto del cierre, sin datos del destinatario; `causa` es la de la última novedad del envío."""

    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    guia: str
    codigo_mostrado: str
    posicion: str
    estado: EstadoOperativo
    causa: str | None = None


class RecaudoCierreOut(BaseModel):
    """Un envío con recaudo cobrado en la hoja y aún en poder del repartidor, por legalizar (D-13)."""

    envio_id: uuid.UUID
    guia: str
    valor: Decimal


class HojaCierreOut(BaseModel):
    """Cabecera de la hoja en el cierre."""

    id: uuid.UUID
    numero: int
    fecha: date
    estado: EstadoHoja
    repartidor_id: uuid.UUID
    repartidor_nombre: str
    vehiculo_id: uuid.UUID
    vehiculo_placa: str


class CierreOut(BaseModel):
    """Resumen del cierre (D-11): entregados, sin resolver (con el repartidor o en la calle), retornados
    (contados por los RETORNO_BODEGA de esta hoja, no por la hoja vigente), faltantes, siniestrados (conservan
    la hoja) y asignados que nunca se recogieron. `recaudo` (los envíos COBRADO de la hoja por legalizar) y
    `recaudo_total` solo con `recaudo.ver` (null sin él). `puede_cerrar`: EN_CURSO sin bultos sin resolver."""

    hoja: HojaCierreOut
    entregados: list[BultoCierreOut]
    sin_resolver: list[BultoCierreOut]
    retornados: list[BultoCierreOut]
    faltantes: list[BultoCierreOut]
    siniestrados: list[BultoCierreOut]
    asignados_sin_recoger: list[BultoCierreOut]
    recaudo: list[RecaudoCierreOut] | None = None
    #: Suma de `recaudo` (D-13); null sin `recaudo.ver`, como `recaudo`.
    recaudo_total: Decimal | None = None
    telefono: TelefonoCierreOut | None = None
    puede_cerrar: bool


# --- legalización del recaudo (D-13, D-14) ----------------------------------------------------------------

#: Qué pasó con cada envío pedido: LEGALIZADO (RECAUDO_LEGALIZADO registrado), YA_LEGALIZADO (su cobro de esta
#: hoja ya no está en poder) o NO_ES_DE_ESTA_HOJA (sin cobro en esta hoja). Nada de eso es un error.
ResultadoLegalizacion = Literal["LEGALIZADO", "YA_LEGALIZADO", "NO_ES_DE_ESTA_HOJA"]


class LegalizacionIn(BaseModel):
    """Los envíos cuyo efectivo recibe en caja quien legaliza (D-13): de 1 a 200, sin repetidos."""

    model_config = ConfigDict(extra="forbid")

    envios: list[uuid.UUID] = Field(min_length=1, max_length=200)

    @field_validator("envios")
    @classmethod
    def _sin_repetidos(cls, v: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(v)) != len(v):
            raise ValueError("Hay envíos repetidos")
        return v


class ResultadoLegalizacionOut(BaseModel):
    envio_id: uuid.UUID
    resultado: ResultadoLegalizacion


class LegalizacionOut(BaseModel):
    """Resultado por envío, en el orden pedido; `total_legalizado` es lo que se recibió con esta petición y
    `en_poder_restante` lo que de esta hoja sigue en poder del repartidor."""

    resultados: list[ResultadoLegalizacionOut]
    total_legalizado: Decimal
    en_poder_restante: Decimal


# --- regreso del vehículo (D-12, R34) ---------------------------------------------------------------------


class RegresoIn(BaseModel):
    """Registrar el regreso del vehículo (D-12): kilometraje opcional y la hora del dispositivo (regla 7).
    Quién recibe y la hora del servidor los pone la API."""

    model_config = ConfigDict(extra="forbid")

    km: Kilometraje | None = None
    hora_dispositivo: HoraUTC
