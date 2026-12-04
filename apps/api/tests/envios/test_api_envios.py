"""API de lectura de envíos (D-16, D-08; R10, R11): GET /envios/resolver y GET /envios/{envio_id}.

Los datos se siembran en `sesion_lucg` (transacción externa que se revierte) y los endpoints usan esa misma
sesión: `sesion_dep` se sustituye por un generador que fija el contexto de RLS del token, igual que
`sesion_con_contexto`, y al terminar devuelve el contexto interno de la siembra. Nada queda en la base.
"""

import uuid
from collections.abc import Callable, Iterator
from typing import Annotated, Any

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal, principal_actual
from app.core.db import sesion_dep
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import crear_cuenta, datos_envio, fijar_contexto, nuevo_evento

LLEGADA, ENTREGA = TipoEvento.IMILE_LLEGADA, TipoEvento.IMILE_ENTREGA
CONECTOR = ActorTipo.CONECTOR
PROBLEMA = "application/problem+json"


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def api(client: TestClient, sesion_lucg: Session) -> Iterator[TestClient]:
    """Cliente cuyos endpoints leen en `sesion_lucg` con el contexto de RLS del token."""
    from app.main import app

    def _sesion(p: Annotated[Principal, Depends(principal_actual)]) -> Iterator[Session]:
        fijar_contexto(sesion_lucg, p.org_tipo, uuid.UUID(p.org_id) if p.org_id else None, p.roles)
        try:
            yield sesion_lucg
        finally:
            fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    app.dependency_overrides[sesion_dep] = _sesion
    try:
        yield client
    finally:
        app.dependency_overrides.pop(sesion_dep, None)


@pytest.fixture
def interno(emitir_token: Callable[..., str]) -> dict[str, str]:
    token = emitir_token(app_metadata={"org_tipo": "lucg", "roles": ["coordinador"]})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def de_cuenta(emitir_token: Callable[..., str]) -> Callable[[uuid.UUID], dict[str, str]]:
    def _cabeceras(cuenta_id: uuid.UUID) -> dict[str, str]:
        meta = {"org_tipo": "cuenta", "org_id": str(cuenta_id), "roles": ["usuario_cuenta"]}
        return {"Authorization": f"Bearer {emitir_token(app_metadata=meta)}"}

    return _cabeceras


def _guia() -> str:
    return f"IMAPI{uuid.uuid4().hex[:10].upper()}"


def _llegada(s: Session, cuenta: uuid.UUID, guia: str) -> uuid.UUID:
    r = registrar_evento(s, nuevo_evento(LLEGADA, CONECTOR), envio_nuevo=datos_envio(cuenta, guia))
    return r.envio_id


def _guia_lucg(s: Session, envio_id: uuid.UUID) -> str:
    return str(
        s.execute(text("select guia_lucg from app.envios where id = :id"), {"id": envio_id}).scalar_one()
    )


def _problema(r: Any, status: int, codigo: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith(PROBLEMA)
    assert r.json()["title"] == codigo


# --- resolver (D-08) -------------------------------------------------------------------------------


def test_resolver_200_por_guia_lucg(api: TestClient, sesion_lucg: Session, interno: dict[str, str]) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    envio = _llegada(sesion_lucg, cuenta, _guia())
    guia_lucg = _guia_lucg(sesion_lucg, envio)

    r = api.get("/api/v1/envios/resolver", params={"ref": guia_lucg}, headers=interno)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["resultado"], cuerpo["nivel"]) == ("ENCONTRADO", "guia_lucg")
    assert cuerpo["candidatos"] == [
        {
            "envio_id": str(envio),
            "cuenta_id": str(cuenta),
            "guia_lucg": guia_lucg,
            "estado_operativo": "RECIBIDO_BODEGA",
        }
    ]


def test_resolver_ambiguo_entre_cuentas(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str]
) -> None:
    guia = _guia()
    a, b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    envios = {_llegada(sesion_lucg, a, guia), _llegada(sesion_lucg, b, guia)}

    r = api.get("/api/v1/envios/resolver", params={"ref": guia}, headers=interno)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["resultado"], cuerpo["nivel"]) == ("AMBIGUO", "bulto")
    assert {uuid.UUID(c["envio_id"]) for c in cuerpo["candidatos"]} == envios

    # El filtro explícito de cuenta deshace la ambigüedad.
    r = api.get("/api/v1/envios/resolver", params={"ref": guia, "cuenta_id": str(a)}, headers=interno)
    assert r.json()["resultado"] == "ENCONTRADO"


def test_resolver_404_problem_json(api: TestClient, interno: dict[str, str]) -> None:
    r = api.get("/api/v1/envios/resolver", params={"ref": _guia()}, headers=interno)
    _problema(r, 404, "REFERENCIA_NO_ENCONTRADA")


@pytest.mark.parametrize("ref", ["", "X" * 101, "   "])
def test_resolver_422_ref_vacia_o_larga(api: TestClient, interno: dict[str, str], ref: str) -> None:
    r = api.get("/api/v1/envios/resolver", params={"ref": ref}, headers=interno)
    assert r.status_code == 422, r.text


def test_resolver_422_sin_ref(api: TestClient, interno: dict[str, str]) -> None:
    assert api.get("/api/v1/envios/resolver", headers=interno).status_code == 422


def test_resolver_cuenta_no_ve_otra_cuenta(
    api: TestClient, sesion_lucg: Session, de_cuenta: Callable[[uuid.UUID], dict[str, str]]
) -> None:
    a, b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    guia_a, guia_b = _guia(), _guia()
    envio_a = _llegada(sesion_lucg, a, guia_a)
    _llegada(sesion_lucg, b, guia_b)

    _problema(
        api.get("/api/v1/envios/resolver", params={"ref": guia_b}, headers=de_cuenta(a)),
        404,
        "REFERENCIA_NO_ENCONTRADA",
    )
    propio = api.get("/api/v1/envios/resolver", params={"ref": guia_a}, headers=de_cuenta(a))
    assert propio.status_code == 200, propio.text
    assert propio.json()["candidatos"][0]["envio_id"] == str(envio_a)


# --- detalle (D-03, regla 7) -----------------------------------------------------------------------


def test_detalle_200_con_bultos_referencias_y_eventos(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str]
) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    llegada = nuevo_evento(LLEGADA, CONECTOR)
    envio = registrar_evento(sesion_lucg, llegada, envio_nuevo=datos_envio(cuenta, guia)).envio_id
    entrega = nuevo_evento(ENTREGA, CONECTOR, envio_id=envio)
    registrar_evento(sesion_lucg, entrega)

    r = api.get(f"/api/v1/envios/{envio}", headers=interno)
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["id"] == str(envio) and e["cuenta_id"] == str(cuenta)
    assert e["guia_lucg"] == _guia_lucg(sesion_lucg, envio)
    assert (e["estado_operativo"], e["custodia_tipo"]) == ("ENTREGADO", "DESTINATARIO")
    assert e["estado_facturacion"] == "FACTURABLE"
    assert [(b["codigo"], b["estado"]) for b in e["bultos"]] == [(guia, "ENTREGADO")]
    assert e["referencias"] == [{"tipo": "guia_aliado", "valor": guia}]
    assert [ev["id"] for ev in e["eventos"]] == [str(llegada.id), str(entrega.id)]
    assert [ev["tipo"] for ev in e["eventos"]] == ["IMILE_LLEGADA", "IMILE_ENTREGA"]
    horas = [ev["hora_servidor"] for ev in e["eventos"]]
    assert horas == sorted(horas)
    # Regla 7: las horas salen en UTC con zona explícita.
    for hora in [*horas, e["creado_en"], *(ev["hora_dispositivo"] for ev in e["eventos"])]:
        assert hora.endswith("Z"), hora
    assert all("coordenadas" not in ev for ev in e["eventos"])


def test_detalle_404_inexistente(api: TestClient, interno: dict[str, str]) -> None:
    _problema(api.get(f"/api/v1/envios/{uuid.uuid4()}", headers=interno), 404, "ENVIO_NO_ENCONTRADO")


def test_detalle_404_de_otra_cuenta(
    api: TestClient, sesion_lucg: Session, de_cuenta: Callable[[uuid.UUID], dict[str, str]]
) -> None:
    a, b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    envio_b = _llegada(sesion_lucg, b, _guia())
    _problema(api.get(f"/api/v1/envios/{envio_b}", headers=de_cuenta(a)), 404, "ENVIO_NO_ENCONTRADO")
    assert api.get(f"/api/v1/envios/{envio_b}", headers=de_cuenta(b)).status_code == 200


def test_detalle_422_id_no_uuid(api: TestClient, interno: dict[str, str]) -> None:
    assert api.get("/api/v1/envios/no-es-uuid", headers=interno).status_code == 422


def test_resolver_no_se_toma_como_id(api: TestClient, interno: dict[str, str]) -> None:
    # Si /{envio_id} se declarara antes, "resolver" daría 422 por uuid inválido y no 404 del resolvedor.
    r = api.get("/api/v1/envios/resolver", params={"ref": _guia()}, headers=interno)
    _problema(r, 404, "REFERENCIA_NO_ENCONTRADA")


# --- autenticación y solo lectura (D-16) -----------------------------------------------------------


@pytest.mark.parametrize(
    "ruta", ["/api/v1/envios/resolver?ref=X", "/api/v1/envios/00000000-0000-4000-8000-000000000000"]
)
def test_sin_token_401(api: TestClient, ruta: str) -> None:
    assert api.get(ruta).status_code == 401


def test_solo_lectura_en_openapi(client: TestClient) -> None:
    rutas = {
        k: v for k, v in client.get("/openapi.json").json()["paths"].items() if k.startswith("/api/v1/envios")
    }
    assert set(rutas) == {"/api/v1/envios/resolver", "/api/v1/envios/{envio_id}"}
    assert all(set(metodos) == {"get"} for metodos in rutas.values())


def test_openapi_sin_nombres_de_esquema_repetidos(client: TestClient) -> None:
    # Dos modelos con el mismo nombre se publican como «app__modules__...»: el cliente TS perdería el nombre.
    esquemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert not [nombre for nombre in esquemas if "__" in nombre]
