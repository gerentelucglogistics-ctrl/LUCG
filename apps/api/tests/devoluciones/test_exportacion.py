"""Excel del lote de devolución (fase 4.1, D-17; T-4.1-29, T-4.1-30): sale del acta congelada."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app.modules.devoluciones import lotes
from app.modules.devoluciones.exportacion import CABECERA, libro_lote
from app.modules.envios.exportacion import MIME_XLSX
from tests.devoluciones.test_pdf import contenido_acta
from tests.envios.conftest import Actores
from tests.fabricas_bodega import crear_envio_bultos
from tests.fabricas_devoluciones import sembrar_lote, sembrar_por_devolver
from tests.inventario.conftest import Cabeceras, principal
from tests.novedades.ayudas_consola import cuenta

URL = "/api/v1/devoluciones/lotes"
GENERADO = datetime(2026, 12, 25, 2, 0, tzinfo=UTC)

Pedir = Callable[..., httpx.Response]


def _hojas(datos: bytes) -> dict[str, list[tuple[Any, ...]]]:
    libro = load_workbook(BytesIO(datos))
    return {h.title: [tuple(f) for f in h.iter_rows(values_only=True)] for h in libro.worksheets}


def _textos(datos: bytes) -> str:
    return " ".join(str(v) for filas in _hojas(datos).values() for f in filas for v in f if v is not None)


@pytest.mark.parametrize("n", [20, 500])
def test_una_fila_por_bulto_en_el_orden_del_acta(n: int) -> None:
    hojas = _hojas(libro_lote(contenido_acta(n), referencia_aliado=None, generado=GENERADO))

    assert list(hojas) == ["Bultos", "Lote"]
    assert CABECERA == (
        "Lote",
        "Guía LUCG",
        "Referencia",
        "Bulto",
        "Motivo",
        "Motivo CRC",
        "Cerrado (hora de Bogotá)",
    )
    cabecera, *filas = hojas["Bultos"]
    assert cabecera == CABECERA
    assert [f[3] for f in filas] == [f"BULTO-{i:04d}" for i in range(n)]
    cerrado = datetime(2026, 12, 24, 15, 30)  # 20:30 UTC en America/Bogota, sin zona
    assert filas[0] == (7, "LUCG000000", "REF-0000", "BULTO-0000", "Rechazado", "Rehusado", cerrado)


def test_la_hoja_lote_lleva_la_referencia_de_devolucion() -> None:
    hojas = _hojas(libro_lote(contenido_acta(3), referencia_aliado="DEV-9", generado=GENERADO))

    assert hojas["Lote"] == [
        ("Lote", 7),
        ("Cuenta", "Cuenta Ñandú S.A.S."),
        ("Referencia de devolución", "DEV-9"),
        ("Cerrado (hora de Bogotá)", datetime(2026, 12, 24, 15, 30)),
        ("Bultos", 3),
        ("Generado (hora de Bogotá)", datetime(2026, 12, 24, 21, 0)),
    ]


def test_ningun_texto_se_vuelve_formula_y_la_referencia_nula_queda_vacia() -> None:
    contenido = contenido_acta(2, referencia="=1+1")
    contenido["renglones"][1]["referencia"] = None
    contenido["cuenta"]["nombre"] = "=HIPERVINCULO()"

    libro = load_workbook(BytesIO(libro_lote(contenido, referencia_aliado="=2+2", generado=GENERADO)))

    for celda in (libro["Bultos"]["C2"], libro["Lote"]["B2"], libro["Lote"]["B3"]):
        assert celda.data_type == "s" and str(celda.value).startswith("="), celda
    assert libro["Bultos"]["C3"].value is None


@pytest.fixture
def pedir(api: TestClient, cabeceras: Cabeceras) -> Pedir:
    def _pedir(lote: uuid.UUID, rol: str = "bodega") -> httpx.Response:
        r: httpx.Response = api.get(f"{URL}/{lote}/exportacion", headers=cabeceras(rol, None))
        return r

    return _pedir


def test_descarga_el_lote_cerrado_sin_datos_personales(
    sesion_lucg: Session, actores: Actores, pedir: Pedir
) -> None:
    c = cuenta(sesion_lucg)
    datos = {
        "destinatario": {"nombre": "Zuleima Destinataria", "telefono": "3009998877"},
        "direccion": "Calle Secreta 45",
    }
    e = crear_envio_bultos(sesion_lucg, c, n=2, actores=actores, datos=datos)
    sembrar_por_devolver(sesion_lucg, e.envio_id, actores["coordinador"], "OTRO")
    lote = sembrar_lote(sesion_lucg, c, e.bultos, actor=actores["coordinador"])
    lotes.cerrar_lote(sesion_lucg, principal(actores, "bodega"), lote_id=lote, clave=str(uuid.uuid4()))
    sesion_lucg.commit()
    lotes.cambiar_referencia(
        sesion_lucg,
        principal(actores, "bodega"),
        lote_id=lote,
        referencia="DEV-ALIADO-9",
        clave=str(uuid.uuid4()),
    )

    r = pedir(lote)

    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == MIME_XLSX
    hojas = _hojas(r.content)
    numero = hojas["Lote"][0][1]
    assert r.headers["content-disposition"] == f'attachment; filename="devolucion-{numero}.xlsx"'
    assert [f[4:6] for f in hojas["Bultos"][1:]] == [("Otro motivo", "Otros")] * 2
    assert hojas["Lote"][2] == ("Referencia de devolución", "DEV-ALIADO-9")
    texto = _textos(r.content)
    for dato in ("Zuleima", "3009998877", "Calle Secreta", "Preparación de prueba"):
        assert dato not in texto, dato


@pytest.mark.parametrize("estado", ["ABIERTO", "ANULADO"])
def test_lote_sin_acta(sesion_lucg: Session, actores: Actores, pedir: Pedir, estado: str) -> None:
    c = cuenta(sesion_lucg)
    e = crear_envio_bultos(sesion_lucg, c, n=1, actores=actores)
    sembrar_por_devolver(sesion_lucg, e.envio_id, actores["coordinador"])
    lote = sembrar_lote(sesion_lucg, c, e.bultos, estado, actor=actores["coordinador"])

    r = pedir(lote)

    assert (r.status_code, r.json()["title"]) == (409, "LOTE_SIN_ACTA")


def test_lote_inexistente_y_sin_permiso(pedir: Pedir) -> None:
    r = pedir(uuid.uuid4())
    assert (r.status_code, r.json()["title"]) == (404, "LOTE_NO_ENCONTRADO")
    assert pedir(uuid.uuid4(), rol="repartidor").status_code == 403
