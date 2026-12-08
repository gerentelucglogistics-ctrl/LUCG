"""Entrada y salida de usuarios (fase 2.1; D-03, D-13, D-17).

Los nombres son únicos en el OpenAPI. Ninguna salida lleva el correo: vive solo en Auth (T-2.1-46).
"""

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

EstadoUsuario = Literal["ACTIVO", "INACTIVO"]

# Sin EmailStr (evita una dependencia nueva); Auth valida la dirección de verdad al enviar.
Correo = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]
NombreUsuario = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# Nunca vacía: un usuario interno sin roles recibiría 403 en todo (plan 03).
RolesLista = Annotated[
    list[Annotated[str, StringConstraints(min_length=1, max_length=40)]], Field(min_length=1, max_length=7)
]


class InvitacionInternaIn(BaseModel):
    """Invitación de un usuario interno de LUCG; con rol repartidor lleva la ficha (D-17)."""

    model_config = ConfigDict(extra="forbid")

    nombre: NombreUsuario
    correo: Correo
    roles: RolesLista
    repartidor_id: uuid.UUID | None = None


class InvitacionCuentaIn(BaseModel):
    """Invitación de un usuario de una cuenta externa."""

    model_config = ConfigDict(extra="forbid")

    nombre: NombreUsuario
    correo: Correo
    roles: RolesLista


class RolesUsuarioIn(BaseModel):
    """Cambio de roles de un usuario interno (D-03); `repartidor_id` si gana el rol repartidor."""

    model_config = ConfigDict(extra="forbid")

    roles: RolesLista
    repartidor_id: uuid.UUID | None = None


class MotivoUsuarioIn(BaseModel):
    """Motivo obligatorio para desactivar o reactivar a un usuario."""

    model_config = ConfigDict(extra="forbid")

    motivo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class UsuarioOut(BaseModel):
    """Usuario sin correo, enlace ni clave."""

    id: uuid.UUID
    nombre: str
    org_tipo: Literal["lucg", "cuenta"]
    cuenta_id: uuid.UUID | None
    roles: list[str]
    estado: EstadoUsuario
    repartidor_id: uuid.UUID | None
