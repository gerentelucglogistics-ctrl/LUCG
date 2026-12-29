"""Contenido de la lista de facturables de una cuenta y un mes (D-10..D-16 de 4.2, ADR-036).

Mismo criterio que `contenido.py`: cerrado, sin datos personales y sin montos (D-16), con las filas en orden
canónico. Sin hora de generación, para que la huella del borrador no dependa de ella. Lo anterior sobre los
montos vale para la versión 1; las listas nuevas usan la 2 (`ContenidoConValores`).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, Field, TypeAdapter, field_validator

from app.modules.envios.estados import EstadoOperativo
from app.modules.recepcion.contenido import _Cerrado
from app.modules.reportes.contenido import SIN_FECHA, CuentaReporte


class CodigoRevision(StrEnum):
    """Por qué un envío está en «Por revisar» (D-11). La frase la arma quien muestra la fila."""

    HECHO_CORREGIDO = "HECHO_CORREGIDO"  # con `estado_corregido`
    CORREGIDO_TRAS_CONFIRMAR = "CORREGIDO_TRAS_CONFIRMAR"  # con `periodo_listado`
    HISTORIA_NO_LEGIBLE = "HISTORIA_NO_LEGIBLE"
    FECHA_NO_CREIBLE = "FECHA_NO_CREIBLE"  # `hecho_en` es la fecha errada
    YA_COBRADO_EN_OTRA_LISTA = "YA_COBRADO_EN_OTRA_LISTA"  # como devolución, en `periodo_listado`


class TotalesFacturables(_Cerrado):
    envios: int
    bultos_totales: int
    bultos_entregados: int
    de_periodo_anterior: int
    por_revisar: int
    devueltos: int


class FilaMunicipio(_Cerrado):
    municipio: str  # vacío: sin municipio
    envios: int
    bultos_entregados: int


class FilaFacturable(_Cerrado):
    envio_id: uuid.UUID
    guia_lucg: str
    referencia: str | None = None
    hecho_en: AwareDatetime
    de_periodo_anterior: bool
    municipio: str
    bultos_totales: int
    bultos_entregados: int
    intentos: int


class FilaPorRevisar(_Cerrado):
    envio_id: uuid.UUID
    guia_lucg: str
    referencia: str | None = None
    hecho_en: AwareDatetime | None = None  # None: la historia no se pudo leer
    corregido_en: AwareDatetime | None = None
    motivo: CodigoRevision
    estado_corregido: EstadoOperativo | None = None
    periodo_listado: str | None = None
    # La corrección que lo deshizo, el hecho con la fecha errada o, si la historia no deriva, su último
    # evento: así no se repite.
    evento_id: uuid.UUID


class FilaDevuelto(_Cerrado):
    envio_id: uuid.UUID
    guia_lucg: str
    referencia: str | None = None
    hecho_en: AwareDatetime  # la devolución
    de_periodo_anterior: bool
    motivo: str | None = None
    intentos: int
    bultos: int
    municipio: str


class ContenidoFacturables(_Cerrado):
    version: Literal[1] = 1
    cuenta: CuentaReporte
    periodo: str
    evento_facturable: EstadoOperativo
    totales: TotalesFacturables
    por_municipio: list[FilaMunicipio]
    facturables: list[FilaFacturable]
    por_revisar: list[FilaPorRevisar]
    devueltos: list[FilaDevuelto]

    @field_validator("por_municipio")
    @classmethod
    def _ordenar_municipios(cls, filas: list[FilaMunicipio]) -> list[FilaMunicipio]:
        """Por nombre; sin municipio, al final."""
        return sorted(filas, key=lambda f: (not f.municipio, f.municipio))

    @field_validator("facturables")
    @classmethod
    def _ordenar_facturables(cls, filas: list[FilaFacturable]) -> list[FilaFacturable]:
        return sorted(filas, key=lambda f: (f.hecho_en, f.guia_lucg, f.envio_id))

    @field_validator("por_revisar")
    @classmethod
    def _ordenar_por_revisar(cls, filas: list[FilaPorRevisar]) -> list[FilaPorRevisar]:
        return sorted(
            filas, key=lambda f: (f.hecho_en or SIN_FECHA, f.guia_lucg, f.envio_id, f.motivo, f.evento_id)
        )

    @field_validator("devueltos")
    @classmethod
    def _ordenar_devueltos(cls, filas: list[FilaDevuelto]) -> list[FilaDevuelto]:
        return sorted(filas, key=lambda f: (f.hecho_en, f.guia_lucg, f.envio_id))


# --- versión 2: con valores (D-15 de 5.1, ADR-040 §11) ---------------------------------------------------
# La versión 1 no se cambia: es lo que ya está congelado, con su huella. Aquí los valores son pesos enteros
# antes de impuestos (D-17) y los kilos, texto de `texto_kilos`. Un valor nulo es «sin valor», nunca 0.


AvisoFacturable = Literal["SIN_TARIFA", "SIN_PESO"]


def sumar_valores(valores: Iterable[int | None]) -> int | None:
    """La suma de los que hay; None si no hay ninguno: «sin valor» no es 0."""
    con_valor = [v for v in valores if v is not None]
    return sum(con_valor) if con_valor else None


def texto_kilos(kilos: Decimal | None) -> str | None:
    """Los kilos sin ceros de más («7.2» y no «7.200»), para que la huella no dependa de cómo se escriban."""
    return None if kilos is None else format(kilos.normalize(), "f")


class TotalesConValores(TotalesFacturables):
    """Cada total suma las filas que tienen valor y es nulo si ninguna lo tiene. `sin_tarifa` cuenta entregas
    y devoluciones; `sin_peso`, solo entregas: la devolución no depende del peso."""

    total: int | None
    total_entregas: int | None
    total_devoluciones: int | None
    devueltos_cobrados: int
    sin_tarifa: int
    sin_peso: int


class MunicipioConValor(FilaMunicipio):
    valor_entregas: int | None


class FacturableConValor(FilaFacturable):
    """`valor` = `base` + `valor_kilos` + `valor_bultos`, tal como se guardó con el envío (D-07)."""

    peso_kg: str | None
    base: int | None
    kilos_adicionales: int | None
    bultos_adicionales: int | None
    valor_kilos: int | None
    valor_bultos: int | None
    valor: int | None
    sin_peso: bool
    sin_tarifa: bool

    @property
    def aviso(self) -> AvisoFacturable | None:
        if self.sin_tarifa:
            return "SIN_TARIFA"
        return "SIN_PESO" if self.sin_peso else None


class DevueltoConValor(FilaDevuelto):
    """`valor` nulo sin `sin_tarifa`: la tarifa no cobra la devolución o el envío ya se cobró como entrega."""

    peso_kg: str | None
    valor: int | None
    sin_tarifa: bool

    @property
    def aviso(self) -> AvisoFacturable | None:
        return "SIN_TARIFA" if self.sin_tarifa else None


class ContenidoConValores(_Cerrado):
    version: Literal[2] = 2
    cuenta: CuentaReporte
    periodo: str
    evento_facturable: EstadoOperativo
    totales: TotalesConValores
    por_municipio: list[MunicipioConValor]
    facturables: list[FacturableConValor]
    por_revisar: list[FilaPorRevisar]
    devueltos: list[DevueltoConValor]

    @field_validator("por_municipio")
    @classmethod
    def _ordenar_municipios(cls, filas: list[MunicipioConValor]) -> list[MunicipioConValor]:
        """Por nombre; sin municipio, al final."""
        return sorted(filas, key=lambda f: (not f.municipio, f.municipio))

    @field_validator("facturables")
    @classmethod
    def _ordenar_facturables(cls, filas: list[FacturableConValor]) -> list[FacturableConValor]:
        return sorted(filas, key=lambda f: (f.hecho_en, f.guia_lucg, f.envio_id))

    @field_validator("por_revisar")
    @classmethod
    def _ordenar_por_revisar(cls, filas: list[FilaPorRevisar]) -> list[FilaPorRevisar]:
        return sorted(
            filas, key=lambda f: (f.hecho_en or SIN_FECHA, f.guia_lucg, f.envio_id, f.motivo, f.evento_id)
        )

    @field_validator("devueltos")
    @classmethod
    def _ordenar_devueltos(cls, filas: list[DevueltoConValor]) -> list[DevueltoConValor]:
        return sorted(filas, key=lambda f: (f.hecho_en, f.guia_lucg, f.envio_id))


ContenidoLista = Annotated[ContenidoFacturables | ContenidoConValores, Field(discriminator="version")]
_LECTOR: TypeAdapter[ContenidoFacturables | ContenidoConValores] = TypeAdapter(ContenidoLista)


def leer_contenido(contenido: Any) -> ContenidoFacturables | ContenidoConValores:
    """Lo congelado, con el modelo de su versión. La huella se comprueba antes, sobre el JSON original."""
    return _LECTOR.validate_python(contenido)
