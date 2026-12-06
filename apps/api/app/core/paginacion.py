"""Parámetros de paginación compartidos por los routers (`posicion`/`limite`, límite de 1 a 500)."""

from typing import Annotated

from fastapi import Query

Posicion = Annotated[int, Query(ge=0)]
Limite = Annotated[int, Query(ge=1, le=500)]
