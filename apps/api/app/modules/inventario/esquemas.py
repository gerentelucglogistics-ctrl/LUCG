"""Entradas y salidas de la API de inventario (fase 2.5; regla 7: horas en UTC con zona).

Las entradas rechazan campos de más (`extra="forbid"`). Las salidas nunca llevan lo esperado (el lógico se
mide al cerrar, D-09) ni datos del destinatario: solo guía, código mostrado y totales (T-2.5-40).
"""

import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints

from app.modules.envios.esquemas import HoraUTC
from app.modules.envios.estados import EstadoOperativo
from app.modules.recepcion.esquemas import MAX_OBSERVACION, CodigoLeido

EstadoConteo = Literal["ABIERTO", "CERRADO", "ANULADO"]
ResultadoLectura = Literal["LEIDO", "YA_LEIDO", "NO_IDENTIFICADO", "AMBIGUO", "LEER_CODIGO_BULTO"]
ResultadoRegistrado = Literal["IDENTIFICADO", "NO_IDENTIFICADO", "AMBIGUO"]


def _recortar(v: object) -> object:
    return v.strip() if isinstance(v, str) else v


#: Motivo de la anulación: obligatorio, sin espacios en los extremos (T-2.5-41).
MotivoAnulacion = Annotated[
    str, BeforeValidator(_recortar), StringConstraints(min_length=1, max_length=MAX_OBSERVACION)
]


class BodegaOut(BaseModel):
    """Bodega activa donde se puede abrir un conteo."""

    id: uuid.UUID
    codigo: str
    nombre: str
    principal: bool


class AbrirConteoIn(BaseModel):
    """Conteo de una bodega: total, o filtrado por cuenta o por zona (D-07)."""

    model_config = ConfigDict(extra="forbid")

    bodega_id: uuid.UUID
    filtro_cuenta_id: uuid.UUID | None = None
    filtro_zona_id: uuid.UUID | None = None


class LecturaConteoIn(BaseModel):
    """Una lectura del lector o la cámara durante el conteo."""

    model_config = ConfigDict(extra="forbid")

    codigo: CodigoLeido
    hora_dispositivo: HoraUTC


class LecturaConteoOut(BaseModel):
    """Resultado de una lectura: qué pasó, la guía y el código mostrado del bulto, y cuántos van leídos."""

    resultado: ResultadoLectura
    guia_lucg: str | None = None
    codigo_mostrado: str | None = None
    leidos: int


class AnularConteoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    motivo: MotivoAnulacion


class ConteoResumenOut(BaseModel):
    """Cabecera de un conteo (sin contenido congelado). `totales` son los del reporte congelado: solo en un
    conteo CERRADO (en uno ABIERTO no hay nada esperado que mostrar, D-09)."""

    id: uuid.UUID
    numero: int
    bodega_id: uuid.UUID
    bodega: str
    filtro_cuenta_id: uuid.UUID | None
    cuenta: str | None
    filtro_zona_id: uuid.UUID | None
    zona: str | None
    estado: EstadoConteo
    abierto_por: uuid.UUID
    abierto_por_nombre: str | None = None
    abierto_en: HoraUTC
    cerrado_en: HoraUTC | None
    anulado_en: HoraUTC | None
    totales: dict[str, int] | None = None


class LecturaRegistradaOut(BaseModel):
    """Una lectura guardada del conteo (lo leído tal cual, sin datos del destinatario)."""

    id: uuid.UUID
    codigo_leido: str
    resultado: ResultadoRegistrado
    envio_id: uuid.UUID | None
    bulto_id: uuid.UUID | None
    guia_lucg: str | None
    leido_en: HoraUTC
    hora_dispositivo: HoraUTC | None


class NoEncontradoActualOut(BaseModel):
    """Situación de hoy de un bulto NO_ENCONTRADO del reporte congelado (ME-02), que el reporte no cambia.

    `movimiento_posterior`: después del cierre el bulto tuvo un evento que dice algo de su presencia (se
    escaneó, se liberó, se movió; no un BLOQUEADO ni una CORRECCION solo de zona) o lo leyó otro conteo.
    `retenible`: se puede retener ahora como NO_UBICADO desde este conteo (D-10)."""

    bulto_id: uuid.UUID
    estado: EstadoOperativo
    movimiento_posterior: bool
    retenible: bool


class ConteoDetalleOut(ConteoResumenOut):
    """Cabecera, total de bultos leídos y las últimas 20 lecturas, la más reciente primero; un conteo CERRADO
    trae además su contenido congelado (`ContenidoConteo`, D-13) y la situación actual de sus no encontrados
    (`no_encontrados_actuales`, ME-02)."""

    motivo_anulacion: str | None
    leidos: int
    ultimas: list[LecturaRegistradaOut]
    contenido: dict[str, Any] | None = None
    #: Huella del contenido congelado (verificada al leer); solo en un conteo CERRADO.
    huella: str | None = None
    no_encontrados_actuales: list[NoEncontradoActualOut] = []


class UrlPdfConteoOut(BaseModel):
    """URL firmada del PDF del conteo en el bucket privado de actas."""

    url: str
    expira_en_segundos: int


class PaginaConteos(BaseModel):
    total: int
    posicion: int
    limite: int
    items: list[ConteoResumenOut]
