"""Motivo de una devolución y su motivo CRC (fase 4.1, D-04; ADR-035 §2; HP-07). Puro, sin base.

Lo que se congela en el evento, el acta y el Excel son `nombre` y `crc`, siempre por separado; `texto` es solo
para mostrar y no se guarda. La observación libre no entra aquí (ADR-024, C10).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

OrigenMotivo = Literal["INTENTO", "CATALOGO"]

_OTROS = "Otros"
#: Los seis motivos de devolución de la CRC (HP-07).
MOTIVOS_CRC: tuple[str, ...] = (
    "Desconocido",
    "Rehusado",
    "No reside",
    "No reclamado",
    "Dirección errada",
    _OTROS,
)


@dataclass(frozen=True)
class MotivoDescrito:
    origen: OrigenMotivo
    codigo: str
    nombre: str
    crc: str
    texto: str


def motivo_crc(alias: Iterable[str]) -> str:
    """El primer alias de la causa que sea motivo CRC; si no hay ninguno, «Otros»."""
    return next((a for a in alias if a in MOTIVOS_CRC), _OTROS)


def describir_motivo(
    origen: OrigenMotivo, codigo: str, nombre: str, alias: Iterable[str] = ()
) -> MotivoDescrito:
    """`nombre` es el del catálogo de origen (causa del intento o motivo de devolución). Con motivo del
    catálogo el CRC es siempre «Otros»; `alias` solo cuenta para la causa de un intento."""
    crc = motivo_crc(alias) if origen == "INTENTO" else _OTROS
    return MotivoDescrito(origen, codigo, nombre, crc, f"{nombre} · CRC: {crc}")
