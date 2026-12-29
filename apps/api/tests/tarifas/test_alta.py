"""Primera tarifa de una cuenta: rutas, candados y lo que se guarda (D-08, D-16, ADR-040 §3 y §8).

Montos ficticios.
"""

import uuid
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, event, text
from sqlalchemy.orm import Session

from app.modules.envios.plazos import BOGOTA
from app.modules.tarifas import precios
from tests.bodega.conftest import Cabeceras
from tests.fabricas import apartar_tarifa_general, crear_tarifa_cuenta
from tests.fabricas_bodega import APARTADO, crear_zona
from tests.inventario.conftest import error_dominio

_NADIE = "00000000-0000-4000-8000-000000000999"
TURBO = "05837"


def _hoy() -> date:
    return datetime.now(BOGOTA).date()


def _cuerpo(desde: date | None = None, **cambios: Any) -> dict[str, Any]:
    return {
        "vigente_desde": (desde or _hoy()).isoformat(),
        "valores": {
            "base": 1111,
            "kilos_incluidos": 2,
            "kilo_adicional": 222,
            "bulto_adicional": 0,
            "devolucion": 333,
        },
        "excepciones": [{"municipio_codigo": TURBO, "base": 4444, "devolucion": 0}],
    } | cambios


def _ruta(cuenta: uuid.UUID | str) -> str:
    return f"/api/v1/cuentas/{cuenta}/tarifas"


def _crear(api: TestClient, cabeceras: Cabeceras, cuenta: uuid.UUID, **cambios: Any) -> Any:
    return api.post(_ruta(cuenta), headers=cabeceras("superadministrador"), json=_cuerpo(**cambios))


def _guardado(s: Session, cuenta: uuid.UUID) -> tuple[int, int, int, int]:
    """Tarifas, revisiones, valores y auditorías de tarifa de la cuenta."""
    fila = s.execute(
        text(
            "select (select count(*) from app.tarifas_cuenta where cuenta_id = :c),"
            " (select count(*) from app.tarifa_revisiones where cuenta_id = :c),"
            " (select count(*) from app.tarifa_valores where cuenta_id = :c),"
            " (select count(*) from app.auditoria where accion = 'TARIFA_CREADA'"
            "   and valor_nuevo ->> 'cuenta_id' = cast(:c as text))"
        ),
        {"c": cuenta},
    ).one()
    return tuple(fila)


@pytest.mark.parametrize(("dias", "estado"), [(0, "VIGENTE"), (30, "PROGRAMADA")])
def test_primera_tarifa_desde_hoy_o_desde_una_fecha_futura(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    actores: dict[str, uuid.UUID],
    dias: int,
    estado: str,
) -> None:
    desde = _hoy() + timedelta(days=dias)

    r = _crear(api, cabeceras, cuenta_directo, desde=desde)

    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert (cuerpo["estado"], cuerpo["vigente_desde"], cuerpo["vigente_hasta"]) == (
        estado,
        desde.isoformat(),
        None,
    )
    assert cuerpo["cuenta_id"] == str(cuenta_directo)
    assert (cuerpo["servicio"], cuerpo["servicio_nombre"]) == ("ULTIMA_MILLA", "Última milla")
    assert cuerpo["revision_actual"] == 1
    assert cuerpo["valores"] == {
        "base": 1111,
        "kilos_incluidos": 2,
        "kilo_adicional": 222,
        "bulto_adicional": 0,
        "devolucion": 333,
    }
    # La devolución en 0 es «no se cobra».
    assert cuerpo["excepciones"] == [
        {
            "municipio_codigo": TURBO,
            "municipio": "TURBO",
            "zona_id": None,
            "zona": None,
            "base": 4444,
            "kilos_incluidos": None,
            "kilo_adicional": 0,
            "bulto_adicional": 0,
            "devolucion": None,
        }
    ]
    assert _guardado(sesion_lucg, cuenta_directo) == (1, 1, 2, 1)
    revision = sesion_lucg.execute(
        text("select numero, tipo, creado_por from app.tarifa_revisiones where tarifa_id = :t"),
        {"t": cuerpo["id"]},
    ).one()
    assert tuple(revision) == (1, "CREADA", actores["superadministrador"])
    actor, objeto = sesion_lucg.execute(
        text("select actor_id, objeto from app.auditoria where objeto_id = :t"), {"t": cuerpo["id"]}
    ).one()
    assert (actor, objeto) == (actores["superadministrador"], "tarifa_cuenta")


def test_el_mismo_post_con_la_misma_clave_no_crea_otra_tarifa(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    h = cabeceras("superadministrador")

    primera = api.post(_ruta(cuenta_directo), headers=h, json=_cuerpo())
    reenvio = api.post(_ruta(cuenta_directo), headers=h, json=_cuerpo())

    assert (primera.status_code, reenvio.status_code) == (201, 201), reenvio.text
    assert reenvio.json() == primera.json()
    assert _guardado(sesion_lucg, cuenta_directo)[0] == 1


def test_un_reenvio_que_esperaba_el_candado_devuelve_la_tarifa_ya_creada(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Doble clic: el primer envío termina justo antes de que el segundo obtenga el candado."""
    h = cabeceras("superadministrador")
    excluir = precios.excluir
    primeras: list[Any] = []

    def _llega_segundo(s: Session, cuenta_id: uuid.UUID | None = None) -> None:
        monkeypatch.setattr(precios, "excluir", excluir)
        primeras.append(api.post(_ruta(cuenta_directo), headers=h, json=_cuerpo()))
        excluir(s, cuenta_id)

    monkeypatch.setattr(precios, "excluir", _llega_segundo)

    segunda = api.post(_ruta(cuenta_directo), headers=h, json=_cuerpo())

    assert [primeras[0].status_code, segunda.status_code] == [201, 201], segunda.text
    assert segunda.json() == primeras[0].json()
    assert _guardado(sesion_lucg, cuenta_directo) == (1, 1, 2, 1)


def test_el_coordinador_lee_y_no_crea(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    negado = api.post(_ruta(cuenta_directo), headers=cabeceras("coordinador"), json=_cuerpo())
    assert negado.status_code == 403, negado.text
    assert _guardado(sesion_lucg, cuenta_directo)[0] == 0
    creada = _crear(api, cabeceras, cuenta_directo).json()

    panel = api.get(_ruta(cuenta_directo), headers=cabeceras("coordinador"))
    una = api.get(f"/api/v1/tarifas/{creada['id']}", headers=cabeceras("coordinador"))

    assert (panel.status_code, una.status_code) == (200, 200), panel.text
    assert panel.json()["vigente"] == creada
    assert {k: una.json()[k] for k in creada} == creada


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_bodega_y_repartidor_no_ven_tarifas(
    api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID, rol: str
) -> None:
    assert api.get(_ruta(cuenta_directo), headers=cabeceras(rol)).status_code == 403


def test_cuenta_o_tarifa_inexistente_404(api: TestClient, cabeceras: Cabeceras) -> None:
    h = cabeceras("superadministrador")

    alta = api.post(_ruta(_NADIE), headers=h, json=_cuerpo())
    lista = api.get(_ruta(_NADIE), headers=h)
    una = api.get(f"/api/v1/tarifas/{_NADIE}", headers=h)

    assert (alta.status_code, alta.json()["title"]) == (404, "CUENTA_NO_ENCONTRADA"), alta.text
    assert (lista.status_code, lista.json()["title"]) == (404, "CUENTA_NO_ENCONTRADA"), lista.text
    assert (una.status_code, una.json()["title"]) == (404, "TARIFA_CUENTA_NO_ENCONTRADA"), una.text


def test_la_segunda_tarifa_empieza_desde_manana(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    manana = _hoy() + timedelta(days=1)
    assert _crear(api, cabeceras, cuenta_directo).status_code == 201

    hoy = _crear(api, cabeceras, cuenta_directo)
    assert (hoy.status_code, hoy.json()["title"]) == (422, "TARIFA_RETROACTIVA"), hoy.text
    assert hoy.json()["extra"]["fecha_minima"] == manana.isoformat()
    assert _guardado(sesion_lucg, cuenta_directo) == (1, 1, 2, 1)

    segunda = _crear(api, cabeceras, cuenta_directo, desde=manana)
    assert (segunda.status_code, segunda.json()["estado"]) == (201, "PROGRAMADA"), segunda.text
    assert _guardado(sesion_lucg, cuenta_directo) == (2, 2, 4, 2)


def test_una_tarifa_no_empieza_en_el_pasado(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    r = _crear(api, cabeceras, cuenta_directo, desde=_hoy() - timedelta(days=1))

    assert (r.status_code, r.json()["title"]) == (422, "TARIFA_RETROACTIVA"), r.text
    assert _guardado(sesion_lucg, cuenta_directo) == (0, 0, 0, 0)


_GENERAL = {"base": 1111}


def test_una_tarifa_cerrada_sin_excepciones(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    ayer = _hoy() - timedelta(days=1)
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, ayer, _GENERAL, vigente_hasta=ayer)
    sesion_lucg.commit()

    r = api.get(_ruta(cuenta_directo), headers=cabeceras("coordinador"))

    assert [(t["estado"], t["excepciones"]) for t in r.json()["historial"]] == [("CERRADA", 0)], r.text
    assert r.json()["vigente"] is None


def test_alta_sin_excepciones(api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID) -> None:
    r = _crear(api, cabeceras, cuenta_directo, excepciones=[])

    assert (r.status_code, r.json()["excepciones"]) == (201, []), r.text


@pytest.mark.parametrize(
    "cambios",
    [
        pytest.param({"valores": {"base": 0}}, id="base-cero"),
        pytest.param({"valores": {"base": 1_000_000_001}}, id="base-enorme"),
        pytest.param({"valores": {"base": "1111"}}, id="monto-como-texto"),
        pytest.param({"valores": {"base": 1111.0}}, id="monto-decimal"),
        pytest.param({"valores": {"base": True}}, id="monto-booleano"),
        pytest.param({"valores": _GENERAL | {"bulto_adicional": -1}}, id="bulto-negativo"),
        pytest.param({"valores": _GENERAL | {"devolucion": 1_000_000_001}}, id="devolucion-enorme"),
        pytest.param({"valores": _GENERAL | {"kilos_incluidos": 1_001}}, id="kilos-de-mas"),
        pytest.param({"valores": _GENERAL | {"kilo_adicional": 5}}, id="kilo-sin-incluidos"),
        pytest.param({"valores": _GENERAL | {"recargo": 1}}, id="campo-de-mas"),
        pytest.param({"cuenta_id": _NADIE}, id="campo-de-mas-en-la-raiz"),
        pytest.param({"vigente_desde": "9999-12-31"}, id="fecha-enorme"),
        pytest.param({"excepciones": [_GENERAL]}, id="excepcion-sin-municipio"),
        pytest.param({"excepciones": [_GENERAL | {"municipio_codigo": TURBO}] * 2}, id="excepcion-repetida"),
        pytest.param(
            {"excepciones": [_GENERAL | {"municipio_codigo": TURBO}] * 201}, id="demasiadas-excepciones"
        ),
    ],
)
def test_valores_fuera_de_rango_422(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    cambios: dict[str, Any],
) -> None:
    r = _crear(api, cabeceras, cuenta_directo, **cambios)

    assert r.status_code == 422, r.text
    assert _guardado(sesion_lucg, cuenta_directo)[0] == 0


def test_excepcion_por_zona_del_municipio(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    zona = crear_zona(sesion_lucg, APARTADO)
    por_zona = _GENERAL | {"municipio_codigo": APARTADO, "zona_id": str(zona)}
    por_municipio = _GENERAL | {"municipio_codigo": APARTADO}

    r = _crear(api, cabeceras, cuenta_directo, excepciones=[por_zona, por_municipio])

    assert r.status_code == 201, r.text
    assert [e["zona_id"] for e in r.json()["excepciones"]] == [None, str(zona)]


@pytest.mark.parametrize("destino", ["municipio-desconocido", "zona-de-otro-municipio", "zona-desconocida"])
def test_destino_que_no_existe_422(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    destino: str,
) -> None:
    excepcion = {
        "municipio-desconocido": {"municipio_codigo": "99999"},
        "zona-de-otro-municipio": {"municipio_codigo": TURBO, "zona_id": str(zona_activa)},
        "zona-desconocida": {"municipio_codigo": APARTADO, "zona_id": _NADIE},
    }[destino]

    r = _crear(api, cabeceras, cuenta_directo, excepciones=[_GENERAL | excepcion])

    assert (r.status_code, r.json()["title"]) == (422, "TARIFA_DESTINO_INVALIDO"), r.text
    assert _guardado(sesion_lucg, cuenta_directo)[0] == 0


# --- candados -------------------------------------------------------------------------------------


@pytest.fixture
def otra_sesion(engine_lucg: Engine) -> Iterator[Session]:
    """Otra conexión a la base, para tener el candado compartido mientras la prueba escribe."""
    with Session(engine_lucg) as s:
        precios.compartir(s)
        yield s
        s.rollback()


def test_con_el_candado_compartido_tomado_responde_tarifas_ocupadas(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    otra_sesion: Session,
) -> None:
    antes = datetime.now(BOGOTA)

    r = _crear(api, cabeceras, cuenta_directo)

    assert (r.status_code, r.json()["title"]) == (409, "TARIFAS_OCUPADAS"), r.text
    assert 2.5 < (datetime.now(BOGOTA) - antes).total_seconds() < 8
    assert _guardado(sesion_lucg, cuenta_directo) == (0, 0, 0, 0)


def test_el_exclusivo_reintenta_hasta_que_se_libera(
    sesion_lucg: Session, otra_sesion: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    esperas: list[float] = []

    def _liberar(segundos: float) -> None:
        esperas.append(segundos)
        otra_sesion.rollback()

    monkeypatch.setattr(precios.time, "sleep", _liberar)

    precios.excluir(sesion_lucg)

    assert len(esperas) == 1


def test_dos_compartidos_no_se_estorban(sesion_lucg: Session, otra_sesion: Session) -> None:
    precios.compartir(sesion_lucg)


def test_excluir_bloquea_la_cuenta_antes_que_el_candado(
    conexion: Connection, sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    sentencias: list[str] = []

    def _anotar(conn: object, cursor: object, sql: str, *resto: object) -> None:
        sentencias.append(sql)

    event.listen(conexion, "before_cursor_execute", _anotar)
    try:
        precios.excluir(sesion_lucg, cuenta_directo)
    finally:
        event.remove(conexion, "before_cursor_execute", _anotar)

    propias = [s for s in sentencias if "app.cuentas" in s or "advisory" in s]
    assert len(propias) == 2, sentencias
    assert "app.cuentas" in propias[0]
    assert "for key share" in propias[0]
    assert "pg_try_advisory_xact_lock(" in propias[1]


def test_excluir_una_cuenta_que_no_existe_404(sesion_lucg: Session) -> None:
    with error_dominio("CUENTA_NO_ENCONTRADA", 404):
        precios.excluir(sesion_lucg, uuid.UUID(_NADIE))


# --- la fixture -----------------------------------------------------------------------------------


@pytest.fixture
def general_previa(conexion: Connection) -> None:
    with Session(bind=conexion, join_transaction_mode="create_savepoint") as s:
        apartar_tarifa_general(s)  # la base local puede traer una sin fecha final
        crear_tarifa_cuenta(s, None, _hoy() + timedelta(days=4000), _GENERAL)
        s.commit()


def test_la_sesion_empieza_sin_tarifa_general(general_previa: None, sesion_lucg: Session) -> None:
    contar = text("select count(*) from app.tarifas_cuenta where cuenta_id is null")

    assert sesion_lucg.execute(contar).scalar_one() == 0
    sesion_lucg.rollback()
    assert sesion_lucg.execute(contar).scalar_one() == 0
