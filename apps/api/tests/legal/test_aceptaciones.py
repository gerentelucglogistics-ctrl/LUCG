"""Aceptaciones legales por API (fase 2.1, plan 11): hash desde el catálogo, idempotencia y solo las propias.

Corren sobre `sesion_lucg` (transacción revertida) con el catálogo de textos sembrado por la prueba.
"""

import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.fabricas import crear_cuenta, crear_usuario

URL = "/api/v1/aceptaciones-legales"
HASH = "c" * 64
Cabeceras = Callable[..., dict[str, str]]


@pytest.fixture
def texto(sesion_lucg: Session) -> str:
    """Un texto publicado con código único por prueba (el catálogo real está vacío)."""
    codigo = f"TEXTO_{uuid.uuid4().hex[:8].upper()}"
    sesion_lucg.execute(
        text("insert into app.textos_legales (codigo, version, hash_texto) values (:c, 'v1', :h)"),
        {"c": codigo, "h": HASH},
    )
    return codigo


def _cuerpo(codigo: str, **extra: object) -> dict[str, object]:
    return {"texto_codigo": codigo, "version": "v1", **extra}


def _clave() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def test_cuenta_registra_con_hash_del_catalogo(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras, texto: str
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    h = cabeceras_lectura(roles=["consulta"], org_tipo="cuenta", org_id=cuenta) | _clave()
    r = api_lectura.post(
        URL, json=_cuerpo(texto, aceptado_en_dispositivo="2026-12-09T08:30:00-05:00"), headers=h
    )
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert cuerpo["hash_texto"] == HASH
    assert cuerpo["cuenta_id"] == str(cuenta)
    assert cuerpo["aceptado_en"].endswith(("Z", "+00:00"))  # servidor en UTC
    assert cuerpo["aceptado_en_dispositivo"].startswith("2026-12-09T13:30:00")  # la del dispositivo, aparte


def test_interno_registra_con_cuenta_nula(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, texto: str
) -> None:
    h = cabeceras_lectura(roles=["coordinador"]) | _clave()
    r = api_lectura.post(URL, json=_cuerpo(texto), headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["cuenta_id"] is None
    assert r.json()["aceptado_en_dispositivo"] is None


def test_texto_no_publicado_422(api_lectura: TestClient, cabeceras_lectura: Cabeceras, texto: str) -> None:
    h = cabeceras_lectura(roles=["coordinador"])
    r = api_lectura.post(URL, json=_cuerpo("NO_EXISTE"), headers=h | _clave())
    assert r.status_code == 422
    assert r.json()["title"] == "TEXTO_LEGAL_NO_PUBLICADO"
    r = api_lectura.post(URL, json={"texto_codigo": texto, "version": "v9"}, headers=h | _clave())
    assert r.json()["title"] == "TEXTO_LEGAL_NO_PUBLICADO"


def test_el_cliente_no_envia_el_hash(
    api_lectura: TestClient, cabeceras_lectura: Cabeceras, texto: str
) -> None:
    h = cabeceras_lectura(roles=["coordinador"]) | _clave()
    assert api_lectura.post(URL, json=_cuerpo(texto, hash_texto="d" * 64), headers=h).status_code == 422


def test_misma_clave_misma_respuesta_y_otra_clave_409(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras, texto: str
) -> None:
    h = cabeceras_lectura(roles=["coordinador"])
    clave = _clave()
    primera = api_lectura.post(URL, json=_cuerpo(texto), headers=h | clave)
    segunda = api_lectura.post(URL, json=_cuerpo(texto), headers=h | clave)
    assert primera.status_code == 201
    assert segunda.status_code == 201
    assert primera.json() == segunda.json()
    filas = sesion_lucg.execute(
        text("select count(*) from app.aceptaciones_legales where texto_codigo = :c"), {"c": texto}
    ).scalar_one()
    assert filas == 1
    otra = api_lectura.post(URL, json=_cuerpo(texto), headers=h | _clave())
    assert otra.status_code == 409
    assert otra.json()["title"] == "ACEPTACION_DUPLICADA"


@pytest.mark.parametrize("org_tipo", ["cuenta", "lucg"])
def test_misma_clave_de_dos_usuarios_de_la_misma_org_registra_las_dos(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras, texto: str, org_tipo: str
) -> None:
    """WR-04: el ámbito de idempotencia es por usuario; nadie recibe la aceptación guardada de otro."""
    cuenta = crear_cuenta(sesion_lucg) if org_tipo == "cuenta" else None
    roles = ["consulta"] if org_tipo == "cuenta" else ["coordinador"]
    clave = {"Idempotency-Key": f"aceptacion-{texto}"}  # clave derivada del texto, igual para los dos
    respuestas = [
        api_lectura.post(
            URL,
            json=_cuerpo(texto),
            headers=cabeceras_lectura(roles=roles, org_tipo=org_tipo, org_id=cuenta) | clave,
        )
        for _ in range(2)
    ]
    assert [r.status_code for r in respuestas] == [201, 201]
    assert respuestas[0].json()["usuario_id"] != respuestas[1].json()["usuario_id"]
    filas = sesion_lucg.execute(
        text("select count(distinct usuario_id) from app.aceptaciones_legales where texto_codigo = :c"),
        {"c": texto},
    ).scalar_one()
    assert filas == 2


def test_sin_clave_400(api_lectura: TestClient, cabeceras_lectura: Cabeceras, texto: str) -> None:
    r = api_lectura.post(URL, json=_cuerpo(texto), headers=cabeceras_lectura(roles=["coordinador"]))
    assert r.status_code == 400


def test_get_devuelve_solo_las_propias(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras, texto: str
) -> None:
    cuenta, otra_cuenta = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    yo = cabeceras_lectura(roles=["consulta"], org_tipo="cuenta", org_id=cuenta)
    companero = cabeceras_lectura(roles=["operador"], org_tipo="cuenta", org_id=cuenta)
    ajeno = cabeceras_lectura(roles=["consulta"], org_tipo="cuenta", org_id=otra_cuenta)
    for h in (yo, companero, ajeno):
        assert api_lectura.post(URL, json=_cuerpo(texto), headers=h | _clave()).status_code == 201
    r = api_lectura.get(URL, headers=yo)
    assert r.status_code == 200
    assert len(r.json()) == 1
    assert r.json()[0]["texto_codigo"] == texto
    assert len(api_lectura.get(URL, headers=cabeceras_lectura(roles=["coordinador"])).json()) == 0


def test_sin_token_401_e_inactivo_403(
    api_lectura: TestClient, sesion_lucg: Session, emitir_token: Callable[..., str], texto: str
) -> None:
    assert api_lectura.post(URL, json=_cuerpo(texto), headers=_clave()).status_code == 401
    assert api_lectura.get(URL).status_code == 401
    inactivo = crear_usuario(sesion_lucg, ["coordinador"], estado="INACTIVO")
    h = {"Authorization": f"Bearer {emitir_token(sub=str(inactivo))}"}
    assert api_lectura.post(URL, json=_cuerpo(texto), headers=h | _clave()).status_code == 403
    assert api_lectura.get(URL, headers=h).status_code == 403
