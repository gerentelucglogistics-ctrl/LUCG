"""El recorrido de las entregas (fase 4.4, ADR-038): importar, releer el original, medir y leer por la API."""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
import sentry_sdk
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.jobs import worker
from app.modules.cruce import medicion
from app.modules.cruce.tipos import dia_de_ilegibles
from app.modules.envios.plazos import BOGOTA
from tests.conftest import StorageFalso
from tests.cruce.conftest import DIAS, Cruzar, Importar, guia_unica, mediciones
from tests.fabricas import crear_cuenta, fijar_contexto

# Con los dos tipos de archivo cubiertos y sin medir los días posteriores al archivo.
pytestmark = pytest.mark.usefixtures("llegadas_cubiertas", "solo_dias_del_archivo")

RUTA = "/api/v1/cruce/dias"
Cabeceras = Callable[..., dict[str, str]]

SIN_DIFERENCIAS = [(dia, 1, "SIN_DIFERENCIAS", 0) for dia in DIAS]


def filas_de_tres_dias() -> list[tuple[str, date]]:
    return [(guia_unica(), dia) for dia in DIAS]


def test_importar_tres_dias_deja_tres_dias_medidos_y_la_api_los_entrega(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    importar: Importar,
    cruzar: Cruzar,
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
) -> None:
    cruzar(importar(cuenta_imile, filas_de_tres_dias()).id)
    cabeceras = cabeceras_lectura()

    r = api_lectura.get(RUTA, params={"cuenta_id": str(cuenta_imile)}, headers=cabeceras)

    assert r.status_code == 200
    cuerpo = r.json()
    assert (cuerpo["total"], cuerpo["posicion"], cuerpo["limite"]) == (3, 0, 50)
    assert [(d["dia"], d["resultado"], d["diferencias"]) for d in cuerpo["items"]] == [
        (dia.isoformat(), "SIN_DIFERENCIAS", 0) for dia in reversed(DIAS)
    ]
    pagina = api_lectura.get(
        RUTA, params={"cuenta_id": str(cuenta_imile), "posicion": 1, "limite": 1}, headers=cabeceras
    ).json()
    assert [d["dia"] for d in pagina["items"]] == [DIAS[1].isoformat()]
    assert pagina["total"] == 3


def test_repetir_no_crea_otra_medicion(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar, cruzar: Cruzar
) -> None:
    filas = filas_de_tres_dias()
    primera = importar(cuenta_imile, filas)
    cruzar(primera.id)
    cruzar(primera.id)  # el mismo job otra vez
    cruzar(importar(cuenta_imile, filas).id)  # el mismo archivo importado de nuevo

    assert mediciones(sesion_lucg, cuenta_imile) == SIN_DIFERENCIAS


def test_un_original_que_no_coincide_con_su_huella_no_se_lee(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    importar: Importar,
    cruzar: Cruzar,
    storage_falso: StorageFalso,
) -> None:
    imp = importar(cuenta_imile, filas_de_tres_dias())
    (ruta,) = list(storage_falso)
    storage_falso[ruta] += b"0"

    cruzar(imp.id)

    errores = sesion_lucg.execute(
        text("select error, filas from app.cruce_archivos where importacion_id = :i"), {"i": imp.id}
    ).all()
    assert [tuple(e) for e in errores] == [("SHA256_NO_COINCIDE", 0)]
    assert mediciones(sesion_lucg, cuenta_imile) == []


def test_hoy_no_se_mide(sesion_lucg: Session, cuenta_imile: uuid.UUID) -> None:
    hoy = datetime.now(UTC).astimezone(BOGOTA).date()

    assert medicion.medir_dia(sesion_lucg, cuenta_imile, hoy, motivo="MANUAL") is False
    assert mediciones(sesion_lucg, cuenta_imile) == []


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_bodega_y_repartidor_no_ven_el_cruce(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID, rol: str
) -> None:
    r = api_lectura.get(RUTA, params={"cuenta_id": str(cuenta_imile)}, headers=cabeceras_lectura([rol]))

    assert r.status_code == 403


def test_una_cuenta_sin_conector_responde_409(
    sesion_lucg: Session, api_lectura: TestClient, cabeceras_lectura: Cabeceras
) -> None:
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    cuenta = crear_cuenta(sesion_lucg, tipo="DIRECTO")

    r = api_lectura.get(RUTA, params={"cuenta_id": str(cuenta)}, headers=cabeceras_lectura())

    assert r.status_code == 409
    assert r.json()["title"] == "CUENTA_SIN_CONECTOR"


def test_un_fallo_al_encolar_no_toca_la_importacion(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    importar: Importar,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imp = importar(cuenta_imile, filas_de_tres_dias())
    avisos: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda m, **kw: avisos.append((m, kw)))

    def falla(*_a: Any, **_kw: Any) -> None:
        raise RuntimeError("Juan Perez 3001234567")

    monkeypatch.setattr(worker.leer_archivo_cruce, "configure", falla)

    worker._encadenar_cruce(imp.id)

    estado = sesion_lucg.execute(
        text("select estado from app.importaciones where id = :i"), {"i": imp.id}
    ).scalar_one()
    assert estado == imp.estado
    assert avisos == [
        ("cruce: no se pudo encolar la lectura del original (RuntimeError)", {"level": "warning"})
    ]


@pytest.mark.parametrize(
    ("ultimo", "cargado", "esperado"),
    [
        (None, "2026-10-09T15:00:00+00:00", date(2026, 10, 9)),
        (date(2026, 10, 12), "2026-10-09T15:00:00+00:00", date(2026, 10, 9)),
        (date(2026, 10, 7), "2026-10-09T15:00:00+00:00", date(2026, 10, 7)),
        # Las 02:00 UTC del 9 son todavía el 8 en Bogotá.
        (None, "2026-10-09T02:00:00+00:00", date(2026, 10, 8)),
    ],
)
def test_dia_de_ilegibles(ultimo: date | None, cargado: str, esperado: date) -> None:
    assert dia_de_ilegibles(ultimo, datetime.fromisoformat(cargado)) == esperado
