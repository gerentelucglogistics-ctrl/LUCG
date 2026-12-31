"""El detalle completo del precio y el peso en `GET /envios/{envio_id}` (D-07, D-10, D-13, D-16, D-18, D-20 de
5.1; UI-SPEC, superficie 6). La consola no calcula nada: todo llega resuelto. Montos ficticios.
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
from app.modules.tarifas import precios
from tests.bodega.conftest import Cabeceras
from tests.envios.conftest import Actores, de_usuario
from tests.fabricas import crear_tarifa_cuenta
from tests.fabricas_bodega import APARTADO, EnvioBultos, crear_envio_bultos, crear_zona
from tests.tarifas.test_precios import en_lista
from tests.tarifas.test_recorrido import _sentencias as sentencias

VALORES = {
    "base": 8000,
    "kilos_incluidos": 5,
    "kilo_adicional": 500,
    "bulto_adicional": 2000,
    "devolucion": 4000,
}
E = EstadoOperativo
Leer = Callable[..., dict[str, Any]]


@pytest.fixture
def leer(api: TestClient, cabeceras: Cabeceras) -> Leer:
    def _leer(envio: uuid.UUID, rol: str = "coordinador", h: dict[str, str] | None = None) -> dict[str, Any]:
        r = api.get(f"/api/v1/envios/{envio}", headers=h or cabeceras(rol))
        assert r.status_code == 200, r.text
        cuerpo: dict[str, Any] = r.json()
        return cuerpo

    return _leer


def _envio(
    s: Session, actores: Actores, cuenta: uuid.UUID, *, n: int = 1, peso: str | None = "4", **kw: Any
) -> EnvioBultos:
    datos = {} if peso is None else {"peso_kg": Decimal(peso)}
    e = crear_envio_bultos(s, cuenta, n=n, actores=actores, datos=datos, **kw)
    s.commit()
    return e


def _pesar(api: TestClient, h: dict[str, str], envio: uuid.UUID, peso: str) -> None:
    r = api.post("/api/v1/bodega/pesos", json={"envio_id": str(envio), "peso": peso}, headers=h)
    assert r.status_code == 200, r.text


def _corregir(s: Session, actores: Actores, e: EnvioBultos, bulto: int, estado: EstadoOperativo) -> None:
    payload = {"motivo": "Prueba del detalle", "estado_destino": estado.value}
    registrar_evento(
        s,
        de_usuario(
            actores, TipoEvento.CORRECCION, envio_id=e.envio_id, bulto_id=e.bultos[bulto], payload=payload
        ),
    )
    s.commit()


def _nombre(s: Session, usuario: uuid.UUID) -> str:
    nombre: str = s.execute(
        text("select nombre from app.usuarios where id = :u"), {"u": usuario}
    ).scalar_one()
    return nombre


# --- historial (D-07) -----------------------------------------------------------------------------------


def test_el_historial_dice_el_peso_que_cambio(
    api: TestClient,
    cabeceras: Cabeceras,
    leer: Leer,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), VALORES)
    envio = _envio(s, actores, cuenta_directo).envio_id
    _pesar(api, cabeceras("bodega"), envio, "7,2")

    peso, inicial = leer(envio)["precio"]["historial"]

    assert peso.pop("creado_en") > inicial.pop("creado_en")
    kilos = peso.pop("peso")
    assert (Decimal(kilos["antes"]), Decimal(kilos["despues"])) == (Decimal(4), Decimal("7.2"))
    assert peso == {
        "causa": "PESO",
        "antes": 8000,
        "despues": 9500,
        "destino": None,
        "devolucion": None,
        "motivo": None,
        "autor": _nombre(s, actores["bodega"]),
    }
    assert (inicial["causa"], inicial["antes"], inicial["despues"]) == ("INICIAL", None, 8000)
    assert (inicial["peso"], inicial["destino"], inicial["devolucion"]) == (None, None, None)


def test_el_historial_dice_el_destino_y_la_devolucion_que_cambiaron(
    leer: Leer, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    """El mismo total con otra devolución también es un cambio de lo que se cobraría (ADR-040 §7)."""
    s = sesion_lucg
    otra = crear_zona(s)
    excepcion = VALORES | {"municipio_codigo": APARTADO, "zona_id": otra, "devolucion": 6000}
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), VALORES, [excepcion])
    envio = _envio(s, actores, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION).envio_id
    payload = {"motivo": "Cambio de zona", "zona_id": str(otra)}
    registrar_evento(s, de_usuario(actores, TipoEvento.CORRECCION, envio_id=envio, payload=payload))
    s.commit()

    cambio = leer(envio)["precio"]["historial"][0]

    assert (cambio["causa"], cambio["antes"], cambio["despues"]) == ("DESTINO", 8000, 8000)
    assert cambio["destino"]["antes"] == {"municipio": None, "zona": None}
    assert cambio["destino"]["despues"]["municipio"] == "APARTADÓ"
    assert cambio["destino"]["despues"]["zona"].startswith("Zona de prueba")
    assert cambio["devolucion"] == {"antes": 4000, "despues": 6000}
    assert cambio["peso"] is None


def test_una_llegada_que_deja_sin_tarifa_y_una_asignacion_con_motivo(
    leer: Leer, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), VALORES)
    envio = _envio(s, actores, cuenta_directo).envio_id
    f = precios.leer(s, envio)
    assert f is not None and f.fecha_aceptacion is not None
    sin_tarifa = precios.Precio("SIN_TARIFA", f.fecha_aceptacion, False, 1, f.peso)
    precios.guardar(s, envio, sin_tarifa, causa="LLEGADA", actor_id=None)
    con_motivo = "Precio acordado antes"
    precios.guardar(s, envio, sin_tarifa, causa="ASIGNACION", motivo=con_motivo, actor_id=None)
    s.commit()

    asignacion, llegada, _ = leer(envio)["precio"]["historial"]

    assert (llegada["causa"], llegada["antes"], llegada["despues"]) == ("LLEGADA", 8000, None)
    assert (llegada["autor"], llegada["destino"], llegada["devolucion"]) == (None, None, None)
    assert (asignacion["motivo"], asignacion["antes"]) == (con_motivo, None)


# --- devolución (D-13, D-20) ----------------------------------------------------------------------------


@pytest.mark.parametrize("valor", [4000, None], ids=["cobrada", "sin-cobro"])
def test_todo_devuelto(
    leer: Leer, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, valor: int | None
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), VALORES | {"devolucion": valor})
    e = _envio(s, actores, cuenta_directo, n=2)
    assert leer(e.envio_id)["precio"]["devolucion"] is None
    _corregir(s, actores, e, 0, E.DEVUELTO_REMITENTE)
    assert leer(e.envio_id)["precio"]["devolucion"] is None  # falta saber del otro bulto

    _corregir(s, actores, e, 1, E.DEVUELTO_REMITENTE)

    caso = "DEVOLUCION_SIN_COBRO" if valor is None else "DEVOLUCION_COBRADA"
    assert leer(e.envio_id)["precio"]["devolucion"] == {"caso": caso, "valor": valor}


def test_parte_entregada_cobra_la_entrega_completa(
    leer: Leer, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), VALORES)
    e = _envio(s, actores, cuenta_directo, n=2)
    _corregir(s, actores, e, 0, E.ENTREGADO)
    _corregir(s, actores, e, 1, E.DEVUELTO_REMITENTE)

    precio = leer(e.envio_id)["precio"]

    assert precio["devolucion"] == {"caso": "ENTREGA_PARCIAL", "valor": None}
    assert precio["total"] == 10000


def test_devuelto_sin_tarifa_no_dice_como_se_cobra(
    leer: Leer, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    e = _envio(sesion_lucg, actores, cuenta_directo)
    _corregir(sesion_lucg, actores, e, 0, E.DEVUELTO_REMITENTE)
    precio = leer(e.envio_id)["precio"]
    assert (precio["situacion"], precio["devolucion"]) == ("SIN_TARIFA", None)


# --- lista confirmada (D-15) ----------------------------------------------------------------------------


def test_en_lista_confirmada(
    leer: Leer, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), VALORES)
    e = _envio(s, actores, cuenta_directo)
    assert leer(e.envio_id)["precio"]["lista"] is None
    en_lista(s, e.envio_id, cuenta_directo, "FACTURABLE")
    s.commit()

    assert leer(e.envio_id)["precio"]["lista"] == {"periodo": "2026-09", "cuenta_id": str(cuenta_directo)}

    # Se cobró la entrega: si después se corrige a devuelto, no se dice que «la entrega no se cobra».
    _corregir(s, actores, e, 0, E.DEVUELTO_REMITENTE)
    precio = leer(e.envio_id)["precio"]
    assert precio["lista"] is not None and precio["devolucion"] is None


def test_un_devuelto_sin_cobro_deja_la_lista_si_cambia_de_estado(
    leer: Leer, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    """La misma regla que congela el precio (`precios.CONGELADO`)."""
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), VALORES | {"devolucion": None})
    e = _envio(s, actores, cuenta_directo)
    _corregir(s, actores, e, 0, E.DEVUELTO_REMITENTE)
    en_lista(s, e.envio_id, cuenta_directo, "DEVUELTO")
    s.commit()
    precio = leer(e.envio_id)["precio"]
    assert precio["lista"] is not None
    assert precio["devolucion"] == {"caso": "DEVOLUCION_SIN_COBRO", "valor": None}

    _corregir(s, actores, e, 0, E.ENTREGADO)
    assert leer(e.envio_id)["precio"]["lista"] is None


# --- redondeo (D-18) ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("peso", "redondeo"),
    [("7.2", ("7.2", "2.2", 3)), ("8", None), ("4", None), (None, None)],
    ids=["redondeado", "exacto", "incluido", "sin-peso"],
)
def test_redondeo(
    leer: Leer,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    peso: str | None,
    redondeo: tuple[str, str, int] | None,
) -> None:
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES)
    envio = _envio(sesion_lucg, actores, cuenta_directo, peso=peso).envio_id

    r = leer(envio)["precio"]["redondeo"]

    if redondeo is None:
        assert r is None
    else:
        assert (Decimal(r["peso_kg"]), Decimal(r["exceso_kg"]), r["cobrados"]) == (
            Decimal(redondeo[0]),
            Decimal(redondeo[1]),
            redondeo[2],
        )


def test_el_redondeo_es_del_peso_cobrado(
    api: TestClient,
    cabeceras: Cabeceras,
    leer: Leer,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    """Pesar después de cobrar cambia el peso del envío, no la explicación de lo que se cobró (S-9)."""
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), VALORES)
    envio = _envio(s, actores, cuenta_directo, peso="7.2").envio_id
    en_lista(s, envio, cuenta_directo, "FACTURABLE")
    s.commit()
    _pesar(api, cabeceras("bodega"), envio, "9,5")

    d = leer(envio)

    assert Decimal(d["peso_kg"]) == Decimal("9.5")
    assert Decimal(d["precio"]["redondeo"]["peso_kg"]) == Decimal("7.2")
    assert d["precio"]["total"] == 9500


# --- peso y servicio, por rol ---------------------------------------------------------------------------


def test_el_personal_ve_peso_y_servicio_y_la_cuenta_no(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_lectura: Callable[..., dict[str, str]],
    leer: Leer,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    envio = _envio(sesion_lucg, actores, cuenta_directo).envio_id
    ultima_milla = {"codigo": "ULTIMA_MILLA", "nombre": "Última milla"}
    for rol, puede in (
        ("superadministrador", True),
        ("coordinador", True),
        ("bodega", True),
        ("repartidor", False),
    ):
        d = leer(envio, rol)
        assert (Decimal(d["peso_kg"]), d["peso_origen"]) == (Decimal(4), "DECLARADO"), rol
        assert (d["servicio"], d["puede_corregir_peso"]) == (ultima_milla, puede), rol

    _pesar(api, cabeceras("bodega"), envio, "4,5")
    assert leer(envio)["peso_origen"] == "CORREGIDO"

    de_la_cuenta = cabeceras_lectura(["administrador"], org_tipo="cuenta", org_id=cuenta_directo)
    d = leer(envio, h=de_la_cuenta)
    assert [d[k] for k in ("peso_kg", "peso_origen", "servicio", "precio")] == [None] * 4
    assert d["puede_corregir_peso"] is False


def test_un_envio_anulado_o_sin_peso(
    leer: Leer, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    envio = _envio(sesion_lucg, actores, cuenta_directo, peso=None, estado=E.ANULADO).envio_id
    d = leer(envio)
    assert (d["peso_kg"], d["peso_origen"], d["puede_corregir_peso"]) == (None, None, False)


def test_sin_tarifas_ver_no_se_consulta_el_precio(
    leer: Leer, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, conexion: Connection
) -> None:
    """T-5.1-23: `precios_envio` cubre también a su historial."""
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES)
    envio = _envio(sesion_lucg, actores, cuenta_directo).envio_id
    for rol, consulta in (("coordinador", True), ("bodega", False), ("repartidor", False)):
        with sentencias(conexion) as anotadas:
            d = leer(envio, rol)
        assert any("precios_envio" in sql for _, sql in anotadas) is consulta, rol
        assert (d["precio"] is not None) is consulta, rol
