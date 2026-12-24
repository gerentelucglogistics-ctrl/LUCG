"""API de equivalencias, repartidores/tarifas y liquidación (fase 1.4, plan 08; D-13, D-15, D-16, D-18).

Todo corre en el SAVEPOINT de `sesion_lucg`: las rutas con transacción propia (las que encolan tras el commit)
reciben una sesión de savepoint sobre la misma conexión (`sin_transaccion`), así ningún POST hace commit real
(`app.repartidores` y `app.tarifas_repartidor` son globales). `encolar_cargos` se sustituye por un registro.
Los nombres sintéticos llevan sufijo uuid y las aserciones se acotan por cuenta_id o por ids.
"""

import io
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session

from app.jobs import worker
from app.modules.liquidacion import router
from app.modules.liquidacion.cargos_servicio import generar_cargos_cuenta
from app.modules.liquidacion.exportacion import CABECERA_EXPORTABLE, MIME_CSV, MIME_XLSX
from tests.fabricas import CONTEXTO_COORDINADOR, crear_usuario, fijar_contexto
from tests.liquidacion.conftest import (
    T1,
    T2,
    DatosLiquidacion,
    confirmar_da,
    crear_repartidor,
    crear_tarifa,
    sufijo,
)

Cabeceras = Callable[..., dict[str, str]]

DESDE = date(2026, 10, 1)
MOTIVO = "La tarifa se pactó mal"
EQ = "/api/v1/equivalencias"
REP = "/api/v1/repartidores"
LIQ = "/api/v1/liquidacion/periodos"


def da(n: int) -> str:
    return f"repartidor {n:02d}"


@pytest.fixture
def cuenta(datos_liquidacion: DatosLiquidacion) -> uuid.UUID:
    return datos_liquidacion.cuenta


@pytest.fixture
def encolados(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    registro: list[uuid.UUID] = []

    async def _encolar(c: uuid.UUID) -> bool:
        registro.append(c)
        return True

    monkeypatch.setattr(worker, "encolar_cargos_async", _encolar)
    return registro


@pytest.fixture
def sin_transaccion(conexion_compartida: Connection, sesion_lucg: Session) -> Iterator[None]:
    """Sesión sin transacción de las rutas que encolan, sobre un savepoint de la conexión del módulo."""
    from app.main import app

    s = Session(bind=conexion_compartida, join_transaction_mode="create_savepoint")
    app.dependency_overrides[router.sesion_sin_transaccion] = lambda: s
    try:
        yield
    finally:
        app.dependency_overrides.pop(router.sesion_sin_transaccion, None)
        s.close()
        fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])


@pytest.fixture
def api(api_lectura: TestClient, encolados: list[uuid.UUID], sin_transaccion: None) -> TestClient:
    return api_lectura


def coordinador(s: Session) -> None:
    fijar_contexto(s, CONTEXTO_COORDINADOR["t"], CONTEXTO_COORDINADOR["o"], CONTEXTO_COORDINADOR["r"])  # type: ignore[arg-type]


def _pendientes(s: Session, cuenta: uuid.UUID) -> None:
    """Las equivalencias PENDIENTE nacen al generar cargos (el generador deja el contexto de sistema)."""
    generar_cargos_cuenta(s, cuenta)
    coordinador(s)


def _equivalencia_id(api: TestClient, h: dict[str, str], cuenta: uuid.UUID, nombre: str) -> str:
    r = api.get(EQ, params={"cuenta_id": str(cuenta), "limite": 500}, headers=h)
    assert r.status_code == 200, r.text
    return next(i["id"] for i in r.json()["items"] if i["da"] == nombre)


def _escenario(s: Session, cuenta: uuid.UUID) -> dict[str, uuid.UUID]:
    """A con DA 01 y 02; B con DA 03 y cambio de tarifa; DA 05 no liquidable; C con DA 11 sin tarifa."""
    suf = sufijo()
    a = crear_repartidor(s, f"Repartidor A {suf}")
    b = crear_repartidor(s, f"Repartidor B {suf}")
    c = crear_repartidor(s, f"Repartidor C {suf}")
    crear_tarifa(s, a, T1, DESDE)
    crear_tarifa(s, b, T1, DESDE, date(2026, 10, 22))
    crear_tarifa(s, b, T2, date(2026, 10, 23))
    for n in (1, 2):
        confirmar_da(s, cuenta, da(n), a)
    confirmar_da(s, cuenta, da(3), b)
    confirmar_da(s, cuenta, da(5), None, "No es repartidor de la operación")
    confirmar_da(s, cuenta, da(11), c)
    generar_cargos_cuenta(s, cuenta)
    coordinador(s)
    return {"a": a, "b": b, "c": c}


# --- permisos (D-15) -----------------------------------------------------------------------------------

_ID = "00000000-0000-4000-8000-000000000001"
_RUTAS: list[tuple[str, str, dict[str, Any] | None]] = [
    ("get", f"{EQ}?cuenta_id={_ID}", None),
    ("post", f"{EQ}/{_ID}/confirmar", {"repartidor_id": _ID}),
    ("post", f"{EQ}/{_ID}/no-liquidable", {"motivo": "x"}),
    ("post", f"{EQ}/{_ID}/reasignar", {"repartidor_id": None, "motivo": "x"}),
    ("get", REP, None),
    ("post", REP, {"nombre": "Permisos"}),
    ("patch", f"{REP}/{_ID}", {"activo": True}),
    ("get", f"{REP}/{_ID}/tarifas", None),
    ("post", f"{REP}/{_ID}/tarifas", {"valor": "1000", "vigente_desde": "2026-10-01"}),
    ("patch", f"{REP}/{_ID}/tarifas/{_ID}", {"valor": "1000"}),
    ("get", LIQ, None),
    ("get", f"{LIQ}/2026-10/resumen", None),
    ("get", f"{LIQ}/2026-10/cargos", None),
    ("get", f"{LIQ}/2026-10/exportable.xlsx", None),
    ("get", f"{LIQ}/2026-10/exportable.csv", None),
    ("post", f"{LIQ}/2026-10/cerrar", None),
]


def cabeceras_actor(
    s: Session, emitir_token: Callable[..., str], roles: list[str] | None = None
) -> dict[str, str]:
    """Cabeceras de un usuario interno con fila activa en app.usuarios: el cierre valida el actor (R14)."""
    roles = roles or ["coordinador"]
    usuario = crear_usuario(s, roles=roles)
    token = emitir_token(sub=str(usuario))
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize(("metodo", "url", "cuerpo"), _RUTAS)
def test_permisos_por_ruta(
    api: TestClient,
    cabeceras_lectura: Cabeceras,
    emitir_token: Callable[..., str],
    sesion_lucg: Session,
    metodo: str,
    url: str,
    cuerpo: dict[str, Any] | None,
) -> None:
    def llamar(h: dict[str, str]) -> int:
        return api.request(metodo, url, json=cuerpo, headers=h).status_code

    assert llamar({}) == 401
    assert llamar(cabeceras_lectura(roles=["consulta"], org_tipo="cuenta")) == 403
    assert llamar(cabeceras_lectura(roles=["repartidor"])) == 403
    for roles in (["coordinador"], ["superadministrador"]):
        assert llamar(cabeceras_actor(sesion_lucg, emitir_token, roles)) not in (401, 403)


def test_permisos_lecturas_dan_200(api: TestClient, cabeceras_lectura: Cabeceras, cuenta: uuid.UUID) -> None:
    for roles in (["coordinador"], ["superadministrador"]):
        h = cabeceras_lectura(roles=roles)
        assert api.get(REP, headers=h).status_code == 200
        assert api.get(LIQ, headers=h).status_code == 200
        assert api.get(f"{EQ}?cuenta_id={cuenta}", headers=h).status_code == 200


# --- equivalencias (D-13) ------------------------------------------------------------------------------


def test_equivalencias_lista_pendientes(
    api: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    h = cabeceras_lectura()
    _pendientes(sesion_lucg, cuenta)
    r = api.get(EQ, params={"cuenta_id": str(cuenta), "limite": 500}, headers=h)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["total"] == 21 and len(cuerpo["items"]) == 21
    assert {i["estado"] for i in cuerpo["items"]} == {"PENDIENTE"}
    assert cuerpo["conteos"] == {"PENDIENTE": 21, "CONFIRMADA": 0, "NO_LIQUIDABLE": 0}
    assert api.get(EQ, headers=h).status_code == 422
    assert (
        api.get(EQ, params={"cuenta_id": str(cuenta), "estado": "CONFIRMADA"}, headers=h).json()["total"] == 0
    )
    assert api.get(EQ, params={"cuenta_id": str(cuenta), "estado": "XX"}, headers=h).status_code == 422


def test_confirmar_encola_la_cuenta_y_404(
    api: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    encolados: list[uuid.UUID],
) -> None:
    h = cabeceras_lectura()
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    _pendientes(sesion_lucg, cuenta)
    eq = _equivalencia_id(api, h, cuenta, da(1))
    r = api.post(f"{EQ}/{eq}/confirmar", json={"repartidor_id": str(a)}, headers=h)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["estado"], cuerpo["repartidor_id"]) == ("CONFIRMADA", str(a))
    assert cuerpo["confirmado_por"] is not None
    assert encolados == [cuenta]
    r = api.post(f"{EQ}/{uuid.uuid4()}/confirmar", json={"repartidor_id": str(a)}, headers=h)
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["title"] == "EQUIVALENCIA_NO_ENCONTRADA"
    assert api.post(f"{EQ}/{eq}/confirmar", json={}, headers=h).status_code == 422
    assert encolados == [cuenta]  # un error no encola


def test_no_liquidable_y_reasignar(
    api: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    h = cabeceras_lectura()
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    d = crear_repartidor(sesion_lucg, f"Repartidor D {sufijo()}")
    crear_tarifa(sesion_lucg, a, T1, DESDE)
    crear_tarifa(sesion_lucg, d, T2, DESDE)
    confirmar_da(sesion_lucg, cuenta, da(1), a)
    _pendientes(sesion_lucg, cuenta)
    eq = _equivalencia_id(api, h, cuenta, da(1))
    assert api.post(f"{EQ}/{eq}/reasignar", json={"repartidor_id": str(d)}, headers=h).status_code == 422
    r = api.post(f"{EQ}/{eq}/reasignar", json={"repartidor_id": str(d), "motivo": "Lo cubrió D"}, headers=h)
    assert r.status_code == 200, r.text
    assert (r.json()["estado"], r.json()["repartidor_id"]) == ("CONFIRMADA", str(d))

    eq2 = _equivalencia_id(api, h, cuenta, da(2))
    assert api.post(f"{EQ}/{eq2}/no-liquidable", json={}, headers=h).status_code == 422
    r = api.post(f"{EQ}/{eq2}/no-liquidable", json={"motivo": "Es de bodega"}, headers=h)
    assert r.status_code == 200, r.text
    assert (r.json()["estado"], r.json()["repartidor_id"], r.json()["motivo"]) == (
        "NO_LIQUIDABLE",
        None,
        "Es de bodega",
    )


@pytest.mark.parametrize(
    ("accion", "nombre", "cuerpo"),
    [
        ("confirmar", da(2), {"repartidor_id": "nuevo"}),
        ("no-liquidable", da(2), {"motivo": "Es de bodega"}),
        ("reasignar", da(1), {"repartidor_id": "nuevo", "motivo": "Lo cubrió D"}),
    ],
)
def test_equivalencia_de_cuenta_sin_conector_409_sin_cambios(
    api: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    encolados: list[uuid.UUID],
    accion: str,
    nombre: str,
    cuerpo: dict[str, Any],
) -> None:
    """Los tres POST resuelven la cuenta de la equivalencia y exigen el conector (D-05 de 3.5.1)."""
    s = sesion_lucg
    h = cabeceras_lectura()
    a = crear_repartidor(s, f"Repartidor A {sufijo()}")
    d = crear_repartidor(s, f"Repartidor D {sufijo()}")
    confirmar_da(s, cuenta, da(1), a)
    _pendientes(s, cuenta)
    eq = _equivalencia_id(api, h, cuenta, nombre)
    fila = text("select confirmado, repartidor_id from app.equivalencias_repartidor where id = :id")
    antes = s.execute(fila, {"id": eq}).one()
    # La cuenta deja de usar el conector (deja de ser aliada) con su equivalencia ya creada.
    s.execute(text("update app.cuentas set tipo = 'DIRECTO' where id = :c"), {"c": cuenta})
    if "repartidor_id" in cuerpo:
        cuerpo = {**cuerpo, "repartidor_id": str(d)}

    r = api.post(f"{EQ}/{eq}/{accion}", json=cuerpo, headers=h)

    assert (r.status_code, r.json()["title"]) == (409, "CUENTA_SIN_CONECTOR"), r.text
    assert s.execute(fila, {"id": eq}).one() == antes
    assert encolados == []


@pytest.mark.parametrize(
    ("accion", "cuerpo"),
    [
        ("no-liquidable", {"motivo": "x"}),
        ("reasignar", {"repartidor_id": None, "motivo": "x"}),
    ],
)
def test_equivalencia_inexistente_404(
    api: TestClient, cabeceras_lectura: Cabeceras, accion: str, cuerpo: dict[str, Any]
) -> None:
    r = api.post(f"{EQ}/{uuid.uuid4()}/{accion}", json=cuerpo, headers=cabeceras_lectura())
    assert (r.status_code, r.json()["title"]) == (404, "EQUIVALENCIA_NO_ENCONTRADA")


# --- repartidores y tarifas ----------------------------------------------------------------------------


def test_repartidores_crud(api: TestClient, cabeceras_lectura: Cabeceras) -> None:
    h = cabeceras_lectura()
    nombre = f"Repartidor API {sufijo()}"
    assert api.post(REP, json={"nombre": nombre, "tipo_documento": "XX"}, headers=h).status_code == 422
    r = api.post(REP, json={"nombre": nombre}, headers=h)
    assert r.status_code == 201, r.text
    nuevo = r.json()
    assert (nuevo["nombre"], nuevo["sin_documento"], nuevo["activo"]) == (nombre, True, True)
    r = api.patch(
        f"{REP}/{nuevo['id']}", json={"tipo_documento": "CC", "numero_documento": sufijo()}, headers=h
    )
    assert r.status_code == 200 and r.json()["sin_documento"] is False
    assert nuevo["id"] in {x["id"] for x in api.get(REP, headers=h).json()}
    r = api.patch(f"{REP}/{uuid.uuid4()}", json={"activo": False}, headers=h)
    assert r.status_code == 404 and r.json()["title"] == "REPARTIDOR_NO_ENCONTRADO"


def test_repartidores_vinculacion_documentos_y_libres(api: TestClient, cabeceras_lectura: Cabeceras) -> None:
    h = cabeceras_lectura()
    docs = [{"tipo": "ARL", "numero": "ARL-1", "vence": "2020-01-01"}]
    r = api.post(
        REP,
        json={"nombre": f"Ficha API {sufijo()}", "vinculacion": "NOMINA", "documentos": docs},
        headers=h,
    )
    assert r.status_code == 201, r.text
    ficha = r.json()
    assert (ficha["vinculacion"], ficha["alerta_documentos"], ficha["usuario_id"]) == (
        "NOMINA",
        "VENCIDO",
        None,
    )
    assert ficha["documentos"][0]["estado"] == "VENCIDO"
    r = api.patch(f"{REP}/{ficha['id']}", json={"vinculacion": "OTRA"}, headers=h)
    assert r.status_code == 422 and r.json()["title"] == "VINCULACION_NO_VALIDA"
    r = api.patch(f"{REP}/{ficha['id']}", json={"documentos": [{"tipo": "ARL", "numero": "X"}]}, headers=h)
    assert r.status_code == 422 and r.json()["title"] == "VENCIMIENTO_REQUERIDO"
    r = api.patch(
        f"{REP}/{ficha['id']}", json={"documentos": [{"tipo": "PASAPORTE", "numero": "X"}]}, headers=h
    )
    assert r.status_code == 422
    libres = api.get(REP, params={"sin_usuario": "true"}, headers=h)
    assert libres.status_code == 200 and ficha["id"] in {x["id"] for x in libres.json()}


def test_tarifas_crear_solapar_y_encolar(
    api: TestClient, cabeceras_lectura: Cabeceras, cuenta: uuid.UUID, encolados: list[uuid.UUID]
) -> None:
    h = cabeceras_lectura()
    rep = api.post(REP, json={"nombre": f"Repartidor API {sufijo()}"}, headers=h).json()["id"]
    url = f"{REP}/{rep}/tarifas"
    assert api.get(url, headers=h).json() == []
    assert api.post(url, json={"valor": "-1", "vigente_desde": "2026-10-01"}, headers=h).status_code == 422
    assert (
        api.post(url, json={"valor": "10.123", "vigente_desde": "2026-10-01"}, headers=h).status_code == 422
    )
    assert encolados == []
    r = api.post(url, json={"valor": "1000.00", "vigente_desde": "2026-10-01"}, headers=h)
    assert r.status_code == 201, r.text
    assert (r.json()["repartidor_id"], Decimal(r.json()["valor"])) == (rep, T1)
    assert cuenta in encolados
    r = api.post(url, json={"valor": "1200.00", "vigente_desde": "2026-10-15"}, headers=h)
    assert r.status_code == 409 and r.json()["title"] == "TARIFA_SOLAPADA"
    assert len(api.get(url, headers=h).json()) == 1
    r = api.post(
        f"{REP}/{uuid.uuid4()}/tarifas", json={"valor": "1.00", "vigente_desde": "2026-10-01"}, headers=h
    )
    assert r.status_code == 404


@pytest.mark.parametrize("valor", [9223372036854775808, "10000000000.00", "10000000000"])
def test_tarifa_que_no_cabe_en_la_columna_es_422(
    api: TestClient, cabeceras_lectura: Cabeceras, encolados: list[uuid.UUID], valor: int | str
) -> None:
    """`valor` es numeric(12,2): sin tope de dígitos Postgres desbordaba y la API respondía 500."""
    h = cabeceras_lectura()
    rep = api.post(REP, json={"nombre": f"Repartidor API {sufijo()}"}, headers=h).json()["id"]
    url = f"{REP}/{rep}/tarifas"
    r = api.post(url, json={"valor": valor, "vigente_desde": "2026-10-01"}, headers=h)
    assert r.status_code == 422, r.text
    assert encolados == []
    r = api.post(url, json={"valor": "9999999999.99", "vigente_desde": "2026-10-01"}, headers=h)
    assert r.status_code == 201, r.text
    r = api.patch(f"{url}/{r.json()['id']}", json={"valor": valor}, headers=h)
    assert r.status_code == 422, r.text


def test_tarifa_que_afecta_cargos_pide_corregir(
    api: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    h = cabeceras_lectura()
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    general = crear_tarifa(sesion_lucg, a, T1, DESDE)
    confirmar_da(sesion_lucg, cuenta, da(1), a)
    generar_cargos_cuenta(sesion_lucg, cuenta)
    coordinador(sesion_lucg)
    municipio = (
        sesion_lucg.execute(
            text(
                "select municipio_codigo from app.cargos"
                " where repartidor_id = :r and municipio_codigo is not null"
            ),
            {"r": a},
        )
        .scalars()
        .first()
    )
    assert municipio is not None
    url = f"{REP}/{a}/tarifas"
    nueva = {"valor": "1200.00", "vigente_desde": "2026-10-01", "municipio_codigo": municipio}
    r = api.post(url, json=nueva, headers=h)
    assert r.status_code == 409 and r.json()["title"] == "TARIFA_AFECTA_CARGOS"
    r = api.post(url, json={**nueva, "corregir": True, "motivo": MOTIVO}, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["municipio_codigo"] == municipio
    # Cambiar el valor de la tarifa general también cambia cargos ya generados.
    r = api.patch(f"{url}/{general}", json={"valor": "1100.00"}, headers=h)
    assert r.status_code == 409 and r.json()["title"] == "TARIFA_AFECTA_CARGOS"
    r = api.patch(
        f"{url}/{general}", json={"valor": "1100.00", "corregir": True, "motivo": MOTIVO}, headers=h
    )
    assert r.status_code == 200, r.text
    assert Decimal(r.json()["valor"]) == Decimal("1100.00")
    assert api.patch(f"{url}/{uuid.uuid4()}", json={"valor": "1.00"}, headers=h).status_code == 404


# --- liquidación por periodo (D-16, D-18) --------------------------------------------------------------


def test_resumen_y_periodo_invalido(
    api: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    h = cabeceras_lectura()
    ids = _escenario(sesion_lucg, cuenta)
    r = api.get(f"{LIQ}/2026-10/resumen", params={"cuenta_id": str(cuenta)}, headers=h)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    fila = next(x for x in cuerpo["por_repartidor"] if x["repartidor_id"] == str(ids["a"]))
    assert (fila["entregas_liquidadas"], fila["valor_bruto"]) == (82, "82000.00")
    assert cuerpo["estado"] == "ABIERTO" and cuerpo["descuentos"]["leyenda"] == "por aprobar: gerencia"
    assert cuerpo["descuentos"]["MULTA_RETRASO"] in ("0", "0.00")
    for malo in ("2026-13", "2026-00", "26-10", "2026-1", "abcd-10", "0000-01"):
        for ruta in ("resumen", "cargos", "exportable.xlsx", "exportable.csv"):
            assert api.get(f"{LIQ}/{malo}/{ruta}", headers=h).status_code == 422, (malo, ruta)
        assert api.post(f"{LIQ}/{malo}/cerrar", headers=h).status_code == 422


def test_cargos_pagina_y_filtra(
    api: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    h = cabeceras_lectura()
    ids = _escenario(sesion_lucg, cuenta)
    r = api.get(
        f"{LIQ}/2026-10/cargos",
        params={"repartidor_id": str(ids["a"]), "cuenta_id": str(cuenta), "limite": 10},
        headers=h,
    )
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["total"], len(cuerpo["items"]), cuerpo["limite"]) == (82, 10, 10)
    assert {i["repartidor_id"] for i in cuerpo["items"]} == {str(ids["a"])}
    assert {i["valor"] for i in cuerpo["items"]} == {"1000.00"}
    siguiente = api.get(
        f"{LIQ}/2026-10/cargos",
        params={"repartidor_id": str(ids["a"]), "limite": 10, "posicion": 80},
        headers=h,
    ).json()
    assert len(siguiente["items"]) == 2
    otra = api.get(f"{LIQ}/2026-10/cargos", params={"cuenta_id": str(uuid.uuid4())}, headers=h)
    assert otra.json()["total"] == 0


def test_exportables_borrador(
    api: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    h = cabeceras_lectura()
    _escenario(sesion_lucg, cuenta)
    r = api.get(f"{LIQ}/2026-10/exportable.xlsx", headers=h)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == MIME_XLSX
    assert r.headers["content-disposition"] == 'attachment; filename="liquidacion-2026-10-borrador.xlsx"'
    libro = load_workbook(io.BytesIO(r.content))
    filas = list(libro["liquidacion"].iter_rows(values_only=True))
    assert filas[0] == CABECERA_EXPORTABLE and len(filas) > 1
    assert ("estado", "BORRADOR") in {tuple(f[:2]) for f in libro["resumen"].iter_rows(values_only=True)}
    r = api.get(f"{LIQ}/2026-10/exportable.csv", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == MIME_CSV
    assert r.headers["content-disposition"] == 'attachment; filename="liquidacion-2026-10-borrador.csv"'
    assert r.content.startswith(b"\xef\xbb\xbf")
    assert r.content.decode("utf-8-sig").splitlines()[0] == ",".join(CABECERA_EXPORTABLE)


def test_cierre_y_exportable_cerrado(
    api: TestClient,
    emitir_token: Callable[..., str],
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    h = cabeceras_actor(sesion_lucg, emitir_token)
    _escenario(sesion_lucg, cuenta)
    cierre_sin_bloqueos(sesion_lucg)  # el cierre es global: ningún DA pendiente en ninguna cuenta
    # Con octubre abierto, cerrar noviembre exige cerrar antes el anterior.
    monkeypatch.setattr(router, "hora_actual", lambda: datetime(2026, 12, 15, 12, 0, tzinfo=UTC))
    r = api.post(f"{LIQ}/2026-11/cerrar", headers=h)
    assert r.status_code == 409 and r.json()["title"] == "PERIODO_ANTERIOR_ABIERTO"
    monkeypatch.setattr(router, "hora_actual", lambda: datetime(2026, 10, 20, 12, 0, tzinfo=UTC))
    r = api.post(f"{LIQ}/2026-10/cerrar", headers=h)
    assert r.status_code == 409 and r.json()["title"] == "PERIODO_NO_TERMINADO"

    monkeypatch.setattr(router, "hora_actual", lambda: datetime(2026, 11, 15, 12, 0, tzinfo=UTC))
    r = api.post(f"{LIQ}/2026-10/cerrar", headers=h)
    assert r.status_code == 200, r.text
    cerrado = r.json()
    assert cerrado["estado"] == "CERRADO" and cerrado["huella"] and cerrado["cerrado_por"]
    assert api.post(f"{LIQ}/2026-10/cerrar", headers=h).json() == cerrado  # idempotente
    # La vía de 1.4 delega en el cierre conjunto: también congela el reporte IMILE de la cuenta (ADR-018).
    assert set(cerrado) == {"periodo", "estado", "cerrado_en", "cerrado_por", "huella"}
    reporte = sesion_lucg.execute(
        text("select huella from app.reportes_cierre_imile where cuenta_id = :c and periodo = '2026-10'"),
        {"c": cuenta},
    ).scalar_one()
    assert len(reporte) == 64
    assert any(p["periodo"] == "2026-10" and p["estado"] == "CERRADO" for p in api.get(LIQ, headers=h).json())

    r = api.get(f"{LIQ}/2026-10/exportable.xlsx", headers=h)
    assert r.status_code == 200
    assert r.headers["content-disposition"] == 'attachment; filename="liquidacion-2026-10.xlsx"'
    resumen = {
        tuple(f[:2]) for f in load_workbook(io.BytesIO(r.content))["resumen"].iter_rows(values_only=True)
    }
    assert ("estado", "CERRADO") in resumen and ("huella", cerrado["huella"]) in resumen
    r = api.get(f"{LIQ}/2026-10/exportable.csv", headers=h)
    assert r.headers["content-disposition"] == 'attachment; filename="liquidacion-2026-10.csv"'
    assert api.get(f"{LIQ}/2026-10/resumen", headers=h).json()["estado"] == "CERRADO"


def test_cerrar_con_da_pendiente_da_409_cierre_bloqueado(
    api: TestClient,
    emitir_token: Callable[..., str],
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    """La vía de 1.4 aplica los bloqueos de D-09 (T-01.5-21): un DA sin confirmar impide cerrar."""
    s = sesion_lucg
    h = cabeceras_actor(s, emitir_token)
    cierre_sin_bloqueos(s)
    s.execute(
        text(
            "update app.equivalencias_repartidor set confirmado = false, motivo = null, confirmado_en = null"
            " where cuenta_id = :c and nombre_externo_normalizado = :da"
        ),
        {"c": cuenta, "da": da(2)},
    )
    monkeypatch.setattr(router, "hora_actual", lambda: datetime(2026, 11, 15, 12, 0, tzinfo=UTC))
    r = api.post(f"{LIQ}/2026-10/cerrar", headers=h)
    assert r.status_code == 409, r.text
    assert r.json()["title"] == "CIERRE_BLOQUEADO"
    assert {"codigo": "DAS_PENDIENTES", "cuenta_id": str(cuenta), "conteo": 1} in r.json()["extra"][
        "bloqueos"
    ]
    estado = s.execute(text("select estado from app.periodos_liquidacion where periodo = '2026-10'"))
    assert estado.scalar_one_or_none() in (None, "ABIERTO")


def test_ahora_es_utc() -> None:
    assert router.hora_actual().tzinfo is not None


# --- encolado real (sin sustituir `encolar_cargos`) ----------------------------------------------------


def _jobs_cargos(engine: Engine, cuenta: uuid.UUID) -> list[str]:
    with engine.connect() as con:
        return list(
            con.execute(
                text("select status::text from procrastinate_jobs where queueing_lock = :l"),
                {"l": f"cargos:{cuenta}"},
            ).scalars()
        )


@pytest.fixture
def cola_real(engine_admin: Engine, cuenta: uuid.UUID) -> Iterator[None]:
    """El pool de procrastinate del lifespan encola de verdad; los jobs de la cuenta se borran al final."""
    yield
    with engine_admin.begin() as con:
        con.execute(
            text("delete from procrastinate_jobs where queueing_lock = :l"), {"l": f"cargos:{cuenta}"}
        )


def test_confirmar_y_crear_tarifa_encolan_con_el_pool_del_lifespan(
    api_lectura: TestClient,
    sin_transaccion: None,
    cola_real: None,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    engine_admin: Engine,
) -> None:
    h = cabeceras_lectura()
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    _pendientes(sesion_lucg, cuenta)
    eq = _equivalencia_id(api_lectura, h, cuenta, da(1))
    r = api_lectura.post(f"{EQ}/{eq}/confirmar", json={"repartidor_id": str(a)}, headers=h)
    assert r.status_code == 200, r.text
    assert _jobs_cargos(engine_admin, cuenta) == ["todo"]
    # Ya en cola: AlreadyEnqueued no es error y no duplica.
    r = api_lectura.post(
        f"{REP}/{a}/tarifas", json={"valor": "1000.00", "vigente_desde": "2026-10-01"}, headers=h
    )
    assert r.status_code == 201, r.text
    assert _jobs_cargos(engine_admin, cuenta) == ["todo"]


def test_confirmar_encola_aunque_el_pool_este_ocupado(
    api_lectura: TestClient,
    sin_transaccion: None,
    cola_real: None,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    engine_admin: Engine,
) -> None:
    """Con el pool de procrastinate lleno, el encolado espera en el bucle del lifespan y sigue al liberarse.

    Encolar desde otro bucle (defer síncrono en el hilo de la ruta) esperaría un aviso que nunca le llega.
    """
    h = cabeceras_lectura()
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    _pendientes(sesion_lucg, cuenta)
    eq = _equivalencia_id(api_lectura, h, cuenta, da(1))
    pool = worker.app.connector.pool  # type: ignore[attr-defined]
    portal = api_lectura.portal
    assert portal is not None

    async def tomar() -> list[Any]:
        return [await pool.getconn() for _ in range(pool.max_size)]

    async def devolver(conexiones: list[Any]) -> None:
        for c in conexiones:
            await pool.putconn(c)

    ocupadas = portal.call(tomar)
    with ThreadPoolExecutor(1) as ex:
        futuro = ex.submit(
            api_lectura.post, f"{EQ}/{eq}/confirmar", json={"repartidor_id": str(a)}, headers=h
        )
        time.sleep(0.5)
        assert not futuro.done()
        portal.call(devolver, ocupadas)
        r = futuro.result(timeout=10)
    assert r.status_code == 200, r.text
    assert _jobs_cargos(engine_admin, cuenta) == ["todo"]


def test_un_encolado_fallido_no_vuelve_500_lo_guardado(
    api_lectura: TestClient,
    sin_transaccion: None,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _cae(_c: uuid.UUID) -> bool:
        raise ConnectionError("detalle con valores que no deben salir")

    avisos: list[str] = []
    monkeypatch.setattr(worker, "encolar_cargos_async", _cae)
    monkeypatch.setattr(router.sentry_sdk, "capture_message", lambda m, **_kw: avisos.append(m))
    h = cabeceras_lectura()
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    _pendientes(sesion_lucg, cuenta)
    eq = _equivalencia_id(api_lectura, h, cuenta, da(1))
    r = api_lectura.post(f"{EQ}/{eq}/confirmar", json={"repartidor_id": str(a)}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "CONFIRMADA"
    assert avisos == ["liquidacion: no se pudo encolar la generación de cargos (ConnectionError)"]


def test_reasignar_y_corregir_tarifa_encolan_tras_el_commit(
    api: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    encolados: list[uuid.UUID],
) -> None:
    """Ambos pueden dejar entregas por generar (p. ej., las SIN_TARIFA del DA reasignado a quien sí tiene
    tarifa, o las que una vigencia extendida cubre): encolan como confirmar y crear_tarifa."""
    h = cabeceras_lectura()
    a = crear_repartidor(sesion_lucg, f"Repartidor A {sufijo()}")
    d = crear_repartidor(sesion_lucg, f"Repartidor D {sufijo()}")
    corta = crear_tarifa(sesion_lucg, d, T2, DESDE, date(2026, 10, 5))
    confirmar_da(sesion_lucg, cuenta, da(1), a)
    _pendientes(sesion_lucg, cuenta)
    eq = _equivalencia_id(api, h, cuenta, da(1))
    r = api.post(f"{EQ}/{eq}/reasignar", json={"repartidor_id": str(d), "motivo": "Lo cubrió D"}, headers=h)
    assert r.status_code == 200, r.text
    assert encolados == [cuenta]
    r = api.patch(f"{REP}/{d}/tarifas/{corta}", json={"vigente_hasta": None}, headers=h)
    assert r.status_code == 200, r.text
    assert encolados.count(cuenta) == 2
