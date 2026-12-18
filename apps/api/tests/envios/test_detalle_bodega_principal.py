"""D-15 de 2.2 en el detalle del envío: custodia BODEGA con id nulo se presenta como la bodega principal.

Solo al leer y solo en la vista interna: la proyección guardada sigue con `custodia_id` nulo y la vista de
cuenta sigue sin custodio. `sesion_lucg` se redefine sobre la conexión `postgres` (como test_custodia) para
sembrar el envío legado y otra bodega del catálogo.
"""

import uuid
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.modules.envios.estados import TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    Actores,
    bultos_detalle,
    crear_actores,
    de_usuario,
    envio_dos_bultos,
    envio_imile_legado,
    llevar_a_ruta,
)
from tests.fabricas import BODEGA_PRINCIPAL, CONTEXTO_COORDINADOR, crear_bodega, crear_cuenta


@pytest.fixture
def sesion_lucg(conexion: Connection) -> Iterator[Session]:
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    s = Session(bind=conexion, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def api(api_lectura: TestClient) -> TestClient:
    return api_lectura


@pytest.fixture
def interno(cabeceras_lectura: Callable[..., dict[str, str]]) -> dict[str, str]:
    return cabeceras_lectura(["coordinador"])


@pytest.fixture
def de_cuenta(cabeceras_lectura: Callable[..., dict[str, str]]) -> Callable[[uuid.UUID], dict[str, str]]:
    def _cabeceras(cuenta_id: uuid.UUID) -> dict[str, str]:
        return cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=cuenta_id)

    return _cabeceras


@pytest.fixture
def actores(sesion_lucg: Session) -> Actores:
    return crear_actores(sesion_lucg)


def _codigos() -> list[str]:
    guia = f"LEG{uuid.uuid4().hex[:8].upper()}"
    return [guia, f"{guia}-2"]


def _guardado(s: Session, envio: uuid.UUID) -> uuid.UUID | None:
    fila = s.execute(text("select custodia_id from app.envios where id = :e"), {"e": envio}).scalar_one()
    return None if fila is None else uuid.UUID(str(fila))


def test_legado_interno_ve_la_principal(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str]
) -> None:
    envio = envio_imile_legado(sesion_lucg, crear_cuenta(sesion_lucg), _codigos())
    r = api.get(f"/api/v1/envios/{envio}", headers=interno)
    assert r.status_code == 200, r.text
    e = r.json()
    assert (e["custodia_tipo"], e["custodia_id"]) == ("BODEGA", str(BODEGA_PRINCIPAL))
    assert [b["custodia_id"] for b in e["bultos"]] == [str(BODEGA_PRINCIPAL)] * 2
    assert e["eventos"][0]["ubicacion_id"] is None  # el evento se muestra tal como se guardó


def test_legado_no_escribe(api: TestClient, sesion_lucg: Session, interno: dict[str, str]) -> None:
    envio = envio_imile_legado(sesion_lucg, crear_cuenta(sesion_lucg), _codigos())
    assert api.get(f"/api/v1/envios/{envio}", headers=interno).status_code == 200
    assert _guardado(sesion_lucg, envio) is None
    assert [b["custodia_id"] for b in bultos_detalle(sesion_lucg, envio)] == [None, None]
    ubicaciones = sesion_lucg.execute(
        text("select ubicacion_id from app.eventos where envio_id = :e"), {"e": envio}
    ).scalars()
    assert list(ubicaciones) == [None]


def test_legado_vista_de_cuenta_sin_custodio(
    api: TestClient, sesion_lucg: Session, de_cuenta: Callable[[uuid.UUID], dict[str, str]]
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    envio = envio_imile_legado(sesion_lucg, cuenta, _codigos())
    r = api.get(f"/api/v1/envios/{envio}", headers=de_cuenta(cuenta))
    assert r.status_code == 200, r.text
    e = r.json()
    assert (e["custodia_tipo"], e["custodia_id"]) == ("BODEGA", None)
    assert [b["custodia_id"] for b in e["bultos"]] == [None, None]


def test_bodega_explicita_no_se_reemplaza(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str], actores: Actores
) -> None:
    """Un bulto devuelto a otra bodega activa conserva su id; nunca se cambia por la principal."""
    sesion_lucg.execute(text("reset role"))
    try:
        otra = crear_bodega(sesion_lucg, codigo=f"B{uuid.uuid4().hex[:8].upper()}")
    finally:
        sesion_lucg.execute(text("set local role lucg_api"))
    envio, bultos = envio_dos_bultos(sesion_lucg, crear_cuenta(sesion_lucg))
    llevar_a_ruta(sesion_lucg, actores, envio, bultos[0])
    devolucion = de_usuario(
        actores, TipoEvento.RETORNO_BODEGA, envio_id=envio, bulto_id=bultos[0], ubicacion_id=otra
    )
    registrar_evento(sesion_lucg, devolucion)
    guardados = bultos_detalle(sesion_lucg, envio)
    assert [(b["custodia_tipo"], b["custodia_id"]) for b in guardados] == [
        ("BODEGA", otra),
        ("BODEGA", BODEGA_PRINCIPAL),
    ]

    e = api.get(f"/api/v1/envios/{envio}", headers=interno).json()
    assert [b["custodia_id"] for b in e["bultos"]] == [str(otra), str(BODEGA_PRINCIPAL)]


def test_repartidor_y_ninguna_tal_como_estan(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str], actores: Actores
) -> None:
    envio, bultos = envio_dos_bultos(sesion_lucg, crear_cuenta(sesion_lucg))
    llevar_a_ruta(sesion_lucg, actores, envio)
    e = api.get(f"/api/v1/envios/{envio}", headers=interno).json()
    assert (e["custodia_tipo"], e["custodia_id"]) == ("REPARTIDOR", str(actores["repartidor"]))
    assert {b["custodia_tipo"] for b in e["bultos"]} == {"REPARTIDOR"}

    faltante = de_usuario(
        actores,
        TipoEvento.FALTANTE,
        envio_id=envio,
        bulto_id=bultos[1],
        payload={"observacion": "No volvió al cerrar la ruta"},  # D-11 de 3.4
    )
    registrar_evento(sesion_lucg, faltante)
    e = api.get(f"/api/v1/envios/{envio}", headers=interno).json()
    ninguna = [b for b in e["bultos"] if b["custodia_tipo"] == "NINGUNA"]
    assert [b["custodia_id"] for b in ninguna] == [None]
