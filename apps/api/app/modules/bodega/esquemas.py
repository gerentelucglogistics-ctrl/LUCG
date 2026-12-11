"""Entradas y salidas de la API de bodega (fase 2.5; regla 7: horas en UTC con zona).

Las entradas rechazan campos de más (`extra="forbid"`); zona y motivo los valida el servicio para responder
con códigos estables. Las salidas no llevan datos del destinatario (nombre, teléfono, dirección): solo guía,
cuenta, municipio, estados y zona (T-2.5-27).
"""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictBool

from app.modules.envios.esquemas import HoraUTC
from app.modules.envios.estados import EstadoOperativo
from app.modules.recepcion.esquemas import CodigoLeido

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
