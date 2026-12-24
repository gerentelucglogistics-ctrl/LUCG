"""API de seguimiento: /api/v1/seguimiento/* (R24; D-01, D-06, D-15, D-16 de 1.3).

Los endpoints usan `sesion_lucg` (rollback al final) con el contexto RLS del token (`api_lectura`). El reloj
es el real: las llegadas de las fixtures (2026-11-01) quedan muy atrás, así que las pruebas afirman conteos
y no rangos de antigüedad. Las fixtures IMILE se importan una vez por módulo (`cuenta_todo`, `cuenta_dos`) y
cada prueba corre en un savepoint que se revierte.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy.orm import Session

from app.modules.envios import exportacion, router_seguimiento
from app.modules.envios.esquemas_seguimiento import AvisoDatosOut, MultaOut, VencimientoOut
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from tests.conectores.imile.conftest import FIXTURES, hacer_libro, importar_bytes
from tests.envios.conftest import bultos_detalle, datos_envio, nuevo_evento
from tests.fabricas import BODEGA_PRINCIPAL, crear_contrato, crear_cuenta, versionar_reglas
from tests.fabricas_devoluciones import sembrar_lote

BASE = "/api/v1/seguimiento"
XLSX = f"{BASE}/vencimientos.xlsx"
PROBLEMA = "application/problem+json"
RUTAS = ("/resumen", "/pendientes", "/vencimientos")
PLAZO = {"plazo_dias": 2, "plazo_corte": "fin_de_dia"}

Cabeceras = Callable[..., dict[str, str]]


def _problema(r: Any, status: int, codigo: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith(PROBLEMA)
    assert r.json()["title"] == codigo


@pytest.fixture
def sesion_lucg(sesion_compartida: Session) -> Session:
    """Savepoint sobre la transacción del módulo, donde viven `cuenta_todo` y `cuenta_dos`."""
    return sesion_compartida


def _get(api: TestClient, ruta: str, cuenta: uuid.UUID | str, h: dict[str, str], **params: Any) -> Any:
    return api.get(f"{BASE}{ruta}", params={"cuenta_id": str(cuenta), **params}, headers=h)


# --- permisos (D-16) ---------------------------------------------------------------------------------


@pytest.mark.parametrize("ruta", RUTAS)
@pytest.mark.parametrize("roles", [["coordinador"], ["superadministrador"]])
def test_permisos_internos_200(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    cuenta_imile: uuid.UUID,
    ruta: str,
    roles: list[str],
) -> None:
    assert _get(api_lectura, ruta, cuenta_imile, cabeceras_lectura(roles)).status_code == 200


@pytest.mark.parametrize("ruta", RUTAS)
def test_permisos_cuenta_y_repartidor_403(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID, ruta: str
) -> None:
    de_cuenta = cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=cuenta_imile)
    assert _get(api_lectura, ruta, cuenta_imile, de_cuenta).status_code == 403
    assert _get(api_lectura, ruta, cuenta_imile, cabeceras_lectura(["repartidor"])).status_code == 403


@pytest.mark.parametrize("ruta", RUTAS)
def test_permisos_sin_token_401(api_lectura: TestClient, cuenta_imile: uuid.UUID, ruta: str) -> None:
    assert _get(api_lectura, ruta, cuenta_imile, {}).status_code == 401


# --- aviso de D-01 y resumen --------------------------------------------------------------------------


def test_aviso_en_las_tres_respuestas(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_dos: uuid.UUID,
) -> None:
    antes = datetime.now().astimezone()
    for ruta in RUTAS:
        cuerpo = _get(api_lectura, ruta, cuenta_dos, cabeceras_lectura()).json()
        for clave in ("calculado_en", "ultima_entrega_importada", "ultima_importacion_entregas"):
            assert cuerpo[clave].endswith("Z"), (ruta, clave, cuerpo[clave])
        assert datetime.fromisoformat(cuerpo["calculado_en"]) >= antes.replace(microsecond=0)


def test_aviso_sin_datos_null(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID
) -> None:
    cuerpo = _get(api_lectura, "/resumen", cuenta_imile, cabeceras_lectura()).json()
    assert cuerpo["calculado_en"].endswith("Z")
    assert (cuerpo["ultima_entrega_importada"], cuerpo["ultima_importacion_entregas"]) == (None, None)
    assert cuerpo["pendientes"] == 0


def test_resumen_api_fixtures(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_todo: uuid.UUID,
) -> None:
    r = _get(api_lectura, "/resumen", cuenta_todo, cabeceras_lectura())
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["pendientes"] == 206
    assert sum(cuerpo["pendientes_por_rango"].values()) == 206
    assert set(cuerpo["pendientes_por_rango"]) == {"0", "1", "2", "3-5", "6+"}
    assert (cuerpo["vencidos"], cuerpo["entregados_tarde"], cuerpo["sin_plazo"]) == (206, 13, 503)
    # Filtro de fechas: solo afecta a los vencimientos (2026-11-03 es la fecha límite de todos).
    fuera = _get(api_lectura, "/resumen", cuenta_todo, cabeceras_lectura(), fecha_desde="2026-11-04").json()
    assert (fuera["pendientes"], fuera["vencidos"], fuera["entregados_tarde"]) == (206, 0, 0)


def test_resumen_api_pendientes_paginados_y_filtros(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_dos: uuid.UUID,
) -> None:
    h = cabeceras_lectura()
    pagina = _get(api_lectura, "/pendientes", cuenta_dos, h, posicion=200, limite=10).json()
    assert (pagina["total"], pagina["posicion"], pagina["limite"], len(pagina["items"])) == (206, 200, 10, 6)
    assert _get(api_lectura, "/pendientes", cuenta_dos, h, vencido="false").json()["total"] == 0
    assert _get(api_lectura, "/pendientes", cuenta_dos, h, rango="0").json()["total"] == 0
    tarde = _get(api_lectura, "/vencimientos", cuenta_dos, h, tipo="TARDE").json()
    assert tarde["total"] == 13 and {v["tipo"] for v in tarde["items"]} == {"TARDE"}


# --- validación (T-01.3-25) -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ruta", "params"),
    [
        ("/pendientes", {"limite": 0}),
        ("/pendientes", {"limite": 501}),
        ("/pendientes", {"posicion": -1}),
        ("/pendientes", {"rango": "7"}),
        ("/vencimientos", {"tipo": "OTRO"}),
        ("/vencimientos", {"limite": 501}),
        ("/resumen", {"fecha_desde": "ayer"}),
        ("/vencimientos", {"fecha_hasta": "2026-13-01"}),
    ],
)
def test_validacion_parametros_422(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    cuenta_imile: uuid.UUID,
    ruta: str,
    params: dict[str, Any],
) -> None:
    assert _get(api_lectura, ruta, cuenta_imile, cabeceras_lectura(), **params).status_code == 422


@pytest.mark.parametrize("ruta", RUTAS)
def test_validacion_cuenta_id(api_lectura: TestClient, cabeceras_lectura: Cabeceras, ruta: str) -> None:
    h = cabeceras_lectura()
    assert _get(api_lectura, ruta, "no-es-uuid", h).status_code == 422
    assert api_lectura.get(f"{BASE}{ruta}", headers=h).status_code == 422  # obligatorio


def test_validacion_reglas_invalidas_409(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session
) -> None:
    cuenta = crear_cuenta(sesion_lucg, f"IMILE {uuid.uuid4().hex[:8]}")
    crear_contrato(sesion_lucg, cuenta, {**PLAZO, "multa": {"tipo": "FIJO_POR_ENVIO", "valor": "x"}})
    r = _get(api_lectura, "/vencimientos", cuenta, cabeceras_lectura())
    _problema(r, 409, "REGLAS_CONTRATO_INVALIDAS")
    assert r.json()["detail"] == (
        "Reglas del contrato vigente inválidas: "
        "la multa, el flete o riesgo_perdido_dias del contrato están mal formados"
    )  # mensaje fijo, sin el valor recibido (T-01.3-13)


# --- multa (D-06) y origen de novedad (D-10) ---------------------------------------------------------


def test_multa_api_por_confirmar(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_dos: uuid.UUID,
) -> None:
    cuerpo = _get(api_lectura, "/vencimientos", cuenta_dos, cabeceras_lectura(), limite=500).json()
    assert cuerpo["multa"] == {
        "estado": "POR_CONFIRMAR",
        "tipo": None,
        "total": None,
        "leyenda": "por confirmar: gerencia",
    }
    assert cuerpo["total"] == len(cuerpo["items"]) == 219  # siguen listados todos los vencidos
    assert {(v["multa_estado"], v["multa_monto"]) for v in cuerpo["items"]} == {("POR_CONFIRMAR", None)}


def test_multa_api_montos_como_string_decimal(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_dos: uuid.UUID,
) -> None:
    cuenta = cuenta_dos
    versionar_reglas(sesion_lucg, cuenta, {"multa": {"tipo": "FIJO_POR_ENVIO", "valor": 1000}})
    cuerpo = _get(api_lectura, "/vencimientos", cuenta, cabeceras_lectura(), limite=1).json()
    assert cuerpo["multa"]["estado"] == "CALCULADA"
    assert cuerpo["multa"]["total"] == "219000.00"
    assert cuerpo["items"][0]["multa_monto"] == "1000.00"
    resumen = _get(api_lectura, "/resumen", cuenta, cabeceras_lectura()).json()
    assert resumen["multa"]["total"] == "219000.00"


def test_origen_novedad_presente_y_null(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_dos: uuid.UUID,
) -> None:
    items = _get(api_lectura, "/vencimientos", cuenta_dos, cabeceras_lectura(), limite=500).json()["items"]
    assert items and all("origen_novedad" in v and v["origen_novedad"] is None for v in items)


# --- exportación .xlsx (D-06, D-15) ------------------------------------------------------------------

FILA_CABECERA = 3  # fila 1: aviso; fila 2: multa; fila 3: cabecera; datos desde la 4


def _hoja(contenido: bytes) -> Worksheet:
    hoja = load_workbook(BytesIO(contenido)).active
    assert isinstance(hoja, Worksheet)
    return hoja


def _datos(hoja: Worksheet) -> list[tuple[Any, ...]]:
    return list(hoja.iter_rows(min_row=FILA_CABECERA + 1, values_only=True))


def _bogota(iso: str | None) -> datetime | None:
    if iso is None:
        return None
    return datetime.fromisoformat(iso).astimezone(BOGOTA).replace(tzinfo=None)


def test_xlsx_fixtures(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_dos: uuid.UUID,
) -> None:
    hoy = datetime.now(UTC).astimezone(BOGOTA).date().isoformat()
    r = api_lectura.get(XLSX, params={"cuenta_id": str(cuenta_dos)}, headers=cabeceras_lectura())
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == exportacion.MIME_XLSX
    assert r.headers["content-disposition"] == f'attachment; filename="vencimientos-{hoy}.xlsx"'
    hoja = _hoja(r.content)
    assert hoja.title == "vencimientos"
    aviso = [c.value for c in hoja[1]]
    assert aviso[0] == "Calculado en (hora de Bogotá)" and isinstance(aviso[1], datetime)
    assert aviso[2] == "Última entrega importada (hora de Bogotá)" and isinstance(aviso[3], datetime)
    assert aviso[4] == "Última importación de entregas (hora de Bogotá)" and isinstance(aviso[5], datetime)
    multa = [c.value for c in hoja[2]][:6]
    assert multa == ["Multa estimada", "POR_CONFIRMAR", "Tipo", None, "Total", "por confirmar: gerencia"]
    assert tuple(c.value for c in hoja[FILA_CABECERA]) == exportacion.CABECERA
    datos = _datos(hoja)
    assert len(datos) == 219
    assert {f[2] for f in datos} == {"VENCIDO", "TARDE"}
    assert {f[8] for f in datos} == {"por confirmar: gerencia"}  # D-06: siguen listados todos
    assert {f[9] for f in datos} == {None}  # origen de novedad (D-10)

    tarde = api_lectura.get(
        XLSX, params={"cuenta_id": str(cuenta_dos), "tipo": "TARDE"}, headers=cabeceras_lectura()
    )
    assert len(_datos(_hoja(tarde.content))) == 13


def test_xlsx_horas_bogota_sin_zona(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_dos: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Misma hora en las dos peticiones: el retraso de los pendientes vencidos crece con el reloj (redondeado a
    # 0,01 h = 36 s) y, sin fijarla, la lista y el .xlsx podían caer a lados distintos de ese redondeo.
    ahora = datetime.now(UTC)
    monkeypatch.setattr(router_seguimiento, "hora_actual", lambda: ahora)
    h = cabeceras_lectura()
    json = _get(api_lectura, "/vencimientos", cuenta_dos, h, limite=500).json()
    por_guia = {v["guia_lucg"]: v for v in json["items"]}
    hoja = _hoja(api_lectura.get(XLSX, params={"cuenta_id": str(cuenta_dos)}, headers=h).content)
    assert hoja.cell(1, 4).value == _bogota(json["ultima_entrega_importada"])
    datos = _datos(hoja)
    assert len(datos) == len(por_guia)
    for f in datos:
        v = por_guia[f[1]]
        assert (f[0], f[2]) == (v["guia"], v["tipo"])
        assert (f[3], f[4], f[5]) == (
            _bogota(v["llegada"]),
            _bogota(v["fecha_limite"]),
            _bogota(v["entregado_en"]),
        )
        assert all(x is None or (isinstance(x, datetime) and x.tzinfo is None) for x in f[3:6])
        assert (f[6], f[7], f[10]) == (v["retraso_horas"], v["dias_retraso"], v["municipio_codigo"])
    # La fecha límite de las fixtures es 2026-11-03 23:59 en Bogotá (no la hora UTC).
    assert {f[4] for f in datos} == {datetime(2026, 11, 3, 23, 59)}


def test_devolucion_en_la_api_y_en_el_xlsx(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, sesion_lucg: Session
) -> None:
    """D-16 de 4.1: el filtro nuevo, el conteo del resumen y la columna «Lote de devolución» al final."""
    s, h = sesion_lucg, cabeceras_lectura()
    cuenta = crear_cuenta(s, f"IMILE {uuid.uuid4().hex[:8]}")
    crear_contrato(s, cuenta, PLAZO)
    llegada = nuevo_evento(
        TipoEvento.IMILE_LLEGADA,
        ActorTipo.CONECTOR,
        ubicacion_id=BODEGA_PRINCIPAL,
        hora_dispositivo=datetime.now(UTC) - timedelta(days=10),
    )
    envio = registrar_evento(s, llegada, envio_nuevo=datos_envio(cuenta, "DEVUELTA-1")).envio_id
    lote = sembrar_lote(s, cuenta, [bultos_detalle(s, envio)[0]["id"]], "CON_SALIDA")

    resumen = _get(api_lectura, "/resumen", cuenta, h).json()
    assert (resumen["vencidos"], resumen["vencidos_en_devolucion"], resumen["entregados_tarde"]) == (0, 1, 0)
    assert _get(api_lectura, "/vencimientos", cuenta, h, tipo="VENCIDO").json()["total"] == 0
    (item,) = _get(api_lectura, "/vencimientos", cuenta, h, tipo="VENCIDO_EN_DEVOLUCION").json()["items"]
    assert (item["tipo"], item["lote_id"], item["por_devolver"]) == (
        "VENCIDO_EN_DEVOLUCION",
        str(lote),
        False,
    )

    hoja = _hoja(api_lectura.get(XLSX, params={"cuenta_id": str(cuenta)}, headers=h).content)
    cabecera = [c.value for c in hoja[FILA_CABECERA]]
    assert (cabecera[2], cabecera[-1]) == (
        "Tipo (VENCIDO/VENCIDO_EN_DEVOLUCION/TARDE)",
        "Lote de devolución",
    )
    (fila,) = _datos(hoja)
    assert (fila[0], fila[2], fila[-1]) == ("DEVUELTA-1", "VENCIDO_EN_DEVOLUCION", item["lote_numero"])


def test_xlsx_formulas_se_guardan_como_texto(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
) -> None:
    hoja_llegada = load_workbook(FIXTURES / "llegada.xlsx").active
    assert hoja_llegada is not None
    filas = [list(f) for f in hoja_llegada.iter_rows(values_only=True)]
    cabecera, fila = [str(c) for c in filas[0]], filas[1]
    fila[cabecera.index("Waybill Number")] = "=1+2"
    # hacer_libro guardaría «=1+2» como fórmula (y la importación, con data_only, leería None): se fija texto.
    libro = load_workbook(BytesIO(hacer_libro(cabecera, [fila])))
    hoja_libro = libro.active
    assert hoja_libro is not None
    hoja_libro.cell(2, cabecera.index("Waybill Number") + 1).data_type = "s"
    salida = BytesIO()
    libro.save(salida)
    imp = importar_bytes(sesion_lucg, cuenta_imile, salida.getvalue())
    assert (imp.conteos.creadas, imp.conteos.errores) == (1, 0), imp.conteos

    r = api_lectura.get(XLSX, params={"cuenta_id": str(cuenta_imile)}, headers=cabeceras_lectura())
    hoja = _hoja(r.content)
    celdas = [c for fila_xlsx in hoja.iter_rows() for c in fila_xlsx]
    assert not [c.coordinate for c in celdas if c.data_type == "f"]
    guia = [c for c in celdas if c.value == "=1+2"]
    assert len(guia) == 1 and guia[0].data_type == "s"


def test_xlsx_formulas_prefijos_y_multa_calculada() -> None:
    ahora = datetime(2026, 11, 5, 17, 0, tzinfo=UTC)
    base = {
        "envio_id": uuid.uuid4(),
        "estado_operativo": "RECIBIDO_BODEGA",
        "tipo": "VENCIDO",
        "llegada": None,
        "fecha_limite": datetime(2026, 11, 4, 4, 59, tzinfo=UTC),
        "entregado_en": None,
        "retraso_horas": 36.02,
        "dias_retraso": 2,
        "multa_estado": "CALCULADA",
        "multa_monto": Decimal("2000.00"),
        "origen_novedad": None,
        "marcas": [],
        "por_devolver": False,
        "lote_id": None,
        "lote_numero": None,
    }
    filas = [
        VencimientoOut(**base, guia=f"{p}GUIA", guia_lucg=f"L{p}", municipio_codigo=f"{p}05837")
        for p in ("=", "+", "-", "@")
    ]
    multa = MultaOut(estado="CALCULADA", tipo="FIJO_POR_DIA", total=Decimal("8000.00"), leyenda=None)
    aviso = AvisoDatosOut(calculado_en=ahora, ultima_entrega_importada=None, ultima_importacion_entregas=None)
    hoja = _hoja(exportacion.vencimientos_xlsx(filas, multa, aviso))
    celdas = [c for fila in hoja.iter_rows() for c in fila]
    assert not [c for c in celdas if c.data_type == "f"]
    multa_fila = [c.value for c in hoja[2]][:6]
    assert multa_fila == ["Multa estimada", "CALCULADA", "Tipo", "FIJO_POR_DIA", "Total", 8000]
    datos = _datos(hoja)
    assert [f[0] for f in datos] == ["=GUIA", "+GUIA", "-GUIA", "@GUIA"]
    assert [f[10] for f in datos] == ["=05837", "+05837", "-05837", "@05837"]
    assert {f[8] for f in datos} == {2000}
    assert datos[0][4] == datetime(2026, 11, 3, 23, 59)
    assert hoja.cell(1, 2).value == datetime(2026, 11, 5, 12, 0)
    assert (hoja.cell(1, 4).value, hoja.cell(1, 6).value) == (None, None)


def test_xlsx_privacidad(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_dos: uuid.UUID,
) -> None:
    hoja = _hoja(
        api_lectura.get(XLSX, params={"cuenta_id": str(cuenta_dos)}, headers=cabeceras_lectura()).content
    )
    textos = {str(c.value) for fila in hoja.iter_rows() for c in fila if c.value is not None}
    cabeceras = " ".join(str(c.value).lower() for c in hoja[FILA_CABECERA])
    for prohibida in ("coordenad", "firmante", "consignatario", "receptor", "repartidor", "nombre"):
        assert prohibida not in cabeceras
    assert "DA" not in cabeceras.upper().split()
    # Ningún valor personal de la fixture de entregas aparece en el libro.
    entregas = load_workbook(FIXTURES / "entregas_dia.xlsx").active
    assert entregas is not None
    filas = list(entregas.iter_rows(values_only=True))
    cab = [str(c) for c in filas[0]]
    columnas = ("DA", "Consignee", "Signer Name", "Feedback coordinates", "POD Shoot Coordinate")
    personales = {str(f[cab.index(col)]) for f in filas[1:] for col in columnas if f[cab.index(col)]}
    assert personales and not personales & textos


def test_xlsx_tope_de_filas_422(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    cuenta_dos: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(exportacion, "MAX_FILAS_XLSX", 5)
    r = api_lectura.get(XLSX, params={"cuenta_id": str(cuenta_dos)}, headers=cabeceras_lectura())
    _problema(r, 422, "EXPORTACION_DEMASIADO_GRANDE")
    assert r.json()["detail"] == "La exportación tiene demasiadas filas: filtre por fechas o por tipo"


def test_xlsx_permisos(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, cuenta_imile: uuid.UUID
) -> None:
    params = {"cuenta_id": str(cuenta_imile)}
    de_cuenta = cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=cuenta_imile)
    assert api_lectura.get(XLSX, params=params, headers=de_cuenta).status_code == 403
    assert api_lectura.get(XLSX, params=params).status_code == 401
    sin_datos = api_lectura.get(XLSX, params=params, headers=cabeceras_lectura(["superadministrador"]))
    assert sin_datos.status_code == 200 and _datos(_hoja(sin_datos.content)) == []
    assert (
        api_lectura.get(XLSX, params={**params, "tipo": "OTRO"}, headers=cabeceras_lectura()).status_code
        == 422
    )


def test_openapi_documenta_xlsx() -> None:
    from app.main import app

    ruta = app.openapi()["paths"]["/api/v1/seguimiento/vencimientos.xlsx"]["get"]
    assert exportacion.MIME_XLSX in ruta["responses"]["200"]["content"]
    nombres = {p["name"] for p in ruta["parameters"]} - {"authorization"}
    assert nombres == {"cuenta_id", "tipo", "fecha_desde", "fecha_hasta"}


def test_llegada_futura_200_sin_antiguedad(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    sesion_lucg: Session,
    storage_falso: dict[str, bytes],
) -> None:
    """Una llegada con fecha futura no tumba /resumen ni /pendientes de la cuenta (antes: 500)."""
    cuenta = crear_cuenta(sesion_lucg, f"IMILE {uuid.uuid4().hex[:8]}")
    crear_contrato(sesion_lucg, cuenta, PLAZO)
    hoja_llegada = load_workbook(FIXTURES / "llegada.xlsx").active
    assert hoja_llegada is not None
    filas = [list(f) for f in hoja_llegada.iter_rows(values_only=True)]
    cabecera, fila = [str(c) for c in filas[0]], filas[1]
    fila[cabecera.index("Scan Time")] = "2099-01-01 09:00:00"
    imp = importar_bytes(sesion_lucg, cuenta, hacer_libro(cabecera, [fila]))
    assert (imp.conteos.creadas, imp.conteos.errores) == (1, 0), imp.conteos

    h = cabeceras_lectura()
    r = _get(api_lectura, "/resumen", cuenta, h)
    assert r.status_code == 200, r.text
    assert (r.json()["pendientes"], r.json()["pendientes_sin_llegada"]) == (1, 1)
    p = _get(api_lectura, "/pendientes", cuenta, h)
    assert p.status_code == 200, p.text
    (item,) = p.json()["items"]
    assert item["llegada"] is not None and (item["dias_antiguedad"], item["rango"]) == (None, None)
