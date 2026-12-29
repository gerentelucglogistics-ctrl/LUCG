"""Lector único del peso de un envío (D-10 de 5.1; ADR-040 §2): plantilla de relación, captura y corrección.

Capa pura. El peso es del envío completo, con todos sus bultos, en kilos y con hasta tres decimales. No sirve
el lector de montos de la plantilla: lee «4.500» como 4500, y aquí no se sabe si son 4,5 kg o 4.500 kg, así
que se rechaza.
"""

import re
from decimal import Decimal
from typing import Any, Literal

from app.core.errors import ErrorDominio
from app.modules.envios.estados import EstadoOperativo

#: Tope de un envío: ataja errores de digitación; no es un límite del servicio.
MAX_PESO_KG = Decimal(1000)
_GRAMO = Decimal("0.001")  # la escala de `envios.peso_kg`
_PESO = re.compile(r"[0-9]{1,4}(?:[.,][0-9]{1,3})?")
#: Punto con tres cifras y parte entera distinta de 0: ¿decimal o miles?
_AMBIGUO = re.compile(r"0*[1-9][0-9]*\.[0-9]{3}")


OrigenPeso = Literal["DECLARADO", "CORREGIDO"]
#: Expresión SQL sobre `app.envios e`: DECLARADO por la cuenta o CORREGIDO en LUCG; nulo sin peso.
ORIGEN_SQL = (
    "(select x.origen from app.pesos_envio x where x.envio_id = e.id order by x.creado_en desc, x.id desc"
    " limit 1)"
)


def admite_corregir_peso(estado: str) -> bool:
    """Un envío anulado no se pesa. Uno entregado o ya cobrado sí: su precio lo protege `precios` (S-9)."""
    return estado != EstadoOperativo.ANULADO


class PesoInvalido(ErrorDominio):
    """El peso no se entiende, es ambiguo o está fuera de rango. 422. El mensaje nunca lleva el valor."""

    def __init__(self) -> None:
        super().__init__("PESO_INVALIDO", "El peso no es un número válido, mayor que 0", status=422)


def leer_peso(valor: Any) -> Decimal | None:
    """Kilos de un texto («4,5» o «4.5») o de un número nativo de Excel; vacío → None.

    `PesoInvalido` si es ambiguo («4.500»), no es un número, no es mayor que 0, pasa de `MAX_PESO_KG` o trae
    más de tres decimales.
    """
    if valor is None:
        return None
    if isinstance(valor, bool):
        raise PesoInvalido()
    if isinstance(valor, float):
        # 15 cifras, la precisión de Excel: 4,1 + 2,2 es 6,3 y no 6,300000000000001.
        numero = Decimal(f"{valor:.15g}")
    elif isinstance(valor, int | Decimal):
        numero = Decimal(valor)
    else:
        texto = str(valor).strip()
        if not texto:
            return None
        if not _PESO.fullmatch(texto) or _AMBIGUO.fullmatch(texto):
            raise PesoInvalido()
        numero = Decimal(texto.replace(",", "."))
    # `is_finite` va primero: comparar un NaN lanza.
    if not numero.is_finite() or not 0 < numero <= MAX_PESO_KG or numero != numero.quantize(_GRAMO):
        raise PesoInvalido()
    return numero.quantize(_GRAMO)
