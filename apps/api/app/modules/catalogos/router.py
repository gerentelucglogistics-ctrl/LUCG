"""API de catálogos de solo lectura (D-01 de 1.5; hueco 3 de RESEARCH).

`GET /catalogos/municipios` devuelve todos, activos e inactivos, para traducir códigos históricos.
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
