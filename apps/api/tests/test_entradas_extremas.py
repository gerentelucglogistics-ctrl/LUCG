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
from app.modules.envios.servicio import registrar_evento
from app.modules.recepcion import router as router_recepcion
from app.modules.recepcion.esquemas import RelacionOut
from tests.dispositivos.conftest import actores, cabeceras_telefono, principal_de, telefono_registrado
from tests.entregas.conftest import EntregaLista, FabricaEntrega, en_poder, entrega_lista, registrar_salida
from tests.envios.conftest import datos_envio, de_usuario
from tests.fabricas import fijar_contexto
from tests.fabricas_bodega import crear_envio_bultos
from tests.recepcion.conftest import fila_csv, importar_relacion
from tests.sync.conftest import URL as URL_SYNC
from tests.sync.conftest import (
    contexto,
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
