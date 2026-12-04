"""Resolvedor único del escáner (R10, D-08). Esqueleto RED: el contrato existe, la lógica no."""

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

Resultado = Literal["ENCONTRADO", "AMBIGUO", "NO_ENCONTRADO"]
Nivel = Literal["guia_lucg", "bulto", "referencia"]


@dataclass(frozen=True)
class Candidato:
    envio_id: uuid.UUID
    cuenta_id: uuid.UUID
    guia_lucg: str
    estado_operativo: str


@dataclass(frozen=True)
class Resolucion:
    resultado: Resultado
    nivel: Nivel | None
    candidatos: tuple[Candidato, ...]


def resolver_referencia(s: Session, valor: str, cuenta_id: uuid.UUID | None = None) -> Resolucion:
    raise NotImplementedError
