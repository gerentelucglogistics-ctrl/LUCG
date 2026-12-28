"""Entradas y salidas de la API del cruce diario (ADR-038). Las salidas las calcula la
API; la consola solo las pinta."""

import uuid
from datetime import date
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.modules.cruce.avance import Efecto, SituacionAvance
from app.modules.cruce.reconteo_dia import EstadoReconteo
from app.modules.cruce.tipos import MAX_GUIA, Concepto, Resultado, SituacionCruce, TipoArchivoCruce
from app.modules.envios.esquemas import HoraUTC


class AccionAvance(StrEnum):
    REGISTRAR_INICIO = "REGISTRAR_INICIO"
    CAMBIAR_INICIO = "CAMBIAR_INICIO"


class AccionDia(StrEnum):
    MARCAR_ERROR_CORREGIDO = "MARCAR_ERROR_CORREGIDO"


class AccionDiferencia(StrEnum):
    ANOTAR_CAUSA = "ANOTAR_CAUSA"
    CORREGIR_CAUSA = "CORREGIR_CAUSA"


class AccionLote(StrEnum):
    ANOTAR_CAUSAS = "ANOTAR_CAUSAS"


class FiltroCausa(StrEnum):
    SIN_CAUSA = "SIN_CAUSA"
    CON_CAUSA = "CON_CAUSA"


class CasillaOut(BaseModel):
    numero: int
    dia: date


class ReinicioOut(BaseModel):
    error: date
    corregido_el: date
    vuelve_a_empezar: date


class AvisoAvanceOut(BaseModel):
    """El día con problema más antiguo. `cantidad` solo con POR_EXPLICAR."""

    tipo: Resultado
    dia: date
    cantidad: int | None
    #: Con EN_ESPERA: los archivos ya están y solo falta el reconteo del día.
    falta_reconteo: bool


class AvanceOut(BaseModel):
    """`numero` son los días seguidos de hoy; con COMPLETO, `completado_el` es el del logro guardado."""

    situacion: SituacionAvance
    numero: int
    meta: int
    inicio: date | None
    casillas: list[CasillaOut]
    reinicio: ReinicioOut | None
    aviso: AvisoAvanceOut | None
    completado_el: date | None
    acciones_permitidas: list[AccionAvance]


class DiaCruceOut(BaseModel):
    """Un día medido: su medición vigente vista con las causas vigentes. En EN_ESPERA no hay cifras."""

    dia: date
    resultado: Resultado
    efecto: Efecto
    #: El número del día en los días seguidos; solo con SUMA.
    numero: int | None
    diferencias: int | None
    sin_causa: int | None
    #: No son diferencias (D-14). None también en las mediciones que no lo guardaban.
    entregas_sin_hoja: int | None
    #: Hubo otra medición después de la primera que comparó.
    cambio_despues: bool
    #: Con EN_ESPERA: los archivos ya están y solo falta el reconteo del día.
    falta_reconteo: bool
    medido_en: HoraUTC


class PaginaDiasCruce(BaseModel):
    total: int
    posicion: int
    limite: int
    items: list[DiaCruceOut]


class ArchivoDiaOut(BaseModel):
    importacion_id: uuid.UUID
    tipo: TipoArchivoCruce
    nombre: str | None
    cargado_en: HoraUTC


class ComparacionOut(BaseModel):
    """Una fila de «Comparación del día»; `propios` None = no aplica."""

    concepto: Concepto
    archivo: int
    plataforma: int
    propios: int | None
    diferencias: int


class ReconteoDiaOut(BaseModel):
    estado: EstadoReconteo
    diferencias: int


class ErrorPlataformaOut(BaseModel):
    """El día tiene un error de la plataforma. `corregido_en` None = sin corregir."""

    corregido_en: HoraUTC | None


class CausaCruceOut(BaseModel):
    codigo: str
    nombre: str


class TipoEntrada(StrEnum):
    MEDICION = "MEDICION"
    CAUSA_ANOTADA = "CAUSA_ANOTADA"
    CAUSA_CORREGIDA = "CAUSA_CORREGIDA"
    ERROR_CORREGIDO = "ERROR_CORREGIDO"


class MotivoMedicion(StrEnum):
    PRIMERA = "PRIMERA"
    ARCHIVO_LLEGADA = "ARCHIVO_LLEGADA"
    ARCHIVO_ENTREGAS = "ARCHIVO_ENTREGAS"
    EVENTO_TARDIO = "EVENTO_TARDIO"
    MANUAL = "MANUAL"


class EntradaHistorialOut(BaseModel):
    """Según `tipo`: la medición (`resultado`, `resultado_anterior`, `motivo_medicion`), las causas anotadas
    de una vez (`cantidad`, `causa`, `nota`), una corrección de causa (`guia`, `causa_anterior`, `causa`,
    `nota` con el motivo) o el error corregido (`nota`)."""

    tipo: TipoEntrada
    hora: HoraUTC
    autor: str | None = None
    resultado: Resultado | None = None
    resultado_anterior: Resultado | None = None
    motivo_medicion: MotivoMedicion | None = None
    #: Con EN_ESPERA en `resultado` o en `resultado_anterior`: los archivos ya estaban y faltaba el reconteo.
    falta_reconteo: bool = False
    faltaba_reconteo: bool = False
    cantidad: int | None = None
    guia: str | None = None
    causa: CausaCruceOut | None = None
    causa_anterior: CausaCruceOut | None = None
    nota: str | None = None


class DetalleDiaOut(DiaCruceOut):
    medicion_id: uuid.UUID
    archivos: list[ArchivoDiaOut]
    #: Vacía en EN_ESPERA y en las mediciones que no guardaban los totales.
    comparacion: list[ComparacionOut]
    reconteo: ReconteoDiaOut | None
    faltan: list[TipoArchivoCruce]
    #: Hay una medición de este día en la cola.
    midiendo: bool
    error_plataforma: ErrorPlataformaOut | None
    #: El más reciente primero.
    historial: list[EntradaHistorialOut]
    acciones_permitidas: list[AccionDia]


class ValorCruceOut(BaseModel):
    """Un valor de una fuente; cada situación llena los suyos. Lo que no está declarado aquí no sale: nada
    del destinatario (T-4.4-35)."""

    hora: HoraUTC | None = None
    pendiente: bool | None = None
    #: De una fila ilegible: los 8 primeros caracteres del archivo, la fila y por qué no se leyó.
    archivo: str | None = None
    fila: int | None = None
    motivo: str | None = None
    estado: str | None = None
    #: De una historia ilegible.
    error: str | None = None
    #: De un reconteo: qué total y en qué lado está.
    total: str | None = None
    situacion: str | None = None


class CausaAnotadaOut(CausaCruceOut):
    """La causa vigente de una diferencia."""

    #: El de `POST /cruce/causas/{id}/correccion`.
    id: uuid.UUID
    nota: str
    autor: str | None
    registrada_en: HoraUTC


class DiferenciaOut(BaseModel):
    #: Sin guía legible, `archivo <sha> fila <n>`.
    guia: str
    envio_id: uuid.UUID | None
    concepto: Concepto
    situacion: SituacionCruce
    #: Vacías: esa fuente «No está».
    archivo: list[ValorCruceOut]
    plataforma: list[ValorCruceOut]
    causa: CausaAnotadaOut | None
    acciones_permitidas: list[AccionDiferencia]


class PaginaDiferencias(BaseModel):
    """`total` y `sin_causa` son del filtro, no de la página; `situaciones`, todas las del día."""

    medicion_id: uuid.UUID
    total: int
    sin_causa: int
    posicion: int
    limite: int
    situaciones: list[SituacionCruce]
    items: list[DiferenciaOut]
    #: Sobre todas las sin causa del filtro, estén o no en la página.
    acciones_permitidas: list[AccionLote]


# --- escrituras ------------------------------------------------------------------------------------------

#: Nota o motivo: obligatorio, sin datos personales (ADR-038 §6). Los topes son los de la migración 0032.
Nota = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)]
CodigoCausa = Annotated[str, StringConstraints(min_length=1, max_length=50)]


class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LlaveDiferenciaIn(_Entrada):
    guia: Annotated[str, StringConstraints(min_length=1, max_length=MAX_GUIA)]
    concepto: Concepto
    situacion: SituacionCruce


class FiltroLoteIn(_Entrada):
    """Todas las diferencias sin causa; con `situacion`, solo las de ella."""

    situacion: SituacionCruce | None = None


class CausasIn(_Entrada):
    #: La medición que se estaba viendo.
    medicion_id: uuid.UUID
    causa: CodigoCausa
    nota: Nota
    diferencia: LlaveDiferenciaIn | None = None
    filtro: FiltroLoteIn | None = None

    @model_validator(mode="after")
    def _una_u_otro(self) -> Self:
        if (self.diferencia is None) == (self.filtro is None):
            raise ValueError("Elige una diferencia o un filtro")
        return self


class CorreccionCausaIn(_Entrada):
    causa: CodigoCausa
    nota: Nota
    motivo: Nota


class ErrorCorregidoIn(_Entrada):
    nota: Nota


class InicioIn(_Entrada):
    dia: date
    #: Obligatorio si ya había un inicio.
    motivo: Nota | None = None


class CausasAnotadasOut(BaseModel):
    medicion_id: uuid.UUID
    #: None cuando se anotó una sola diferencia.
    lote_id: uuid.UUID | None
    cantidad: int


class CausaCorregidaOut(BaseModel):
    id: uuid.UUID


class ErrorCorregidoOut(BaseModel):
    id: uuid.UUID
    dia: date


class InicioOut(BaseModel):
    id: uuid.UUID
    dia: date
