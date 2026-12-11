"""Rutas /api/v1/bodega de bloqueos, desbloqueos, corrección de zona, retenidos y foto (fase 2.5, D-06,
D-14..D-18; T-2.5-29..T-2.5-35)."""

import hashlib
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.envios.estados import EstadoOperativo
from tests.bodega.conftest import Cabeceras
from tests.conftest import StorageFalso
from tests.envios.conftest import Actores
from tests.fabricas import crear_usuario
from tests.fabricas_bodega import crear_envio_bultos, crear_zona

URL = "/api/v1/bodega"
HORA = "2026-12-11T10:00:00-05:00"
FOTO = b"\xff\xd8\xff\xe0" + b"foto del bloqueo" * 20
E = EstadoOperativo


def _retener(api: TestClient, h: dict[str, str], envio_id: uuid.UUID, **extra: Any) -> Any:
    cuerpo = {"envio_id": str(envio_id), "motivo": "RETENIDO_POR_CUENTA", "hora_dispositivo": HORA, **extra}
    return api.post(f"{URL}/bloqueos", json=cuerpo, headers=h)


def _desbloquear(api: TestClient, h: dict[str, str], envio_id: uuid.UUID, **extra: Any) -> Any:
    cuerpo = {"envio_id": str(envio_id), "observacion": "Autorizado", "hora_dispositivo": HORA, **extra}
    return api.post(f"{URL}/desbloqueos", json=cuerpo, headers=h)


def _subir(api: TestClient, h: dict[str, str], envio_id: uuid.UUID, datos: bytes) -> Any:
    archivo = {"archivo": ("foto.jpg", datos, "image/jpeg")}
    return api.post(f"{URL}/envios/{envio_id}/fotos", files=archivo, headers=h)


def _problema(r: Any, status: int, titulo: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["title"] == titulo


# --- retener ------------------------------------------------------------------------------------------


def test_retener_con_bodega_y_reenviar(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, actores=actores)
    h = cabeceras("bodega")
    r = _retener(api, h, e.envio_id)
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["envio_id"], d["retenidos"], d["total_bultos"]) == (str(e.envio_id), 3, 3)
    assert _retener(api, h, e.envio_id).json() == d
    _problema(
        _retener(api, h, e.envio_id, motivo="OTRO", observacion="x"), 422, "IDEMPOTENCY_KEY_REUTILIZADA"
    )


def test_retener_sin_idempotency_key_400(api: TestClient, cabeceras: Cabeceras) -> None:
    _problema(_retener(api, cabeceras("bodega", clave=None), uuid.uuid4()), 400, "IDEMPOTENCY_KEY_REQUERIDA")


def test_retener_entrada_invalida_422(api: TestClient, cabeceras: Cabeceras) -> None:
    h = cabeceras("bodega")
    cuerpo = {
        "envio_id": str(uuid.uuid4()),
        "bulto_id": str(uuid.uuid4()),
        "motivo": "OTRO",
        "hora_dispositivo": HORA,
    }
    assert api.post(f"{URL}/bloqueos", json=cuerpo, headers=h).status_code == 422
    assert _retener(api, cabeceras("bodega"), uuid.uuid4(), extra="x").status_code == 422


def test_retener_errores_de_dominio(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, actores=actores)
    _problema(_retener(api, cabeceras("bodega"), e.envio_id, motivo="NO_EXISTE"), 422, "MOTIVO_INVALIDO")
    _problema(_retener(api, cabeceras("bodega"), e.envio_id, motivo="NO_UBICADO"), 409, "NO_UBICADO_INVALIDO")
    asignado = crear_envio_bultos(sesion_lucg, cuenta_directo, estado=E.ASIGNADO, actores=actores)
    _problema(_retener(api, cabeceras("bodega"), asignado.envio_id), 409, "NADA_QUE_RETENER")


def test_retener_sin_permiso_403(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, emitir_token: Any, cuenta_directo: uuid.UUID
) -> None:
    assert _retener(api, cabeceras("repartidor"), uuid.uuid4()).status_code == 403
    usuario = crear_usuario(sesion_lucg, ["administrador"], org_tipo="cuenta", cuenta_id=cuenta_directo)
    h = {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}", "Idempotency-Key": str(uuid.uuid4())}
    assert _retener(api, h, uuid.uuid4()).status_code == 403


# --- desbloquear y corregir zona (T-2.5-29) ------------------------------------------------------------


def test_desbloquear_bodega_403_coordinador_200(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, estado=E.BLOQUEADO_BODEGA, actores=actores)
    assert _desbloquear(api, cabeceras("bodega"), e.envio_id).status_code == 403
    _problema(_desbloquear(api, cabeceras("coordinador"), e.envio_id), 422, "ZONA_REQUERIDA")
    r = _desbloquear(api, cabeceras("coordinador"), e.envio_id, zona_id=str(zona_activa))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["liberados"] == 3 and d["zona"]["id"] == str(zona_activa) and len(d["eventos"]) == 3
    _problema(_desbloquear(api, cabeceras("coordinador"), e.envio_id), 409, "NADA_QUE_RETENER")


def test_desbloquear_sin_observacion_422(api: TestClient, cabeceras: Cabeceras) -> None:
    assert _desbloquear(api, cabeceras("coordinador"), uuid.uuid4(), observacion=" ").status_code == 422


def test_corregir_zona_bodega_403_coordinador_200(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    otra = crear_zona(sesion_lucg)
    cuerpo = {
        "envio_id": str(e.envio_id),
        "zona_id": str(otra),
        "motivo": "Barrio mal anunciado",
        "hora_dispositivo": "2026-12-11T10:00:00-05:00",
    }
    url = f"{URL}/correcciones-zona"
    assert api.post(url, json=cuerpo, headers=cabeceras("bodega")).status_code == 403
    r = api.post(url, json=cuerpo, headers=cabeceras("coordinador"))
    assert r.status_code == 200, r.text
    assert r.json()["zona"]["id"] == str(otra)
    _problema(api.post(url, json=cuerpo, headers=cabeceras("coordinador")), 409, "ZONA_NO_CORREGIBLE")
    assert api.post(url, json={**cuerpo, "motivo": ""}, headers=cabeceras("coordinador")).status_code == 422


# --- retenidos (D-18, T-2.5-34) ------------------------------------------------------------------------


def test_retenidos_con_bodega_200_y_cuenta_403(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    emitir_token: Any,
    cuenta_directo: uuid.UUID,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=2, actores=actores)
    assert (
        _retener(api, cabeceras("bodega"), e.envio_id, motivo="OTRO", observacion="Caja rota").status_code
        == 200
    )
    params: dict[str, str | int] = {
        "cuenta_id": str(cuenta_directo),
        "motivo": "OTRO",
        "posicion": 0,
        "limite": 1,
    }
    r = api.get(f"{URL}/retenidos", params=params, headers=cabeceras("bodega", clave=None))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["total"] == 2 and len(d["renglones"]) == 1
    renglon = d["renglones"][0]
    assert renglon["motivo"] == "OTRO" and renglon["observacion"] == "Caja rota"
    assert renglon["dias_retenido"] == 0 and renglon["desde"].endswith(("Z", "+00:00"))
    assert renglon["retenido_por"] and renglon["zona_propuesta"] is not None
    usuario = crear_usuario(sesion_lucg, ["administrador"], org_tipo="cuenta", cuenta_id=cuenta_directo)
    h = {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}
    assert api.get(f"{URL}/retenidos", headers=h).status_code == 403
    assert (
        api.get(
            f"{URL}/retenidos", params={"limite": 501}, headers=cabeceras("bodega", clave=None)
        ).status_code
        == 422
    )


# --- foto del bloqueo (D-16, T-2.5-32, T-2.5-33) -------------------------------------------------------


def test_foto_ida_y_vuelta(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    h = cabeceras("bodega", clave=None)
    r = _subir(api, h, e.envio_id, FOTO)
    assert r.status_code == 201, r.text
    foto_id = r.json()["foto_id"]
    assert foto_id == hashlib.sha256(FOTO).hexdigest()
    bucket = get_settings().storage_bucket_evidencias
    assert storage_falso[bucket, f"bloqueos/{cuenta_directo}/{foto_id}.jpg"] == FOTO
    assert (bucket, f"recepcion/{cuenta_directo}/{foto_id}.jpg") not in storage_falso
    # Antes de que un BLOQUEADO la referencie, no hay URL.
    _problema(api.get(f"{URL}/envios/{e.envio_id}/fotos/{foto_id}/url", headers=h), 404, "FOTO_NO_ENCONTRADA")
    r = _retener(api, cabeceras("bodega"), e.envio_id, foto_id=foto_id)
    assert r.status_code == 200, r.text
    payload = sesion_lucg.execute(
        text("select payload from app.eventos where id = :i"), {"i": r.json()["eventos"][0]}
    ).scalar_one()
    assert payload["foto_sha256"] == foto_id
    r = api.get(f"{URL}/envios/{e.envio_id}/fotos/{foto_id}/url", headers=h)
    assert r.status_code == 200, r.text
    assert f"bloqueos/{cuenta_directo}/{foto_id}.jpg" in r.json()["url"]
    assert r.json()["expira_en_segundos"] == 300


def test_foto_de_otro_envio_404(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    otro = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    h = cabeceras("bodega", clave=None)
    foto_id = _subir(api, h, e.envio_id, FOTO).json()["foto_id"]
    assert _retener(api, cabeceras("bodega"), e.envio_id, foto_id=foto_id).status_code == 200
    _problema(
        api.get(f"{URL}/envios/{otro.envio_id}/fotos/{foto_id}/url", headers=h), 404, "FOTO_NO_ENCONTRADA"
    )
    assert api.get(f"{URL}/envios/{e.envio_id}/fotos/no-es-sha/url", headers=h).status_code == 422


def test_foto_rechazos(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    h = cabeceras("bodega", clave=None)
    _problema(_subir(api, h, e.envio_id, b"\xff\xd8\xff" + b"0" * (512 * 1024)), 413, "FOTO_DEMASIADO_GRANDE")
    _problema(_subir(api, h, e.envio_id, b"GIF89a no es jpeg"), 422, "FOTO_INVALIDA")
    _problema(_subir(api, h, uuid.uuid4(), FOTO), 404, "ENVIO_NO_ENCONTRADO")
    assert _subir(api, cabeceras("repartidor", clave=None), e.envio_id, FOTO).status_code == 403
    assert storage_falso == {}


@pytest.mark.parametrize(
    "operacion",
    [
        "bodega_retener",
        "bodega_desbloquear",
        "bodega_corregir_zona",
        "bodega_listar_retenidos",
        "bodega_subir_foto",
        "bodega_url_foto",
    ],
)
def test_operation_id_estables(operacion: str) -> None:
    from app.main import app

    ids = {
        op.get("operationId")
        for ruta, metodos in app.openapi()["paths"].items()
        if ruta.startswith(URL)
        for op in metodos.values()
    }
    assert operacion in ids
