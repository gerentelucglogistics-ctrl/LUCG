"""API de aceptaciones legales: cualquier usuario activo registra y lee las suyas (D-21, ADR-022)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia
from app.modules.legal import servicio
from app.modules.legal.esquemas import AceptacionIn, AceptacionOut

_puede_registrar = requiere_permiso("aceptaciones.registrar")
PrincipalDep = Annotated[Principal, Depends(_puede_registrar)]

router = APIRouter(prefix="/aceptaciones-legales", tags=["legal"], dependencies=[Depends(_puede_registrar)])


@router.post("", response_model=AceptacionOut, status_code=201)
def registrar(datos: AceptacionIn, p: PrincipalDep, s: SesionDep, clave: ClaveIdempotencia) -> AceptacionOut:
    """Deja constancia de que el usuario aceptó un texto publicado; el hash sale del catálogo."""
    return servicio.registrar_aceptacion(s, p, clave, datos)


@router.get("", response_model=list[AceptacionOut])
def propias(p: PrincipalDep, s: SesionDep) -> list[AceptacionOut]:
    """Las aceptaciones del usuario que llama."""
    return servicio.listar_propias(s, p)
