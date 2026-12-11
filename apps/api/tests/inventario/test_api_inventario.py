"""Rutas /api/v1/inventario (fase 2.5; D-07, D-08, D-12; T-2.5-36, 39, 40).

Bodega abre, lee y consulta; solo coordinador y superadministrador anulan. Usuarios de cuenta y repartidor
no ven nada del inventario.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.recepcion.contenido import huella
from tests.conftest import StorageFalso
from tests.envios.conftest import Actores
from tests.fabricas import crear_usuario
from tests.fabricas_bodega import crear_envio_bultos
from tests.inventario.conftest import BODEGA_PRINCIPAL, Cabeceras, foto_operativa

URL = "/api/v1/inventario"
HORA = "2026-12-11T10:00:00-05:00"


def _abrir(api: TestClient, h: dict[str, str], **filtros: str) -> Any:
    return api.post(f"{URL}/conteos", json={"bodega_id": str(BODEGA_PRINCIPAL), **filtros}, headers=h)


def _leer(api: TestClient, h: dict[str, str], conteo_id: str, codigo: str) -> Any:
    return api.post(
        f"{URL}/conteos/{conteo_id}/lecturas", json={"codigo": codigo, "hora_dispositivo": HORA}, headers=h
    )


def _anular(api: TestClient, h: dict[str, str], conteo_id: str, motivo: str = "Conteo repetido") -> Any:
    return api.post(f"{URL}/conteos/{conteo_id}/anulacion", json={"motivo": motivo}, headers=h)


def _problema(r: Any, status: int, titulo: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["title"] == titulo


def _abierto(api: TestClient, cabeceras: Cabeceras) -> str:
    r = _abrir(api, cabeceras("bodega"))
    assert r.status_code == 200, r.text
    conteo_id: str = r.json()["id"]
    return conteo_id


# --- bodega cuenta --------------------------------------------------------------------------------------


def test_bodega_lista_bodegas_abre_y_lee(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    antes = foto_operativa(sesion_lucg)
    h = cabeceras("bodega", clave=None)
    r = api.get(f"{URL}/bodegas", headers=h)
    assert r.status_code == 200 and r.json()[0]["id"] == str(BODEGA_PRINCIPAL)

    clave = cabeceras("bodega")
    abierto = _abrir(api, clave)
    assert abierto.status_code == 200, abierto.text
    assert abierto.json()["estado"] == "ABIERTO"
    assert _abrir(api, clave).json() == abierto.json()  # misma clave: mismo conteo
    _problema(_abrir(api, cabeceras("bodega")), 409, "CONTEO_YA_ABIERTO")

    lectura = _leer(api, cabeceras("bodega"), abierto.json()["id"], e.codigos[0])
    assert lectura.status_code == 200, lectura.text
    d = lectura.json()
    assert (d["resultado"], d["codigo_mostrado"], d["leidos"]) == ("LEIDO", e.codigos[0], 1)
    assert set(d) == {"resultado", "guia_lucg", "codigo_mostrado", "leidos"}  # nada esperado ni personal
    assert foto_operativa(sesion_lucg) == antes


def test_bodega_lista_cuentas_para_el_filtro_sin_cuentas_ver(
    api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    """ME-03 (D-12): bodega abre un conteo por cuenta; la lista sale con `inventario.contar`."""
    h = cabeceras("bodega", clave=None)
    assert api.get("/api/v1/cuentas", headers=h).status_code == 403
    r = api.get(f"{URL}/cuentas", headers=h)
    assert r.status_code == 200, r.text
    assert {"id": str(cuenta_directo), "nombre": _nombre(api, r, cuenta_directo)} in r.json()


def _nombre(api: TestClient, r: Any, cuenta_id: uuid.UUID) -> str:
    nombre: str = next(c["nombre"] for c in r.json() if c["id"] == str(cuenta_id))
    return nombre


def test_entrada_invalida_422(api: TestClient, cabeceras: Cabeceras) -> None:
    r = api.post(f"{URL}/conteos", json={"bodega_id": str(BODEGA_PRINCIPAL), "x": 1}, headers=cabeceras())
    assert r.status_code == 422
    _problema(_abrir(api, cabeceras(), filtro_zona_id=str(uuid.uuid4())), 422, "FILTRO_INVALIDO")
    conteo_id = _abierto(api, cabeceras)
    assert _anular(api, cabeceras("coordinador"), conteo_id, motivo="  ").status_code == 422


# --- coordinador anula (D-12) ---------------------------------------------------------------------------


def test_anular_bodega_403_coordinador_200(api: TestClient, cabeceras: Cabeceras) -> None:
    conteo_id = _abierto(api, cabeceras)
    assert _anular(api, cabeceras("bodega"), conteo_id).status_code == 403
    r = _anular(api, cabeceras("coordinador"), conteo_id)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "ANULADO"
    _problema(_leer(api, cabeceras("bodega"), conteo_id, "ALGO"), 409, "CONTEO_CERRADO")
    _problema(_anular(api, cabeceras("superadministrador"), conteo_id), 409, "CONTEO_CERRADO")


@pytest.mark.parametrize("rol", ["repartidor", "cuenta"])
def test_cuenta_y_repartidor_403_en_todas(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    emitir_token: Any,
    cuenta_directo: uuid.UUID,
    rol: str,
) -> None:
    conteo_id = _abierto(api, cabeceras)
    if rol == "cuenta":
        usuario = crear_usuario(sesion_lucg, ["administrador"], org_tipo="cuenta", cuenta_id=cuenta_directo)
        h = {
            "Authorization": f"Bearer {emitir_token(sub=str(usuario))}",
            "Idempotency-Key": str(uuid.uuid4()),
        }
    else:
        h = cabeceras(rol)
    respuestas = [
        api.get(f"{URL}/bodegas", headers=h),
        api.get(f"{URL}/cuentas", headers=h),
        api.get(f"{URL}/conteos", headers=h),
        api.get(f"{URL}/conteos/{conteo_id}", headers=h),
        _abrir(api, h),
        _leer(api, h, conteo_id, "ALGO"),
        _anular(api, h, conteo_id),
    ]
    assert [r.status_code for r in respuestas] == [403] * 7


@pytest.mark.parametrize("ruta", ["abrir", "leer", "anular"])
def test_sin_idempotency_key_400(api: TestClient, cabeceras: Cabeceras, ruta: str) -> None:
    conteo_id = _abierto(api, cabeceras)
    if ruta == "abrir":
        r = _abrir(api, cabeceras("bodega", clave=None))
    elif ruta == "leer":
        r = _leer(api, cabeceras("bodega", clave=None), conteo_id, "ALGO")
    else:
        r = _anular(api, cabeceras("coordinador", clave=None), conteo_id)
    _problema(r, 400, "IDEMPOTENCY_KEY_REQUERIDA")


# --- consulta -------------------------------------------------------------------------------------------


def test_listar_y_detalle(api: TestClient, cabeceras: Cabeceras) -> None:
    conteo_id = _abierto(api, cabeceras)
    _leer(api, cabeceras("bodega"), conteo_id, "NO-EXISTE-1")
    h = cabeceras("bodega", clave=None)

    r = api.get(f"{URL}/conteos", params={"estado": "ABIERTO"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 1 and r.json()["items"][0]["id"] == conteo_id
    item = r.json()["items"][0]
    assert item["totales"] is None and item["abierto_por_nombre"]  # abierto: sin reporte, con quién lo abrió
    assert api.get(f"{URL}/conteos", params={"estado": "OTRO"}, headers=h).status_code == 422

    d = api.get(f"{URL}/conteos/{conteo_id}", headers=h)
    assert d.status_code == 200, d.text
    assert d.json()["leidos"] == 0 and d.json()["huella"] is None
    assert [u["resultado"] for u in d.json()["ultimas"]] == ["NO_IDENTIFICADO"]


def test_detalle_inexistente_404(api: TestClient, cabeceras: Cabeceras) -> None:
    r = api.get(f"{URL}/conteos/{uuid.uuid4()}", headers=cabeceras("bodega", clave=None))
    _problema(r, 404, "CONTEO_NO_ENCONTRADO")


# --- cierre y PDF (D-13; T-2.5-44, T-2.5-45) ------------------------------------------------------------


def _cerrar(api: TestClient, h: dict[str, str], conteo_id: str) -> Any:
    return api.post(f"{URL}/conteos/{conteo_id}/cierre", headers=h)


def test_cerrar_bodega_403_coordinador_200(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=2, actores=actores)
    conteo_id = _abierto(api, cabeceras)
    _leer(api, cabeceras("bodega"), conteo_id, e.codigos[0])
    antes = foto_operativa(sesion_lucg)
    assert _cerrar(api, cabeceras("bodega"), conteo_id).status_code == 403
    h = cabeceras("coordinador")
    r = _cerrar(api, h, conteo_id)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["estado"] == "CERRADO" and d["contenido"]["totales"]["PRESENTE"] >= 1
    grupos = {x["bulto_id"]: x["grupo"] for x in d["contenido"]["renglones"] if x.get("bulto_id")}
    assert grupos[str(e.bultos[0])] == "PRESENTE" and grupos[str(e.bultos[1])] == "NO_ENCONTRADO"
    assert _cerrar(api, h, conteo_id).json() == d  # misma clave: misma respuesta
    _problema(_cerrar(api, cabeceras("coordinador"), conteo_id), 409, "CONTEO_CERRADO")
    _problema(_cerrar(api, cabeceras("coordinador", clave=None), conteo_id), 400, "IDEMPOTENCY_KEY_REQUERIDA")
    assert foto_operativa(sesion_lucg) == antes
    detalle = api.get(f"{URL}/conteos/{conteo_id}", headers=cabeceras("bodega", clave=None))
    assert detalle.json()["contenido"] == d["contenido"]
    assert d["huella"] == huella(d["contenido"])
    lista = api.get(f"{URL}/conteos", params={"estado": "CERRADO"}, headers=cabeceras("bodega", clave=None))
    assert lista.json()["items"][0]["totales"] == d["contenido"]["totales"]


def test_pdf_cerrado_200_abierto_409(
    api: TestClient, cabeceras: Cabeceras, storage_falso: StorageFalso
) -> None:
    conteo_id = _abierto(api, cabeceras)
    h = cabeceras("bodega", clave=None)
    _problema(api.get(f"{URL}/conteos/{conteo_id}/pdf", headers=h), 409, "CONTEO_NO_CERRADO")
    assert _cerrar(api, cabeceras("coordinador"), conteo_id).status_code == 200
    r = api.get(f"{URL}/conteos/{conteo_id}/pdf", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["expira_en_segundos"] == 300 and f"conteos/{conteo_id}.pdf" in r.json()["url"]
    assert any(ruta == f"conteos/{conteo_id}.pdf" for _, ruta in storage_falso)
