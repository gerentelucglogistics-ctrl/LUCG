"""Teléfono revocado en `/sync/eventos` (fase 3.2, D-02; ADR-030 §3; T-3.2-35).

Revocar no impide subir la cola: los ítems con `hora_dispositivo <= revocado_en` se procesan y quedan anotados
`dispositivo_revocado` (revisión en 3.5); los posteriores → TELEFONO_DESACTIVADO.
"""

import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.fabricas_rutas import ActoresRutas
from tests.sync.conftest import Asignados, Cabeceras, enviar, eventos_del_bulto, item_json, lote, resultados

Registrado = Callable[[str], dict[str, str]]
_FILA = text(
    "select estado, revocado_en, ultima_sincronizacion_en from app.dispositivos_repartidor"
    " where usuario_id = :u and dispositivo_id = :d"
)


@pytest.fixture
def revocado_a(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas, telefono_registrado: Registrado
) -> dict[str, str]:
    """Teléfono de A registrado y luego revocado por el coordinador."""
    h = telefono_registrado("repartidor_a")
    r = api.post(
        f"/api/v1/repartidores/{actores.repartidor_a.repartidor_id}/telefono/revocar",
        json={"motivo": "Teléfono perdido en ruta"},
        headers=cabeceras("coordinador"),
    )
    assert r.status_code == 200, r.text
    return h


def _fila(s: Session, actores: ActoresRutas, h: dict[str, str]) -> dict[str, object]:
    return dict(
        s.execute(_FILA, {"u": actores.repartidor_a.usuario_id, "d": h["X-Dispositivo-Id"]}).mappings().one()
    )


def test_antes_de_revocar_se_acepta_anotado_y_despues_se_rechaza(
    api: TestClient,
    revocado_a: dict[str, str],
    sesion_lucg: Session,
    actores: ActoresRutas,
    hoja_a: uuid.UUID,
    asignados: Asignados,
) -> None:
    s = sesion_lucg
    fila = _fila(s, actores, revocado_a)
    assert fila["estado"] == "REVOCADO"
    revocado_en = fila["revocado_en"]
    assert isinstance(revocado_en, datetime)
    e = asignados(hoja_a, n=3)
    items = [
        item_json(e.bultos[0], hora=revocado_en - timedelta(minutes=5)),
        item_json(e.bultos[1], hora=revocado_en),  # en el borde: todavía cuenta
        item_json(e.bultos[2], hora=revocado_en + timedelta(seconds=1)),
    ]
    assert resultados(enviar(api, revocado_a, lote(items))) == [
        ("aceptado", None),
        ("aceptado", None),
        ("rechazado", "TELEFONO_DESACTIVADO"),
    ]
    for b in e.bultos[:2]:
        [ev] = eventos_del_bulto(s, b)
        assert ev["payload"]["_servidor"]["dispositivo_revocado"] is True
    assert eventos_del_bulto(s, e.bultos[2]) == []


def test_revocado_escribe_ultima_sincronizacion(
    api: TestClient, revocado_a: dict[str, str], sesion_lucg: Session, actores: ActoresRutas
) -> None:
    assert _fila(sesion_lucg, actores, revocado_a)["ultima_sincronizacion_en"] is None
    resultados(enviar(api, revocado_a, lote([item_json(uuid.uuid4(), tipo="ENTREGA")])))
    fila = _fila(sesion_lucg, actores, revocado_a)
    assert isinstance(fila["ultima_sincronizacion_en"], datetime)
    assert fila["estado"] == "REVOCADO"


def test_revocado_sube_la_cola_pero_no_descarga(
    api: TestClient, revocado_a: dict[str, str], hoja_a: uuid.UUID, asignados: Asignados
) -> None:
    """D-02: la cola previa sube; la descarga y la lectura en línea exigen teléfono activo."""
    assert (
        api.get("/api/v1/hojas-ruta/mia/descarga", headers=revocado_a).json()["title"]
        == "DISPOSITIVO_REVOCADO"
    )
    r = enviar(api, revocado_a, lote([item_json(uuid.uuid4(), hora=datetime(2026, 1, 1).astimezone())]))
    assert resultados(r) == [("rechazado", "BULTO_NO_ENCONTRADO")]


def test_reemplazado_por_otro_telefono_sube_su_cola(
    api: TestClient,
    cabeceras_telefono: Cabeceras,
    telefono_registrado: Registrado,
    sesion_lucg: Session,
    actores: ActoresRutas,
    hoja_a: uuid.UUID,
    asignados: Asignados,
) -> None:
    """Registrar otro teléfono (sesión nueva) revoca el anterior con REEMPLAZADO: su cola previa también
    sube."""
    viejo = telefono_registrado("repartidor_a")
    nuevo = cabeceras_telefono("repartidor_a", sesion=str(uuid.uuid4()), dispositivo="tel-nuevo")
    assert api.post("/api/v1/dispositivos", json={"instalada": True}, headers=nuevo).status_code == 201
    revocado_en = _fila(sesion_lucg, actores, viejo)["revocado_en"]
    assert isinstance(revocado_en, datetime)
    e = asignados(hoja_a, n=1)
    cuerpo = lote([item_json(e.bultos[0], hora=revocado_en - timedelta(minutes=1))])
    assert resultados(enviar(api, viejo, cuerpo)) == [("aceptado", None)]
    [ev] = eventos_del_bulto(sesion_lucg, e.bultos[0])
    assert ev["payload"]["_servidor"] == {"dispositivo_revocado": True}
    assert ev["dispositivo_id"] == viejo["X-Dispositivo-Id"]
