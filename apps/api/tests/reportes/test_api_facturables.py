"""API de la lista de facturables (D-14 de 4.2, ADR-036; D-15 de 5.1, ADR-040 §11): permisos por rol,
lecturas, valores, Excel y confirmación por HTTP.

Todo corre en `sesion_lucg`, que se revierte. Los hechos se registran en 2040 y el reloj de la ruta se
reemplaza, así el mes de las pruebas está terminado.
"""

import json
import uuid
from collections.abc import Callable, Iterator
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo
from app.modules.reportes import libro, router_facturables
from tests.envios.conftest import Actores
from tests.fabricas import crear_contrato, crear_cuenta
from tests.reportes.conftest import tarifa_hoy
from tests.reportes.test_facturables import (
    CENTINELAS,
    DIC,
    ENE,
    NOV,
    _corregir,
    _devuelto,
    _en,
    _entregado,
)
from tests.reportes.test_lista_v1 import MUESTRA as LISTA_V1

E = EstadoOperativo
BASE = "/api/v1/facturables"
NADIE = "00000000-0000-4000-8000-0000000000ff"
#: Reloj de las pruebas: noviembre y diciembre de 2040 ya terminaron.
AHORA = _en(1, 15, anio=2041)

CabecerasRol = Callable[..., dict[str, str]]


@pytest.fixture(autouse=True)
def reloj() -> Iterator[None]:
    from app.main import app

    app.dependency_overrides[router_facturables.hora_actual] = lambda: AHORA
    try:
        yield
    finally:
        app.dependency_overrides.pop(router_facturables.hora_actual, None)


def _cuenta(s: Session, nombre: str | None = None) -> uuid.UUID:
    cuenta = crear_cuenta(s, nombre, tipo="DIRECTO")
    crear_contrato(s, cuenta)
    return cuenta


@pytest.fixture
def cuenta(sesion_lucg: Session) -> uuid.UUID:
    return _cuenta(sesion_lucg)


def _get(api: TestClient, cabeceras: CabecerasRol, ruta: str, **params: Any) -> Any:
    r = api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador"), params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _lecturas(cuenta: uuid.UUID | str, periodo: str = NOV) -> list[str]:
    mes = f"/{cuenta}/{periodo}"
    return ["/cuentas", f"/{cuenta}/meses", mes, f"{mes}/por-revisar", f"{mes}/envios", f"{mes}/excel"]


# --- permisos ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["superadministrador", "coordinador"])
def test_con_permiso_lee_todas_las_rutas(
    api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, rol: str
) -> None:
    for ruta in _lecturas(cuenta):
        assert api.get(f"{BASE}{ruta}", headers=cabeceras(rol)).status_code == 200, ruta


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_interno_sin_permiso_403(
    api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, rol: str
) -> None:
    for ruta in _lecturas(cuenta):
        assert api.get(f"{BASE}{ruta}", headers=cabeceras(rol)).status_code == 403, ruta


@pytest.mark.parametrize("rol", ["administrador", "operador", "consulta"])
@pytest.mark.parametrize("propia", [True, False], ids=["su-cuenta", "otra-cuenta"])
def test_externo_403_aunque_sea_su_cuenta(
    api: TestClient,
    cabeceras_lectura: CabecerasRol,
    cuenta: uuid.UUID,
    rol: str,
    propia: bool,
) -> None:
    h = cabeceras_lectura(roles=[rol], org_tipo="cuenta", org_id=cuenta if propia else None)
    for ruta in _lecturas(cuenta):
        assert api.get(f"{BASE}{ruta}", headers=h).status_code == 403, ruta


def test_sin_sesion_401(api: TestClient, cuenta: uuid.UUID) -> None:
    for ruta in _lecturas(cuenta):
        assert api.get(f"{BASE}{ruta}").status_code == 401, ruta


# --- entradas ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("periodo", ["9999-12", "2026-13", "abc", "2019-12", "2100-01", "2026-1", "%00"])
def test_periodo_invalido_422(
    api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, periodo: str
) -> None:
    for ruta in _lecturas(cuenta, periodo)[2:]:
        r = api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador"))
        assert r.status_code == 422, ruta


def test_cuenta_inexistente_404(api: TestClient, cabeceras: CabecerasRol) -> None:
    for ruta in _lecturas(NADIE)[1:]:
        r = api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador"))
        assert (r.status_code, r.json()["title"]) == (404, "CUENTA_NO_ENCONTRADA"), ruta


def test_cuenta_que_no_es_uuid_422(api: TestClient, cabeceras: CabecerasRol) -> None:
    for ruta in _lecturas("abc")[1:]:
        assert api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador")).status_code == 422, ruta


@pytest.mark.parametrize(
    ("params", "esperado"),
    [
        ({"posicion": 2**63 - 1, "limite": 500}, 200),
        ({"posicion": 2**63}, 422),
        ({"posicion": -1}, 422),
        ({"limite": 0}, 422),
        ({"limite": 501}, 422),
    ],
)
@pytest.mark.parametrize("ruta", ["por-revisar", "envios"])
def test_paginacion_extrema(
    api: TestClient,
    cabeceras: CabecerasRol,
    cuenta: uuid.UUID,
    params: dict[str, int],
    esperado: int,
    ruta: str,
) -> None:
    r = api.get(f"{BASE}/{cuenta}/{NOV}/{ruta}", headers=cabeceras("coordinador"), params=params)
    assert r.status_code == esperado, r.text


# --- lecturas ---------------------------------------------------------------------------------------------


def test_cuentas_con_contrato_solo_id_y_nombre(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    sin_contrato = crear_cuenta(sesion_lucg)

    filas = _get(api, cabeceras, "/cuentas")

    ids = [f["id"] for f in filas]
    assert str(cuenta) in ids and str(sin_contrato) not in ids
    assert all(set(f) == {"id", "nombre"} for f in filas)


def test_meses_con_estado_y_periodo_inicial(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    _entregado(sesion_lucg, cuenta, _en(11, 5))
    _entregado(sesion_lucg, cuenta, _en(12, 5))

    r = _get(api, cabeceras, f"/{cuenta}/meses")

    assert r["periodo_inicial"] == NOV
    por_mes = {m["periodo"]: (m["estado"], m["facturables"]) for m in r["meses"]}
    assert por_mes[NOV] == por_mes[DIC] == ("BORRADOR", 1)
    assert por_mes[ENE] == ("BORRADOR", 0)  # el actual, según el reloj de la ruta


def test_detalle_del_borrador(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, cuenta: uuid.UUID
) -> None:
    _entregado(sesion_lucg, cuenta, _en(11, 5))
    # Lo de otra cuenta no entra.
    _entregado(sesion_lucg, _cuenta(sesion_lucg), _en(11, 5))

    r = _get(api, cabeceras, f"/{cuenta}/{NOV}")

    assert (r["cuenta"]["id"], r["periodo"], r["estado"]) == (str(cuenta), NOV, "BORRADOR")
    assert len(r["huella"]) == 64
    assert r["hecho_facturado"] == {"codigo": "ENTREGADO", "nombre": "Entregado", "es_entrega": True}
    assert (r["totales"]["envios"], r["totales"]["bultos_entregados"]) == (1, 1)
    assert r["por_municipio"] == [
        {"municipio": "APARTADÓ", "envios": 1, "bultos_entregados": 1, "valor_entregas": None}
    ]
    assert (r["con_valores"], r["totales"]["total"], r["totales"]["sin_tarifa"]) == (True, None, 1)
    assert [i["codigo"] for i in r["verificacion"]] == [
        "MES_NO_TERMINADO",
        "MES_ANTERIOR_SIN_CONFIRMAR",
        "CONFLICTOS_ABIERTOS",
        "ENVIOS_POR_REVISAR",
        "ENVIOS_SIN_TARIFA",
        "ENVIOS_SIN_PESO",
    ]
    assert set(r["verificacion"][0]) == {"codigo", "cumplido", "bloquea", "conteo", "periodo"}
    assert (r["puede_confirmar"], r["confirmacion"], r["corregidos_despues"]) == (True, None, [])


def test_hecho_facturado_que_no_es_la_entrega(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session
) -> None:
    cuenta = crear_cuenta(sesion_lucg, tipo="DIRECTO")
    crear_contrato(sesion_lucg, cuenta, reglas={"evento_facturable": E.RECIBIDO_BODEGA.value})

    r = _get(api, cabeceras, f"/{cuenta}/{NOV}")

    assert r["hecho_facturado"] == {
        "codigo": "RECIBIDO_BODEGA",
        "nombre": "Recibido en bodega",
        "es_entrega": False,
    }
    assert r["puede_confirmar"] is False


def test_por_revisar_pagina_con_total_y_motivo(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta: uuid.UUID,
) -> None:
    envios = []
    for dia in (5, 6):
        envio = _entregado(sesion_lucg, cuenta, _en(11, dia))
        _corregir(sesion_lucg, actores, envio, E.RECIBIDO_BODEGA, _en(11, dia + 2))
        envios.append(str(envio))

    r = api.get(
        f"{BASE}/{cuenta}/{NOV}/por-revisar",
        headers=cabeceras("coordinador"),
        params={"posicion": 1, "limite": 1},
    )

    assert r.status_code == 200, r.text
    pagina = r.json()
    assert (pagina["total"], pagina["posicion"], pagina["limite"]) == (2, 1, 1)
    (fila,) = pagina["items"]
    assert fila["envio_id"] == envios[1]
    assert (fila["motivo"], fila["motivo_texto"]) == ("HECHO_CORREGIDO", "Se corrigió: Entregado")
    assert fila["hecho_en"] and fila["corregido_en"]
    assert not any(c in r.text for c in CENTINELAS)


# --- valores (D-15 de 5.1) --------------------------------------------------------------------------------


@pytest.fixture
def con_valores(sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID) -> dict[str, str]:
    """Noviembre con un envío de cada caso; total 8700 + 8000 + 4000 = 20700. Nombre del caso → envío."""
    s = sesion_lucg
    # Los dos primeros son anteriores a la tarifa.
    casos = {
        "sin_tarifa": _entregado(s, cuenta, _en(11, 4)),
        "devuelto_sin_tarifa": _devuelto(s, actores, cuenta, _en(11, 5)),
    }
    tarifa_hoy(s, cuenta, base=8000, kilos_incluidos=5, kilo_adicional=700, devolucion=4000)
    casos["con_peso"] = _entregado(s, cuenta, _en(11, 6), peso_kg=Decimal("5.500"))
    casos["sin_peso"] = _entregado(s, cuenta, _en(11, 7))
    casos["devuelto"] = _devuelto(s, actores, cuenta, _en(11, 8))
    return {nombre: str(envio) for nombre, envio in casos.items()}


def _envios(api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, **params: Any) -> Any:
    return _get(api, cabeceras, f"/{cuenta}/{NOV}/envios", **params)


def test_los_envios_de_todas_las_paginas_suman_el_total_de_la_lista(
    api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, con_valores: dict[str, str]
) -> None:
    lista = _get(api, cabeceras, f"/{cuenta}/{NOV}")
    paginas = [_envios(api, cabeceras, cuenta, posicion=n, limite=2) for n in (0, 2, 4)]
    filas = [f for p in paginas for f in p["items"]]

    assert [p["total"] for p in paginas] == [5, 5, 5]
    assert [(f["envio_id"], f["concepto"], f["peso_kg"], f["valor"], f["aviso"]) for f in filas] == [
        (con_valores["sin_tarifa"], "ENTREGA", None, None, "SIN_TARIFA"),
        (con_valores["devuelto_sin_tarifa"], "DEVOLUCION", None, None, "SIN_TARIFA"),
        (con_valores["con_peso"], "ENTREGA", "5.5", 8700, None),
        (con_valores["sin_peso"], "ENTREGA", None, 8000, "SIN_PESO"),
        (con_valores["devuelto"], "DEVOLUCION", None, 4000, None),
    ]
    t = lista["totales"]
    assert lista["con_valores"] is True
    assert sum(f["valor"] or 0 for f in filas) == t["total"] == 20700
    assert (t["total_entregas"], t["total_devoluciones"], t["devueltos_cobrados"]) == (16700, 4000, 1)
    assert (t["sin_tarifa"], t["sin_peso"], t["envios"]) == (2, 1, 3)
    assert [m["valor_entregas"] for m in lista["por_municipio"]] == [16700]


@pytest.mark.parametrize(
    ("aviso", "casos"), [("SIN_TARIFA", ["sin_tarifa", "devuelto_sin_tarifa"]), ("SIN_PESO", ["sin_peso"])]
)
def test_el_filtro_de_aviso_da_los_que_cuentan_los_totales(
    api: TestClient,
    cabeceras: CabecerasRol,
    cuenta: uuid.UUID,
    con_valores: dict[str, str],
    aviso: str,
    casos: list[str],
) -> None:
    pagina = _envios(api, cabeceras, cuenta, aviso=aviso)

    assert [f["envio_id"] for f in pagina["items"]] == [con_valores[c] for c in casos]
    totales = _get(api, cabeceras, f"/{cuenta}/{NOV}")["totales"]
    assert pagina["total"] == totales[aviso.lower()] == len(casos)


def test_una_devolucion_que_no_se_cobra_no_sale_en_envios(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    tarifa_hoy(sesion_lucg, cuenta, base=8000)
    _devuelto(sesion_lucg, actores, cuenta, _en(11, 9))

    assert _envios(api, cabeceras, cuenta)["items"] == []
    totales = _get(api, cabeceras, f"/{cuenta}/{NOV}")["totales"]
    assert (totales["devueltos"], totales["devueltos_cobrados"], totales["sin_tarifa"]) == (1, 0, 0)


@pytest.mark.parametrize("aviso", ["OTRO", "", "sin_peso"])
def test_un_aviso_desconocido_422(
    api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, aviso: str
) -> None:
    ruta = f"{BASE}/{cuenta}/{NOV}/envios"
    r = api.get(ruta, headers=cabeceras("coordinador"), params={"aviso": aviso})
    assert r.status_code == 422, r.text


def test_en_una_confirmada_los_envios_son_los_congelados(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta: uuid.UUID,
    con_valores: dict[str, str],
) -> None:
    antes = _envios(api, cabeceras, cuenta)
    r = _confirmar(api, cabeceras("coordinador"), cuenta, _huella(api, cabeceras, cuenta))
    assert r.status_code == 200, r.text

    envio = uuid.UUID(con_valores["con_peso"])
    _corregir(sesion_lucg, actores, envio, E.RECIBIDO_BODEGA, _en(1, 20, anio=2041))

    assert _envios(api, cabeceras, cuenta) == antes
    assert _get(api, cabeceras, f"/{cuenta}/{NOV}")["totales"]["total"] == 20700


def test_una_lista_confirmada_sin_valores_se_lee_y_no_tiene_envios(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    contenido, huella = LISTA_V1["contenido"], LISTA_V1["huella"]
    sesion_lucg.execute(
        text(
            "insert into app.listas_facturables (cuenta_id, periodo, evento_facturable, contenido, huella,"
            " confirmada_por) values (:c, :p, 'ENTREGADO', cast(:j as jsonb), :h, :u)"
        ),
        {"c": cuenta, "p": NOV, "j": json.dumps(contenido), "h": huella, "u": actores["coordinador"]},
    )

    lista = _get(api, cabeceras, f"/{cuenta}/{NOV}")
    r = api.get(f"{BASE}/{cuenta}/{NOV}/envios", headers=cabeceras("coordinador"))

    assert (lista["estado"], lista["huella"], lista["con_valores"]) == ("CONFIRMADA", huella, False)
    assert lista["totales"] == contenido["totales"] | dict.fromkeys(
        ("total", "total_entregas", "total_devoluciones", "devueltos_cobrados", "sin_tarifa", "sin_peso")
    )
    assert {m["valor_entregas"] for m in lista["por_municipio"]} == {None}
    assert (r.status_code, r.json()["title"]) == (409, "LISTA_SIN_VALORES")


def _hojas(contenido: bytes) -> dict[str, list[tuple[Any, ...]]]:
    wb = load_workbook(BytesIO(contenido))
    return {n: list(wb[n].iter_rows(values_only=True)) for n in wb.sheetnames}


def test_excel_del_borrador(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, actores: Actores
) -> None:
    cuenta = _cuenta(sesion_lucg, f"Cuenta Zapote {uuid.uuid4().hex[:6]}")
    _entregado(sesion_lucg, cuenta, _en(11, 5))
    _devuelto(sesion_lucg, actores, cuenta, _en(11, 9))

    r = api.get(f"{BASE}/{cuenta}/{NOV}/excel", headers=cabeceras("coordinador"))

    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    disposicion = r.headers["content-disposition"]
    assert disposicion == f'attachment; filename="facturables-{NOV}-borrador.xlsx"'
    hojas = _hojas(r.content)
    assert len(hojas["Facturables"]) == len(hojas["Devueltos"]) == 2


def test_excel_con_demasiadas_filas_422(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _entregado(sesion_lucg, cuenta, _en(11, 5))
    monkeypatch.setattr(libro, "MAX_FILAS_XLSX", 0)

    r = api.get(f"{BASE}/{cuenta}/{NOV}/excel", headers=cabeceras("coordinador"))

    assert (r.status_code, r.json()["title"]) == (422, "EXPORTACION_DEMASIADO_GRANDE")


# --- confirmación -----------------------------------------------------------------------------------------


def _huella(api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, periodo: str = NOV) -> str:
    huella: str = _get(api, cabeceras, f"/{cuenta}/{periodo}")["huella"]
    return huella


def _confirmar(
    api: TestClient,
    headers: dict[str, str],
    cuenta: uuid.UUID | str,
    huella: str,
    periodo: str = NOV,
) -> Any:
    return api.post(f"{BASE}/{cuenta}/{periodo}/confirmacion", headers=headers, json={"huella": huella})


def _listas(s: Session, cuenta: uuid.UUID) -> int:
    total: int = s.execute(
        text("select count(*) from app.listas_facturables where cuenta_id = :c"), {"c": cuenta}
    ).scalar_one()
    return total


@pytest.fixture
def entregada(sesion_lucg: Session, cuenta: uuid.UUID) -> uuid.UUID:
    """La cuenta con una entrega de noviembre; devuelve el envío."""
    return _entregado(sesion_lucg, cuenta, _en(11, 5))


def test_confirmar_sin_clave_400(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, cuenta: uuid.UUID, entregada: uuid.UUID
) -> None:
    huella = _huella(api, cabeceras, cuenta)

    r = _confirmar(api, cabeceras("coordinador", None), cuenta, huella)

    assert (r.status_code, r.json()["title"]) == (400, "IDEMPOTENCY_KEY_REQUERIDA")
    assert _listas(sesion_lucg, cuenta) == 0


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_confirmar_interno_sin_permiso_403(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, cuenta: uuid.UUID, rol: str
) -> None:
    assert _confirmar(api, cabeceras(rol), cuenta, "a" * 64).status_code == 403
    assert _listas(sesion_lucg, cuenta) == 0


@pytest.mark.parametrize("rol", ["administrador", "operador", "consulta"])
def test_confirmar_externo_403(
    api: TestClient, cabeceras_lectura: CabecerasRol, cuenta: uuid.UUID, rol: str
) -> None:
    for propia in (cuenta, None):
        h = cabeceras_lectura(roles=[rol], org_tipo="cuenta", org_id=propia)
        h["Idempotency-Key"] = str(uuid.uuid4())
        assert _confirmar(api, h, cuenta, "a" * 64).status_code == 403


def test_confirmar_sin_sesion_401(api: TestClient, cuenta: uuid.UUID) -> None:
    assert _confirmar(api, {"Idempotency-Key": "k"}, cuenta, "a" * 64).status_code == 401


@pytest.mark.parametrize("rol", ["superadministrador", "coordinador"])
def test_confirmar_congela_y_reenviar_no_duplica(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta: uuid.UUID,
    entregada: uuid.UUID,
    rol: str,
) -> None:
    huella = _huella(api, cabeceras, cuenta)
    h = cabeceras(rol, str(uuid.uuid4()))

    r = _confirmar(api, h, cuenta, huella)
    otra_vez = _confirmar(api, h, cuenta, huella)

    assert r.status_code == otra_vez.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["estado"], cuerpo["huella"], cuerpo["totales"]["envios"]) == ("CONFIRMADA", huella, 1)
    assert (cuerpo["verificacion"], cuerpo["puede_confirmar"]) == ([], False)
    assert otra_vez.json() == cuerpo
    assert _listas(sesion_lucg, cuenta) == 1
    actor = sesion_lucg.execute(
        text("select confirmada_por from app.listas_facturables where cuenta_id = :c"), {"c": cuenta}
    ).scalar_one()
    assert actor == actores[rol]


def test_misma_clave_y_otra_huella_422(
    api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, entregada: uuid.UUID
) -> None:
    h = cabeceras("coordinador", str(uuid.uuid4()))
    assert _confirmar(api, h, cuenta, _huella(api, cabeceras, cuenta)).status_code == 200

    r = _confirmar(api, h, cuenta, "a" * 64)

    assert (r.status_code, r.json()["title"]) == (422, "IDEMPOTENCY_KEY_REUTILIZADA")


def test_huella_vieja_409(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, cuenta: uuid.UUID, entregada: uuid.UUID
) -> None:
    huella = _huella(api, cabeceras, cuenta)
    _entregado(sesion_lucg, cuenta, _en(11, 6))

    r = _confirmar(api, cabeceras("coordinador"), cuenta, huella)

    assert (r.status_code, r.json()["title"]) == (409, "LISTA_CAMBIO")
    assert _listas(sesion_lucg, cuenta) == 0


def test_con_bloqueos_409(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, cuenta: uuid.UUID, entregada: uuid.UUID
) -> None:
    _entregado(sesion_lucg, cuenta, _en(12, 5))

    r = _confirmar(api, cabeceras("coordinador"), cuenta, _huella(api, cabeceras, cuenta, DIC), DIC)

    assert (r.status_code, r.json()["title"]) == (409, "LISTA_BLOQUEADA")
    assert r.json()["extra"]["bloqueos"] == [{"codigo": "MES_ANTERIOR_SIN_CONFIRMAR", "conteo": 1}]
    assert _listas(sesion_lucg, cuenta) == 0


def test_mes_vacio_409(api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID) -> None:
    r = _confirmar(api, cabeceras("coordinador"), cuenta, _huella(api, cabeceras, cuenta))

    assert (r.status_code, r.json()["title"]) == (409, "LISTA_SIN_FACTURABLES")


def test_ya_confirmada_por_otra_persona_200(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    entregada: uuid.UUID,
) -> None:
    huella = _huella(api, cabeceras, cuenta)
    primera = _confirmar(api, cabeceras("superadministrador"), cuenta, huella).json()

    # Otra persona, otra clave y una huella vieja: ve quién y cuándo, sin error.
    r = _confirmar(api, cabeceras("coordinador"), cuenta, "a" * 64)

    assert r.status_code == 200, r.text
    assert r.json() == primera
    assert primera["confirmacion"]["confirmada_por_nombre"]
    assert primera["confirmacion"]["confirmada_en"].startswith("2041-01-15T15:00:00")
    assert _listas(sesion_lucg, cuenta) == 1


def test_confirmada_se_lee_descarga_y_avisa_lo_corregido(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta: uuid.UUID,
    entregada: uuid.UUID,
) -> None:
    otra = _cuenta(sesion_lucg)
    _entregado(sesion_lucg, otra, _en(11, 5))
    huella = _huella(api, cabeceras, cuenta)
    assert _confirmar(api, cabeceras("coordinador"), cuenta, huella).status_code == 200
    _corregir(sesion_lucg, actores, entregada, E.RECIBIDO_BODEGA, _en(1, 20, anio=2041))

    lista = _get(api, cabeceras, f"/{cuenta}/{NOV}")
    excel = api.get(f"{BASE}/{cuenta}/{NOV}/excel", headers=cabeceras("coordinador"))

    assert (lista["estado"], lista["huella"], lista["totales"]["envios"]) == ("CONFIRMADA", huella, 1)
    (corregido,) = lista["corregidos_despues"]
    assert corregido["envio_id"] == str(entregada)
    assert corregido["motivo_texto"] == ("Ya incluido en la lista de noviembre de 2040 y corregido después")
    assert excel.headers["content-disposition"] == f'attachment; filename="facturables-{NOV}.xlsx"'
    assert _get(api, cabeceras, f"/{otra}/{NOV}")["estado"] == "BORRADOR"
    assert _listas(sesion_lucg, otra) == 0


@pytest.mark.parametrize(
    "cuerpo",
    [
        {},
        {"huella": "a" * 63},
        {"huella": "a" * 65},
        {"huella": "A" * 64},
        {"huella": "g" * 64},
        {"huella": "a" * 64 + "\n"},
        {"huella": "\x00" * 64},
        {"huella": "\ud800" * 64},
        {"huella": 1},
        {"huella": "a" * 64, "de_mas": 1},
        {"huella": "a" * 64, "\ud800": 1},
        [],
        None,
    ],
    ids=ascii,
)
def test_cuerpo_invalido_422(
    api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, cuerpo: Any
) -> None:
    h = {**cabeceras("coordinador"), "Content-Type": "application/json"}

    r = api.post(f"{BASE}/{cuenta}/{NOV}/confirmacion", headers=h, content=json.dumps(cuerpo))

    assert r.status_code == 422, r.text


@pytest.mark.parametrize("periodo", ["9999-12", "2026-13", "abc"])
def test_confirmar_periodo_invalido_422(
    api: TestClient, cabeceras: CabecerasRol, cuenta: uuid.UUID, periodo: str
) -> None:
    r = _confirmar(api, cabeceras("coordinador"), cuenta, "a" * 64, periodo)

    assert r.status_code == 422


def test_confirmar_cuenta_inexistente_404(api: TestClient, cabeceras: CabecerasRol) -> None:
    r = _confirmar(api, cabeceras("coordinador"), NADIE, "a" * 64)

    assert (r.status_code, r.json()["title"]) == (404, "CUENTA_NO_ENCONTRADA")


# --- contrato ---------------------------------------------------------------------------------------------


def _referidos(nodo: Any, componentes: dict[str, Any], vistos: dict[str, Any]) -> None:
    if isinstance(nodo, dict):
        nombre = str(nodo.get("$ref", "")).rpartition("/")[2]
        if nombre and nombre not in vistos:
            vistos[nombre] = componentes[nombre]
            _referidos(componentes[nombre], componentes, vistos)
        for hijo in nodo.values():
            _referidos(hijo, componentes, vistos)
    elif isinstance(nodo, list):
        for hijo in nodo:
            _referidos(hijo, componentes, vistos)


def test_el_openapi_no_habla_del_flete_ni_del_recaudo() -> None:
    from app.main import app

    documento = app.openapi()
    rutas = {r: v for r, v in documento["paths"].items() if r.startswith(BASE)}
    operaciones = [o for v in rutas.values() for o in v.values()]
    assert operaciones and all(o["operationId"].startswith("facturables_") for o in operaciones)
    vistos: dict[str, Any] = {}
    _referidos(rutas, documento["components"]["schemas"], vistos)
    # El 422 de FastAPI es común a toda la API y no es de estas rutas.
    vistos.pop("ValidationError", None)
    texto = f"{rutas} {vistos}".lower()
    for palabra in ("flete", "recaudo", "multa"):
        assert palabra not in texto, palabra
