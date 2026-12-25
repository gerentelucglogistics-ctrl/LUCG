"""API del reporte diario (D-05, D-08, D-17 de 4.2, ADR-036): permisos por rol, lista, detalle y Excel.

Todo corre en `sesion_lucg`, que se revierte. Los reportes se emiten con `emitir` sobre días de 2040.
"""

import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.reportes import archivo, consulta_diarios, diario
from app.modules.reportes.contenido import ContenidoDiario
from app.modules.reportes.exportacion_diario import texto_aviso_datos
from tests.conftest import StorageFalso
from tests.envios.conftest import Actores
from tests.fabricas import crear_cuenta
from tests.reportes.conftest import CORREO_REPORTE, TRAMOS_ENCENDIDO, contratos_en_tramos
from tests.reportes.test_calculo_diario import crear, hora
from tests.reportes.test_correo_reporte import emitido, notificaciones_de
from tests.reportes.test_diario import emitir_dia, fila

BASE = "/api/v1/reportes/diarios"
NADIE = "00000000-0000-4000-8000-0000000000ff"

CabecerasRol = Callable[..., dict[str, str]]


def _get(api: TestClient, cabeceras: CabecerasRol, ruta: str = "", **params: Any) -> Any:
    r = api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador"), params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _lecturas(reporte: uuid.UUID | str) -> list[str]:
    return ["", "/cuentas", f"/{reporte}", f"/{reporte}/excel"]


def _cuenta(s: Session, nombre: str) -> uuid.UUID:
    cuenta = crear_cuenta(s, f"{nombre} {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    s.execute(
        text("update app.cuentas set correos_notificacion = array[:e] where id = :c"),
        {"e": CORREO_REPORTE, "c": cuenta},
    )
    contratos_en_tramos(s, cuenta, TRAMOS_ENCENDIDO)
    return cuenta


def _estado_correo(s: Session, nid: uuid.UUID, estado: str, *, error: str | None = None) -> None:
    s.execute(
        text(
            "update app.notificaciones set estado = :e, codigo_error = :err,"
            " enviada_en = case when :e = 'ENVIADA' then now() end where id = :id"
        ),
        {"e": estado, "err": error, "id": nid},
    )


def _otra_notificacion(s: Session, reporte: uuid.UUID, estado: str) -> uuid.UUID:
    """Una segunda notificación, creada después: `now()` es igual en toda la transacción de la prueba."""
    nid = s.execute(
        text(
            "insert into app.notificaciones (cuenta_id, reporte_diario_id, estado, destinatarios, creado_en)"
            " select cuenta_id, id, 'PENDIENTE', array['a@x.test', 'b@x.test'], now() + interval '1 hour'"
            " from app.reportes_diarios where id = :r returning id"
        ),
        {"r": reporte},
    ).scalar_one()
    _estado_correo(s, nid, estado)
    return uuid.UUID(str(nid))


def _fijar_reconteo(s: Session, reporte: uuid.UUID, envio: uuid.UUID) -> None:
    """El reconteo se fija una vez: el reporte tiene que haberse emitido `sin_recontar`."""
    fila_ = {"envio_id": str(envio), "guia_lucg": "LUCG1"}
    resultado = {
        "estado": "CON_DIFERENCIAS",
        "diferencias": [
            fila_ | {"total": "PENDIENTES", "situacion": "SOLO_REPORTE"},
            fila_ | {"total": None, "situacion": "NO_DERIVABLE"},
        ],
    }
    s.execute(
        text(
            "update app.reportes_diarios set reconteo = cast(:v as jsonb), reconteo_en = now() where id = :r"
        ),
        {"v": json.dumps(resultado), "r": reporte},
    )


def _emitir_sin_recontar(s: Session, cuenta: uuid.UUID, n: int = 0) -> uuid.UUID:
    with pytest.MonkeyPatch.context() as m:
        m.setattr(diario, "_recontar", lambda *a: None)
        return emitir_dia(s, cuenta, n).reporte_id


# --- permisos ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["superadministrador", "coordinador"])
def test_con_permiso_lee(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    rol: str,
) -> None:
    reporte, _ = emitido(sesion_lucg, actores, cuenta_con_reporte, storage_falso)

    for ruta in _lecturas(reporte):
        assert api.get(f"{BASE}{ruta}", headers=cabeceras(rol)).status_code == 200, ruta


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_interno_sin_permiso_403(api: TestClient, cabeceras: CabecerasRol, rol: str) -> None:
    for ruta in _lecturas(NADIE):
        assert api.get(f"{BASE}{ruta}", headers=cabeceras(rol)).status_code == 403, ruta


@pytest.mark.parametrize("rol", ["administrador", "operador", "consulta"])
@pytest.mark.parametrize("propia", [True, False], ids=["su-cuenta", "otra-cuenta"])
def test_externo_403_aunque_sea_su_cuenta(
    api: TestClient,
    cabeceras_lectura: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    rol: str,
    propia: bool,
) -> None:
    reporte, _ = emitido(sesion_lucg, actores, cuenta_con_reporte, storage_falso)
    h = cabeceras_lectura(roles=[rol], org_tipo="cuenta", org_id=cuenta_con_reporte if propia else None)

    for ruta in _lecturas(reporte):
        assert api.get(f"{BASE}{ruta}", headers=h).status_code == 403, ruta


def test_sin_sesion_401(api: TestClient) -> None:
    for ruta in _lecturas(NADIE):
        assert api.get(f"{BASE}{ruta}").status_code == 401, ruta


def test_reporte_inexistente_404(api: TestClient, cabeceras: CabecerasRol) -> None:
    for ruta in _lecturas(NADIE)[2:]:
        r = api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador"))
        assert (r.status_code, r.json()["title"]) == (404, "REPORTE_NO_ENCONTRADO"), ruta


# --- estado y lista ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("correos", "esperado"),
    [
        (("PENDIENTE",), "PENDIENTE"),
        (("ENVIADA",), "ENVIADO"),
        (("FALLIDA",), "FALLIDO"),
        (("ENVIADA", "FALLIDA"), "ENVIADO"),
        (("ENVIADA", "PENDIENTE"), "ENVIADO"),
        (("FALLIDA", "PENDIENTE"), "PENDIENTE"),
    ],
    ids="-".join,
)
def test_estado_derivado_de_las_notificaciones(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    correos: tuple[str, ...],
    esperado: str,
) -> None:
    reporte, nid = emitido(sesion_lucg, actores, cuenta_con_reporte, storage_falso)
    _estado_correo(sesion_lucg, nid, correos[0])
    for estado in correos[1:]:
        _otra_notificacion(sesion_lucg, reporte, estado)

    (item,) = _get(api, cabeceras, cuenta_id=cuenta_con_reporte, estado=esperado)["items"]

    assert (item["id"], item["estado"]) == (str(reporte), esperado)
    assert (item["enviado_en"] is not None) == (esperado == "ENVIADO")
    assert _get(api, cabeceras, f"/{reporte}")["estado"] == esperado
    for otro in {"PENDIENTE", "ENVIADO", "FALLIDO", "SIN_CONTENIDO"} - {esperado}:
        assert _get(api, cabeceras, cuenta_id=cuenta_con_reporte, estado=otro)["total"] == 0


def test_la_fila_de_la_lista(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    reporte, _ = emitido(sesion_lucg, actores, cuenta_con_reporte, storage_falso)
    nombre = sesion_lucg.execute(
        text("select nombre from app.cuentas where id = :c"), {"c": cuenta_con_reporte}
    ).scalar_one()
    totales = fila(sesion_lucg, reporte)["totales"]

    (item,) = _get(api, cabeceras, cuenta_id=cuenta_con_reporte)["items"]

    assert item == {
        "id": str(reporte),
        "dia": "2040-03-12",
        "cuenta": {"id": str(cuenta_con_reporte), "nombre": nombre},
        "estado": "PENDIENTE",
        "reconteo": "COINCIDE",
        "diferencias": 0,
        "entregados": totales["entregados"],
        "con_novedad": totales["con_novedad"],
        "pendientes": 1,
        "enviado_en": None,
        "datos_incompletos": False,
    }


def test_lista_el_dia_mas_reciente_primero_pagina_y_muestra_los_dias_sin_contenido(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
) -> None:
    s = sesion_lucg
    vacio = emitir_dia(s, cuenta_con_reporte, -1).reporte_id
    crear(s, actores, cuenta_con_reporte, hora(0, 8)).recibir(hora(0, 9))
    lleno = emitir_dia(s, cuenta_con_reporte).reporte_id
    siguiente = emitir_dia(s, cuenta_con_reporte, 1).reporte_id

    todo = _get(api, cabeceras, cuenta_id=cuenta_con_reporte)
    pagina = _get(api, cabeceras, cuenta_id=cuenta_con_reporte, posicion=1, limite=1)
    sin = _get(api, cabeceras, cuenta_id=cuenta_con_reporte, estado="SIN_CONTENIDO")

    assert [i["id"] for i in todo["items"]] == [str(siguiente), str(lleno), str(vacio)]
    assert (pagina["total"], pagina["posicion"], pagina["limite"]) == (3, 1, 1)
    assert [i["id"] for i in pagina["items"]] == [str(lleno)]
    assert (sin["total"], [i["id"] for i in sin["items"]]) == (1, [str(vacio)])


def test_filtro_de_reconteo(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
) -> None:
    s = sesion_lucg
    envio = crear(s, actores, cuenta_con_reporte, hora(0, 8)).recibir(hora(0, 9))
    coincide = emitir_dia(s, cuenta_con_reporte).reporte_id
    con_diferencias = _emitir_sin_recontar(s, cuenta_con_reporte, 1)
    _fijar_reconteo(s, con_diferencias, envio.id)
    pendiente = _emitir_sin_recontar(s, cuenta_con_reporte, 2)

    for reconteo, reporte, diferencias in (
        ("COINCIDE", coincide, 0),
        ("CON_DIFERENCIAS", con_diferencias, 2),
        ("PENDIENTE", pendiente, 0),
    ):
        r = _get(api, cabeceras, cuenta_id=cuenta_con_reporte, reconteo=reconteo)
        assert r["total"] == 1, reconteo
        assert (r["items"][0]["id"], r["items"][0]["reconteo"]) == (str(reporte), reconteo)
        assert r["items"][0]["diferencias"] == diferencias


def test_el_filtro_de_cuenta_no_mezcla_y_cuentas_lista_las_que_tienen_reporte(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    cuenta_con_reporte: uuid.UUID,
) -> None:
    s = sesion_lucg
    otra, sin_reporte = _cuenta(s, "Otra"), _cuenta(s, "Sin reporte")
    emitir_dia(s, cuenta_con_reporte)
    ajeno = emitir_dia(s, otra).reporte_id

    r = _get(api, cabeceras, cuenta_id=otra)
    cuentas = _get(api, cabeceras, "/cuentas")

    assert [i["id"] for i in r["items"]] == [str(ajeno)]
    ids = {c["id"] for c in cuentas}
    assert {str(cuenta_con_reporte), str(otra)} <= ids and str(sin_reporte) not in ids
    assert all(set(c) == {"id", "nombre"} for c in cuentas)
    assert _get(api, cabeceras, cuenta_id=NADIE)["total"] == 0


@pytest.mark.parametrize(("telefono", "falta"), [("", True), ("  ", True), ("3000000000", False)])
def test_la_pagina_dice_si_falta_el_telefono(
    api: TestClient,
    cabeceras: CabecerasRol,
    monkeypatch: pytest.MonkeyPatch,
    telefono: str,
    falta: bool,
) -> None:
    monkeypatch.setattr(get_settings(), "telefono_coordinacion", telefono)

    assert _get(api, cabeceras, limite=1)["falta_telefono"] is falta


@pytest.mark.parametrize(
    "params",
    [{"estado": "OTRO"}, {"reconteo": "OTRO"}, {"cuenta_id": "abc"}, {"limite": 0}, {"posicion": 2**63}],
)
def test_filtros_invalidos_422(api: TestClient, cabeceras: CabecerasRol, params: dict[str, Any]) -> None:
    r = api.get(BASE, headers=cabeceras("coordinador"), params=params)

    assert r.status_code == 422, r.text


# --- detalle ----------------------------------------------------------------------------------------------


def test_detalle(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    reporte, _ = emitido(sesion_lucg, actores, cuenta_con_reporte, storage_falso)
    guardado = fila(sesion_lucg, reporte)
    contenido = ContenidoDiario.model_validate(guardado["contenido"])

    r = _get(api, cabeceras, f"/{reporte}")

    assert (r["id"], r["dia"], r["cuenta"]["id"]) == (str(reporte), "2040-03-12", str(cuenta_con_reporte))
    assert (r["estado"], r["con_contenido"], r["huella"]) == ("PENDIENTE", True, guardado["huella"])
    assert r["totales"] == guardado["totales"]
    assert set(r["totales"]) == {
        "recibidos",
        "entregados",
        "con_novedad",
        "devueltos",
        "pendientes",
        "vencidos",
    }
    assert (r["registrados_despues"], r["correcciones"]) == (
        contenido.registrados_despues,
        contenido.correcciones,
    )
    assert r["aviso_datos"] == texto_aviso_datos(contenido)
    assert (r["reconteo"], r["diferencias"]) == ("COINCIDE", [])
    assert r["emitido_en"].startswith("2040-03-13T12:00")
    (correo,) = r["correos"]
    assert correo | {"creado_en": None} == {
        "estado": "PENDIENTE",
        "creado_en": None,
        "enviada_en": None,
        "destinatarios": 1,
        "es_reenvio": False,
        "sin_destinatarios": False,
    }
    assert (r["puede_reenviar"], r["reenvio_directo"]) == (False, True)


def test_detalle_con_diferencias(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
) -> None:
    s = sesion_lucg
    envio = crear(s, actores, cuenta_con_reporte, hora(0, 8)).recibir(hora(0, 9))
    reporte = _emitir_sin_recontar(s, cuenta_con_reporte)
    assert _get(api, cabeceras, f"/{reporte}")["reconteo"] == "PENDIENTE"
    _fijar_reconteo(s, reporte, envio.id)

    r = _get(api, cabeceras, f"/{reporte}")

    assert r["reconteo"] == "CON_DIFERENCIAS"
    base = {"envio_id": str(envio.id), "guia_lucg": "LUCG1"}
    assert r["diferencias"] == [
        base | {"total": "PENDIENTES", "situacion": "SOLO_REPORTE"},
        base | {"total": None, "situacion": "NO_DERIVABLE"},
    ]


def test_detalle_de_los_correos_el_mas_reciente_arriba_y_reenvio(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    s = sesion_lucg
    reporte, nid = emitido(s, actores, cuenta_con_reporte, storage_falso)
    _estado_correo(s, nid, "ENVIADA")
    _otra_notificacion(s, reporte, "FALLIDA")

    r = _get(api, cabeceras, f"/{reporte}")

    nuevo, primero = r["correos"]
    assert (nuevo["estado"], nuevo["es_reenvio"], nuevo["destinatarios"]) == ("FALLIDA", True, 2)
    assert (primero["estado"], primero["es_reenvio"], primero["destinatarios"]) == ("ENVIADA", False, 1)
    assert primero["enviada_en"] is not None
    assert (r["puede_reenviar"], r["reenvio_directo"]) == (True, False)


@pytest.mark.parametrize(
    ("estado", "error", "sin_destinatarios"),
    [("FALLIDA", "SIN_DESTINATARIOS", True), ("FALLIDA", "CORREO_RECHAZADO", False)],
)
def test_reenvio_directo_si_nunca_salio(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    estado: str,
    error: str,
    sin_destinatarios: bool,
) -> None:
    reporte, nid = emitido(sesion_lucg, actores, cuenta_con_reporte, storage_falso)
    _estado_correo(sesion_lucg, nid, estado, error=error)

    r = _get(api, cabeceras, f"/{reporte}")

    assert r["correos"][0]["sin_destinatarios"] is sin_destinatarios
    assert (r["puede_reenviar"], r["reenvio_directo"]) == (True, True)


def test_sin_excel_no_se_puede_reenviar(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    reporte, nid = emitido(sesion_lucg, actores, cuenta_con_reporte, storage_falso, con_excel=False)
    _estado_correo(sesion_lucg, nid, "FALLIDA")

    assert _get(api, cabeceras, f"/{reporte}")["puede_reenviar"] is False


def test_detalle_sin_contenido(
    api: TestClient, cabeceras: CabecerasRol, sesion_lucg: Session, cuenta_con_reporte: uuid.UUID
) -> None:
    reporte = emitir_dia(sesion_lucg, cuenta_con_reporte).reporte_id

    r = _get(api, cabeceras, f"/{reporte}")

    assert (r["estado"], r["con_contenido"], r["correos"]) == ("SIN_CONTENIDO", False, [])
    assert r["puede_reenviar"] is False
    assert r["reconteo"] == "COINCIDE"


def test_ninguna_respuesta_trae_direcciones_de_correo(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    reporte, _ = emitido(sesion_lucg, actores, cuenta_con_reporte, storage_falso)
    assert notificaciones_de(sesion_lucg, reporte)[0]["destinatarios"] == [CORREO_REPORTE]

    for ruta in _lecturas(reporte):
        assert "@" not in api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador")).text, ruta


# --- Excel e integridad -----------------------------------------------------------------------------------


def test_excel_con_url_firmada_de_300_segundos(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reporte, _ = emitido(sesion_lucg, actores, cuenta_con_reporte, storage_falso)
    pedidas: list[tuple[str, str, int]] = []

    def _firmar(bucket: str, ruta: str, segundos: int) -> str:
        pedidas.append((bucket, ruta, segundos))
        return "https://firmada.example/excel"

    monkeypatch.setattr(consulta_diarios.storage, "firmar_lectura", _firmar)

    r = _get(api, cabeceras, f"/{reporte}/excel")

    assert r == {"url": "https://firmada.example/excel", "expira_en_segundos": 300}
    assert pedidas == [("reportes", fila(sesion_lucg, reporte)["xlsx_ruta"], 300)]


def test_excel_en_proceso_o_sin_contenido_409(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    s = sesion_lucg
    vacio = emitir_dia(s, cuenta_con_reporte, -1).reporte_id
    reporte, _ = emitido(s, actores, cuenta_con_reporte, storage_falso, con_excel=False)

    for reporte_id, codigo in ((reporte, "EXCEL_EN_PROCESO"), (vacio, "REPORTE_SIN_CONTENIDO")):
        r = api.get(f"{BASE}/{reporte_id}/excel", headers=cabeceras("coordinador"))
        assert (r.status_code, r.json()["title"]) == (409, codigo)

    archivo.procesar_reporte(s, reporte)
    assert api.get(f"{BASE}/{reporte}/excel", headers=cabeceras("coordinador")).status_code == 200


def test_huella_que_no_coincide_500(
    api: TestClient,
    cabeceras: CabecerasRol,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reporte, _ = emitido(sesion_lucg, actores, cuenta_con_reporte, storage_falso)
    avisos: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(consulta_diarios, "huella", lambda _: "0" * 64)
    monkeypatch.setattr(
        consulta_diarios.sentry_sdk, "capture_message", lambda m, **kw: avisos.append((m, kw))
    )

    for ruta in (f"/{reporte}", f"/{reporte}/excel"):
        r = api.get(f"{BASE}{ruta}", headers=cabeceras("coordinador"))
        assert (r.status_code, r.json()["title"]) == (500, "INTEGRIDAD_REPORTE"), ruta

    esperado = (
        "reportes: huella de reporte diario no coincide",
        {"level": "error", "tags": {"reporte_id": str(reporte)}},
    )
    assert avisos == [esperado, esperado]
