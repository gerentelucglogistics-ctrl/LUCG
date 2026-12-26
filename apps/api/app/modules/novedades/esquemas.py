"""Contratos del módulo `novedades` (fase 3.4; ADR-033 §3, §4).

Entradas de la cola del teléfono (`/sync/eventos`), validadas dentro del manejador: un payload que no cumple
rechaza solo ese ítem (PAYLOAD_INVALIDO). Sin claves extra.

- `PayloadNovedad` (D-01, D-02): uno o varios bultos de un envío, una causa del catálogo (la API la revalida
  contra `app.causas_novedad`), nota opcional, de 0 a 3 fotos (nunca firma) y exactamente uno de `ubicacion`
  o `ubicacion_falta` (como la entrega: un punto inválido no rechaza el ítem).
- `PayloadReprogramado` (D-08): los bultos CON_NOVEDAD a reprogramar, la fecha acordada opcional (su rango lo
  valida `registrar_evento`, A6) y la novedad de la que viene.

Lista «Novedades» de la consola (D-15, plan 11): `NovedadOut` por envío con sus bultos (`BultoNovedadOut`), la
causa del último intento, la política de intentos y el repartidor y la hoja de ese intento. Sin nota, fotos
ni punto GPS (Hallazgo 5, T-3.4-41).

Decisiones del coordinador (D-06, D-08, D-15): `DecisionNovedadIn` (INTENTO_EXTRA exige motivo, T-3.4-42;
REPROGRAMAR exige la fecha acordada y solo él la lleva) y `DecisionNovedadOut` con el estado de cada bulto
decidido.
"""

import uuid
from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.entregas.esquemas import MAX_FOTOS, EvidenciaDeclarada, UbicacionFalta, UbicacionIn
from app.modules.envios.devolucion import AccionDevolucion
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.vencimientos import Nivel

#: Decisiones del coordinador desde la consola (las mismas de `envios.servicio.DECISIONES_NOVEDAD`).
Decision = Literal["REINTENTAR", "INTENTO_EXTRA", "REPROGRAMAR"]
#: Estados que filtran la lista «Novedades» (`GET /novedades?estado=`).
EstadoNovedad = Literal["CON_NOVEDAD", "REPROGRAMADO", "DEVUELTO_BODEGA"]


class PayloadNovedad(BaseModel):
    """Payload del ítem NOVEDAD: un INTENTO_FALLIDO por bulto con una sola causa y una sola evidencia."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID
    bultos: list[uuid.UUID] = Field(min_length=1, max_length=100)
    causa: str = Field(min_length=1, max_length=40)
    nota: str | None = Field(default=None, max_length=500)
    evidencias: list[EvidenciaDeclarada] = Field(default_factory=list, max_length=MAX_FOTOS)
    ubicacion: UbicacionIn | None = None
    ubicacion_falta: UbicacionFalta | None = None

    @model_validator(mode="after")
    def _coherente(self) -> Self:
        if len(set(self.bultos)) != len(self.bultos):
            raise ValueError("bultos repetidos")
        if (self.ubicacion is None) == (self.ubicacion_falta is None):
            raise ValueError("exactamente uno de ubicacion y ubicacion_falta")
        if len({e.id for e in self.evidencias}) != len(self.evidencias):
            raise ValueError("evidencias repetidas")
        if any(e.clase != "FOTO" for e in self.evidencias):
            raise ValueError("la novedad solo lleva fotos")
        return self


class PayloadReprogramado(BaseModel):
    """Payload del ítem REPROGRAMADO: un REPROGRAMADO por bulto, con la fecha acordada si la hay."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID
    bultos: list[uuid.UUID] = Field(min_length=1, max_length=100)
    fecha_acordada: date | None = None
    novedad_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _coherente(self) -> Self:
        if len(set(self.bultos)) != len(self.bultos):
            raise ValueError("bultos repetidos")
        return self


class BultoNovedadOut(BaseModel):
    """Un bulto del envío con novedad: código mostrado (etiqueta LUCG si es de captura), «n de N» y estado."""

    bulto_id: uuid.UUID
    codigo_mostrado: str
    posicion: str
    estado: EstadoOperativo


class NovedadOut(BaseModel):
    """Una fila de la lista «Novedades» (D-15): el envío, sus bultos, la causa del último INTENTO_FALLIDO,
    los intentos (usados / máximo, vencimiento de la ventana, agotado), la fecha acordada vigente y el
    repartidor y la hoja del último intento (los del payload del intento, no la hoja vigente del bulto)."""

    envio_id: uuid.UUID
    guia: str
    cuenta_id: uuid.UUID
    cuenta_nombre: str
    estado_envio: EstadoOperativo
    bultos: list[BultoNovedadOut]
    causa: str | None
    causa_nombre: str | None
    intentos_usados: int
    intentos_maximo: int
    ventana_vence: date | None
    agotado: bool
    fecha_acordada: date | None
    #: D-15 (ADR-034 §11): la fecha acordada más lejana que la API aceptaría hoy, de
    #: `envios.intentos.reprogramar_hasta_de` sin simular un fallido (el coordinador no lo registra); null =
    #: ninguna.
    reprogramar_hasta: date | None = Field(
        description="Solo para mostrar y limitar el selector: la app no decide con ellos; la API valida"
        " FECHA_FUERA_DE_VENTANA (D-15, ADR-034 §11).",
    )
    repartidor_nombre: str | None
    hoja_ruta_id: uuid.UUID | None
    ultimo_intento_en: datetime | None
    #: Plazo de entrega y su nivel del semáforo (D-14 de 4.3); ambos null sin plazo.
    fecha_limite: datetime | None
    nivel: Nivel | None
    #: Hora con la que se calculó `nivel`, la misma en todas las filas de una respuesta.
    calculado_en: datetime
    #: Las decisiones que `POST /novedades/decisiones` acepta hoy para este envío, calculadas con la misma
    #: validación (`decisiones.validar_decision`). La consola ofrece exactamente estas (WR-08, regla 5).
    #: Con el envío por devolver va vacía (D-01 de 4.1).
    decisiones_permitidas: list[Decision]
    por_devolver: bool
    #: Lo que la consola puede ofrecer sobre la devolución (`envios.devolucion`); el permiso lo mira ella.
    acciones_devolucion: list[AccionDevolucion]


class DecisionNovedadIn(BaseModel):
    """Decisión del coordinador sobre los bultos de un envío con novedad (D-15)."""

    model_config = ConfigDict(extra="forbid")

    envio_id: uuid.UUID
    decision: Decision
    motivo: str | None = Field(default=None, max_length=500)
    fecha_acordada: date | None = None

    @model_validator(mode="after")
    def _coherente(self) -> Self:
        self.motivo = (self.motivo or "").strip() or None
        if self.decision == "INTENTO_EXTRA" and self.motivo is None:
            raise ValueError("el intento extra exige un motivo")
        if (self.decision == "REPROGRAMAR") != (self.fecha_acordada is not None):
            raise ValueError("la fecha acordada va solo con REPROGRAMAR, y REPROGRAMAR la exige")
        return self


class BultoDecididoOut(BaseModel):
    bulto_id: uuid.UUID
    estado: EstadoOperativo


class DecisionNovedadOut(BaseModel):
    """Lo decidido: el envío, la decisión y el estado de cada bulto sobre el que se registró un evento."""

    envio_id: uuid.UUID
    decision: Decision
    bultos: list[BultoDecididoOut]
