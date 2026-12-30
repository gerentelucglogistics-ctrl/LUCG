"""Entradas que daban 500 (fase 3.5.2, D-06): texto que Postgres no acepta y horas fuera de rango.

NUL y sustituto suelto responden 422 `TEXTO_INVALIDO` sin reflejar lo enviado; cualquier otro `DataError` o
`UnicodeEncodeError` sigue en 500 y llega a Sentry.

Una hora que no cabe en UTC o en Bogotá responde 422 y nunca queda guardada: Postgres la escribe y después no
la puede leer, y `app.eventos` es inmutable. Cada caso comprueba que la misma petición con una hora normal da
2xx, para que un 404 o un 409 no pase por bueno.
"""

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import psycopg
import pytest
import sentry_sdk
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, TypeAdapter
from sqlalchemy import text
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from app.core.errors import registrar_manejadores
from app.modules.envios.errores import PayloadInvalido
from app.modules.envios.esquemas import HoraDispositivo
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.pqr import router as router_pqr
from app.modules.recepcion import router as router_recepcion
from app.modules.recepcion.esquemas import RelacionOut
from app.modules.reportes import router_diarios
from tests.devoluciones.ayudas_recibo import JPEG, Consola, consola_de, crear_lote, recibo
from tests.dispositivos.conftest import actores, cabeceras_telefono, principal_de, telefono_registrado
from tests.entregas.conftest import EntregaLista, FabricaEntrega, en_poder, entrega_lista, registrar_salida
from tests.envios.conftest import datos_envio, de_usuario
from tests.fabricas import apartar_tarifa_general, crear_cuenta, crear_tarifa_cuenta, fijar_contexto
from tests.fabricas_bodega import crear_envio_bultos
from tests.fabricas_devoluciones import sembrar_por_devolver
from tests.recepcion.conftest import fila_csv, importar_relacion
from tests.sync.conftest import URL as URL_SYNC
from tests.sync.conftest import (
    contexto,
    contexto_coordinador,
    cuenta_directo,
    enviar,
    hoja_a,
    item_json,
    lote,
    operacion,
    resultados,
)
from tests.vehiculos.conftest import api, cabeceras, sesion_lucg, sesiones_por_rol, vehiculo_a, vehiculo_b

__all__ = [
    "actores",
    "api",
    "cabeceras",
    "cabeceras_telefono",
    "contexto",
    "cuenta_directo",
    "en_poder",
    "entrega_lista",
    "hoja_a",
    "operacion",
    "principal_de",
    "registrar_salida",
    "sesion_lucg",
    "sesiones_por_rol",
    "telefono_registrado",
    "vehiculo_a",
    "vehiculo_b",
]

HORA = "2026-12-11T10:00:00-05:00"
MARCA = "MARCA-SECRETA"
NUL = f"{MARCA}\x00"
SUSTITUTO = f"{MARCA}\ud800"
Cabeceras = Callable[..., dict[str, str]]


def _enviar_json(
    cliente: TestClient, metodo: str, url: str, h: dict[str, str], cuerpo: Any
) -> httpx.Response:
    """Cuerpo con `\\uXXXX` escapado: httpx no puede codificar en UTF-8 un sustituto suelto."""
    cabeceras_json = {**h, "Content-Type": "application/json"}
    return cliente.request(metodo, url, content=json.dumps(cuerpo).encode(), headers=cabeceras_json)


def _texto_invalido(r: httpx.Response) -> None:
    assert r.status_code == 422, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["title"] == "TEXTO_INVALIDO"
    assert MARCA not in r.text


@pytest.fixture
def avisos(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str | None]]:
    """Llamadas a `sentry_sdk.capture_message` como (mensaje, nivel)."""
    registro: list[tuple[str, str | None]] = []

    def _capturar(mensaje: str, level: str | None = None, **_: Any) -> None:
        registro.append((mensaje, level))

    monkeypatch.setattr(sentry_sdk, "capture_message", _capturar)
    return registro


def _de_lote(avisos: list[tuple[str, str | None]]) -> list[tuple[str, str | None]]:
    return [a for a in avisos if a[0].startswith("sync: lote rechazado")]


# --- NUL y sustituto suelto en las rutas reales ----------------------------------------------------------


@pytest.mark.parametrize(
    ("rol", "ruta"),
    [
        ("coordinador", "/api/v1/envios/resolver?ref=MARCA-SECRETA%00"),
        ("superadministrador", "/api/v1/usuarios?rol=MARCA-SECRETA%00"),
        ("coordinador", "/api/v1/bodega/retenidos?motivo=MARCA-SECRETA%00"),
    ],
    ids=["resolver", "usuarios", "retenidos"],
)
def test_nul_en_un_filtro_422(api: TestClient, cabeceras: Cabeceras, rol: str, ruta: str) -> None:
    _texto_invalido(api.get(ruta, headers=cabeceras(rol, clave=None)))


def test_nul_en_hallazgos_de_calidad_422(
    api: TestClient, cabeceras: Cabeceras, cuenta_imile: uuid.UUID
) -> None:
    ruta = f"/api/v1/calidad/hallazgos?cuenta_id={cuenta_imile}&da=MARCA-SECRETA%00"
    _texto_invalido(api.get(ruta, headers=cabeceras("coordinador", clave=None)))


def test_nul_en_aceptacion_legal_422(api: TestClient, cabeceras: Cabeceras) -> None:
    cuerpo = {"texto_codigo": "TEXTO_PRUEBA", "version": NUL}
    r = api.post("/api/v1/aceptaciones-legales", json=cuerpo, headers=cabeceras("coordinador"))
    _texto_invalido(r)


@pytest.mark.parametrize("codigo", [NUL, SUSTITUTO], ids=["nul", "sustituto"])
def test_texto_invalido_en_lectura_de_clasificacion_422(
    api: TestClient, cabeceras: Cabeceras, codigo: str
) -> None:
    cuerpo = {"codigo": codigo, "hora_dispositivo": HORA}
    url = "/api/v1/bodega/clasificacion/lecturas"
    _texto_invalido(_enviar_json(api, "POST", url, cabeceras("bodega", clave=None), cuerpo))


def test_nul_en_bloqueo_422(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cuenta_directo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, estado=EstadoOperativo.RECIBIDO_BODEGA)
    cuerpo = {
        "envio_id": str(e.envio_id),
        "motivo": "RETENIDO_POR_CUENTA",
        "observacion": NUL,
        "hora_dispositivo": HORA,
    }
    _texto_invalido(api.post("/api/v1/bodega/bloqueos", json=cuerpo, headers=cabeceras("bodega")))


def test_nul_al_editar_una_cuenta_422(
    api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    r = api.patch(
        f"/api/v1/cuentas/{cuenta_directo}",
        json={"nombre": NUL},
        headers=cabeceras("superadministrador"),
    )
    _texto_invalido(r)


# --- qué se considera texto inválido (app mínima) --------------------------------------------------------


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")

    a: int = 0


def _app_que_lanza(error: Exception | None = None) -> TestClient:
    app = FastAPI()
    registrar_manejadores(app)

    @app.get("/falla")
    def _falla() -> None:
        assert error is not None
        raise error

    @app.post("/estricto")
    def _estricto(d: _Estricto) -> None:
        return None

    return TestClient(app, raise_server_exceptions=False)


def _de_datos(orig: Exception) -> DataError:
    return DataError("select 1", {}, orig)


@pytest.mark.parametrize(
    "error",
    [
        _de_datos(psycopg.errors.CharacterNotInRepertoire()),
        _de_datos(psycopg.errors.UntranslatableCharacter()),
        _de_datos(psycopg.DataError("PostgreSQL text fields cannot contain NUL (0x00) bytes")),
        UnicodeEncodeError("utf-8", SUSTITUTO, len(MARCA), len(MARCA) + 1, "surrogates not allowed"),
    ],
    ids=["22021", "22P05", "nul-del-cliente", "sustituto"],
)
def test_texto_que_postgres_no_acepta_422(error: Exception) -> None:
    _texto_invalido(_app_que_lanza(error).get("/falla"))


@pytest.mark.parametrize(
    "error",
    [
        _de_datos(psycopg.errors.NumericValueOutOfRange()),
        _de_datos(psycopg.DataError("timestamp too large (after year 10K)")),
        UnicodeEncodeError("latin-1", "€", 0, 1, "ordinal not in range(256)"),
    ],
    ids=["22003", "sin-sqlstate", "latin-1"],
)
def test_otros_errores_de_datos_siguen_en_500(error: Exception) -> None:
    assert _app_que_lanza(error).get("/falla").status_code == 500


def test_clave_extra_con_sustituto_no_es_500() -> None:
    r = _enviar_json(_app_que_lanza(), "POST", "/estricto", {}, {SUSTITUTO: 1})
    assert r.status_code == 422, r.text


# --- aviso de un lote de sync rechazado ------------------------------------------------------------------


@pytest.fixture
def tel_a(telefono_registrado: Callable[[str], dict[str, str]]) -> dict[str, str]:
    return telefono_registrado("repartidor_a")


def _item_de_entrega(lista: EntregaLista, **cambios: Any) -> dict[str, Any]:
    """Ítem ENTREGA válido de todos los bultos, con una foto y el punto GPS."""
    foto = {"id": str(uuid.uuid4()), "clase": "FOTO", "sha256": "a" * 64, "bytes": 2048}
    payload = {
        "envio_id": str(lista.envio_id),
        "bultos": [str(b) for b in lista.bultos],
        "receptor": {
            "tipo": "DESTINATARIO",
            "nombre": "Ana Pérez",
            "documento_tipo": "CC",
            "documento": "1020304050",
        },
        "evidencias": [foto],
        "ubicacion": {"lat": 7.8833, "lon": -76.6333, "precision_m": 12.5, "hora": HORA},
        **cambios,
    }
    return item_json(tipo="ENTREGA", payload=payload)


def test_nul_en_un_lote_422_con_un_aviso(
    api: TestClient,
    tel_a: dict[str, str],
    entrega_lista: FabricaEntrega,
    avisos: list[tuple[str, str | None]],
) -> None:
    lista = entrega_lista()
    _texto_invalido(enviar(api, tel_a, lote([_item_de_entrega(lista, observaciones=NUL)])))
    assert _de_lote(avisos) == [("sync: lote rechazado TEXTO_INVALIDO", "warning")]
    # El mismo ítem sin el NUL entra: lo que rechaza el lote es el texto.
    r = enviar(api, tel_a, lote([_item_de_entrega(lista, observaciones="bien")]))
    assert resultados(r) == [("aceptado", None)]


@pytest.mark.parametrize(
    ("cambios", "tipo"),
    [
        ({"payload": {"x": SUSTITUTO}}, "value_error"),
        ({MARCA: 1}, "extra_forbidden"),
    ],
    ids=["sustituto", "clave-extra"],
)
def test_item_que_tumba_el_lote_avisa_solo_con_los_tipos(
    api: TestClient,
    tel_a: dict[str, str],
    avisos: list[tuple[str, str | None]],
    cambios: dict[str, Any],
    tipo: str,
) -> None:
    cuerpo = lote([{**item_json(uuid.uuid4()), **cambios}])
    h = {**tel_a, "Idempotency-Key": cuerpo["lote_id"]}
    r = _enviar_json(api, "POST", URL_SYNC, h, cuerpo)
    assert r.status_code == 422, r.text
    assert _de_lote(avisos) == [(f"sync: lote rechazado {tipo}", "warning")]


def test_sin_aviso_fuera_de_un_lote_rechazado(
    api: TestClient,
    cabeceras: Cabeceras,
    tel_a: dict[str, str],
    avisos: list[tuple[str, str | None]],
) -> None:
    ruta = "/api/v1/envios/resolver?ref=MARCA-SECRETA%00"
    _texto_invalido(api.get(ruta, headers=cabeceras("coordinador", clave=None)))
    r = enviar(api, tel_a, lote([item_json(uuid.uuid4(), tipo="TIPO_FUTURO")]))
    assert resultados(r) == [("rechazado", "TIPO_NO_ADMITIDO")]
    assert _de_lote(avisos) == []


# --- horas que no caben en UTC o en Bogotá ---------------------------------------------------------------

# Antes de 1 en UTC, después de 9999 en UTC y antes de 1 solo al pasar a Bogotá.
HORAS_EXTREMAS = ["0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-12:00", "0001-01-01T00:00:00+00:00"]
con_horas_extremas = pytest.mark.parametrize(
    "extrema", HORAS_EXTREMAS, ids=["antes-de-utc", "despues-de-utc", "antes-de-bogota"]
)


def _hora_rechazada(r: httpx.Response, campo: str) -> None:
    """422 por la validación de `campo`, no por una regla de negocio que también responda 422."""
    assert r.status_code == 422, r.text
    errores = [(e["loc"][-1], e["msg"]) for e in r.json()["detail"]]
    assert errores == [(campo, "La fecha y hora no son válidas.")]


def _contar(s: Session, tabla: str) -> int:
    return int(s.execute(text(f"select count(*) from app.{tabla}")).scalar_one())  # noqa: S608 (constante)


@con_horas_extremas
def test_hora_extrema_en_lectura_de_clasificacion_422(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    extrema: str,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo)
    url = "/api/v1/bodega/clasificacion/lecturas"
    h = cabeceras("bodega", clave=None)
    cuerpo = {"codigo": e.codigos[0]}
    _hora_rechazada(
        api.post(url, json={**cuerpo, "hora_dispositivo": extrema}, headers=h), "hora_dispositivo"
    )
    r = api.post(url, json={**cuerpo, "hora_dispositivo": HORA}, headers=h)
    assert r.status_code == 200, r.text


@con_horas_extremas
def test_hora_extrema_en_aceptacion_legal_422(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, extrema: str
) -> None:
    codigo = f"TEXTO_{uuid.uuid4().hex[:8].upper()}"
    sesion_lucg.execute(
        text("insert into app.textos_legales (codigo, version, hash_texto) values (:c, 'v1', :h)"),
        {"c": codigo, "h": "c" * 64},
    )
    url = "/api/v1/aceptaciones-legales"
    cuerpo = {"texto_codigo": codigo, "version": "v1"}
    antes = _contar(sesion_lucg, "aceptaciones_legales")
    r = api.post(url, json={**cuerpo, "aceptado_en_dispositivo": extrema}, headers=cabeceras("coordinador"))
    _hora_rechazada(r, "aceptado_en_dispositivo")
    assert _contar(sesion_lucg, "aceptaciones_legales") == antes
    r = api.post(url, json={**cuerpo, "aceptado_en_dispositivo": HORA}, headers=cabeceras("coordinador"))
    assert r.status_code == 201, r.text


@pytest.fixture
def relacion(
    sesion_lucg: Session,
    storage_falso: Any,
    cuenta_directo: uuid.UUID,
    actores: Any,
) -> RelacionOut:
    """Relación ABIERTA con A1 y A2, de un bulto cada uno."""
    return importar_relacion(
        sesion_lucg, actores["coordinador"], cuenta_directo, fila_csv("A1"), fila_csv("A2")
    )


@pytest.fixture
def api_recepcion(
    api: TestClient, sesion_lucg: Session, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """`api` con lo que piden las rutas del acta: reloj fijo, sin cola y sesión de importación."""
    from app.main import app

    async def _sin_cola(_: uuid.UUID) -> bool:
        return True

    def _sesion_sin_transaccion() -> Iterator[Session]:
        try:
            yield sesion_lucg
        finally:
            fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    monkeypatch.setattr(router_recepcion, "encolar_acta", _sin_cola)
    monkeypatch.setattr(router_recepcion, "encolar_notificacion_async", _sin_cola)
    monkeypatch.setattr(router_recepcion, "hora_actual", lambda: datetime(2026, 12, 9, 18, 0, tzinfo=UTC))
    app.dependency_overrides[router_recepcion.sesion_importacion] = _sesion_sin_transaccion
    try:
        yield api
    finally:
        app.dependency_overrides.pop(router_recepcion.sesion_importacion, None)


@con_horas_extremas
def test_hora_extrema_en_lectura_de_recepcion_422(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, relacion: RelacionOut, extrema: str
) -> None:
    url = f"/api/v1/relaciones/{relacion.id}/lecturas"
    antes = _contar(sesion_lucg, "eventos")
    r = api.post(url, json={"codigo": "A1", "hora_dispositivo": extrema}, headers=cabeceras("bodega"))
    _hora_rechazada(r, "hora_dispositivo")
    assert _contar(sesion_lucg, "eventos") == antes
    r = api.post(url, json={"codigo": "A1", "hora_dispositivo": HORA}, headers=cabeceras("bodega"))
    assert r.status_code == 200, r.text
    assert r.json()["resultado"] == "RECIBIDO"


def _datos_captura(hora: str) -> dict[str, Any]:
    return {
        "bultos": 1,
        "destinatario": "Destinatario Prueba",
        "telefono": "3000000000",
        "direccion": "Calle 1",
        "municipio": "Apartadó",
        "hora_dispositivo": hora,
    }


@con_horas_extremas
def test_hora_extrema_en_captura_422(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    storage_falso: Any,
    extrema: str,
) -> None:
    cuerpo = {"cuenta_id": str(cuenta_directo), "caja_aqui": True}
    antes = _contar(sesion_lucg, "envios")
    r = api.post(
        "/api/v1/capturas", json={**cuerpo, **_datos_captura(extrema)}, headers=cabeceras("coordinador")
    )
    _hora_rechazada(r, "hora_dispositivo")
    assert _contar(sesion_lucg, "envios") == antes
    r = api.post(
        "/api/v1/capturas", json={**cuerpo, **_datos_captura(HORA)}, headers=cabeceras("coordinador")
    )
    assert r.status_code == 201, r.text


@con_horas_extremas
def test_hora_extrema_en_sobrante_capturado_422(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, relacion: RelacionOut, extrema: str
) -> None:
    base = f"/api/v1/relaciones/{relacion.id}/sobrantes"
    r = api.post(base, json={"codigo": "AJENO-1"}, headers=cabeceras("bodega"))
    assert r.status_code == 201, r.text
    url = f"{base}/{r.json()['id']}/envio"
    antes = _contar(sesion_lucg, "envios")
    r = api.post(url, json=_datos_captura(extrema), headers=cabeceras("bodega"))
    _hora_rechazada(r, "hora_dispositivo")
    assert _contar(sesion_lucg, "envios") == antes
    r = api.post(url, json=_datos_captura(HORA), headers=cabeceras("bodega"))
    assert r.status_code == 201, r.text


@con_horas_extremas
def test_hora_extrema_en_objecion_de_un_acta_422(
    api_recepcion: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    relacion: RelacionOut,
    extrema: str,
) -> None:
    api = api_recepcion
    lectura = {"codigo": "A1", "hora_dispositivo": HORA}
    r = api.post(f"/api/v1/relaciones/{relacion.id}/lecturas", json=lectura, headers=cabeceras("bodega"))
    assert r.status_code == 200, r.text
    r = api.post(f"/api/v1/relaciones/{relacion.id}/cierres", headers=cabeceras("bodega"))
    assert r.status_code == 201, r.text
    url = f"/api/v1/actas/{r.json()['id']}/objecion"

    def _objetar(hora: str) -> httpx.Response:
        cuerpo = {"recibida_en": hora, "motivo": "Faltan cajas"}
        return api.post(url, json=cuerpo, headers=cabeceras("coordinador"))

    _hora_rechazada(_objetar(extrema), "recibida_en")
    r = _objetar("2026-12-09T12:30:00-05:00")
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "OBJETADA"


@con_horas_extremas
def test_hora_extrema_en_un_item_de_sync_rechaza_el_lote(
    api: TestClient,
    sesion_lucg: Session,
    tel_a: dict[str, str],
    entrega_lista: FabricaEntrega,
    avisos: list[tuple[str, str | None]],
    extrema: str,
) -> None:
    lista = entrega_lista()
    item = _item_de_entrega(lista)
    antes = _contar(sesion_lucg, "eventos")
    r = enviar(api, tel_a, lote([{**item, "hora_dispositivo": extrema}]))
    _hora_rechazada(r, "hora_dispositivo")
    assert _contar(sesion_lucg, "eventos") == antes
    assert _de_lote(avisos) == [("sync: lote rechazado value_error", "warning")]
    assert resultados(enviar(api, tel_a, lote([item]))) == [("aceptado", None)]


@con_horas_extremas
def test_hora_extrema_del_gps_no_rechaza_la_entrega(
    api: TestClient,
    sesion_lucg: Session,
    tel_a: dict[str, str],
    entrega_lista: FabricaEntrega,
    extrema: str,
) -> None:
    """D-04 de 3.3: una ubicación inválida nunca rechaza el ítem; se guarda sin punto."""
    lista = entrega_lista(bultos=1)
    gps = {"lat": 7.8833, "lon": -76.6333, "precision_m": 12.5, "hora": extrema}
    r = enviar(api, tel_a, lote([_item_de_entrega(lista, ubicacion=gps)]))
    assert resultados(r) == [("aceptado", None)]
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    payload, coordenadas = sesion_lucg.execute(
        text(
            "select payload, coordenadas::text from app.eventos"
            " where envio_id = :e and tipo = 'INTENTO_EXITOSO'"
        ),
        {"e": lista.envio_id},
    ).one()
    assert payload["ubicacion_falta"] == "SIN_POSICION" and "ubicacion" not in payload
    assert coordenadas is None


@con_horas_extremas
def test_registrar_evento_no_guarda_una_hora_extrema(
    sesion_lucg: Session, actores: Any, cuenta_directo: uuid.UUID, extrema: str
) -> None:
    """La última barrera de una tabla inmutable: los servicios arman `EventoNuevo` sin pasar por HTTP."""
    hora = datetime.fromisoformat(extrema)
    ev = de_usuario(actores, TipoEvento.ENVIO_CREADO, hora_dispositivo=hora)
    envio = datos_envio(cuenta_directo, f"HORA{uuid.uuid4().hex[:10].upper()}")
    antes = _contar(sesion_lucg, "eventos")
    with pytest.raises(PayloadInvalido):
        registrar_evento(sesion_lucg, ev, envio_nuevo=envio)
    assert _contar(sesion_lucg, "eventos") == antes

    normal = datetime.fromisoformat(HORA)
    registrar_evento(sesion_lucg, ev.model_copy(update={"hora_dispositivo": normal}), envio_nuevo=envio)
    guardada = sesion_lucg.execute(
        text("select hora_dispositivo from app.eventos where id = :i"), {"i": ev.id}
    ).scalar_one()
    assert guardada == normal


def test_la_hora_normal_del_dispositivo_no_se_convierte() -> None:
    """Regla 7: se conserva la hora del dispositivo con su zona (y la huella de los ítems ya guardados)."""
    hora = TypeAdapter(HoraDispositivo).validate_python(HORA)
    assert hora.isoformat() == HORA
    assert hora.utcoffset() == timedelta(hours=-5)


# --- montos que no caben en la columna -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("campo", "motivo"), [("valor_declarado", "VALOR_INVALIDO"), ("recaudo", "RECAUDO_INVALIDO")]
)
@pytest.mark.parametrize("monto", ["1000000000000", "999999999999,999", "9" * 30])
def test_monto_de_captura_que_no_cabe_es_422(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    storage_falso: Any,
    campo: str,
    motivo: str,
    monto: str,
) -> None:
    cuerpo = {"cuenta_id": str(cuenta_directo), "caja_aqui": True, **_datos_captura(HORA)}
    antes = _contar(sesion_lucg, "envios")
    r = api.post("/api/v1/capturas", json={**cuerpo, campo: monto}, headers=cabeceras("coordinador"))
    assert r.status_code == 422, r.text
    assert motivo in r.text
    assert _contar(sesion_lucg, "envios") == antes


def test_el_mayor_monto_de_captura_se_guarda(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    storage_falso: Any,
) -> None:
    cuerpo = {"cuenta_id": str(cuenta_directo), "caja_aqui": True, **_datos_captura(HORA)}
    r = api.post(
        "/api/v1/capturas",
        json={**cuerpo, "valor_declarado": "999999999999,99"},
        headers=cabeceras("coordinador"),
    )
    assert r.status_code == 201, r.text


# --- devoluciones (fase 4.1, R50) -------------------------------------------------------------------------


@pytest.fixture
def devoluciones(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    storage_falso: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Consola]:
    with consola_de(api, cabeceras, sesion_lucg, monkeypatch) as c:
        yield c


def _ahora() -> str:
    return datetime.now(BOGOTA).isoformat()


#: caso → (ruta, estado del lote, cuerpo sin el texto, campo del texto). Sin lote, el estado dice si el envío
#: ya está POR_DEVOLVER (None: sin decidir). `{lote}`, `{envio}`, `{bulto}` y `{cuenta}` son los sembrados.
_CON_TEXTO: dict[str, tuple[str, str | None, dict[str, Any], str]] = {
    "decidir-observacion": ("/envios/{envio}", None, {"motivo_codigo": "OTRO"}, "observacion"),
    "marcar-observacion": ("/marcas", None, {"envios": ["{envio}"], "motivo_codigo": "OTRO"}, "observacion"),
    "cancelar-motivo": ("/envios/{envio}/cancelacion", "POR_DEVOLVER", {}, "motivo"),
    "abrir-referencia": ("/lotes", "POR_DEVOLVER", {"cuenta_id": "{cuenta}"}, "referencia_aliado"),
    "cambiar-referencia": ("/lotes/{lote}/referencia", "CERRADO", {}, "referencia_aliado"),
    "anular-motivo": ("/lotes/{lote}/anulacion", "ABIERTO", {}, "motivo"),
    "leer-codigo": ("/lotes/{lote}/lecturas", "ABIERTO", {"hora_dispositivo": HORA}, "codigo"),
    "salida-transportador": ("/lotes/{lote}/salida", "CERRADO", {"modalidad": "LUCG_ENVIA"}, "transportador"),
    "salida-placa": ("/lotes/{lote}/salida", "CERRADO", {"modalidad": "LUCG_ENVIA"}, "placa"),
    "salida-guia": ("/lotes/{lote}/salida", "CERRADO", {"modalidad": "LUCG_ENVIA"}, "guia_transportador"),
    "recibo-nombre": ("/lotes/{lote}/recibos", "CON_SALIDA", {}, "recibio_nombre"),
    "siniestro-motivo": (
        "/lotes/{lote}/bultos/{bulto}/siniestro",
        "CON_SALIDA",
        {"valor_cobrado": "0"},
        "motivo",
    ),
}


@pytest.mark.parametrize("invalido", ["\x00", "\ud800"], ids=["nul", "sustituto"])
@pytest.mark.parametrize("caso", _CON_TEXTO)
def test_texto_invalido_en_devoluciones_422(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Any,
    cuenta_directo: uuid.UUID,
    devoluciones: Consola,
    caso: str,
    invalido: str,
) -> None:
    ruta, estado, cuerpo, campo = _CON_TEXTO[caso]
    s = sesion_lucg
    if estado in (None, "POR_DEVOLVER"):
        e = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
        if estado is not None:
            sembrar_por_devolver(s, e.envio_id, actores["coordinador"])
        ids = {"envio": e.envio_id, "cuenta": cuenta_directo}
    else:
        lote = crear_lote(s, actores, estado=estado)
        ids = {"lote": lote.id, "bulto": lote.bultos[0]}
        if campo == "recibio_nombre":
            cuerpo = recibo(devoluciones, lote.id, lote.bultos)
    if campo in ("transportador", "placa", "guia_transportador"):
        cuerpo = {**cuerpo, "salida_en": _ahora()}
    url, crudo = "/api/v1/devoluciones" + ruta, json.dumps(cuerpo)
    for nombre, valor in ids.items():
        url, crudo = (x.replace(f"{{{nombre}}}", str(valor)) for x in (url, crudo))
    cuerpo = json.loads(crudo)
    # La placa admite 10 caracteres: el texto tiene que llegar a la base.
    texto = "ABC" if campo == "placa" else f"{MARCA} de prueba"

    h = cabeceras("coordinador")
    _texto_invalido(_enviar_json(api, "POST", url, h, {**cuerpo, campo: texto + invalido}))
    r = _enviar_json(api, "POST", url, cabeceras("coordinador"), {**cuerpo, campo: texto})
    assert 200 <= r.status_code < 300, r.text


@pytest.mark.parametrize("invalido", ["\x00", "\ud800"], ids=["nul", "sustituto"])
def test_texto_invalido_en_la_consulta_de_codigos_422(
    api: TestClient, cabeceras: Cabeceras, invalido: str
) -> None:
    url, h = "/api/v1/devoluciones/consulta", cabeceras("coordinador")
    _texto_invalido(_enviar_json(api, "POST", url, h, {"codigos": [MARCA + invalido]}))
    r = _enviar_json(api, "POST", url, h, {"codigos": [MARCA]})
    assert (r.status_code, r.json()["resultados"][0]["resultado"]) == (200, "NO_ENCONTRADO")


@con_horas_extremas
def test_hora_extrema_en_la_salida_y_la_lectura_del_lote_422(
    sesion_lucg: Session, actores: Any, devoluciones: Consola, extrema: str
) -> None:
    cerrado = crear_lote(sesion_lucg, actores, estado="CERRADO")
    salida = {"modalidad": "LUCG_ENVIA", "salida_en": extrema}
    _hora_rechazada(devoluciones("POST", f"/lotes/{cerrado.id}/salida", salida), "salida_en")
    r = devoluciones("POST", f"/lotes/{cerrado.id}/salida", {**salida, "salida_en": _ahora()})
    assert r.status_code == 200, r.text

    abierto = crear_lote(sesion_lucg, actores, estado="ABIERTO")
    lectura = {"codigo": "X", "hora_dispositivo": extrema}
    _hora_rechazada(devoluciones("POST", f"/lotes/{abierto.id}/lecturas", lectura), "hora_dispositivo")
    r = devoluciones("POST", f"/lotes/{abierto.id}/lecturas", {**lectura, "hora_dispositivo": HORA})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("fecha", ["0001-01-01", "9999-12-31"])
def test_fecha_de_recibo_extrema_422(
    sesion_lucg: Session, actores: Any, devoluciones: Consola, fecha: str
) -> None:
    lote = crear_lote(sesion_lucg, actores)
    cuerpo = recibo(devoluciones, lote.id, lote.bultos)
    antes = _contar(sesion_lucg, "eventos")
    r = devoluciones("POST", f"/lotes/{lote.id}/recibos", {**cuerpo, "fecha_recibo": fecha})
    assert (r.status_code, r.json()["title"]) == (422, "FECHA_RECIBO_INVALIDA")
    assert _contar(sesion_lucg, "eventos") == antes
    assert devoluciones("POST", f"/lotes/{lote.id}/recibos", cuerpo).status_code == 201


_NADIE = str(uuid.UUID(int=0))
_MOTIVO = "Motivo de la prueba"
#: Cada ruta del módulo con un id, y un cuerpo válido (None: sin cuerpo).
_CON_ID: dict[tuple[str, str], Any] = {
    ("GET", "/lotes/{lote_id}"): None,
    ("GET", "/lotes/{lote_id}/faltantes"): None,
    ("GET", "/lotes/{lote_id}/bultos"): None,
    ("GET", "/lotes/{lote_id}/pdf"): None,
    ("GET", "/lotes/{lote_id}/exportacion"): None,
    ("GET", "/lotes/{lote_id}/por-confirmar"): None,
    ("GET", "/recibos/{recibo_id}/acta-firmada"): None,
    ("GET", "/envios/{envio_id}/propuesta"): None,
    ("POST", "/envios/{envio_id}"): {"motivo_codigo": "DANADO"},
    ("POST", "/envios/{envio_id}/cancelacion"): {"motivo": _MOTIVO},
    ("POST", "/lotes/{lote_id}/cierre"): None,
    ("POST", "/lotes/{lote_id}/anulacion"): {"motivo": _MOTIVO},
    ("POST", "/lotes/{lote_id}/referencia"): {"referencia_aliado": "R1"},
    ("POST", "/lotes/{lote_id}/lecturas"): {"codigo": "X", "hora_dispositivo": HORA},
    ("POST", "/lotes/{lote_id}/bultos/{bulto_id}/retiro"): None,
    ("POST", "/lotes/{lote_id}/salida"): {"modalidad": "CUENTA_RECOGE"},
    ("POST", "/lotes/{lote_id}/notificacion"): None,
    ("POST", "/lotes/{lote_id}/acta-firmada"): JPEG,
    ("POST", "/lotes/{lote_id}/recibos"): {
        "archivo_sha256": "a" * 64,
        "archivo_mime": "image/jpeg",
        "recibio_nombre": "Quien recibe",
        "fecha_recibo": "2026-12-01",
        "bultos": [_NADIE],
    },
    ("POST", "/lotes/{lote_id}/bultos/{bulto_id}/siniestro"): {"valor_cobrado": "0", "motivo": _MOTIVO},
}


def test_la_tabla_de_ids_cubre_todas_las_rutas_de_devoluciones() -> None:
    from app.main import app

    base = "/api/v1/devoluciones"
    rutas = {
        (metodo.upper(), ruta.removeprefix(base))
        for ruta, metodos in app.openapi()["paths"].items()
        if ruta.startswith(base) and "{" in ruta
        for metodo in metodos
    }
    assert rutas == set(_CON_ID)


@pytest.mark.parametrize(("metodo", "ruta"), list(_CON_ID), ids=str)
def test_id_inexistente_en_devoluciones_404(devoluciones: Consola, metodo: str, ruta: str) -> None:
    cuerpo = _CON_ID[metodo, ruta]
    url = ruta.format(lote_id=_NADIE, bulto_id=_NADIE, envio_id=_NADIE, recibo_id=_NADIE)
    if isinstance(cuerpo, bytes):
        r = devoluciones(metodo, url, archivo=("acta.jpg", cuerpo, "image/jpeg"))
    else:
        r = devoluciones(metodo, url, cuerpo)
    assert r.status_code == 404, r.text


def test_id_inexistente_en_el_cuerpo_de_devoluciones(
    sesion_lucg: Session, actores: Any, devoluciones: Consola
) -> None:
    assert devoluciones("POST", "/lotes", {"cuenta_id": _NADIE}).status_code == 404
    marcas = devoluciones("POST", "/marcas", {"envios": [_NADIE], "motivo_codigo": "DANADO"})
    assert [e["resultado"] for e in marcas.json()["envios"]] == ["NO_ENCONTRADO"]

    lote = crear_lote(sesion_lucg, actores)
    cuerpo = {**recibo(devoluciones, lote.id, lote.bultos), "bultos": [_NADIE]}
    assert devoluciones("POST", f"/lotes/{lote.id}/recibos", cuerpo).status_code == 404
    siniestro = {"valor_cobrado": "0", "motivo": _MOTIVO}
    r = devoluciones("POST", f"/lotes/{lote.id}/bultos/{_NADIE}/siniestro", siniestro)
    assert r.status_code == 404
    abierto = crear_lote(sesion_lucg, actores, estado="ABIERTO")
    assert devoluciones("POST", f"/lotes/{abierto.id}/bultos/{_NADIE}/retiro").status_code == 404


# --- reportes y facturables (fase 4.2) --------------------------------------------------------------------

_DIARIOS = "/api/v1/reportes/diarios"
_FACTURABLES = "/api/v1/facturables"
_HUELLA = "a" * 64

#: Las rutas de la fase con sus parámetros de ruta.
_RUTAS_4_2: list[tuple[str, str]] = [
    ("GET", _DIARIOS),
    ("GET", f"{_DIARIOS}/cuentas"),
    ("GET", f"{_DIARIOS}/{{reporte_id}}"),
    ("GET", f"{_DIARIOS}/{{reporte_id}}/excel"),
    ("POST", f"{_DIARIOS}/{{reporte_id}}/notificacion"),
    ("GET", f"{_FACTURABLES}/cuentas"),
    ("GET", f"{_FACTURABLES}/{{cuenta_id}}/meses"),
    ("GET", f"{_FACTURABLES}/{{cuenta_id}}/{{periodo}}"),
    ("GET", f"{_FACTURABLES}/{{cuenta_id}}/{{periodo}}/por-revisar"),
    ("GET", f"{_FACTURABLES}/{{cuenta_id}}/{{periodo}}/envios"),
    ("GET", f"{_FACTURABLES}/{{cuenta_id}}/{{periodo}}/excel"),
    ("POST", f"{_FACTURABLES}/{{cuenta_id}}/{{periodo}}/confirmacion"),
]


def _pedir_4_2(
    api: TestClient,
    cabeceras: Cabeceras,
    metodo: str,
    ruta: str,
    *,
    cuenta: str = _NADIE,
    periodo: str = "2026-11",
    reporte: str = _NADIE,
) -> httpx.Response:
    url = ruta.format(cuenta_id=cuenta, periodo=periodo, reporte_id=reporte)
    cuerpo = {"huella": _HUELLA} if url.endswith("/confirmacion") else None
    r: httpx.Response = api.request(metodo, url, json=cuerpo, headers=cabeceras("coordinador"))
    return r


def test_la_tabla_cubre_todas_las_rutas_de_reportes_y_facturables() -> None:
    from app.main import app

    rutas = {
        (metodo.upper(), ruta)
        for ruta, metodos in app.openapi()["paths"].items()
        if ruta.startswith((_DIARIOS, _FACTURABLES))
        for metodo in metodos
    }
    assert rutas == set(_RUTAS_4_2)


@pytest.fixture
def reenvio_en_la_prueba(sesion_lucg: Session) -> Iterator[None]:
    """El reenvío abre su propia sesión: aquí es la de la prueba."""
    from app.main import app

    app.dependency_overrides[router_diarios.sesion_sin_transaccion] = lambda: sesion_lucg
    try:
        yield
    finally:
        app.dependency_overrides.pop(router_diarios.sesion_sin_transaccion, None)


@pytest.mark.parametrize(("metodo", "ruta"), [r for r in _RUTAS_4_2 if "{" in r[1]], ids=str)
@pytest.mark.parametrize("malo", ["abc", "%00", "%ED%A0%80", "9999-12"])
def test_id_que_no_es_uuid_en_la_fase_4_2_422(
    api: TestClient, cabeceras: Cabeceras, reenvio_en_la_prueba: None, metodo: str, ruta: str, malo: str
) -> None:
    r = _pedir_4_2(api, cabeceras, metodo, ruta, cuenta=malo, reporte=malo)

    assert r.status_code == 422, r.text


@pytest.mark.parametrize(("metodo", "ruta"), [r for r in _RUTAS_4_2 if "{" in r[1]], ids=str)
def test_id_inexistente_en_la_fase_4_2_404(
    api: TestClient, cabeceras: Cabeceras, reenvio_en_la_prueba: None, metodo: str, ruta: str
) -> None:
    r = _pedir_4_2(api, cabeceras, metodo, ruta)

    assert r.status_code == 404, r.text


@pytest.mark.parametrize(("metodo", "ruta"), [r for r in _RUTAS_4_2 if "{periodo}" in r[1]], ids=str)
@pytest.mark.parametrize("periodo", ["9999-12", "0000-00", "2026-13", "2026-11%00", "%ED%A0%80", "x" * 500])
def test_mes_extremo_422(api: TestClient, cabeceras: Cabeceras, metodo: str, ruta: str, periodo: str) -> None:
    r = _pedir_4_2(api, cabeceras, metodo, ruta, periodo=periodo)

    assert r.status_code == 422, r.text


@pytest.mark.parametrize(
    "ruta", [_DIARIOS, f"{_FACTURABLES}/{{cuenta_id}}/2026-11/por-revisar"], ids=["diarios", "por-revisar"]
)
@pytest.mark.parametrize(
    "consulta",
    ["posicion=-1", f"posicion={2**63}", f"posicion={'9' * 5000}", "posicion=%00", "limite=0", "limite=501"],
    ids=["negativa", "bigint", "enorme", "nul", "limite-0", "limite-501"],
)
def test_pagina_fuera_de_rango_422(
    api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID, ruta: str, consulta: str
) -> None:
    url = f"{ruta.format(cuenta_id=cuenta_directo)}?{consulta}"

    r = api.get(url, headers=cabeceras("coordinador"))

    assert r.status_code == 422, r.text


@pytest.mark.parametrize("filtro", ["cuenta_id", "estado", "reconteo"])
@pytest.mark.parametrize("valor", ["MARCA-SECRETA%00", "MARCA-SECRETA%ED%A0%80", "x" * 2000])
def test_filtro_extremo_del_reporte_diario_422(
    api: TestClient, cabeceras: Cabeceras, filtro: str, valor: str
) -> None:
    r = api.get(f"{_DIARIOS}?{filtro}={valor}", headers=cabeceras("coordinador"))

    assert r.status_code == 422, r.text
    assert "MARCA-SECRETA" not in r.text


def test_la_ultima_posicion_posible_de_los_reportes_200(api: TestClient, cabeceras: Cabeceras) -> None:
    url = f"{_DIARIOS}?posicion={2**63 - 1}&limite=500"

    r = api.get(url, headers=cabeceras("coordinador"))

    assert (r.status_code, r.json()["items"]) == (200, [])


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"huella": NUL},
        {"huella": SUSTITUTO},
        {"huella": _HUELLA + "\x00"},
        {"huella": _HUELLA, NUL: 1},
        {"huella": _HUELLA, SUSTITUTO: 1},
        {"huella": {SUSTITUTO: SUSTITUTO}},
        SUSTITUTO,
    ],
    ids=["nul", "sustituto", "nul-al-final", "campo-nul", "campo-sustituto", "objeto", "cadena"],
)
def test_huella_extrema_al_confirmar_422(
    api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID, cuerpo: Any
) -> None:
    url = f"{_FACTURABLES}/{cuenta_directo}/2026-11/confirmacion"

    r = _enviar_json(api, "POST", url, cabeceras("coordinador"), cuerpo)

    assert r.status_code == 422, r.text


@pytest.mark.parametrize(
    ("clave", "esperado"),
    [(b"MARCA-SECRETA\x00", 422), (b"x" * 5000, 400), (b"", 400)],
    ids=["nul", "larga", "vacia"],
)
@pytest.mark.parametrize("ruta", ["reenvio", "confirmacion"])
def test_clave_extrema_4xx(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    reenvio_en_la_prueba: None,
    ruta: str,
    clave: bytes,
    esperado: int,
) -> None:
    url, cuerpo = _escritura_4_2(sesion_lucg, cuenta_directo, ruta)
    h: dict[str, Any] = {**cabeceras("coordinador", clave=None), "Idempotency-Key": clave}

    r = api.post(url, json=cuerpo, headers=h)

    assert r.status_code == esperado, r.text
    assert "MARCA-SECRETA" not in r.text


@pytest.mark.parametrize("ruta", ["reenvio", "confirmacion"])
def test_clave_con_bytes_de_un_sustituto_no_da_5xx(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    reenvio_en_la_prueba: None,
    ruta: str,
) -> None:
    """Una cabecera se lee en latin-1: esos bytes son tres caracteres que Postgres sí guarda."""
    url, cuerpo = _escritura_4_2(sesion_lucg, cuenta_directo, ruta)
    h: dict[str, Any] = {**cabeceras("coordinador", clave=None), "Idempotency-Key": b"\xed\xa0\x80"}

    r = api.post(url, json=cuerpo, headers=h)

    assert r.status_code < 500, r.text


def _escritura_4_2(s: Session, cuenta: uuid.UUID, ruta: str) -> tuple[str, dict[str, str] | None]:
    """Una escritura de la fase que llega hasta guardar la clave: el reenvío de un reporte que existe y con
    qué enviarlo, o la confirmación de una huella cualquiera."""
    if ruta == "confirmacion":
        return f"{_FACTURABLES}/{cuenta}/2026-11/confirmacion", {"huella": _HUELLA}
    s.execute(
        text("update app.cuentas set correos_notificacion = array['a@x.test'] where id = :c"), {"c": cuenta}
    )
    reporte = s.execute(
        text(
            "insert into app.reportes_diarios (cuenta_id, dia, contenido, huella, totales, con_contenido,"
            " datos_hasta, datos_incompletos) values (:c, '2026-11-01', '{}', :h, '{}', true, now(), false)"
            " returning id"
        ),
        {"c": cuenta, "h": _HUELLA},
    ).scalar_one()
    return f"{_DIARIOS}/{reporte}/notificacion", None


# --- PQR (fase 4.3) ---------------------------------------------------------------------------------------

_PQR = "/api/v1/pqr"
_OPERACION = "/api/v1/operacion"

#: Las rutas de la fase con sus parámetros de ruta.
_RUTAS_4_3: list[tuple[str, str]] = [
    ("GET", _PQR),
    ("POST", _PQR),
    ("GET", f"{_PQR}/responsables"),
    ("GET", f"{_PQR}/{{pqr_id}}"),
    ("POST", f"{_PQR}/{{pqr_id}}/notas"),
    ("POST", f"{_PQR}/{{pqr_id}}/respuesta"),
    ("POST", f"{_PQR}/{{pqr_id}}/reapertura"),
    ("POST", f"{_PQR}/{{pqr_id}}/responsable"),
    ("POST", f"{_PQR}/{{pqr_id}}/correccion"),
    ("POST", f"{_PQR}/{{pqr_id}}/siniestro"),
    ("POST", f"{_PQR}/{{pqr_id}}/adjuntos"),
    ("GET", f"{_PQR}/{{pqr_id}}/movimientos/{{movimiento_id}}/adjunto"),
    ("GET", f"{_OPERACION}/resumen"),
    ("GET", f"{_OPERACION}/pendientes"),
    ("GET", f"{_OPERACION}/contador"),
    ("GET", f"{_OPERACION}/indicadores"),
    ("GET", f"{_OPERACION}/indicadores/excel"),
]

_FECHA = "2026-12-15"
#: Un cuerpo válido por escritura sobre una PQR, sin depender de que exista.
_CUERPOS_PQR: dict[str, dict[str, Any]] = {
    "notas": {"texto": "Nota"},
    "respuesta": {"version": 1, "texto": "Respuesta", "fecha": _FECHA, "canal": "CORREO"},
    "reapertura": {"version": 1, "fecha": _FECHA, "texto": "Recurso"},
    "responsable": {"version": 1, "responsable_id": _NADIE},
    "correccion": {"version": 1, "motivo": "Se digitó mal", "clase": "PETICION", "fecha": _FECHA},
    "siniestro": {
        "version": 1,
        "motivo": "No apareció en bodega",
        "bultos": [{"bulto_id": _NADIE, "valor_cobrado": "0"}],
    },
}
_EXTREMOS: list[Any] = [
    None,
    "",
    "abc",
    NUL,
    SUSTITUTO,
    "x" * 20_000,
    "0001-01-01",
    "9999-12-31",
    "2026-13-45",
    "NaN",
    "Infinity",
    "1e1000000",
    -1,
    2**70,
    1e308,
    True,
    [],
    {},
]


def _nueva_pqr(responsable: str) -> dict[str, Any]:
    return {
        "clase": "PETICION",
        "descripcion": "Prueba",
        "nombre": "Prueba",
        "relacion": "OTRA",
        "telefono": "3000000000",
        "recibida_en": _FECHA,
        "canal": "TELEFONO",
        "responsable_id": responsable,
    }


def _pedir_4_3(
    api: TestClient,
    cabeceras: Cabeceras,
    metodo: str,
    ruta: str,
    *,
    pqr: str = _NADIE,
    movimiento: str = _NADIE,
) -> httpx.Response:
    url = ruta.format(pqr_id=pqr, movimiento_id=movimiento)
    h = cabeceras("coordinador")
    if url.endswith("/adjuntos"):
        r: httpx.Response = api.post(url, files={"archivo": ("a.jpg", JPEG, "image/jpeg")}, headers=h)
        return r
    cuerpo = _CUERPOS_PQR.get(url.rsplit("/", 1)[-1])
    return _enviar_json(api, metodo, url, h, cuerpo)


@pytest.fixture
def subida_en_la_prueba(sesion_lucg: Session) -> Iterator[None]:
    """La subida del adjunto abre su propia sesión: aquí es la de la prueba."""
    from app.main import app

    app.dependency_overrides[router_pqr.sesion_sin_transaccion] = lambda: sesion_lucg
    try:
        yield
    finally:
        app.dependency_overrides.pop(router_pqr.sesion_sin_transaccion, None)


def test_la_tabla_cubre_todas_las_rutas_de_la_fase_4_3() -> None:
    from app.main import app

    rutas = {
        (metodo.upper(), ruta)
        for ruta, metodos in app.openapi()["paths"].items()
        if ruta.startswith((_PQR, _OPERACION))
        for metodo in metodos
    }
    assert rutas == set(_RUTAS_4_3)


@pytest.mark.parametrize(("metodo", "ruta"), [r for r in _RUTAS_4_3 if "{" in r[1]], ids=str)
@pytest.mark.parametrize("malo", ["abc", "%00", "%ED%A0%80", "9999-12"])
def test_id_que_no_es_uuid_en_la_fase_4_3_422(
    api: TestClient, cabeceras: Cabeceras, subida_en_la_prueba: None, metodo: str, ruta: str, malo: str
) -> None:
    r = _pedir_4_3(api, cabeceras, metodo, ruta, pqr=malo, movimiento=malo)

    assert r.status_code == 422, r.text


@pytest.mark.parametrize(("metodo", "ruta"), [r for r in _RUTAS_4_3 if "{" in r[1]], ids=str)
def test_id_inexistente_en_la_fase_4_3_404(
    api: TestClient, cabeceras: Cabeceras, subida_en_la_prueba: None, metodo: str, ruta: str
) -> None:
    r = _pedir_4_3(api, cabeceras, metodo, ruta)

    assert r.status_code == 404, r.text


@pytest.mark.parametrize(
    "consulta",
    [
        "posicion=-1",
        f"posicion={2**63}",
        "limite=0",
        "limite=501",
        "estado=%00",
        "plazo=abc",
        "clase=%ED%A0%80",
        "cuenta_id=abc",
        "envio_id=%00",
        "sin_cuenta=quizas",
    ],
)
def test_filtro_extremo_de_la_lista_de_pqr_422(api: TestClient, cabeceras: Cabeceras, consulta: str) -> None:
    r = api.get(f"{_PQR}?{consulta}", headers=cabeceras("coordinador", clave=None))

    assert r.status_code == 422, r.text


def test_la_posicion_maxima_de_la_lista_de_pqr(api: TestClient, cabeceras: Cabeceras) -> None:
    r = api.get(f"{_PQR}?posicion={2**63 - 1}&limite=500", headers=cabeceras("coordinador", clave=None))

    assert (r.status_code, r.json()["filas"]) == (200, []), r.text


@pytest.mark.parametrize("campo", [*_nueva_pqr(_NADIE), "valor_declarado", "envio_id", "cuenta_id"])
def test_registro_de_pqr_con_valores_extremos_no_da_5xx(
    api: TestClient, cabeceras: Cabeceras, actores: Any, campo: str
) -> None:
    normal = _nueva_pqr(str(actores["coordinador"]))
    h = cabeceras("coordinador", clave=None)
    for valor in _EXTREMOS:
        cuerpo = {**normal, campo: valor}
        cabeceras_json = {**h, "Idempotency-Key": str(uuid.uuid4())}
        r = _enviar_json(api, "POST", _PQR, cabeceras_json, cuerpo)
        assert r.status_code < 500, f"{campo}={valor!r}: {r.status_code} {r.text[:300]}"


@pytest.mark.parametrize("accion", list(_CUERPOS_PQR))
def test_escrituras_de_pqr_con_valores_extremos_no_dan_5xx(
    api: TestClient, cabeceras: Cabeceras, actores: Any, sesion_lucg: Session, accion: str
) -> None:
    h = cabeceras("coordinador", clave=None)

    def _enviar(url: str, cuerpo: dict[str, Any]) -> httpx.Response:
        return _enviar_json(api, "POST", url, {**h, "Idempotency-Key": str(uuid.uuid4())}, cuerpo)

    creada = _enviar(_PQR, _nueva_pqr(str(actores["coordinador"])))
    assert creada.status_code == 201, creada.text
    url = f"{_PQR}/{creada.json()['id']}/{accion}"
    for campo in _CUERPOS_PQR[accion]:
        for valor in _EXTREMOS:
            r = _enviar(url, {**_CUERPOS_PQR[accion], campo: valor})
            assert r.status_code < 500, f"{campo}={valor!r}: {r.status_code} {r.text[:300]}"


@pytest.mark.parametrize(
    "ruta", [r for _, r in _RUTAS_4_3 if r.startswith(_OPERACION) and not r.endswith("/contador")]
)
@pytest.mark.parametrize("valor", ["MARCA-SECRETA%00", "MARCA-SECRETA%ED%A0%80", "x" * 2000])
def test_filtro_extremo_del_tablero_y_los_indicadores_422(
    api: TestClient, cabeceras: Cabeceras, ruta: str, valor: str
) -> None:
    url = f"{ruta}?desde=2026-11-01&hasta=2026-11-30&cuenta_id={valor}"

    r = api.get(url, headers=cabeceras("coordinador", clave=None))

    assert r.status_code == 422, r.text
    assert "MARCA-SECRETA" not in r.text


# --- cruce diario (fase 4.4) ------------------------------------------------------------------------------

_CRUCE = "/api/v1/cruce"
_RUTAS_4_4: list[tuple[str, str]] = [
    ("GET", f"{_CRUCE}/avance"),
    ("GET", f"{_CRUCE}/dias"),
    ("GET", f"{_CRUCE}/dias/{{dia}}"),
    ("GET", f"{_CRUCE}/dias/{{dia}}/diferencias"),
    ("GET", f"{_CRUCE}/causas"),
    ("POST", f"{_CRUCE}/dias/{{dia}}/causas"),
    ("POST", f"{_CRUCE}/causas/{{causa_id}}/correccion"),
    ("POST", f"{_CRUCE}/dias/{{dia}}/error-corregido"),
    ("POST", f"{_CRUCE}/inicio"),
]
_DIA_CRUCE = "2026-12-15"
_NOTA_CRUCE = "Nota de diez caracteres o más"
#: Un cuerpo válido por escritura, por el último tramo de su ruta.
_CUERPOS_CRUCE: dict[str, dict[str, Any]] = {
    "causas": {"medicion_id": _NADIE, "causa": "OTRA", "nota": _NOTA_CRUCE, "filtro": {}},
    "correccion": {"causa": "OTRA", "nota": _NOTA_CRUCE, "motivo": _NOTA_CRUCE},
    "error-corregido": {"nota": _NOTA_CRUCE},
    "inicio": {"dia": _DIA_CRUCE},
}
_ESCRITURAS_4_4 = [ruta for metodo, ruta in _RUTAS_4_4 if metodo == "POST"]


def _pedir_4_4(
    api: TestClient,
    cabeceras: Cabeceras,
    metodo: str,
    ruta: str,
    cuenta: uuid.UUID | str,
    *,
    dia: str = _DIA_CRUCE,
    causa: str = _NADIE,
    cuerpo: Any = None,
    consulta: str = "",
) -> httpx.Response:
    url = ruta.format(dia=dia, causa_id=causa) + f"?cuenta_id={cuenta}{consulta}"
    # El superadministrador puede las nueve.
    h = cabeceras("superadministrador")
    if metodo == "GET":
        r: httpx.Response = api.get(url, headers=h)
        return r
    valido = _CUERPOS_CRUCE[ruta.rsplit("/", 1)[-1]]
    return _enviar_json(api, metodo, url, h, valido if cuerpo is None else cuerpo)


def test_la_tabla_cubre_todas_las_rutas_de_la_fase_4_4() -> None:
    from app.main import app

    rutas = {
        (metodo.upper(), ruta)
        for ruta, metodos in app.openapi()["paths"].items()
        if ruta.startswith(f"{_CRUCE}/")
        for metodo in metodos
    }
    assert rutas == set(_RUTAS_4_4)


@pytest.mark.parametrize(("metodo", "ruta"), [r for r in _RUTAS_4_4 if "{dia}" in r[1]], ids=str)
@pytest.mark.parametrize("dia", ["2026-13-45", "2026-02-30", "abc", "%00", "%ED%A0%80", "10000-01-01"])
def test_dia_imposible_en_el_cruce_422(
    api: TestClient, cabeceras: Cabeceras, cuenta_imile: uuid.UUID, metodo: str, ruta: str, dia: str
) -> None:
    r = _pedir_4_4(api, cabeceras, metodo, ruta, cuenta_imile, dia=dia)

    assert r.status_code == 422, r.text


@pytest.mark.parametrize(("metodo", "ruta"), [r for r in _RUTAS_4_4 if "{dia}" in r[1]], ids=str)
@pytest.mark.parametrize("dia", ["0001-01-01", "9999-12-31"])
def test_dia_sin_medicion_en_el_cruce_404(
    api: TestClient, cabeceras: Cabeceras, cuenta_imile: uuid.UUID, metodo: str, ruta: str, dia: str
) -> None:
    r = _pedir_4_4(api, cabeceras, metodo, ruta, cuenta_imile, dia=dia)

    assert r.status_code == 404, r.text


@pytest.mark.parametrize(("causa", "esperado"), [(_NADIE, 404), ("abc", 422), ("%00", 422)])
def test_causa_ajena_o_ilegible_en_el_cruce(
    api: TestClient, cabeceras: Cabeceras, cuenta_imile: uuid.UUID, causa: str, esperado: int
) -> None:
    ruta = f"{_CRUCE}/causas/{{causa_id}}/correccion"

    r = _pedir_4_4(api, cabeceras, "POST", ruta, cuenta_imile, causa=causa)

    assert r.status_code == esperado, r.text


@pytest.mark.parametrize(("metodo", "ruta"), _RUTAS_4_4[:4] + _RUTAS_4_4[5:], ids=str)
@pytest.mark.parametrize("cuenta", [_NADIE, "abc", "%00"])
def test_cuenta_ajena_o_ilegible_en_el_cruce_4xx_o_vacio(
    api: TestClient, cabeceras: Cabeceras, metodo: str, ruta: str, cuenta: str
) -> None:
    r = _pedir_4_4(api, cabeceras, metodo, ruta, cuenta)

    # Las lecturas de una cuenta sin nada responden vacío; lo demás, 4xx.
    lista = ruta.endswith(("/avance", "/dias"))
    assert r.status_code < 500, r.text
    assert r.status_code >= 400 or (lista and cuenta == _NADIE), r.text


@pytest.mark.parametrize(
    "consulta",
    ["posicion=-1", f"posicion={2**63}", "limite=0", "limite=501", "situacion=%00", "causa=abc"],
)
def test_filtro_extremo_del_cruce_422(
    api: TestClient, cabeceras: Cabeceras, cuenta_imile: uuid.UUID, consulta: str
) -> None:
    ruta = f"{_CRUCE}/dias/{{dia}}/diferencias"

    r = _pedir_4_4(api, cabeceras, "GET", ruta, cuenta_imile, consulta=f"&{consulta}")

    assert r.status_code == 422, r.text


@pytest.mark.parametrize("ruta", _ESCRITURAS_4_4)
@pytest.mark.parametrize("malo", _EXTREMOS, ids=lambda v: repr(v)[:20])
def test_cuerpo_extremo_en_el_cruce_nunca_5xx(
    api: TestClient,
    cabeceras: Cabeceras,
    cuenta_imile: uuid.UUID,
    ruta: str,
    malo: Any,
) -> None:
    """Cada campo de cada cuerpo, uno por uno, y el cuerpo entero."""
    valido = _CUERPOS_CRUCE[ruta.rsplit("/", 1)[-1]]
    for cuerpo in [malo, *({**valido, campo: malo} for campo in valido)]:
        if cuerpo is None:
            continue
        r = _pedir_4_4(api, cabeceras, "POST", ruta, cuenta_imile, cuerpo=cuerpo)
        assert r.status_code < 500, f"{cuerpo!r:.200}: {r.text}"


@pytest.mark.parametrize("ruta", _ESCRITURAS_4_4)
@pytest.mark.parametrize("texto", [NUL, SUSTITUTO, "x" * 1001], ids=["nul", "sustituto", "enorme"])
def test_nota_que_no_se_puede_guardar_en_el_cruce_422(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    ruta: str,
    texto: str,
) -> None:
    campo = "motivo" if ruta.endswith(("/inicio", "/correccion")) else "nota"
    cuerpo = {**_CUERPOS_CRUCE[ruta.rsplit("/", 1)[-1]], campo: texto}

    r = _pedir_4_4(api, cabeceras, "POST", ruta, cuenta_imile, cuerpo=cuerpo)

    # Una ruta que antes de guardar no encuentra lo que se le pide responde 404.
    assert 400 <= r.status_code < 500, r.text
    assert "MARCA-SECRETA" not in r.text
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    guardados = sesion_lucg.execute(
        text("select count(*) from app.cruce_inicios where cuenta_id = :c"), {"c": cuenta_imile}
    ).scalar_one()
    assert guardados == 0


@pytest.mark.parametrize("ruta", _ESCRITURAS_4_4)
@pytest.mark.parametrize(
    ("clave", "esperado"),
    [(b"x" * 5000, 400), (b"", 400), (b"MARCA-SECRETA\x00", 422)],
    ids=["larga", "vacia", "nul"],
)
def test_clave_extrema_en_el_cruce_4xx(
    api: TestClient,
    cabeceras: Cabeceras,
    cuenta_imile: uuid.UUID,
    ruta: str,
    clave: bytes,
    esperado: int,
) -> None:
    url = ruta.format(dia=_DIA_CRUCE, causa_id=_NADIE) + f"?cuenta_id={cuenta_imile}"
    h: dict[str, Any] = {**cabeceras("superadministrador", clave=None), "Idempotency-Key": clave}

    r = api.post(url, json=_CUERPOS_CRUCE[ruta.rsplit("/", 1)[-1]], headers=h)

    # La corrección busca la causa antes de usar la clave.
    ajena = ruta.endswith("/correccion") and esperado == 422
    assert r.status_code == (404 if ajena else esperado), r.text
    assert "MARCA-SECRETA" not in r.text


# --- tarifas, precio y peso (fase 5.1) --------------------------------------------------------------------

_TARIFAS = "/api/v1/tarifas"
_DE_CUENTA = "/api/v1/cuentas/{cuenta_id}/tarifas"
_UNA_TARIFA = f"{_TARIFAS}/{{tarifa_id}}"
_PESOS = "/api/v1/bodega/pesos"
_ENVIOS_FACTURABLES = f"{_FACTURABLES}/{{cuenta_id}}/{{periodo}}/envios"

_RUTAS_5_1: list[tuple[str, str]] = [
    ("GET", _DE_CUENTA),
    ("POST", _DE_CUENTA),
    ("GET", f"{_TARIFAS}/general"),
    ("POST", f"{_TARIFAS}/general"),
    ("GET", f"{_TARIFAS}/destinos"),
    ("GET", f"{_TARIFAS}/por-resolver"),
    ("GET", f"{_TARIFAS}/asignacion/opciones"),
    ("POST", f"{_TARIFAS}/asignacion/efecto"),
    ("POST", f"{_TARIFAS}/asignacion"),
    ("GET", _UNA_TARIFA),
    ("PATCH", _UNA_TARIFA),
    ("POST", f"{_UNA_TARIFA}/correccion/efecto"),
    ("POST", f"{_UNA_TARIFA}/correccion"),
    ("POST", _PESOS),
    ("GET", _ENVIOS_FACTURABLES),
]

_VALORES = {
    "base": 8000,
    "kilos_incluidos": 5,
    "kilo_adicional": 500,
    "bulto_adicional": 2000,
    "devolucion": 4000,
}
_EXCEPCION = {**_VALORES, "municipio_codigo": "05045"}
_DE_VALORES: dict[str, Any] = {"valores": _VALORES, "excepciones": [_EXCEPCION]}
_CON_MOTIVO = {"motivo": "Motivo de diez caracteres o más", "huella": _HUELLA}


def _alta(dias: int = 0) -> dict[str, Any]:
    return {**_DE_VALORES, "vigente_desde": (hoy_bogota() + timedelta(days=dias)).isoformat()}


#: Las cinco escrituras de valores de una tarifa, con un cuerpo válido.
_CON_VALORES: dict[tuple[str, str], Callable[[], dict[str, Any]]] = {
    ("POST", _DE_CUENTA): _alta,
    ("POST", f"{_TARIFAS}/general"): _alta,
    ("PATCH", _UNA_TARIFA): lambda: {**_alta(1), "revision_vista": 1},
    ("POST", f"{_UNA_TARIFA}/correccion/efecto"): lambda: dict(_DE_VALORES),
    ("POST", f"{_UNA_TARIFA}/correccion"): lambda: {**_DE_VALORES, **_CON_MOTIVO, "revision_vista": 1},
}
_CON_FECHA = [ruta for ruta, cuerpo in _CON_VALORES.items() if "vigente_desde" in cuerpo()]


@pytest.fixture
def superadmin(cabeceras: Cabeceras) -> Callable[[], dict[str, str]]:
    return lambda: cabeceras("superadministrador")


def _pedir_5_1(
    api: TestClient,
    h: dict[str, str],
    ruta: tuple[str, str],
    cuerpo: Any = None,
    *,
    cuenta: uuid.UUID | str = _NADIE,
    tarifa: uuid.UUID | str = _NADIE,
    consulta: str = "",
) -> httpx.Response:
    metodo, plantilla = ruta
    url = plantilla.format(cuenta_id=cuenta, tarifa_id=tarifa, periodo="2026-11") + consulta
    if cuerpo is None:
        r: httpx.Response = api.request(metodo, url, headers=h)
        return r
    return _enviar_json(api, metodo, url, h, cuerpo)


def test_la_tabla_cubre_todas_las_rutas_de_la_fase_5_1() -> None:
    from app.main import app

    rutas = {
        (metodo.upper(), ruta)
        for ruta, metodos in app.openapi()["paths"].items()
        if ruta.startswith((_TARIFAS, _DE_CUENTA, _PESOS)) or ruta == _ENVIOS_FACTURABLES
        for metodo in metodos
    }
    assert rutas == set(_RUTAS_5_1)


@pytest.fixture
def tarifas_5_1(sesion_lucg: Session, cuenta_directo: uuid.UUID) -> dict[tuple[str, str], Any]:
    """Los ids de cada escritura: la cuenta sin tarifa para el alta, una programada para editar y una vigente
    para corregir. Sin tarifa general."""
    s = sesion_lucg
    apartar_tarifa_general(s)
    contexto_coordinador(s)
    programada = crear_tarifa_cuenta(s, crear_cuenta(s), hoy_bogota() + timedelta(days=5), _VALORES)
    vigente = crear_tarifa_cuenta(s, crear_cuenta(s), hoy_bogota(), _VALORES)
    s.commit()
    return {
        ruta: {
            "cuenta": cuenta_directo,
            "tarifa": programada if ruta[0] == "PATCH" else vigente,
        }
        for ruta in _CON_VALORES
    }


@pytest.mark.parametrize("ruta", _CON_VALORES, ids=str)
def test_el_cuerpo_normal_de_una_tarifa_pasa(
    api: TestClient,
    superadmin: Callable[[], dict[str, str]],
    tarifas_5_1: dict[tuple[str, str], Any],
    ruta: tuple[str, str],
) -> None:
    """Sin esto, un 422 de abajo podría ser de un cuerpo mal armado. La corrección lleva una huella de
    relleno: su 409 ya pasó la validación."""
    r = _pedir_5_1(api, superadmin(), ruta, _CON_VALORES[ruta](), **tarifas_5_1[ruta])

    esperado = {"POST": 201, "PATCH": 200}[ruta[0]]
    if "/correccion" in ruta[1]:
        esperado = 200 if ruta[1].endswith("/efecto") else 409
    assert r.status_code == esperado, r.text


@pytest.mark.parametrize("campo", _VALORES)
@pytest.mark.parametrize("ruta", _CON_VALORES, ids=str)
def test_valor_de_tarifa_extremo_422(
    api: TestClient,
    superadmin: Callable[[], dict[str, str]],
    tarifas_5_1: dict[tuple[str, str], Any],
    ruta: tuple[str, str],
    campo: str,
) -> None:
    for malo in (10**30, -1, 1.5, "1e400", float("inf"), NUL):
        valido = _CON_VALORES[ruta]()
        for cuerpo in (
            {**valido, "valores": {**_VALORES, campo: malo}},
            {**valido, "excepciones": [{**_EXCEPCION, campo: malo}]},
        ):
            r = _pedir_5_1(api, superadmin(), ruta, cuerpo, **tarifas_5_1[ruta])

            assert r.status_code == 422, f"{campo}={malo!r}: {r.status_code} {r.text[:300]}"
            assert MARCA not in r.text


@pytest.mark.parametrize("ruta", _CON_FECHA, ids=str)
def test_fecha_de_tarifa_extrema_422(
    api: TestClient,
    superadmin: Callable[[], dict[str, str]],
    tarifas_5_1: dict[tuple[str, str], Any],
    ruta: tuple[str, str],
) -> None:
    for fecha in ("0001-01-01", "9999-12-31", "10000-01-01", "2026-02-30", 10**30, -1, 1.5, NUL):
        cuerpo = {**_CON_VALORES[ruta](), "vigente_desde": fecha}

        r = _pedir_5_1(api, superadmin(), ruta, cuerpo, **tarifas_5_1[ruta])

        assert r.status_code == 422, f"{fecha!r}: {r.status_code} {r.text[:300]}"


@pytest.mark.parametrize(
    "ruta", [r for r in _CON_VALORES if r[0] == "PATCH" or "/correccion" in r[1]], ids=str
)
def test_revision_motivo_y_huella_extremos_422(
    api: TestClient,
    superadmin: Callable[[], dict[str, str]],
    tarifas_5_1: dict[tuple[str, str], Any],
    ruta: tuple[str, str],
) -> None:
    valido = _CON_VALORES[ruta]()
    malos: dict[str, tuple[Any, ...]] = {
        "revision_vista": (10**30, 2**31, 0, -1, 1.5),
        "motivo": ("corto", "x" * 1001),
        "huella": (NUL, SUSTITUTO, "x" * 64, "a" * 65),
    }
    for campo, valores in malos.items():
        if campo not in valido:
            continue
        for malo in valores:
            r = _pedir_5_1(api, superadmin(), ruta, {**valido, campo: malo}, **tarifas_5_1[ruta])

            assert r.status_code == 422, f"{campo}={malo!r:.80}: {r.status_code} {r.text[:300]}"
            assert MARCA not in r.text


@pytest.mark.parametrize("que", ["correccion", "asignacion"])
def test_motivo_que_no_se_puede_guardar_con_la_huella_buena_422(
    api: TestClient,
    superadmin: Callable[[], dict[str, str]],
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    que: str,
) -> None:
    """Con una huella de relleno el texto no llega a la base: va la del efecto que la API acaba de dar."""
    s = sesion_lucg
    apartar_tarifa_general(s)
    contexto_coordinador(s)
    envio = crear_envio_bultos(s, cuenta_directo).envio_id  # antes de la tarifa: queda sin precio
    tarifa = crear_tarifa_cuenta(s, cuenta_directo, hoy_bogota(), _VALORES)
    s.commit()
    if que == "correccion":
        url = f"{_TARIFAS}/{tarifa}/correccion"
        cuerpo: dict[str, Any] = dict(_DE_VALORES)
        extra = {"revision_vista": 1}
    else:
        url = f"{_TARIFAS}/asignacion"
        cuerpo = {"alcance": {"envio_id": str(envio)}, "tarifa_id": str(tarifa)}
        extra = {}
    efecto = _enviar_json(api, "POST", f"{url}/efecto", superadmin(), cuerpo)
    assert efecto.status_code == 200, efecto.text
    completo = {**cuerpo, **extra, "huella": efecto.json()["huella"]}

    for texto in (NUL, SUSTITUTO):
        r = _enviar_json(api, "POST", url, superadmin(), {**completo, "motivo": texto})

        assert r.status_code == 422, r.text
        assert MARCA not in r.text
    r = _enviar_json(api, "POST", url, superadmin(), {**completo, "motivo": _MOTIVO})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize(
    "ruta", [r for r in _RUTAS_5_1 if "{cuenta_id}" in r[1] or "{tarifa_id}" in r[1]], ids=str
)
def test_id_de_la_ruta_en_la_fase_5_1(
    api: TestClient, superadmin: Callable[[], dict[str, str]], ruta: tuple[str, str]
) -> None:
    cuerpo = _CON_VALORES[ruta]() if ruta in _CON_VALORES else None
    for malo, esperado in (("abc", 422), ("%00", 422), ("%ED%A0%80", 422), (_NADIE, 404)):
        r = _pedir_5_1(api, superadmin(), ruta, cuerpo, cuenta=malo, tarifa=malo)

        assert r.status_code == esperado, f"{malo}: {r.status_code} {r.text[:300]}"


@pytest.mark.parametrize("ruta", [("GET", f"{_TARIFAS}/por-resolver"), ("GET", _ENVIOS_FACTURABLES)], ids=str)
@pytest.mark.parametrize(
    "consulta",
    ["posicion=-1", f"posicion={2**63}", f"posicion={'9' * 5000}", "limite=0", "limite=501", "aviso=%00"],
    ids=["negativa", "bigint", "enorme", "limite-0", "limite-501", "aviso-nul"],
)
def test_filtro_extremo_en_la_fase_5_1_422(
    api: TestClient,
    superadmin: Callable[[], dict[str, str]],
    cuenta_directo: uuid.UUID,
    ruta: tuple[str, str],
    consulta: str,
) -> None:
    r = _pedir_5_1(api, superadmin(), ruta, cuenta=cuenta_directo, consulta=f"?{consulta}")

    assert r.status_code == 422, r.text


@pytest.mark.parametrize("ruta", ["por-resolver", "asignacion/opciones"])
@pytest.mark.parametrize("cuenta", ["abc", "%00", "%ED%A0%80", "x" * 2000])
def test_cuenta_ilegible_en_el_filtro_de_tarifas_422(
    api: TestClient, superadmin: Callable[[], dict[str, str]], ruta: str, cuenta: str
) -> None:
    r = api.get(f"{_TARIFAS}/{ruta}?cuenta_id={cuenta}", headers=superadmin())

    assert r.status_code == 422, r.text


@pytest.mark.parametrize("ruta", [f"{_TARIFAS}/asignacion/efecto", f"{_TARIFAS}/asignacion"])
def test_asignacion_extrema_4xx(api: TestClient, superadmin: Callable[[], dict[str, str]], ruta: str) -> None:
    extra = {} if ruta.endswith("/efecto") else _CON_MOTIVO
    valido = {"alcance": {"envio_id": _NADIE}, "tarifa_id": _NADIE, **extra}
    assert _pedir_5_1(api, superadmin(), ("POST", ruta), valido).status_code == 404
    for malo in (10**30, -1, 1.5, "abc", NUL, SUSTITUTO):
        for cuerpo in (
            {**valido, "tarifa_id": malo},
            {**valido, "alcance": {"envio_id": malo}},
            {**valido, "alcance": {"cuenta_id": malo, "aviso": "SIN_TARIFA"}},
            {**valido, **dict.fromkeys(extra, malo)},
        ):
            if cuerpo == valido:
                continue
            r = _pedir_5_1(api, superadmin(), ("POST", ruta), cuerpo)

            assert r.status_code == 422, f"{cuerpo!r:.200}: {r.status_code} {r.text[:300]}"
            assert MARCA not in r.text


@pytest.mark.parametrize(
    "peso",
    ["1e400", "-1", "0", "4.500", "1001", "0,0001", "9" * 30, "9" * 41, 10**30, -1, 1.5, NUL, SUSTITUTO],
    ids=lambda v: repr(v)[:20],
)
def test_peso_extremo_422(api: TestClient, superadmin: Callable[[], dict[str, str]], peso: Any) -> None:
    r = _pedir_5_1(api, superadmin(), ("POST", _PESOS), {"envio_id": _NADIE, "peso": peso})

    assert r.status_code == 422, r.text
    assert MARCA not in r.text


@pytest.mark.parametrize("envio", ["abc", NUL, SUSTITUTO, 10**30])
def test_envio_ilegible_al_pesar_422(
    api: TestClient, superadmin: Callable[[], dict[str, str]], envio: Any
) -> None:
    r = _pedir_5_1(api, superadmin(), ("POST", _PESOS), {"envio_id": envio, "peso": "4"})

    assert r.status_code == 422, r.text


@pytest.mark.parametrize("peso", ["1e400", "9" * 30, "-1"])
def test_peso_extremo_en_la_captura_422(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    storage_falso: Any,
    peso: str,
) -> None:
    cuerpo = {"cuenta_id": str(cuenta_directo), "caja_aqui": True, **_datos_captura(HORA), "peso": peso}
    antes = _contar(sesion_lucg, "envios")

    r = api.post("/api/v1/capturas", json=cuerpo, headers=cabeceras("coordinador"))

    assert r.status_code == 422, r.text
    assert _contar(sesion_lucg, "envios") == antes
