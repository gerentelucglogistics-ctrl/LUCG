"""API de catálogos de solo lectura (D-01 de 1.5; hueco 3 de RESEARCH).

`GET /catalogos/municipios` devuelve todos, activos e inactivos, para traducir códigos históricos.
`GET /catalogos/vinculaciones` y `GET /catalogos/documentos-repartidor` (fase 2.1, D-21) alimentan la
ficha del repartidor: la consola toma de aquí los códigos y las descripciones (reglas 5 y 8), nunca de una
lista propia.
Solo coordinador (o superadministrador) interno.
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text

from app.core.auth import requiere_permiso
from app.core.db import SesionDep

# Una sola instancia: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("catalogos.ver")

router = APIRouter(prefix="/catalogos", tags=["catalogos"], dependencies=[Depends(_puede_ver)])


class MunicipioOut(BaseModel):
    codigo: str
    nombre: str
    activo: bool


@router.get("/municipios", response_model=list[MunicipioOut])
def municipios(s: SesionDep) -> list[MunicipioOut]:
    """Municipios ordenados por nombre; el código es el estable."""
    filas = s.execute(
        text("select codigo, nombre, activo from app.municipios order by nombre, codigo")
    ).mappings()
    return [MunicipioOut.model_validate(f) for f in filas]


class VinculacionOut(BaseModel):
    codigo: str
    nombre: str
    activo: bool


class TipoDocumentoRepartidorOut(BaseModel):
    codigo: str
    nombre: str
    # Si el documento lleva fecha de vencimiento (la API la exige y calcula su alerta).
    vence: bool
    activo: bool


@router.get("/vinculaciones", response_model=list[VinculacionOut])
def vinculaciones(s: SesionDep) -> list[VinculacionOut]:
    """Vinculaciones del repartidor, activas e inactivas (para nombrar las históricas), por código."""
    filas = s.execute(text("select codigo, nombre, activo from app.vinculaciones order by codigo")).mappings()
    return [VinculacionOut.model_validate(f) for f in filas]


@router.get("/documentos-repartidor", response_model=list[TipoDocumentoRepartidorOut])
def documentos_repartidor(s: SesionDep) -> list[TipoDocumentoRepartidorOut]:
    """Documentos que se llevan por repartidor (licencia, contrato, PILA, ARL), ordenados por código."""
    filas = s.execute(
        text("select codigo, nombre, vence, activo from app.tipos_documento_repartidor order by codigo")
    ).mappings()
    return [TipoDocumentoRepartidorOut.model_validate(f) for f in filas]
