"""Fórmula del precio y elección del destino (ADR-040 §1 y §2). La fórmula vive solo aquí (regla 5).

Capa pura: no toca la base ni la hora del sistema. Montos en pesos enteros antes de impuestos (D-17) y peso en
`Decimal`, como las columnas de `app.tarifa_valores` y `app.precios_envio`.

- D-01: se cobra por envío; el bulto adicional cuenta desde el segundo.
- D-02 y D-18: el base cubre hasta los kilos incluidos y cada kilo empezado por encima se cobra completo.
- D-03: gana la excepción de la zona, luego la del municipio, luego todos los destinos. El origen no cuenta.
- D-11: sin peso se cobra el base y se marca «sin peso», solo si la tarifa cobra kilo adicional.
- D-13 y D-20: la devolución viaja en `Valores` y nunca entra al total; con entrega parcial es el completo.
- D-22: sin municipio vale el precio de todos los destinos, salvo que la tarifa tenga excepciones.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from typing import Literal

Concepto = Literal["BASE", "KILO_ADICIONAL", "BULTO_ADICIONAL"]


@dataclass(frozen=True)
class Valores:
    base: int
    kilos_incluidos: int | None  # obligatorio si hay kilo adicional
    kilo_adicional: int  # 0: el peso no cambia el precio
    bulto_adicional: int
    devolucion: int | None  # None: no se cobra


@dataclass(frozen=True)
class Destino:
    """Una fila de `app.tarifa_valores`. Sin municipio ni zona es el precio de todos los destinos."""

    id: uuid.UUID
    municipio_codigo: str | None
    zona_id: uuid.UUID | None
    valores: Valores


@dataclass(frozen=True)
class Linea:
    """Un sumando del precio."""

    concepto: Concepto
    cantidad: int
    unitario: int

    @property
    def subtotal(self) -> int:
        return self.cantidad * self.unitario


@dataclass(frozen=True)
class Desglose:
    valores: Valores
    kilos_adicionales: int
    bultos_adicionales: int
    total: int
    sin_peso: bool


def general_de(destinos: Sequence[Destino]) -> Destino:
    """El precio de todos los destinos, obligatorio en cada revisión (la base lo exige)."""
    return next(d for d in destinos if d.municipio_codigo is None)


def elegir_destino(
    destinos: Sequence[Destino], municipio: str | None, zona: uuid.UUID | None, *, con_precio: bool = False
) -> Destino | None:
    """El destino que se le aplica a un envío; None es SIN_DESTINO (D-22).

    `con_precio`: el envío ya lo tenía. Sin municipio conserva el de todos los destinos aunque ahora haya
    excepciones (ADR-040 §6)."""
    if municipio is None:
        # Con cualquier excepción no se sabe si le tocaba: lo resuelve el coordinador.
        return general_de(destinos) if con_precio or len(destinos) == 1 else None
    if zona is not None:
        for d in destinos:
            if d.zona_id == zona:
                return d
    for d in destinos:
        if d.zona_id is None and d.municipio_codigo == municipio:
            return d
    return general_de(destinos)


def lineas(
    base: int, kilos: int, kilo_adicional: int, bultos_adicionales: int, bulto_adicional: int
) -> tuple[Linea, ...]:
    """Los sumandos del precio: el total es la suma de sus subtotales."""
    return (
        Linea("BASE", 1, base),
        Linea("KILO_ADICIONAL", kilos, kilo_adicional),
        Linea("BULTO_ADICIONAL", bultos_adicionales, bulto_adicional),
    )


def exceso(peso: Decimal, kilos_incluidos: int) -> Decimal:
    """Kilos por encima de los incluidos, antes de redondear (D-18)."""
    return max(Decimal(0), peso - kilos_incluidos)


def calcular(valores: Valores, peso: Decimal | None, bultos: int) -> Desglose:
    cobra_kilo = valores.kilo_adicional > 0
    kilos = 0
    if cobra_kilo and peso is not None:
        assert valores.kilos_incluidos is not None
        kilos = int(exceso(peso, valores.kilos_incluidos).to_integral_value(rounding=ROUND_CEILING))
    adicionales = max(0, bultos - 1)
    sumandos = lineas(valores.base, kilos, valores.kilo_adicional, adicionales, valores.bulto_adicional)
    total = sum(linea.subtotal for linea in sumandos)
    return Desglose(valores, kilos, adicionales, total, sin_peso=cobra_kilo and peso is None)
