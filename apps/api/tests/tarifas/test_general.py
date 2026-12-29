"""Tarifa general, situación de la cuenta, detalle, edición y destinos por la API (D-03, D-05, D-08, D-16).

Montos ficticios. Las fechas se escriben en días desde hoy (Bogotá).
"""

import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.bodega.conftest import Cabeceras
from tests.envios.conftest import Actores, de_usuario
from tests.fabricas import crear_cuenta, crear_tarifa_cuenta, poner_estado_cuenta
from tests.fabricas_bodega import APARTADO, crear_zona, zona_de_municipio
from tests.tarifas.test_recorrido import _crear as crear_envio
from tests.test_migracion_0034 import SQL_LISTA, SQL_RENGLON

TURBO = "05837"
GENERAL = "/api/v1/tarifas/general"
VALORES = {
    "base": 1000,
    "kilos_incluidos": 2,
    "kilo_adicional": 100,
    "bulto_adicional": 50,
    "devolucion": 300,
}
Escribir = Callable[..., dict[str, Any]]


def _dia(n: int) -> str:
    return (hoy_bogota() + timedelta(days=n)).isoformat()


def _de_cuenta(cuenta: uuid.UUID) -> str:
    return f"/api/v1/cuentas/{cuenta}/tarifas"


def _cuerpo(desde: int, excepciones: list[dict[str, Any]] | None = None, **valores: Any) -> dict[str, Any]:
    return {"vigente_desde": _dia(desde), "valores": VALORES | valores, "excepciones": excepciones or []}


def _edicion(vista: int, *args: Any, **valores: Any) -> dict[str, Any]:
    return _cuerpo(*args, **valores) | {"revision_vista": vista}


@pytest.fixture
def crear(api: TestClient, cabeceras: Cabeceras) -> Escribir:
    """POST del superadministrador en esa ruta; devuelve la tarifa creada."""

    def _crear(ruta: str, desde: int, *args: Any, **valores: Any) -> dict[str, Any]:
        r = api.post(ruta, headers=cabeceras("superadministrador"), json=_cuerpo(desde, *args, **valores))
        assert r.status_code == 201, r.text
        return dict(r.json())

    return _crear


@pytest.fixture
def leer(api: TestClient, cabeceras: Cabeceras) -> Callable[..., Any]:
    def _leer(ruta: str, rol: str = "coordinador") -> Any:
        r = api.get(ruta, headers=cabeceras(rol))
        assert r.status_code == 200, r.text
        return r.json()

    return _leer


# --- situación de la cuenta ---------------------------------------------------------------------------


def test_las_cuatro_situaciones(
    crear: Escribir,
    leer: Callable[..., Any],
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    cuenta_imile: uuid.UUID,
) -> None:
    def _situacion(cuenta: uuid.UUID) -> str:
        return str(leer(_de_cuenta(cuenta))["situacion"])

    assert (_situacion(cuenta_directo), _situacion(cuenta_imile)) == ("SIN_GENERAL", "ALIADO_SIN_TARIFA")
    crear(GENERAL, 0)
    assert (_situacion(cuenta_directo), _situacion(cuenta_imile)) == ("USA_GENERAL", "ALIADO_SIN_TARIFA")
    # Una programada todavía no cambia la situación.
    crear(_de_cuenta(cuenta_directo), 3)
    crear(_de_cuenta(cuenta_imile), 0)
    assert (_situacion(cuenta_directo), _situacion(cuenta_imile)) == ("USA_GENERAL", "CON_TARIFA")


def test_envios_sin_tarifa_de_la_cuenta(
    leer: Callable[..., Any], sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    """Los anulados y los que ya salieron en una lista confirmada no están por resolver (ADR-040 §7)."""

    def _cuantos() -> int:
        sesion_lucg.commit()
        return int(leer(_de_cuenta(cuenta_directo))["envios_sin_tarifa"])

    crear_envio(sesion_lucg, actores, crear_cuenta(sesion_lucg, tipo="DIRECTO"))
    _, anulado, cobrado, devuelto = (
        crear_envio(sesion_lucg, actores, cuenta_directo).envio_id for _ in range(4)
    )
    assert _cuantos() == 4

    registrar_evento(sesion_lucg, de_usuario(actores, TipoEvento.ANULADO, envio_id=anulado))
    assert _cuantos() == 3
    lista = sesion_lucg.execute(
        text(SQL_LISTA), {"c": cuenta_directo, "per": "2026-01", "u": actores["coordinador"]}
    ).scalar_one()
    for envio, clase in ((cobrado, "FACTURABLE"), (devuelto, "DEVUELTO")):
        renglon = {"l": lista, "c": cuenta_directo, "e": envio, "clase": clase, "valor": None}
        sesion_lucg.execute(text(SQL_RENGLON), renglon)
    assert _cuantos() == 2  # el de la fila DEVUELTO ya no está devuelto: se puede resolver


def test_panel_de_la_cuenta(
    crear: Escribir, leer: Callable[..., Any], sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    crear_tarifa_cuenta(
        sesion_lucg,
        cuenta_directo,
        hoy_bogota() - timedelta(days=9),
        VALORES,
        vigente_hasta=hoy_bogota() - timedelta(days=1),
    )
    sesion_lucg.commit()
    general = crear(GENERAL, 0)
    vigente = crear(_de_cuenta(cuenta_directo), 0, [{"municipio_codigo": TURBO, "base": 7000}], base=2000)
    programada = crear(_de_cuenta(cuenta_directo), 4, base=3000)

    panel = leer(_de_cuenta(cuenta_directo))

    assert [(t["estado"], t["vigente_desde"], t["vigente_hasta"], t["base"]) for t in panel["historial"]] == [
        ("PROGRAMADA", _dia(4), None, 3000),
        ("VIGENTE", _dia(0), _dia(3), 2000),
        ("CERRADA", _dia(-9), _dia(-1), 1000),
    ]
    assert [t["excepciones"] for t in panel["historial"]] == [0, 1, 0]
    assert [t["corregida_en"] for t in panel["historial"]] == [None] * 3
    assert [t["id"] for t in panel["historial"][:2]] == [programada["id"], vigente["id"]]
    assert general["id"] not in [t["id"] for t in panel["historial"]]
    assert panel["vigente"] == vigente | {"vigente_hasta": _dia(3)}
    assert panel["fecha_minima"] == {"fecha": _dia(5), "razon": "CON_PROGRAMADA"}
    assert panel["cuentas_que_la_usan"] is None


def test_la_correccion_mas_reciente_sale_en_el_historial(
    crear: Escribir,
    leer: Callable[..., Any],
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    tarifa = crear(_de_cuenta(cuenta_directo), 0, base=30000)
    _corregir(sesion_lucg, actores, tarifa["id"], cuenta_directo, base=3000)

    (fila,) = leer(_de_cuenta(cuenta_directo))["historial"]
    corregida, creada = leer(f"/api/v1/tarifas/{tarifa['id']}")["revisiones"]

    assert (fila["base"], fila["corregida_en"]) == (3000, corregida["creado_en"])
    assert (creada["tipo"], creada["cambios"]) == ("CREADA", [])
    assert (corregida["tipo"], corregida["motivo"]) == ("CORREGIDA", "Valor mal digitado")
    assert corregida["envios_cambiados"] == 42
    (cambio,) = corregida["cambios"]
    assert cambio["valores"] == [{"campo": "BASE", "antes": 30000, "despues": 3000}]


def _corregir(s: Session, actores: Actores, tarifa: str, cuenta: uuid.UUID, base: int) -> None:
    """Una corrección escrita a mano: la ruta es del plan 08."""
    revision = s.execute(
        text(
            "insert into app.tarifa_revisiones (tarifa_id, cuenta_id, numero, tipo, motivo, envios_cambiados,"
            " creado_por) values (:t, :c, 2, 'CORREGIDA', 'Valor mal digitado', 42, :u) returning id"
        ),
        {"t": tarifa, "c": cuenta, "u": actores["superadministrador"]},
    ).scalar_one()
    s.execute(
        text(
            "insert into app.tarifa_valores (revision_id, cuenta_id, base, kilos_incluidos, kilo_adicional,"
            " bulto_adicional, devolucion) values (:r, :c, :base, 2, 100, 50, 300)"
        ),
        {"r": revision, "c": cuenta, "base": base},
    )
    s.execute(text("update app.tarifas_cuenta set revision_actual = 2 where id = :t"), {"t": tarifa})
    s.commit()


@pytest.mark.parametrize(
    ("altas", "fecha", "razon"),
    [([], 0, "PRIMERA"), ([0], 1, "SIGUIENTE"), ([0, 5], 6, "CON_PROGRAMADA")],
)
@pytest.mark.parametrize("general", [False, True], ids=["cuenta", "general"])
def test_fecha_minima_del_panel(
    crear: Escribir,
    leer: Callable[..., Any],
    cuenta_directo: uuid.UUID,
    general: bool,
    altas: list[int],
    fecha: int,
    razon: str,
) -> None:
    ruta = GENERAL if general else _de_cuenta(cuenta_directo)
    for desde in altas:
        crear(ruta, desde)

    assert leer(ruta)["fecha_minima"] == {"fecha": _dia(fecha), "razon": razon}


# --- la general -----------------------------------------------------------------------------------------


def test_panel_de_la_general_y_cuantas_cuentas_la_usan(
    crear: Escribir, leer: Callable[..., Any], sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    vacio = leer(GENERAL)
    assert (vacio["situacion"], vacio["vigente"], vacio["historial"]) == ("SIN_GENERAL", None, [])
    assert vacio["envios_sin_tarifa"] is None

    creada = crear(GENERAL, 0)
    crear(_de_cuenta(cuenta_directo), 0)
    antes = leer(GENERAL)
    for tipo in ("TIENDA", "OCASIONAL", "ALIADO"):
        crear_cuenta(sesion_lucg, tipo=tipo)
    poner_estado_cuenta(sesion_lucg, crear_cuenta(sesion_lucg, tipo="DIRECTO"), "INACTIVA")
    con_programada = crear_cuenta(sesion_lucg, tipo="DIRECTO")
    sesion_lucg.commit()
    crear(_de_cuenta(con_programada), 2)
    despues = leer(GENERAL)

    assert creada["cuenta_id"] is None
    assert (antes["situacion"], antes["vigente"]) == ("CON_TARIFA", creada)
    assert [t["id"] for t in antes["historial"]] == [creada["id"]]
    assert despues["cuentas_que_la_usan"] == antes["cuentas_que_la_usan"] + 3


def test_reenviar_el_alta_de_la_general_no_crea_otra(
    api: TestClient, cabeceras: Cabeceras, leer: Callable[..., Any]
) -> None:
    h = cabeceras("superadministrador")

    primera, segunda = (api.post(GENERAL, headers=h, json=_cuerpo(0)) for _ in range(2))

    assert (primera.status_code, segunda.status_code) == (201, 201), segunda.text
    assert segunda.json() == primera.json()
    assert len(leer(GENERAL)["historial"]) == 1


def test_sin_cuenta_en_la_ruta_no_se_crea_una_general(
    api: TestClient, cabeceras: Cabeceras, leer: Callable[..., Any]
) -> None:
    """T-5.1-15."""
    for cuenta in ("", "null", "undefined", "general"):
        r = api.post(
            f"/api/v1/cuentas/{cuenta}/tarifas", headers=cabeceras("superadministrador"), json=_cuerpo(0)
        )
        assert r.status_code in (404, 405, 422), (cuenta, r.text)
    assert leer(GENERAL)["historial"] == []


@pytest.mark.parametrize("rol", ["coordinador", "bodega", "repartidor"])
def test_solo_el_superadministrador_escribe(
    api: TestClient, cabeceras: Cabeceras, crear: Escribir, leer: Callable[..., Any], rol: str
) -> None:
    programada = crear(GENERAL, 3)

    alta = api.post(GENERAL, headers=cabeceras(rol), json=_cuerpo(9))
    edicion = api.patch(f"/api/v1/tarifas/{programada['id']}", headers=cabeceras(rol), json=_edicion(1, 4))

    assert (alta.status_code, edicion.status_code) == (403, 403)
    assert [t["vigente_desde"] for t in leer(GENERAL)["historial"]] == [_dia(3)]


@pytest.mark.parametrize("ruta", [GENERAL, "/api/v1/tarifas/destinos"])
def test_bodega_no_lee(api: TestClient, cabeceras: Cabeceras, ruta: str) -> None:
    assert api.get(ruta, headers=cabeceras("bodega")).status_code == 403


# --- detalle y edición ------------------------------------------------------------------------------------


def test_acciones_y_fecha_minima_del_detalle(
    crear: Escribir, leer: Callable[..., Any], sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    ruta = _de_cuenta(cuenta_directo)
    ayer = hoy_bogota() - timedelta(days=1)
    cerrada = crear_tarifa_cuenta(sesion_lucg, cuenta_directo, ayer, VALORES, vigente_hasta=ayer)
    sesion_lucg.commit()
    vigente, programada = crear(ruta, 0)["id"], crear(ruta, 5)["id"]

    esperado = {
        str(cerrada): (["CORREGIR"], None),
        vigente: (["CORREGIR"], None),
        programada: (["EDITAR"], {"fecha": _dia(1), "razon": "SIGUIENTE"}),
    }
    for tarifa, (acciones, minima) in esperado.items():
        detalle = leer(f"/api/v1/tarifas/{tarifa}", "superadministrador")
        assert (detalle["acciones_permitidas"], detalle["fecha_minima"]) == (acciones, minima)
        assert leer(f"/api/v1/tarifas/{tarifa}")["acciones_permitidas"] == []
    assert leer(ruta)["fecha_minima"] == {"fecha": _dia(6), "razon": "CON_PROGRAMADA"}


def test_editar_deja_en_el_detalle_cada_valor_anterior_y_nuevo(
    api: TestClient,
    cabeceras: Cabeceras,
    crear: Escribir,
    leer: Callable[..., Any],
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    zona = str(crear_zona(sesion_lucg, APARTADO))
    sesion_lucg.commit()
    turbo = VALORES | {"municipio_codigo": TURBO, "base": 7000}
    carepa = VALORES | {"municipio_codigo": "05147"}
    por_zona = VALORES | {"municipio_codigo": APARTADO, "zona_id": zona}
    creada = crear(_de_cuenta(cuenta_directo), 3, [turbo, carepa])
    ruta = f"/api/v1/tarifas/{creada['id']}"
    h = cabeceras("superadministrador")
    cambios = _edicion(1, 5, [turbo | {"base": 7500}, por_zona], devolucion=None)

    editada, reenvio = (api.patch(ruta, headers=h, json=cambios) for _ in range(2))

    assert (editada.status_code, reenvio.status_code) == (200, 200), editada.text
    assert editada.json() == reenvio.json()
    assert (editada.json()["vigente_desde"], editada.json()["revision_actual"]) == (_dia(5), 2)
    detalle = leer(ruta)
    nombre = text("select nombre from app.cuentas where id = :c")
    assert detalle["cuenta_nombre"] == sesion_lucg.execute(nombre, {"c": cuenta_directo}).scalar_one()
    segunda, primera = detalle["revisiones"]
    autor = text("select nombre from app.usuarios where id = :u")
    assert segunda["autor"] == sesion_lucg.execute(autor, {"u": actores["superadministrador"]}).scalar_one()
    assert (primera["tipo"], primera["vigente_desde"], primera["cambios"]) == ("CREADA", None, [])
    assert (segunda["numero"], segunda["tipo"], segunda["motivo"]) == (2, "EDITADA", None)
    assert segunda["vigente_desde"] == {"antes": _dia(3), "despues": _dia(5)}
    assert [(c["municipio"], c["zona"] is not None, c["tipo"]) for c in segunda["cambios"]] == [
        (None, False, "CAMBIADO"),
        ("APARTADÓ", True, "NUEVO"),
        ("CAREPA", False, "QUITADO"),
        ("TURBO", False, "CAMBIADO"),
    ]
    todos, nuevo, quitado, de_turbo = (c["valores"] for c in segunda["cambios"])
    assert todos == [{"campo": "DEVOLUCION", "antes": 300, "despues": None}]
    assert de_turbo == [{"campo": "BASE", "antes": 7000, "despues": 7500}]
    assert nuevo[0] == {"campo": "BASE", "antes": None, "despues": 1000}
    assert quitado[0] == {"campo": "BASE", "antes": 1000, "despues": None}
    assert (len(nuevo), len(quitado)) == (5, 5)


def test_editar_solo_los_valores_no_anota_la_fecha(
    api: TestClient, cabeceras: Cabeceras, crear: Escribir, leer: Callable[..., Any]
) -> None:
    ruta = f"/api/v1/tarifas/{crear(GENERAL, 3)['id']}"

    r = api.patch(ruta, headers=cabeceras("superadministrador"), json=_edicion(1, 3, base=1500))

    assert r.status_code == 200, r.text
    detalle = leer(ruta)
    assert (detalle["cuenta_id"], detalle["cuenta_nombre"]) == (None, None)
    assert detalle["revisiones"][0]["vigente_desde"] is None


def test_editar_una_vigente_409_y_una_que_no_existe_404(
    api: TestClient, cabeceras: Cabeceras, crear: Escribir
) -> None:
    vigente = crear(GENERAL, 0)["id"]
    h = cabeceras("superadministrador")

    una = api.patch(f"/api/v1/tarifas/{vigente}", headers=h, json=_edicion(1, 5))
    otra = api.patch(f"/api/v1/tarifas/{uuid.uuid4()}", headers=h, json=_edicion(1, 5))

    assert (una.status_code, una.json()["title"]) == (409, "TARIFA_NO_EDITABLE"), una.text
    assert (otra.status_code, otra.json()["title"]) == (404, "TARIFA_CUENTA_NO_ENCONTRADA"), otra.text


def test_editar_exige_la_revision_vista_y_la_compara(
    api: TestClient,
    cabeceras: Cabeceras,
    crear: Escribir,
    leer: Callable[..., Any],
    cuenta_directo: uuid.UUID,
) -> None:
    ruta = f"/api/v1/tarifas/{crear(_de_cuenta(cuenta_directo), 3)['id']}"

    def editar(cuerpo: dict[str, Any]) -> Any:
        return api.patch(ruta, headers=cabeceras("superadministrador"), json=cuerpo)

    assert editar(_cuerpo(3)).status_code == 422
    assert editar(_edicion(1, 3, base=1500)).status_code == 200
    tarde = editar(_edicion(1, 3, base=1700))
    assert (tarde.status_code, tarde.json()["title"]) == (409, "TARIFA_CAMBIO"), tarde.text
    assert leer(ruta)["valores"]["base"] == 1500


# --- destinos ---------------------------------------------------------------------------------------------


def test_destinos_ofrece_zonas_solo_si_hay_varias(leer: Callable[..., Any], sesion_lucg: Session) -> None:
    def _de(municipio: str) -> list[str | None]:
        destinos = leer("/api/v1/tarifas/destinos")
        return [d["zona_id"] for d in destinos if d["municipio_codigo"] == municipio]

    sembrada = zona_de_municipio(sesion_lucg)
    assert (_de(APARTADO), _de(TURBO)) == ([None], [None])

    nueva = crear_zona(sesion_lucg, APARTADO)
    sesion_lucg.commit()

    assert _de(APARTADO)[0] is None
    assert set(_de(APARTADO)[1:]) == {str(sembrada), str(nueva)}
    assert _de(TURBO) == [None]
    municipios = text("select count(*) from app.municipios where activo")
    destinos = leer("/api/v1/tarifas/destinos")
    assert len(destinos) == sesion_lucg.execute(municipios).scalar_one() + 2
    nombres = [d["municipio"] for d in destinos]
    assert nombres.count("APARTADÓ") == 3

    sesion_lucg.execute(text("update app.zonas set activo = false where id = :z"), {"z": nueva})
    sesion_lucg.commit()
    assert _de(APARTADO) == [None]
