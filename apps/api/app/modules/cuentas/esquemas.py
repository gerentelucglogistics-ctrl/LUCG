"""Salida de cuentas para el selector de la consola (D-01 de 1.5)."""

import uuid

from pydantic import BaseModel


class CuentaOut(BaseModel):
    """Cuenta con conector; `contrato_vigente` no expone reglas ni montos, solo si hay contrato hoy."""

    id: uuid.UUID
    nombre: str
    tipo: str
    contrato_vigente: bool
