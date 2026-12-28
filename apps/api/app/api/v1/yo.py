import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text

from app.core.auth import Principal, principal_actual
from app.core.db import SesionDep
from app.core.permisos import permisos_de

router = APIRouter(tags=["identidad"])


class YoOut(BaseModel):
    usuario: str
    nombre: str | None
    roles: list[str]
    rol_db: str
    org_tipo: str | None
    interno: bool
    permisos: list[str]
    cuenta_id: uuid.UUID | None


@router.get("/yo", response_model=YoOut)
def yo(
    p: Annotated[Principal, Depends(principal_actual)],
    s: SesionDep,
) -> YoOut:
    fila = s.execute(
        text(
            "select current_user, app.org_tipo(), app.es_interno(),"
            " (select u.nombre from app.usuarios u where u.id = cast(:id as uuid))"
        ),
        {"id": p.user_id},
    ).one()
    return YoOut(
        usuario=p.user_id,
        nombre=fila[3],
        roles=p.roles,
        rol_db=fila[0],
        org_tipo=fila[1],
        interno=bool(fila[2]),
        permisos=sorted(permisos_de(p.roles)),
        cuenta_id=uuid.UUID(p.org_id) if p.org_id else None,
    )
