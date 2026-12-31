"""Entradas y salidas de la API de bodega (fase 2.5; regla 7: horas en UTC con zona).

Las entradas rechazan campos de más (`extra="forbid"`); zona y motivo los valida el servicio para responder
con códigos estables. Las salidas no llevan datos del destinatario (nombre, teléfono, dirección): solo guía,
cuenta, municipio, estados y zona (T-2.5-27).
"""

import uuid
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

from app.modules.envios.devolucion import AccionDevolucion
from app.modules.envios.esquemas import HoraUTC
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.pesos import OrigenPeso
from app.modules.recepcion.esquemas import MAX_OBSERVACION, CodigoLeido, FotoId, Observacion


def _recortar(v: object) -> object:
    return v.strip() if isinstance(v, str) else v


#: Texto obligatorio (observación del desbloqueo, motivo de la corrección): sin espacios en los extremos y
#: no vacío.
TextoObligatorio = Annotated[
    str, BeforeValidator(_recortar), StringConstraints(min_length=1, max_length=MAX_OBSERVACION)
]
#: Código de `motivos_bloqueo`; que exista y esté activo lo valida `registrar_evento` (MOTIVO_INVALIDO).
CodigoMotivo = Annotated[str, BeforeValidator(_recortar), StringConstraints(min_length=1, max_length=40)]

ResultadoClasificacion = Literal[
    "IDENTIFICADO",
    "AMBIGUO",
    "LEER_CODIGO_BULTO",
    "YA_CLASIFICADO",
    "NO_ENCONTRADO",
    "NO_CLASIFICABLE",
]


class ZonaOut(BaseModel):
    """Zona de reparto del catálogo (`app.zonas`)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    codigo: str
    nombre: str
    municipio_codigo: str


class MotivoOut(BaseModel):
    """Motivo de bloqueo activo; `seleccionable` es falso para NO_UBICADO (solo desde un conteo, D-10)."""

    codigo: str
    nombre: str
    seleccionable: bool


class ZonaEnvioOut(BaseModel):
    """Zona de un envío (D-17): la actual, la propuesta (la actual o la única del municipio) y si le falta."""

    zona_actual: ZonaOut | None
    zona_propuesta: ZonaOut | None
    requiere_zona: bool


class LecturaBodegaIn(BaseModel):
    """Una lectura del lector o la cámara en bodega (no escribe nada)."""

    model_config = ConfigDict(extra="forbid")

    codigo: CodigoLeido
    hora_dispositivo: HoraUTC


class CandidatoBultoOut(BaseModel):
    """Candidato de una lectura AMBIGUO (D-04): un bulto por fila. `admite_etiqueta` lo decide la API: solo
    cuentas sin conector (ADR-027; nada de IMILE se reetiqueta)."""

    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    guia_lucg: str
    cuenta_id: uuid.UUID
    cuenta: str
    posicion: int | None
    admite_etiqueta: bool


class LecturaClasificacionOut(BaseModel):
    """Lo leído en la pantalla de clasificación (D-01, D-03..D-05), sin escribir nada.

    - IDENTIFICADO: un bulto que se puede clasificar, con la zona propuesta (sin ella, el operador elige).
    - NO_CLASIFICABLE: el bulto está en un estado que la matriz no deja clasificar (`estado_bulto`).
    - YA_CLASIFICADO: la guía o la referencia de un envío sin códigos propios que ya no tiene bultos por
      clasificar.
    - AMBIGUO: el código señala varios bultos (`candidatos`); LEER_CODIGO_BULTO: hay que leer el rótulo de la
      caja; NO_ENCONTRADO: nada coincide.

    `requiere_confirmar_diferencia`: el bulto está en CON_DIFERENCIA_RECEPCION y clasificar exige confirmarlo
    (D-05). `aviso_envio_con_diferencia`: el envío tiene diferencia de recepción pero este bulto no (solo
    informativo). `retenible`: algún bulto del envío se puede bloquear (la consola ofrece «retener»).
    `elegido_por_guia`: se leyó la guía o la referencia de un envío de varios bultos sin código propio y la
    API eligió el primero que se puede clasificar (P1 de ADR-028); la consola pide imprimir la etiqueta LUCG
    para distinguir las cajas (HI-01).
    `peso_kg` y `peso_origen` (nulos sin peso) son del envío completo, con sus `total_bultos`;
    `puede_corregir_peso` ofrece «Corregir peso» (D-10 de 5.1). Nada aquí habla del precio (D-16 de 5.1).
    """

    resultado: ResultadoClasificacion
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
    estado_envio: EstadoOperativo | None = None
    zona_propuesta: ZonaOut | None = None
    requiere_confirmar_diferencia: bool = False
    aviso_envio_con_diferencia: bool = False
    retenible: bool = False
    elegido_por_guia: bool = False
    total_bultos: int | None = None
    peso_kg: Decimal | None = None
    peso_origen: OrigenPeso | None = None
    puede_corregir_peso: bool = False
    candidatos: list[CandidatoBultoOut] = []


class ClasificacionIn(BaseModel):
    """Clasificar un bulto en una zona (D-01). `confirma_diferencia` debe ser `true` (booleano) para un bulto
    en CON_DIFERENCIA_RECEPCION (D-05). La `Idempotency-Key` la genera la consola por clasificación."""

    model_config = ConfigDict(extra="forbid")

    bulto_id: uuid.UUID
    zona_id: uuid.UUID
    confirma_diferencia: StrictBool = False
    hora_dispositivo: HoraUTC


class ClasificacionOut(BaseModel):
    """Resultado de clasificar (Pitfall 7): el estado del bulto **y** el agregado del envío, con cuántos de
    sus bultos están ya clasificados (DISPONIBLE_ASIGNACION)."""

    evento_id: uuid.UUID
    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    estado_bulto: EstadoOperativo
    estado_envio: EstadoOperativo
    zona: ZonaOut
    clasificados: int
    total_bultos: int


# --- bloqueos, desbloqueos y corrección de zona (D-06, D-10, D-14..D-17) ----------------------------------


class RetencionIn(BaseModel):
    """Retener un envío entero (`envio_id`, D-15) o un bulto no ubicado en un conteo cerrado (`bulto_id` con
    motivo NO_UBICADO y `conteo_id`, D-10): exactamente uno de los dos. `foto_id` es el sha256 de una foto
    subida a `POST /bodega/envios/{envio_id}/fotos` (D-16)."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID | None = None
    bulto_id: uuid.UUID | None = None
    motivo: CodigoMotivo
    observacion: Observacion | None = None
    foto_id: FotoId | None = None
    conteo_id: uuid.UUID | None = None
    hora_dispositivo: HoraUTC

    @model_validator(mode="after")
    def _envio_o_bulto(self) -> Self:
        if (self.envio_id is None) == (self.bulto_id is None):
            raise ValueError("Indique exactamente uno de envio_id o bulto_id")
        return self


class RetencionOut(BaseModel):
    """Resultado de retener: un evento BLOQUEADO por bulto retenido, «`retenidos` de `total_bultos`»."""

    envio_id: uuid.UUID
    eventos: list[uuid.UUID]
    retenidos: int
    total_bultos: int


class DesbloqueoIn(BaseModel):
    """Liberar los bultos retenidos del envío, o solo `bulto_id` (D-17). `zona_id` es obligatoria si el envío
    aún no tiene zona (ZONA_REQUERIDA)."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID
    bulto_id: uuid.UUID | None = None
    observacion: TextoObligatorio
    zona_id: uuid.UUID | None = None
    hora_dispositivo: HoraUTC


class DesbloqueoOut(BaseModel):
    """Resultado de desbloquear: un DESBLOQUEADO por bulto liberado y la zona del envío después.
    `omitidos_no_ubicado`: bultos que siguen retenidos porque su bloqueo es NO_UBICADO y se pidió liberar el
    envío entero (ME-01); se liberan uno a uno."""

    envio_id: uuid.UUID
    eventos: list[uuid.UUID]
    liberados: int
    omitidos_no_ubicado: int = 0
    zona: ZonaOut | None


class CorreccionZonaIn(BaseModel):
    """Corregir la zona de un envío (D-06): CORRECCION sin `estado_destino`, con motivo y la hora del
    dispositivo (regla 7, LO-05)."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID
    zona_id: uuid.UUID
    motivo: TextoObligatorio
    hora_dispositivo: HoraUTC


class CorreccionZonaOut(BaseModel):
    """La CORRECCION registrada y la zona del envío después."""

    evento_id: uuid.UUID
    zona: ZonaOut


class PesoIn(BaseModel):
    """Corregir el peso del envío completo, con todos sus bultos (D-10 de 5.1). `peso` es texto con coma o
    punto decimal; lo valida `envios.pesos.leer_peso` (PESO_INVALIDO, también vacío)."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID
    peso: Annotated[str, Field(max_length=40)]


class PrecioDelPesoOut(BaseModel):
    """El total del envío antes y después, en pesos antes de impuestos; nulo es «sin precio».
    `en_lista_confirmada`: el envío ya salió en una lista de facturables y su precio no cambia (S-9)."""

    anterior: int | None
    nuevo: int | None
    en_lista_confirmada: bool


class PesoCorregidoOut(BaseModel):
    """El peso que quedó. `precio` va nulo sin `tarifas.ver` (D-16 de 5.1) o si el envío aún no tiene fila de
    precio."""

    envio_id: uuid.UUID
    guia_lucg: str
    peso_kg: Decimal
    precio: PrecioDelPesoOut | None


# --- vista de retenidos (D-18) -------------------------------------------------------------------------


class RetenidoOut(BaseModel):
    """Un bulto BLOQUEADO_BODEGA con su bloqueo vigente (el último BLOQUEADO del bulto). `desde` es la hora
    del servidor (UTC); `dias_retenido`, días calendario de America/Bogota hasta ahora, calculados en la API.
    `zona_actual` y `zona_propuesta` sirven al desbloqueo (D-17)."""

    bulto_id: uuid.UUID
    codigo: str
    envio_id: uuid.UUID
    guia_lucg: str
    cuenta_id: uuid.UUID
    cuenta: str
    motivo: str | None
    motivo_nombre: str | None
    observacion: str | None
    retenido_por: str | None
    desde: HoraUTC
    dias_retenido: int
    zona_actual: ZonaOut | None
    zona_propuesta: ZonaOut | None
    #: D-05 de 4.1: marca y acciones del envío (`envios.devolucion`), iguales en todos sus renglones.
    por_devolver: bool
    acciones_devolucion: list[AccionDevolucion]


class PaginaRetenidos(BaseModel):
    """Una página de retenidos, ordenados por `desde`; `total` con los mismos filtros."""

    total: int
    renglones: list[RetenidoOut]
