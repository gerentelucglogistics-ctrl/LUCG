"""Contratos de entrada y salida de liquidación (fase 1.4).

Montos en `Decimal` (Pydantic los serializa como texto, nunca float); horas en UTC con zona
(`HoraUTC`, regla 7).
Los nombres son únicos en el OpenAPI: no reutilizar nombres de otros módulos.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.modules.envios.esquemas import HoraUTC

EstadoEquivalencia = Literal["PENDIENTE", "CONFIRMADA", "NO_LIQUIDABLE"]
EstadoPeriodo = Literal["ABIERTO", "CERRADO"]
TipoDocumento = Literal["CC", "CE", "PPT", "PEP", "PA", "NIT"]

TipoDocumentoRepartidor = Literal["LICENCIA", "CONTRATO", "PILA", "ARL"]
EstadoDocumento = Literal["VIGENTE", "POR_VENCER", "VENCIDO", "SIN_FECHA"]
AlertaDocumentos = Literal["VIGENTE", "POR_VENCER", "VENCIDO", "SIN_DOCUMENTOS"]

Motivo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
#: Tarifas: la columna es numeric(12,2); sin tope de dígitos la base desborda (500).
Monto = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Nombre = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
NumeroDocumento = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
NumeroDocumentoFicha = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
#: Código de app.categorias_licencia (A1..C3); la API lo valida contra el catálogo activo.
CategoriaLicencia = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=4)
]
#: Código de app.municipios (DANE); la API lo valida contra el catálogo.
CodigoMunicipio = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]
Municipios = Annotated[list[CodigoMunicipio], Field(max_length=50)]


class SugerenciaOut(BaseModel):
    """Repartidor más cercano al DA; es solo una sugerencia, nunca confirma (D-13)."""

    repartidor_id: uuid.UUID
    nombre: str
    distancia: int


class EquivalenciaOut(BaseModel):
    id: uuid.UUID
    cuenta_id: uuid.UUID
    da: str
    entregas: int
    estado: EstadoEquivalencia
    repartidor_id: uuid.UUID | None
    sugerencia: SugerenciaOut | None
    motivo: str | None
    confirmado_por: uuid.UUID | None
    confirmado_en: HoraUTC | None


class ConteosEquivalenciasOut(BaseModel):
    PENDIENTE: int
    CONFIRMADA: int
    NO_LIQUIDABLE: int


class PaginaEquivalenciasOut(BaseModel):
    total: int
    posicion: int
    limite: int
    conteos: ConteosEquivalenciasOut
    items: list[EquivalenciaOut]


class ConfirmarEquivalenciaIn(BaseModel):
    repartidor_id: uuid.UUID
    motivo: Motivo | None = None


class NoLiquidableIn(BaseModel):
    motivo: Motivo


class ReasignarEquivalenciaIn(BaseModel):
    repartidor_id: uuid.UUID | None
    motivo: Motivo


class DocumentoRepartidorIn(BaseModel):
    """Documento de la ficha (D-21): uno por tipo; `vence` obligatorio si el tipo vence (catálogo)."""

    model_config = ConfigDict(extra="forbid")

    tipo: TipoDocumentoRepartidor
    numero: NumeroDocumentoFicha
    vence: date | None = None
    #: Solo LICENCIA (PR-13, D-16): opcional al guardar, exigida por la aptitud del vehículo (ADR-029 §4).
    categoria: CategoriaLicencia | None = None


class DocumentoRepartidorOut(DocumentoRepartidorIn):
    estado: EstadoDocumento


class RepartidorIn(BaseModel):
    nombre: Nombre
    tipo_documento: TipoDocumento | None = None
    numero_documento: NumeroDocumento | None = None
    activo: bool = True
    vinculacion: str | None = None
    documentos: list[DocumentoRepartidorIn] | None = None
    #: Municipios donde reparte (D-10, aviso de zona de la hoja de ruta).
    municipios: Municipios = Field(default_factory=list)


class RepartidorCambiosIn(BaseModel):
    nombre: Nombre | None = None
    tipo_documento: TipoDocumento | None = None
    numero_documento: NumeroDocumento | None = None
    activo: bool | None = None
    vinculacion: str | None = None
    documentos: list[DocumentoRepartidorIn] | None = None
    #: Ausente o nulo: no cambian.
    municipios: Municipios | None = None


class RepartidorOut(BaseModel):
    id: uuid.UUID
    nombre: str
    tipo_documento: TipoDocumento | None
    numero_documento: str | None
    activo: bool
    sin_documento: bool
    vinculacion: str
    usuario_id: uuid.UUID | None
    documentos: list[DocumentoRepartidorOut]
    alerta_documentos: AlertaDocumentos
    municipios: list[str]


class TarifaIn(BaseModel):
    valor: Monto
    vigente_desde: date
    vigente_hasta: date | None = None
    municipio_codigo: str | None = None
    corregir: bool = False
    motivo: Motivo | None = None


class TarifaCambiosIn(BaseModel):
    valor: Monto | None = None
    vigente_hasta: date | None = None
    corregir: bool = False
    motivo: Motivo | None = None


class TarifaOut(BaseModel):
    id: uuid.UUID
    repartidor_id: uuid.UUID
    valor: Decimal
    vigente_desde: date
    vigente_hasta: date | None
    municipio_codigo: str | None


class CargoOut(BaseModel):
    id: uuid.UUID
    cuenta_id: uuid.UUID
    envio_id: uuid.UUID
    evento_entrega_id: uuid.UUID
    concepto: str
    repartidor_id: uuid.UUID | None
    tarifa_id: uuid.UUID | None
    cantidad: int
    valor_unitario: Decimal
    valor: Decimal
    fecha_entrega: date
    semana_iso: str
    municipio_codigo: str | None
    periodo_entrega: str
    periodo: str
    version: int
    revierte_cargo_id: uuid.UUID | None
    de_periodo_anterior: bool


class PaginaCargosOut(BaseModel):
    total: int
    posicion: int
    limite: int
    items: list[CargoOut]


class RepartidorLiquidacionOut(BaseModel):
    repartidor_id: uuid.UUID
    nombre: str
    entregas_liquidadas: int
    valor_bruto: Decimal
    entregas_sin_tarifa: int
    entregas_por_generar: int
    de_periodo_anterior: int
    reversos: int
    sin_documento: bool


class ConteoEntregasOut(BaseModel):
    das: int
    entregas: int


class DescuentosOut(BaseModel):
    """Descuentos pendientes de aprobación de gerencia: en 0 hasta que se definan."""

    DESCUENTO_FALTANTE: Decimal = Decimal(0)
    MULTA_RETRASO: Decimal = Decimal(0)
    PERDIDO: Decimal = Decimal(0)
    leyenda: str = "por aprobar: gerencia"


class ResumenLiquidacionOut(BaseModel):
    periodo: str
    estado: EstadoPeriodo
    por_repartidor: list[RepartidorLiquidacionOut]
    no_liquidables: ConteoEntregasOut
    pendientes: ConteoEntregasOut
    no_entregados: ConteoEntregasOut
    repartidores_sin_documento: int
    descuentos: DescuentosOut
    inconsistentes: int
    calculado_en: HoraUTC
    cerrado_en: HoraUTC | None
    cerrado_por: uuid.UUID | None
    huella: str | None


class PeriodoOut(BaseModel):
    periodo: str
    estado: EstadoPeriodo
    cerrado_en: HoraUTC | None
    cerrado_por: uuid.UUID | None
    huella: str | None
