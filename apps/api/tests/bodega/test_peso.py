"""Corregir el peso (D-07, D-10, D-16 de 5.1; S-9; ADR-040 §7, §8 y §12): POST /api/v1/bodega/pesos.

Montos ficticios. Bodega corrige un dato que mueve un valor que no puede ver: ninguna respuesta se lo dice.
"""

import uuid
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.bodega.conftest import Cabeceras
from tests.envios.conftest import UBICACION, Actores, de_usuario
from tests.fabricas import apartar_tarifa_general, crear_tarifa_cuenta
from tests.fabricas_bodega import crear_envio_bultos
from tests.tarifas.test_precios import corregir as corregir_envio
from tests.tarifas.test_precios import en_lista
from tests.tarifas.test_recorrido import _fila as fila_de
from tests.tarifas.test_recorrido import _historial as historial_de
from tests.tarifas.test_recorrido import _sentencias as sentencias

URL = "/api/v1/bodega/pesos"
URL_LECTURAS = "/api/v1/bodega/clasificacion/lecturas"
HORA = "2026-12-29T10:00:00-05:00"
#: Un valor que no aparece por casualidad en una respuesta.
BASE = 7654321
VALORES = {"base": BASE, "kilos_incluidos": 5, "kilo_adicional": 500}
E = EstadoOperativo

Nuevo = Callable[..., uuid.UUID]


@pytest.fixture(autouse=True)
def sin_tarifa_general(sesion_lucg: Session) -> None:
    """El commit solo libera el savepoint: un rollback posterior de la prueba no trae la general de vuelta."""
    apartar_tarifa_general(sesion_lucg)
    sesion_lucg.commit()


@pytest.fixture
def tarifa(sesion_lucg: Session, cuenta_directo: uuid.UUID) -> uuid.UUID:
    return crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES)


@pytest.fixture
def nuevo(sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID) -> Nuevo:
    """Un envío recibido de un bulto, con el peso declarado que se pida."""

    def _nuevo(peso: str | None = "4", cuenta: uuid.UUID | None = None, **datos: Any) -> uuid.UUID:
        declarado = {} if peso is None else {"peso_kg": Decimal(peso)}
        argumentos = {"n": 1, "actores": actores, "datos": declarado} | datos
        e = crear_envio_bultos(sesion_lucg, cuenta or cuenta_directo, **argumentos)
        sesion_lucg.commit()
        return e.envio_id

    return _nuevo


def _corregir(api: TestClient, h: dict[str, str], envio: uuid.UUID, peso: Any) -> Any:
    return api.post(URL, json={"envio_id": str(envio), "peso": peso}, headers=h)


def _bien(r: Any) -> dict[str, Any]:
    assert r.status_code == 200, r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


def _problema(r: Any, status: int, titulo: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["title"] == titulo


def _pesos(s: Session, envio: uuid.UUID) -> list[tuple[Any, ...]]:
    filas = s.execute(
        text(
            "select anterior, nuevo, origen, actor_id from app.pesos_envio where envio_id = :e"
            " order by creado_en"
        ),
        {"e": envio},
    )
    return [tuple(f) for f in filas]


def _foto(s: Session, envio: uuid.UUID) -> dict[str, Any]:
    """Todo lo que una corrección puede tocar, más la cuenta de eventos, que no cambia nunca."""
    uno = {"e": envio}
    return {
        "peso": s.execute(text("select peso_kg from app.envios where id = :e"), uno).scalar_one(),
        "pesos": _pesos(s, envio),
        "precio": fila_de(s, envio),
        "historial": historial_de(s, envio),
        "auditoria": s.execute(
            text("select count(*) from app.auditoria where objeto_id = :e"), uno
        ).scalar_one(),
        "eventos": s.execute(text("select count(*) from app.eventos")).scalar_one(),
    }


# --- el recálculo (D-07, D-10) --------------------------------------------------------------------------


@pytest.mark.usefixtures("tarifa")
def test_corregir_recalcula_con_rastro(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: Actores, nuevo: Nuevo
) -> None:
    s, envio = sesion_lucg, nuevo("4")
    antes = _foto(s, envio)

    d = _bien(_corregir(api, cabeceras("coordinador"), envio, "7,2"))

    assert (d["envio_id"], Decimal(d["peso_kg"])) == (str(envio), Decimal("7.2"))
    assert d["precio"] == {"anterior": BASE, "nuevo": BASE + 1500, "en_lista_confirmada": False}
    ahora = _foto(s, envio)
    assert ahora["peso"] == Decimal("7.200")
    quien = actores["coordinador"]
    assert ahora["pesos"] == [*antes["pesos"], (Decimal("4.000"), Decimal("7.200"), "CORREGIDO", quien)]
    precio = ahora["precio"]
    assert (precio["total"], precio["kilos_adicionales"]) == (BASE + 1500, 3)
    assert precio["peso_kg"] == Decimal("7.200")
    assert [h["causa"] for h in ahora["historial"]] == ["INICIAL", "PESO"]
    cambio = ahora["historial"][-1]
    assert (cambio["antes"]["total"], cambio["despues"]["total"]) == (BASE, BASE + 1500)
    assert (cambio["antes"]["peso_kg"], cambio["despues"]["peso_kg"]) == (4.0, 7.2)
    assert cambio["actor_id"] == quien
    assert ahora["eventos"] == antes["eventos"]


@pytest.mark.usefixtures("tarifa")
def test_queda_en_auditoria(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: Actores, nuevo: Nuevo
) -> None:
    """T-5.1-24."""
    envio = nuevo(None)
    _bien(_corregir(api, cabeceras("bodega"), envio, "4.5"))

    fila = sesion_lucg.execute(
        text(
            "select actor_id, accion, objeto, valor_anterior, valor_nuevo from app.auditoria"
            " where objeto_id = :e"
        ),
        {"e": envio},
    ).one()
    assert tuple(fila) == (
        actores["bodega"],
        "PESO_CORREGIDO",
        "envio",
        {"peso_kg": None},
        {"peso_kg": "4.500"},
    )


@pytest.mark.usefixtures("tarifa")
def test_el_mismo_total_guarda_el_peso_sin_entrada_en_el_historial(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, nuevo: Nuevo
) -> None:
    """Sin peso se cobra el base; con 3 kg también, pero ya no va «sin peso» (D-11)."""
    s, envio = sesion_lucg, nuevo(None)
    assert fila_de(s, envio)["sin_peso"] is True

    d = _bien(_corregir(api, cabeceras("coordinador"), envio, "3"))

    assert d["precio"] == {"anterior": BASE, "nuevo": BASE, "en_lista_confirmada": False}
    fila = fila_de(s, envio)
    assert (fila["sin_peso"], fila["peso_kg"], fila["total"]) == (False, Decimal("3.000"), BASE)
    assert [h["causa"] for h in historial_de(s, envio)] == ["INICIAL"]


def test_recalcula_con_la_tarifa_guardada(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, nuevo: Nuevo, cuenta_directo: uuid.UUID
) -> None:
    """D-07: la primera tarifa propia no cambia un precio ya dado con la general, tampoco al pesar."""
    s = sesion_lucg
    general = crear_tarifa_cuenta(s, None, hoy_bogota(), VALORES)
    envio = nuevo("4")
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), VALORES | {"base": 1000})

    _bien(_corregir(api, cabeceras("bodega"), envio, "5,001"))

    fila = fila_de(s, envio)
    assert (fila["tarifa_id"], fila["total"]) == (general, BASE + 500)


# --- lo que no agrega nada ------------------------------------------------------------------------------


@pytest.mark.usefixtures("tarifa")
@pytest.mark.parametrize("peso", ["4", "4,0", " 4.00 "])
def test_el_mismo_peso_no_agrega_nada(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, nuevo: Nuevo, peso: str
) -> None:
    envio = nuevo("4")
    antes = _foto(sesion_lucg, envio)

    d = _bien(_corregir(api, cabeceras("coordinador"), envio, peso))

    assert d["precio"] == {"anterior": BASE, "nuevo": BASE, "en_lista_confirmada": False}
    assert _foto(sesion_lucg, envio) == antes


@pytest.mark.usefixtures("tarifa")
def test_la_misma_clave_devuelve_la_misma_respuesta(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, nuevo: Nuevo
) -> None:
    envio, h = nuevo("4"), cabeceras("coordinador")
    primera = _bien(_corregir(api, h, envio, "7,2"))
    # Otra corrección en medio: el reenvío no vuelve a poner el peso anterior.
    _bien(_corregir(api, cabeceras("bodega"), envio, "9"))
    antes = _foto(sesion_lucg, envio)

    assert _bien(_corregir(api, h, envio, "7.2")) == primera
    _problema(_corregir(api, h, envio, "8"), 422, "IDEMPOTENCY_KEY_REUTILIZADA")
    assert _foto(sesion_lucg, envio) == antes


@pytest.mark.usefixtures("tarifa")
@pytest.mark.parametrize("peso", ["", "  ", "0", "-1", "4.500", "1000,1", "1e400", "abc", "NaN", "4,1234"])
def test_un_peso_invalido_no_guarda_nada(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, nuevo: Nuevo, peso: str
) -> None:
    envio = nuevo("4")
    antes = _foto(sesion_lucg, envio)
    _problema(_corregir(api, cabeceras("bodega"), envio, peso), 422, "PESO_INVALIDO")
    assert _foto(sesion_lucg, envio) == antes


def test_el_peso_viaja_en_texto_y_la_clave_es_obligatoria(
    api: TestClient, cabeceras: Cabeceras, nuevo: Nuevo
) -> None:
    envio = nuevo("4")
    assert _corregir(api, cabeceras("bodega"), envio, 7.2).status_code == 422
    sin_clave = _corregir(api, cabeceras("bodega", clave=None), envio, "7,2")
    _problema(sin_clave, 400, "IDEMPOTENCY_KEY_REQUERIDA")
    _problema(_corregir(api, cabeceras("bodega"), uuid.uuid4(), "7,2"), 404, "ENVIO_NO_ENCONTRADO")


# --- sin precio todavía ---------------------------------------------------------------------------------


def test_un_aliado_que_no_ha_llegado_toma_despues_el_precio_con_ese_peso(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    nuevo: Nuevo,
    cuenta_imile: uuid.UUID,
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, hoy_bogota(), VALORES)
    envio = nuevo(None, cuenta_imile, estado=E.GUIA_CREADA)

    d = _bien(_corregir(api, cabeceras("coordinador"), envio, "7,2"))

    assert d["precio"] == {"anterior": None, "nuevo": None, "en_lista_confirmada": False}
    assert fila_de(s, envio)["situacion_precio"] == "PRECIO_AL_LLEGAR"
    assert historial_de(s, envio) == []
    recepcion = de_usuario(actores, TipoEvento.RECEPCION_ESCANEO, envio_id=envio, ubicacion_id=UBICACION)
    registrar_evento(s, recepcion)
    fila = fila_de(s, envio)
    assert (fila["total"], fila["peso_kg"], fila["sin_peso"]) == (BASE + 1500, Decimal("7.200"), False)


def test_sin_tarifa_guarda_el_peso(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, nuevo: Nuevo
) -> None:
    s, envio = sesion_lucg, nuevo("4")
    d = _bien(_corregir(api, cabeceras("coordinador"), envio, "7,2"))
    assert d["precio"] == {"anterior": None, "nuevo": None, "en_lista_confirmada": False}
    fila = fila_de(s, envio)
    assert (fila["situacion_precio"], fila["total"], fila["peso_kg"]) == (
        "SIN_TARIFA",
        None,
        Decimal("7.200"),
    )
    assert [h["causa"] for h in historial_de(s, envio)] == ["INICIAL"]


# --- congelado, anulado y roles -------------------------------------------------------------------------


@pytest.mark.usefixtures("tarifa")
def test_en_una_lista_confirmada_cambia_el_peso_y_no_el_precio(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, nuevo: Nuevo, cuenta_directo: uuid.UUID
) -> None:
    """S-9, T-5.1-25."""
    s, envio = sesion_lucg, nuevo("4")
    en_lista(s, envio, cuenta_directo, "FACTURABLE")
    antes = _foto(s, envio)

    d = _bien(_corregir(api, cabeceras("coordinador"), envio, "7,2"))
    assert d["precio"] == {"anterior": BASE, "nuevo": BASE, "en_lista_confirmada": True}
    assert _bien(_corregir(api, cabeceras("bodega"), envio, "8"))["precio"] is None

    ahora = _foto(s, envio)
    assert ahora["peso"] == Decimal("8.000")
    assert len(ahora["pesos"]) == len(antes["pesos"]) + 2
    assert (ahora["precio"], ahora["historial"]) == (antes["precio"], antes["historial"])


@pytest.mark.usefixtures("tarifa")
def test_deshacer_la_devolucion_aplica_el_peso_corregido_mientras_estuvo_congelado(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    nuevo: Nuevo,
    cuenta_directo: uuid.UUID,
) -> None:
    """Un devuelto listado sin valor deja de estar congelado si se deshace la devolución."""
    s, envio = sesion_lucg, nuevo("4")
    corregir_envio(s, actores, envio, estado_destino="DEVUELTO_REMITENTE")
    en_lista(s, envio, cuenta_directo, "DEVUELTO")
    d = _bien(_corregir(api, cabeceras("coordinador"), envio, "7"))
    assert d["precio"] == {"anterior": BASE, "nuevo": BASE, "en_lista_confirmada": True}
    corregir_envio(s, actores, envio, estado_destino="RECIBIDO_BODEGA")
    antes = _foto(s, envio)
    assert antes["precio"]["total"] == BASE + 1000
    assert historial_de(s, envio)[-1]["causa"] == "PESO"

    d = _bien(_corregir(api, cabeceras("coordinador"), envio, "7"))

    assert d["precio"] == {"anterior": BASE + 1000, "nuevo": BASE + 1000, "en_lista_confirmada": False}
    assert _foto(s, envio) == antes


@pytest.mark.usefixtures("tarifa")
def test_un_envio_anulado_no_admite_otro_peso(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, nuevo: Nuevo
) -> None:
    envio = nuevo("4", estado=E.ANULADO)
    antes = _foto(sesion_lucg, envio)
    _problema(_corregir(api, cabeceras("coordinador"), envio, "7,2"), 409, "PESO_NO_CORREGIBLE")
    assert _foto(sesion_lucg, envio) == antes


@pytest.mark.usefixtures("tarifa")
def test_repartidor_y_cuenta_no_corrigen(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_lectura: Callable[..., dict[str, str]],
    nuevo: Nuevo,
    cuenta_directo: uuid.UUID,
) -> None:
    envio = nuevo("4")
    de_la_cuenta = cabeceras_lectura(["administrador"], org_tipo="cuenta", org_id=cuenta_directo)
    for quien in (cabeceras("repartidor"), de_la_cuenta | {"Idempotency-Key": "peso-de-la-cuenta"}):
        assert _corregir(api, quien, envio, "7,2").status_code == 403


@pytest.mark.usefixtures("tarifa")
def test_a_bodega_nada_le_habla_del_precio(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, nuevo: Nuevo
) -> None:
    """T-5.1-23, también si reenvía la clave de quien sí lo ve: la respuesta guardada no se filtra."""
    envio, clave = nuevo("4"), str(uuid.uuid4())
    con_precio = _bien(_corregir(api, cabeceras("coordinador", clave=clave), envio, "7,2"))
    assert con_precio["precio"]["nuevo"] == BASE + 1500

    for r in (
        _corregir(api, cabeceras("bodega", clave=clave), envio, "7,2"),
        _corregir(api, cabeceras("bodega"), envio, "9"),
    ):
        d = _bien(r)
        assert set(d) == {"envio_id", "guia_lucg", "peso_kg", "precio"}
        assert d["guia_lucg"] and d["precio"] is None
        assert "7654" not in r.text.replace(str(envio), "").replace(d["guia_lucg"], "")


@pytest.mark.usefixtures("tarifa")
def test_el_candado_va_despues_del_envio_y_solo_en_su_sentencia(
    api: TestClient, cabeceras: Cabeceras, conexion: Connection, nuevo: Nuevo
) -> None:
    """ADR-040 §8: envío `for update`, después el compartido y solo entonces la fila de precio."""
    envio, h = nuevo("4"), cabeceras("bodega")
    with sentencias(conexion) as anotadas:
        _bien(_corregir(api, h, envio, "7,2"))
    orden = [sql for momento, sql in anotadas if momento == "empieza"]
    bloqueo = next(i for i, x in enumerate(orden) if "app.envios" in x and "for update" in x)
    candado = next(i for i, x in enumerate(orden) if "pg_advisory_xact_lock_shared" in x)
    precio = next(i for i, x in enumerate(orden) if "app.precios_envio" in x)
    assert bloqueo < candado < precio
    assert "from app." not in orden[candado]


# --- la lectura de «Clasificar» -------------------------------------------------------------------------


@pytest.mark.usefixtures("tarifa")
def test_clasificar_lee_el_peso_y_nunca_el_precio(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    conexion: Connection,
) -> None:
    datos = {"peso_kg": Decimal("7.2")}
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=2, actores=actores, datos=datos)
    sesion_lucg.commit()
    cuerpo = {"codigo": e.codigos[0], "hora_dispositivo": HORA}
    h = cabeceras("bodega", clave=None)

    with sentencias(conexion) as anotadas:
        r = api.post(URL_LECTURAS, json=cuerpo, headers=h)

    d = _bien(r)
    assert (Decimal(d["peso_kg"]), d["peso_origen"]) == (Decimal("7.2"), "DECLARADO")
    assert (d["total_bultos"], d["puede_corregir_peso"]) == (2, True)
    assert not any("precio" in k or "tarifa" in k for k in d)
    assert not any("precios_envio" in sql for _, sql in anotadas)

    _bien(_corregir(api, cabeceras("bodega"), e.envio_id, "8"))
    d = _bien(api.post(URL_LECTURAS, json=cuerpo, headers=h))
    assert (Decimal(d["peso_kg"]), d["peso_origen"]) == (Decimal(8), "CORREGIDO")


def test_clasificar_un_envio_sin_peso_y_uno_anulado(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    for estado, puede in ((E.RECIBIDO_BODEGA, True), (E.ANULADO, False)):
        e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores, estado=estado)
        sesion_lucg.commit()
        cuerpo = {"codigo": e.codigos[0], "hora_dispositivo": HORA}
        d = _bien(api.post(URL_LECTURAS, json=cuerpo, headers=cabeceras("bodega", clave=None)))
        assert (d["peso_kg"], d["peso_origen"], d["puede_corregir_peso"]) == (None, None, puede), estado
