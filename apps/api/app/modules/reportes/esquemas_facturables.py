"""Entradas y salidas de la API de facturables (D-12..D-15 de 4.2, ADR-036; D-15 de 5.1, ADR-040 §11).

Los valores son pesos enteros antes de impuestos; nulo es «sin valor», nunca 0. Una lista confirmada antes de
la fase 5.1 no los tiene. Sin datos personales del destinatario. Las frases y los nombres que la consola
pinta salen armados de aquí (regla 5).
"""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.envios.esquemas import HoraUTC
from app.modules.envios.estados import EstadoOperativo
from app.modules.reportes.confirmacion import CodigoVerificacion
from app.modules.reportes.contenido import CuentaReporte
from app.modules.reportes.contenido_facturables import (
    AvisoFacturable,
    CodigoRevision,
    FilaMunicipio,
    TotalesFacturables,
)


class _DesdeObjeto(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ConfirmarFacturablesIn(BaseModel):
    """La huella del borrador que se estaba viendo (D-14)."""

    model_config = ConfigDict(extra="forbid")

    huella: str = Field(pattern=r"^[0-9a-f]{64}$")


class MesFacturablesOut(_DesdeObjeto):
    periodo: str
    estado: Literal["BORRADOR", "CONFIRMADA"]
    facturables: int


class MesesFacturablesOut(_DesdeObjeto):
    #: El mes en que abre la pantalla: el más antiguo sin confirmar con entregas o devoluciones que cobrar.
    periodo_inicial: str
    meses: list[MesFacturablesOut]


class HechoFacturadoOut(BaseModel):
    """El hecho que factura el contrato en ese mes."""

    codigo: EstadoOperativo
    nombre: str
    es_entrega: bool


class VerificacionFacturablesOut(_DesdeObjeto):
    codigo: CodigoVerificacion
    cumplido: bool
    bloquea: bool
    conteo: int
    #: Solo en MES_ANTERIOR_SIN_CONFIRMAR: el mes más antiguo por confirmar.
    periodo: str | None


class ConfirmacionFacturablesOut(BaseModel):
    confirmada_en: HoraUTC
    confirmada_por_nombre: str | None


class RevisionFacturablesOut(_DesdeObjeto):
    """Un envío que no suma, o que se corrigió después de confirmar su lista."""

    envio_id: uuid.UUID
    guia_lucg: str
    referencia: str | None
    hecho_en: HoraUTC | None
    corregido_en: HoraUTC | None
    motivo: CodigoRevision
    motivo_texto: str


class PaginaRevisionFacturables(BaseModel):
    total: int
    posicion: int
    limite: int
    items: list[RevisionFacturablesOut]


class TotalesFacturablesOut(TotalesFacturables):
    """Los valores y sus conteos son nulos en una lista sin valores."""

    #: Entregas más devoluciones; nulo si ningún envío tiene valor, y lo mismo cada parte.
    total: int | None
    total_entregas: int | None
    total_devoluciones: int | None
    devueltos_cobrados: int | None
    sin_tarifa: int | None
    sin_peso: int | None


class MunicipioFacturablesOut(FilaMunicipio):
    #: Sin las devoluciones.
    valor_entregas: int | None


ConceptoFacturable = Literal["ENTREGA", "DEVOLUCION"]


class EnvioFacturablesOut(BaseModel):
    """Un envío de la lista con lo que se cobra por él."""

    envio_id: uuid.UUID
    guia_lucg: str
    referencia: str | None
    concepto: ConceptoFacturable
    hecho_en: HoraUTC
    municipio: str
    bultos: int
    #: Kilos en texto decimal («7.2»).
    peso_kg: str | None
    valor: int | None
    aviso: AvisoFacturable | None


class PaginaEnviosFacturables(BaseModel):
    total: int
    posicion: int
    limite: int
    items: list[EnvioFacturablesOut]


class ListaFacturablesOut(BaseModel):
    """La lista de una cuenta y un mes: borrador o confirmada. Los envíos van paginados aparte."""

    cuenta: CuentaReporte
    periodo: str
    estado: Literal["BORRADOR", "CONFIRMADA"]
    huella: str
    hecho_facturado: HechoFacturadoOut
    #: Falso en una lista confirmada antes de que la plataforma tuviera precios.
    con_valores: bool
    totales: TotalesFacturablesOut
    por_municipio: list[MunicipioFacturablesOut]
    #: Vacía en una lista confirmada.
    verificacion: list[VerificacionFacturablesOut]
    puede_confirmar: bool
    confirmacion: ConfirmacionFacturablesOut | None
    corregidos_despues: list[RevisionFacturablesOut]
