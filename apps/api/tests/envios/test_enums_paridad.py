"""Enums de Python == pg_enum (orden incluido) == packages/domain/src/index.ts. T-01.1-07."""

import re
from enum import StrEnum
from functools import cache
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import (
    ActorTipo,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)

RAIZ = Path(__file__).resolve().parents[4]
INDEX_TS = RAIZ / "packages" / "domain" / "src" / "index.ts"

ENUMS_PG: list[tuple[str, type[StrEnum]]] = [
    ("estado_operativo", EstadoOperativo),
    ("estado_recaudo", EstadoRecaudo),
    ("estado_facturacion", EstadoFacturacion),
    ("tipo_evento", TipoEvento),
    ("actor_tipo", ActorTipo),
    ("tipo_custodia", TipoCustodia),
]
ARRAYS_TS: list[tuple[str, type[StrEnum]]] = [
    ("ESTADOS_OPERATIVOS", EstadoOperativo),
    ("ESTADOS_RECAUDO", EstadoRecaudo),
    ("ESTADOS_FACTURACION", EstadoFacturacion),
]


@pytest.mark.parametrize(("tipo", "enum"), ENUMS_PG, ids=[t for t, _ in ENUMS_PG])
def test_enum_python_igual_a_pg(sesion_lucg: Session, tipo: str, enum: type[StrEnum]) -> None:
    pg = (
        sesion_lucg.execute(
            text(
                "select e.enumlabel from pg_enum e join pg_type t on t.oid = e.enumtypid "
                "join pg_namespace n on n.oid = t.typnamespace where n.nspname = 'app' and t.typname = :t "
                "order by e.enumsortorder"
            ),
            {"t": tipo},
        )
        .scalars()
        .all()
    )
    assert pg, f"app.{tipo} no existe"
    assert list(pg) == [x.value for x in enum]


@cache
def _index_ts() -> str:
    return INDEX_TS.read_text(encoding="utf-8")


@pytest.mark.parametrize(("nombre", "enum"), ARRAYS_TS, ids=[n for n, _ in ARRAYS_TS])
def test_packages_domain_igual_a_python(nombre: str, enum: type[StrEnum]) -> None:
    m = re.search(rf"export const {nombre} = \[(.*?)\] as const;", _index_ts(), re.DOTALL)
    assert m, f"{nombre} no está en packages/domain/src/index.ts"
    assert re.findall(r'"([A-Z_0-9]+)"', m.group(1)) == [x.value for x in enum]
