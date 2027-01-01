"""De la tarifa al precio guardado con el envío (D-01, D-04, D-06, D-07, D-16; ADR-040 §4 a §8).

Montos ficticios.
"""

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, event, text
from sqlalchemy.orm import Session

from app.modules.envios.esquemas import EventoNuevo, EventoRegistrado
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.tarifas import precios
from tests.bodega.conftest import Cabeceras
from tests.envios.conftest import UBICACION, Actores, datos_envio, de_usuario, nuevo_evento
from tests.fabricas import crear_tarifa_cuenta
from tests.fabricas_bodega import APARTADO

TURBO = "05837"
VALORES = {
    "base": 8000,
    "kilos_incluidos": 5,
    "kilo_adicional": 500,
    "bulto_adicional": 2000,
    "devolucion": 3000,
}


def _creacion(actores: Actores) -> EventoNuevo:
    return nuevo_evento(TipoEvento.ENVIO_CREADO, ActorTipo.USUARIO, actor_id=actores["coordinador"])


def _crear(
    s: Session, actores: Actores, cuenta: uuid.UUID, *, bultos: int = 1, **datos: Any
) -> EventoRegistrado:
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    codigos = [f"{guia}-{n}" for n in range(1, bultos + 1)]
    nuevo = datos_envio(cuenta, guia, bultos=codigos, **({"municipio_codigo": APARTADO} | datos))
    return registrar_evento(s, _creacion(actores), envio_nuevo=nuevo)


def _fila(s: Session, envio_id: uuid.UUID) -> dict[str, Any]:
    fila = s.execute(text("select * from app.precios_envio where envio_id = :e"), {"e": envio_id})
    una = fila.mappings().one_or_none()
    assert una is not None, "el envío no tiene fila de precio"
    return dict(una)


def _historial(s: Session, envio_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text("select * from app.precios_envio_historial where envio_id = :e order by creado_en"),
        {"e": envio_id},
    ).mappings()
    return [dict(f) for f in filas]


def _precio(api: TestClient, cabeceras: dict[str, str], envio_id: uuid.UUID | str) -> Any:
    r = api.get(f"/api/v1/envios/{envio_id}", headers=cabeceras)
    assert r.status_code == 200, r.text
    assert "precio" in r.json(), "la respuesta no trae el campo «precio»"
    return r.json()["precio"]


@contextmanager
def _sentencias(conexion: Connection) -> Iterator[list[tuple[str, str]]]:
    """Lo que se ejecuta, en orden: («empieza» | «termina», sentencia)."""
    anotadas: list[tuple[str, str]] = []

    def _antes(conn: object, cursor: object, sql: str, *resto: object) -> None:
        anotadas.append(("empieza", sql))

    def _despues(conn: object, cursor: object, sql: str, *resto: object) -> None:
        anotadas.append(("termina", sql))

    event.listen(conexion, "before_cursor_execute", _antes)
    event.listen(conexion, "after_cursor_execute", _despues)
    try:
        yield anotadas
    finally:
        event.remove(conexion, "before_cursor_execute", _antes)
        event.remove(conexion, "after_cursor_execute", _despues)


# --- el recorrido por la API ------------------------------------------------------------------------


def test_de_la_tarifa_al_precio_del_envio(
    api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    tarifa = api.post(
        f"/api/v1/cuentas/{cuenta_directo}/tarifas",
        headers=cabeceras("superadministrador"),
        json={"vigente_desde": hoy_bogota().isoformat(), "valores": VALORES},
    )
    assert tarifa.status_code == 201, tarifa.text
    creado = api.post(
        "/api/v1/capturas",
        headers=cabeceras("coordinador"),
        json={
            "cuenta_id": str(cuenta_directo),
            "caja_aqui": True,
            "bultos": 1,
            "destinatario": "Destinatario Prueba",
            "telefono": "3000000000",
            "direccion": "Calle 1",
            "municipio": "Apartadó",
        },
    )
    assert creado.status_code == 201, creado.text

    precio = _precio(api, cabeceras("coordinador"), creado.json()["id"])

    assert [h["causa"] for h in precio.pop("historial")] == ["INICIAL"]
    assert precio == {
        "situacion": "CON_PRECIO",
        "motivo": None,
        "acciones_permitidas": [],
        "total": 8000,
        "lineas": [{"concepto": "BASE", "cantidad": 1, "unitario": 8000, "subtotal": 8000}],
        "kilos_incluidos": 5,
        "tarifa": {
            "id": tarifa.json()["id"],
            "general": False,
            "vigente_desde": hoy_bogota().isoformat(),
            "destino": {"municipio": None, "zona": None},
        },
        "aceptado_el": hoy_bogota().isoformat(),
        "provisional": False,
        "sin_peso": True,
        "redondeo": None,
        "devolucion": None,
        "lista": None,
    }


def test_el_desglose_suma_el_total_y_nombra_el_destino(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    turbo = VALORES | {"municipio_codigo": TURBO, "base": 9000}
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES, [turbo])
    r = _crear(sesion_lucg, actores, cuenta_directo, bultos=2, peso_kg=Decimal("7.2"), municipio_codigo=TURBO)
    sesion_lucg.commit()

    precio = _precio(api, cabeceras("coordinador"), r.envio_id)

    assert [(x["concepto"], x["cantidad"], x["unitario"], x["subtotal"]) for x in precio["lineas"]] == [
        ("BASE", 1, 9000, 9000),
        ("KILO_ADICIONAL", 3, 500, 1500),
        ("BULTO_ADICIONAL", 1, 2000, 2000),
    ]
    assert precio["total"] == 12500 == sum(x["subtotal"] for x in precio["lineas"])
    assert precio["tarifa"]["destino"] == {"municipio": "TURBO", "zona": None}
    assert precio["sin_peso"] is False


def test_solo_quien_tiene_tarifas_ver_recibe_el_precio(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_lectura: Callable[..., dict[str, str]],
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES)
    envio = _crear(sesion_lucg, actores, cuenta_directo).envio_id
    de_la_cuenta = cabeceras_lectura(["administrador"], org_tipo="cuenta", org_id=cuenta_directo)
    sesion_lucg.commit()

    for rol in ("superadministrador", "coordinador"):
        assert _precio(api, cabeceras(rol), envio)["total"] == 8000, rol
    for quien in (cabeceras("bodega"), cabeceras("repartidor"), de_la_cuenta):
        assert _precio(api, quien, envio) is None


def test_sin_tarifa_el_envio_se_crea_igual(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    r = _crear(sesion_lucg, actores, cuenta_directo)
    sesion_lucg.commit()

    assert r.envio_creado
    fila = _fila(sesion_lucg, r.envio_id)
    assert (fila["situacion_precio"], fila["total"], fila["tarifa_id"]) == ("SIN_TARIFA", None, None)
    assert fila["fecha_aceptacion"] == hoy_bogota()
    precio = _precio(api, cabeceras("coordinador"), r.envio_id)
    assert (precio["situacion"], precio["motivo"], precio["total"]) == (
        "SIN_TARIFA",
        "SIN_TARIFA_GENERAL",
        None,
    )
    assert (precio["lineas"], precio["tarifa"], precio["sin_peso"]) == ([], None, False)


# --- lo que queda guardado ----------------------------------------------------------------------------


def test_guarda_desglose_servicio_peso_e_historial(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    tarifa = crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES)

    envio = _crear(sesion_lucg, actores, cuenta_directo, bultos=3, peso_kg=Decimal("5.001")).envio_id

    fila = _fila(sesion_lucg, envio)
    esperado = VALORES | {
        "situacion_precio": "CON_PRECIO",
        "motivo": None,
        "fecha_aceptacion": hoy_bogota(),
        "fecha_provisional": False,
        "tarifa_id": tarifa,
        "kilos_adicionales": 1,
        "bultos": 3,
        "bultos_adicionales": 2,
        "peso_kg": Decimal("5.001"),
        "total": 12500,
        "sin_peso": False,
        "asignada_a_mano": False,
    }
    assert {k: fila[k] for k in esperado} == esperado
    (inicial,) = _historial(sesion_lucg, envio)
    assert (inicial["causa"], inicial["antes"], inicial["motivo"]) == ("INICIAL", None, None)
    assert (inicial["actor_id"], inicial["cuenta_id"]) == (actores["coordinador"], cuenta_directo)
    assert (inicial["despues"]["total"], inicial["despues"]["tarifa_id"]) == (12500, str(tarifa))
    revision = text("select id from app.tarifa_revisiones where tarifa_id = :t")
    assert inicial["revision_id"] == sesion_lucg.execute(revision, {"t": tarifa}).scalar_one()
    guardado = sesion_lucg.execute(
        text("select servicio, peso_kg from app.envios where id = :e"), {"e": envio}
    ).one()
    assert tuple(guardado) == ("ULTIMA_MILLA", Decimal("5.001"))
    peso = sesion_lucg.execute(
        text("select anterior, nuevo, origen, actor_id from app.pesos_envio where envio_id = :e"),
        {"e": envio},
    ).one()
    assert tuple(peso) == (None, Decimal("5.001"), "DECLARADO", actores["coordinador"])


def test_sin_peso_no_hay_historial_de_peso(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    envio = _crear(sesion_lucg, actores, cuenta_directo).envio_id

    servicio, peso, pesos = sesion_lucg.execute(
        text(
            "select servicio, peso_kg, (select count(*) from app.pesos_envio where envio_id = e.id)"
            " from app.envios e where id = :e"
        ),
        {"e": envio},
    ).one()
    assert (servicio, peso, pesos) == ("ULTIMA_MILLA", None, 0)


def test_un_aliado_espera_su_llegada(sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID) -> None:
    crear_tarifa_cuenta(sesion_lucg, cuenta_imile, hoy_bogota(), VALORES)

    envio = _crear(sesion_lucg, actores, cuenta_imile).envio_id

    fila = _fila(sesion_lucg, envio)
    assert (fila["situacion_precio"], fila["fecha_aceptacion"]) == ("PRECIO_AL_LLEGAR", None)
    assert _historial(sesion_lucg, envio) == []


def test_sin_municipio_y_con_excepciones_falta_el_destino(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    excepcion = VALORES | {"municipio_codigo": TURBO}
    tarifa = crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES, [excepcion])

    envio = _crear(sesion_lucg, actores, cuenta_directo, municipio_codigo=None).envio_id

    fila = _fila(sesion_lucg, envio)
    assert (fila["situacion_precio"], fila["motivo"]) == ("SIN_TARIFA", "SIN_DESTINO")
    assert (fila["tarifa_id"], fila["valores_id"], fila["total"]) == (tarifa, None, None)


# --- qué tarifa toca (D-05, D-06) -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("propia_desde", "total"),
    [
        pytest.param(0, 8000, id="la-propia"),
        pytest.param(1, 5000, id="la-propia-empieza-manana"),
        pytest.param(None, 5000, id="solo-la-general"),
    ],
)
def test_la_general_solo_si_no_hay_propia_ese_dia(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    propia_desde: int | None,
    total: int,
) -> None:
    crear_tarifa_cuenta(sesion_lucg, None, hoy_bogota(), {"base": 5000})
    if propia_desde is not None:
        crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota() + timedelta(days=propia_desde), VALORES)

    envio = _crear(sesion_lucg, actores, cuenta_directo).envio_id

    assert _fila(sesion_lucg, envio)["total"] == total


def test_la_vigencia_incluye_sus_dos_extremos(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    ayer = hoy_bogota() - timedelta(days=1)
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, ayer, {"base": 1000}, vigente_hasta=ayer)
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES, vigente_hasta=hoy_bogota())

    envio = _crear(sesion_lucg, actores, cuenta_directo).envio_id

    assert _fila(sesion_lucg, envio)["total"] == 8000


# --- transacción, reenvío y candado -----------------------------------------------------------------------


def test_si_el_registro_falla_no_queda_nada(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Falla después de guardar el precio: el envío, el evento y el precio se van juntos (D-07)."""
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES)
    guardar = precios.guardar

    def _guardar_y_fallar(*args: Any, **kwargs: Any) -> None:
        guardar(*args, **kwargs)
        raise RuntimeError("falla de prueba")

    monkeypatch.setattr(precios, "guardar", _guardar_y_fallar)

    with pytest.raises(RuntimeError, match="falla de prueba"):
        _crear(sesion_lucg, actores, cuenta_directo)

    for tabla in ("envios", "eventos", "precios_envio", "precios_envio_historial"):
        cuantas = text(f"select count(*) from app.{tabla} where cuenta_id = :c")  # noqa: S608 (constantes)
        assert sesion_lucg.execute(cuantas, {"c": cuenta_directo}).scalar_one() == 0, tabla


def test_reenviar_el_evento_no_agrega_historial(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES)
    ev, nuevo = _creacion(actores), datos_envio(cuenta_directo, f"GUIA{uuid.uuid4().hex[:10].upper()}")

    primero = registrar_evento(sesion_lucg, ev, envio_nuevo=nuevo)
    antes = _fila(sesion_lucg, primero.envio_id)
    segundo = registrar_evento(sesion_lucg, ev, envio_nuevo=nuevo)

    assert (primero.duplicado, segundo.duplicado) == (False, True)
    assert len(_historial(sesion_lucg, primero.envio_id)) == 1
    assert _fila(sesion_lucg, primero.envio_id) == antes


def test_el_candado_termina_antes_de_leer_la_tarifa(
    conexion: Connection, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    """En READ COMMITTED una sentencia toma su foto antes de esperar: unirlas daría la revisión anterior."""
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES)

    with _sentencias(conexion) as anotadas:
        _crear(sesion_lucg, actores, cuenta_directo)

    candado = [i for i, (_, sql) in enumerate(anotadas) if "pg_advisory_xact_lock_shared" in sql]
    tarifa = [i for i, (_, sql) in enumerate(anotadas) if "app.tarifa" in sql]
    assert [anotadas[i][0] for i in candado] == ["empieza", "termina"]
    assert tarifa, "la creación no leyó la tarifa"
    assert candado[-1] < tarifa[0]


def test_un_evento_sin_efecto_en_el_precio_no_consulta_ni_bloquea(
    conexion: Connection, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    crear_tarifa_cuenta(sesion_lucg, cuenta_directo, hoy_bogota(), VALORES)
    envio = _crear(sesion_lucg, actores, cuenta_directo).envio_id
    antes = _fila(sesion_lucg, envio)
    recepcion = de_usuario(actores, TipoEvento.RECEPCION_ESCANEO, envio_id=envio, ubicacion_id=UBICACION)

    with _sentencias(conexion) as anotadas:
        registrar_evento(sesion_lucg, recepcion)

    # El bloqueo del envío ya trae si su precio espera una fecha: no es una consulta más.
    otras = [sql for _, sql in anotadas if "for update of e" not in sql]
    assert not [sql for sql in otras if "precio" in sql or "app.tarifa" in sql or "lock_shared" in sql]
    assert _fila(sesion_lucg, envio) == antes
