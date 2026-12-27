"""Ayudas del cruce: Excel de entregas sintéticos y las tareas del worker sobre la sesión de la prueba.

Todo corre en la transacción de `sesion_lucg` y se revierte. La cola es de memoria: se ejecutan las mismas
tareas que encola el worker, con los mismos argumentos.
"""

import uuid
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from datetime import date

import pytest
from procrastinate.testing import InMemoryConnector
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.jobs import worker
from app.modules.conectores.imile.esquemas import ImportacionOut
from app.modules.reportes import diario
from tests.conectores.imile.conftest import importar_bytes, libro_de, valores_fila

#: Tres días ya terminados.
DIAS = (date(2026, 10, 5), date(2026, 10, 6), date(2026, 10, 7))


def guia_unica() -> str:
    return f"CRZ{uuid.uuid4().hex[:12].upper()}"


def libro_entregas(filas: list[tuple[str, date]]) -> bytes:
    """Excel de entregas con una fila por (guía, día), a mediodía."""
    base = valores_fila("entregas_mes.xlsx")
    return libro_de(
        "entregas_mes.xlsx",
        [
            {
                **base,
                "Waybill No.": guia,
                "Delivered time": f"{dia.isoformat()} 12:00:00",
                "Offline Delivered time": None,
            }
            for guia, dia in filas
        ],
    )


Cruzar = Callable[[uuid.UUID], None]


@pytest.fixture
def cruzar(monkeypatch: pytest.MonkeyPatch, sesion_lucg: Session) -> Iterator[Cruzar]:
    """Lo que hace el worker tras una importación: encola la lectura y corre lo que se vaya encolando."""
    monkeypatch.setattr(worker, "SessionLocal", lambda: nullcontext(sesion_lucg))
    monkeypatch.setattr(diario, "sesion_de_foto", lambda: nullcontext(sesion_lucg))
    cola = InMemoryConnector()
    tareas = {t.name: t for t in (worker.leer_archivo_cruce, worker.medir_cruce)}

    def _cruzar(importacion_id: uuid.UUID) -> None:
        worker._encadenar_cruce(importacion_id)
        while pendientes := [j for j in cola.jobs.values() if j["status"] == "todo"]:
            for job in pendientes:
                job["status"] = "succeeded"
                tareas[job["task_name"]].func(**job["args"])

    with worker.app.replace_connector(cola):
        yield _cruzar


Importar = Callable[..., ImportacionOut]


@pytest.fixture
def importar(sesion_lucg: Session, storage_falso: dict[str, bytes]) -> Importar:
    """Importa un libro de entregas con el importador real, sin cruzar."""

    def _importar(cuenta: uuid.UUID, filas: list[tuple[str, date]]) -> ImportacionOut:
        return importar_bytes(sesion_lucg, cuenta, libro_entregas(filas))

    return _importar


def mediciones(s: Session, cuenta: uuid.UUID) -> list[tuple[date, int, str, int]]:
    """(día, número, resultado, diferencias) de cada medición guardada."""
    sql = text(
        "select dia, numero, resultado, diferencias from app.cruce_mediciones where cuenta_id = :c"
        " order by dia, numero"
    )
    return [tuple(f) for f in s.execute(sql, {"c": cuenta})]
