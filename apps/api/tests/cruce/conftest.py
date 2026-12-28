"""Ayudas del cruce: Excel de entregas sintéticos y las tareas del worker sobre la sesión de la prueba.

Todo corre en la transacción de `sesion_lucg` y se revierte. La cola es de memoria: se ejecutan las mismas
tareas que encola el worker, con los mismos argumentos.
"""

import uuid
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from procrastinate.testing import InMemoryConnector
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.jobs import worker
from app.modules.conectores.imile.esquemas import ImportacionOut
from app.modules.cruce import archivos
from app.modules.cruce.tipos import TipoArchivoCruce
from app.modules.envios.plazos import BOGOTA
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


def archivo_vacio(
    s: Session,
    cuenta: uuid.UUID,
    tipo: TipoArchivoCruce,
    desde: date,
    hasta: date,
    cargado: datetime | None = None,
) -> None:
    """Un original leído que va de `desde` a `hasta` sin hechos; cargado, si no se dice, más adelante."""
    importacion = s.execute(
        text(
            "insert into app.importaciones (cuenta_id, tipo, origen, sha256, nombre_archivo, ruta_storage,"
            " estado) values (:c, :t, 'CLI', :h, 'x.xlsx', :r, 'COMPLETADA') returning id"
        ),
        {"c": cuenta, "t": tipo.value, "h": uuid.uuid4().hex * 2, "r": f"prueba/{uuid.uuid4()}"},
    ).scalar_one()
    s.execute(
        text(
            "insert into app.cruce_archivos (cuenta_id, importacion_id, tipo, sha256, cargado_en, filas,"
            " primer_dia, ultimo_dia) values (:c, :i, :t, repeat('b', 64), :cargado, 0, :p, :u)"
        ),
        {
            "c": cuenta,
            "i": importacion,
            "t": tipo.value,
            "cargado": cargado or datetime.now(BOGOTA) + timedelta(days=15),
            "p": desde,
            "u": hasta,
        },
    )


@pytest.fixture
def llegadas_cubiertas(sesion_lucg: Session, cuenta_imile: uuid.UUID) -> None:
    """Un archivo de llegadas sin filas sobre `DIAS`: sin él, un día con solo entregas queda en espera."""
    archivo_vacio(sesion_lucg, cuenta_imile, TipoArchivoCruce.LLEGADA, DIAS[0], DIAS[-1])


@pytest.fixture
def solo_dias_del_archivo(monkeypatch: pytest.MonkeyPatch) -> None:
    """Se miden los días hasta el último del archivo, no hasta ayer: los de después quedarían en espera."""
    real = archivos.dias_afectados

    def _acotados(s: Session, cuenta: uuid.UUID, *, ultimo_dia: date | None, **kw: Any) -> list[date]:
        dias = real(s, cuenta, ultimo_dia=ultimo_dia, **kw)
        return [d for d in dias if ultimo_dia is None or d <= ultimo_dia]

    monkeypatch.setattr(archivos, "dias_afectados", _acotados)
