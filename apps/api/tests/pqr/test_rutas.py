"""Rutas de PQR (fase 4.3; D-01 a D-05 y D-09; T-4.3-31 y T-4.3-33): el ciclo completo por HTTP y quién puede
pedir qué."""

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.adjuntos import MAX_BYTES_PDF
from app.core.permisos import PERMISOS
from app.modules.pqr import router as router_pqr
from tests.conftest import StorageFalso
from tests.envios.conftest import Actores
from tests.fabricas_bodega import crear_envio_bultos
from tests.pqr.conftest import cuerpo_pqr

URL = "/api/v1/pqr"
PDF = b"%PDF-1.7 respuesta de prueba"
_ID = "00000000-0000-4000-8000-0000000000ff"

Pedir = Callable[..., httpx.Response]

#: Las doce rutas de la PQR.
RUTAS: list[tuple[str, str]] = [
    ("GET", ""),
    ("POST", ""),
    ("GET", "/responsables"),
    ("GET", "/{pqr_id}"),
    ("POST", "/{pqr_id}/notas"),
    ("POST", "/{pqr_id}/respuesta"),
    ("POST", "/{pqr_id}/reapertura"),
    ("POST", "/{pqr_id}/responsable"),
    ("POST", "/{pqr_id}/correccion"),
    ("POST", "/{pqr_id}/siniestro"),
    ("POST", "/{pqr_id}/adjuntos"),
    ("GET", "/{pqr_id}/movimientos/{movimiento_id}/adjunto"),
]


@pytest.fixture
def pedir(
    api_lectura: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    sesion_lucg: Session,
) -> Iterator[Pedir]:
    """`(metodo, ruta, json, rol=, clave=)` bajo `/pqr`. La clave es nueva si no se da; None la omite. La
    subida usa la sesión de la prueba."""
    from app.main import app

    cabeceras: dict[str, dict[str, str]] = {}
    app.dependency_overrides[router_pqr.sesion_sin_transaccion] = lambda: sesion_lucg

    def _pedir(
        metodo: str,
        ruta: str,
        datos: Any = None,
        *,
        rol: str = "coordinador",
        clave: str | None = "",
        archivo: bytes | None = None,
    ) -> httpx.Response:
        if rol not in cabeceras:
            externo = rol == "administrador"
            cabeceras[rol] = cabeceras_lectura(roles=[rol], org_tipo="cuenta" if externo else "lucg")
        h = dict(cabeceras[rol])
        if clave is not None:
            h["Idempotency-Key"] = clave or str(uuid.uuid4())
        if archivo is not None:
            ficheros = {"archivo": ("respuesta.pdf", archivo, "application/pdf")}
            return api_lectura.request(metodo, URL + ruta, files=ficheros, headers=h)
        return api_lectura.request(metodo, URL + ruta, json=datos, headers=h)

    try:
        yield _pedir
    finally:
        app.dependency_overrides.pop(router_pqr.sesion_sin_transaccion, None)


def _ok(r: httpx.Response, estado: int = 200) -> Any:
    assert r.status_code == estado, r.text
    return r.json()


def test_el_ciclo_completo_por_http(
    pedir: Pedir,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    envio = crear_envio_bultos(sesion_lucg, cuenta_directo, n=2, actores=actores)
    nueva = cuerpo_pqr(actores, clase="RECLAMO", motivo_reclamo="DANO", envio_id=str(envio.envio_id))
    clave = str(uuid.uuid4())
    p = _ok(pedir("POST", "", nueva, clave=clave), 201)
    assert _ok(pedir("POST", "", nueva, clave=clave), 201)["id"] == p["id"]
    una = f"/{p['id']}"

    assert [f["id"] for f in _ok(pedir("GET", f"?envio_id={envio.envio_id}"))["filas"]] == [p["id"]]
    p = _ok(pedir("POST", f"{una}/notas", {"texto": "Se pidió la foto"}))
    huella = _ok(pedir("POST", f"{una}/adjuntos", archivo=PDF, clave=None), 201)
    assert huella["mime"] == "application/pdf"
    respuesta = {
        "version": p["version"],
        "texto": "Se entregó la respuesta",
        "fecha": "2026-12-15",
        "canal": "CORREO",
        "archivo_sha256": huella["sha256"],
        "archivo_mime": huella["mime"],
    }
    p = _ok(pedir("POST", f"{una}/respuesta", respuesta))
    assert not sesion_lucg.in_transaction()  # la ruta maneja su transacción: la confirma
    assert p["estado"] == "CERRADA"
    movimiento = p["movimientos"][-1]["id"]
    url = _ok(pedir("GET", f"{una}/movimientos/{movimiento}/adjunto"))
    assert url["segundos"] == 300 and huella["sha256"] in url["url"]

    recurso = {"version": p["version"], "fecha": "2026-12-16", "texto": "No está conforme"}
    p = _ok(pedir("POST", f"{una}/reapertura", recurso))
    assert p["estado"] == "REABIERTA"
    otro = next(r for r in _ok(pedir("GET", "/responsables")) if r["id"] == str(actores["coordinador"]))
    p = _ok(pedir("POST", f"{una}/responsable", {"responsable_id": otro["id"], "version": p["version"]}))
    correccion = {
        "version": p["version"],
        "motivo": "Se digitó mal el motivo",
        "clase": "RECLAMO",
        "motivo_reclamo": "PERDIDA",
        "envio_id": str(envio.envio_id),
        "fecha": "2026-12-16",
    }
    p = _ok(pedir("POST", f"{una}/correccion", correccion))
    siniestro = {
        "version": p["version"],
        "motivo": "No apareció en bodega",
        "bultos": [{"bulto_id": p["envio"]["bultos_siniestrables"][0]["id"], "valor_cobrado": "0"}],
    }
    p = _ok(pedir("POST", f"{una}/siniestro", siniestro))
    assert [m["tipo"] for m in p["movimientos"]] == [
        "REGISTRO",
        "NOTA",
        "RESPUESTA",
        "REAPERTURA",
        "RESPONSABLE",
        "CORRECCION",
        "SINIESTRO",
    ]
    assert _ok(pedir("GET", una))["version"] == p["version"]


@pytest.mark.parametrize("rol", ["bodega", "repartidor", "administrador"])
@pytest.mark.parametrize(("metodo", "ruta"), RUTAS, ids=str)
def test_sin_permiso_403(pedir: Pedir, rol: str, metodo: str, ruta: str) -> None:
    r = pedir(metodo, ruta.format(pqr_id=_ID, movimiento_id=_ID), rol=rol)

    assert r.status_code == 403, r.text


def test_siniestro_sin_permiso_del_evento_403(pedir: Pedir, monkeypatch: pytest.MonkeyPatch) -> None:
    """El coordinador conserva `pqr.gestionar` y pierde `envios.siniestro`."""
    monkeypatch.setitem(PERMISOS, "envios.siniestro", frozenset({"superadministrador"}))
    cuerpo = {
        "version": 1,
        "motivo": "No apareció en bodega",
        "bultos": [{"bulto_id": _ID, "valor_cobrado": "0"}],
    }

    assert pedir("POST", f"/{_ID}/siniestro", cuerpo).status_code == 403
    assert pedir("POST", f"/{_ID}/notas", {"texto": "Nota"}).status_code == 404


@pytest.mark.parametrize(
    ("metodo", "ruta", "datos", "codigo"),
    [
        ("GET", f"/{_ID}", None, "PQR_NO_ENCONTRADA"),
        ("POST", f"/{_ID}/notas", {"texto": "Nota"}, "PQR_NO_ENCONTRADA"),
        (
            "POST",
            f"/{_ID}/respuesta",
            {
                "version": 1,
                "texto": "Respuesta",
                "fecha": "2026-12-15",
                "canal": "CORREO",
                "archivo_sha256": "a" * 64,
                "archivo_mime": "application/pdf",
            },
            "PQR_NO_ENCONTRADA",
        ),
        ("GET", f"/{_ID}/movimientos/{_ID}/adjunto", None, "ADJUNTO_NO_ENCONTRADO"),
    ],
    ids=["ficha", "nota", "respuesta-con-adjunto", "url"],
)
def test_id_inexistente_404(
    pedir: Pedir, storage_falso: StorageFalso, metodo: str, ruta: str, datos: Any, codigo: str
) -> None:
    r = pedir(metodo, ruta, datos)

    assert (r.status_code, r.json()["title"]) == (404, codigo), r.text


def test_lista_con_filtro_contradictorio_422(pedir: Pedir) -> None:
    r = pedir("GET", f"?cuenta_id={_ID}&sin_cuenta=true")

    assert (r.status_code, r.json()["title"]) == (422, "FILTRO_CONTRADICTORIO"), r.text


@pytest.mark.parametrize(
    ("ruta", "datos"),
    [
        ("", {}),
        (f"/{_ID}/notas", {"texto": "Nota"}),
        (f"/{_ID}/reapertura", {"version": 1, "fecha": "2026-12-15", "texto": "Recurso"}),
    ],
    ids=["registrar", "nota", "reapertura"],
)
def test_escritura_sin_clave_400(pedir: Pedir, ruta: str, datos: dict[str, Any]) -> None:
    r = pedir("POST", ruta, datos, clave=None)

    assert (r.status_code, r.json()["title"]) == (400, "IDEMPOTENCY_KEY_REQUERIDA"), r.text


def test_adjunto_de_6_mb_413(pedir: Pedir, actores: Actores, storage_falso: StorageFalso) -> None:
    p = _ok(pedir("POST", "", cuerpo_pqr(actores)), 201)
    grande = PDF + b"0" * (MAX_BYTES_PDF + 1024 * 1024)

    r = pedir("POST", f"/{p['id']}/adjuntos", archivo=grande, clave=None)

    assert (r.status_code, r.json()["title"]) == (413, "ARCHIVO_DEMASIADO_GRANDE"), r.text
    assert not storage_falso


def test_doce_operaciones_y_ninguna_delete() -> None:
    from app.main import app

    operaciones = {
        (metodo.upper(), ruta.removeprefix(URL))
        for ruta, metodos in app.openapi()["paths"].items()
        if ruta.startswith(URL)
        for metodo in metodos
    }
    assert operaciones == set(RUTAS)
