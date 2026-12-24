"""Parámetros de paginación compartidos (`posicion`, `desde_fila` y `limite`, este de 1 a 500)."""

from typing import Annotated

from fastapi import Query

# Tope de bigint: Postgres rechaza un OFFSET o un id mayor, y sin tope eso era un 500.
MAX_BIGINT = 2**63 - 1

Posicion = Annotated[int, Query(ge=0, le=MAX_BIGINT)]
DesdeFila = Annotated[int, Query(ge=2, le=MAX_BIGINT)]
Limite = Annotated[int, Query(ge=1, le=500)]
