"""Teléfono revocado en `/sync/eventos` (fase 3.2, D-02; ADR-030 §3; T-3.2-35; WR-01 de la revisión).

Revocar no impide subir la cola: los ítems con `hora_dispositivo <= revocado_en` se procesan y quedan anotados
`dispositivo_revocado` (revisión en 3.5); los posteriores → TELEFONO_DESACTIVADO. El corte no depende solo
del reloj del teléfono: la custodia de un bulto asignado (hora del servidor) después de revocar se rechaza, y
un ítem ya aceptado que se reenvía después de revocar sigue siendo `duplicado`. Desde 3.5 (D-02, Pitfall 2)
TELEFONO_DESACTIVADO es de negocio: las dos salidas (el corte previo y el del manejador) crean conflicto.

Las pruebas corren en una sola transacción: el bulto se asigna antes de revocar para que su ASIGNADO
(`clock_timestamp()`) quede antes de `revocado_en` (también `clock_timestamp()`).
"""

import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.fabricas_rutas import ActoresRutas
from tests.sync.conftest import (
    Asignados,
    Cabeceras,
    contexto_coordinador,
    enviar,
    eventos_del_bulto,
    item_json,
    lote,
    resultados,
)

Registrado = Callable[[str], dict[str, str]]
Revocar = Callable[[], datetime]
_CONFLICTOS = text("select motivo, veces from app.conflictos_sync where item_id = :i")
_FILA = text(
    "select estado, revocado_en, ultima_sincronizacion_en from app.dispositivos_repartidor"
    " where usuario_id = :u and dispositivo_id = :d"
)


def _fila(s: Session, actores: ActoresRutas, h: dict[str, str]) -> dict[str, object]:
    return dict(
        s.execute(_FILA, {"u": actores.repartidor_a.usuario_id, "d": h["X-Dispositivo-Id"]}).mappings().one()
    )


@pytest.fixture
def telefono_a(telefono_registrado: Registrado) -> dict[str, str]:
    """Teléfono de A registrado (ACTIVO)."""
    return telefono_registrado("repartidor_a")


@pytest.fixture
def revocar(
    api: TestClient,
    cabeceras: Cabeceras,
    actores: ActoresRutas,
    sesion_lucg: Session,
    telefono_a: dict[str, str],
) -> Revocar:
    """El coordinador revoca el teléfono de A; devuelve `revocado_en`."""

    def _revocar() -> datetime:
        r = api.post(
            f"/api/v1/repartidores/{actores.repartidor_a.repartidor_id}/telefono/revocar",
            json={"motivo": "Teléfono perdido en ruta"},
            headers=cabeceras("coordinador"),
        )
        assert r.status_code == 200, r.text
        fila = _fila(sesion_lucg, actores, telefono_a)
        assert fila["estado"] == "REVOCADO"
        revocado_en = fila["revocado_en"]
        assert isinstance(revocado_en, datetime)
        return revocado_en

    return _revocar


def test_antes_de_revocar_se_acepta_anotado_y_despues_se_rechaza(
    api: TestClient,
    telefono_a: dict[str, str],
    revocar: Revocar,
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
) -> None:
    s = sesion_lucg
    e = asignados(hoja_a, n=3)
    revocado_en = revocar()
    items = [
        item_json(e.bultos[0], hora=revocado_en - timedelta(minutes=5)),
        item_json(e.bultos[1], hora=revocado_en),  # en el borde: todavía cuenta
        item_json(e.bultos[2], hora=revocado_en + timedelta(seconds=1)),
    ]
    assert resultados(enviar(api, telefono_a, lote(items))) == [
        ("aceptado", None),
        ("aceptado", None),
        ("rechazado", "TELEFONO_DESACTIVADO"),
    ]
    for b in e.bultos[:2]:
        [ev] = eventos_del_bulto(s, b)
        assert ev["payload"]["_servidor"]["dispositivo_revocado"] is True
    assert eventos_del_bulto(s, e.bultos[2]) == []


def test_bulto_asignado_despues_de_revocar_se_rechaza_aunque_la_hora_del_telefono_sea_anterior(
    api: TestClient,
    telefono_a: dict[str, str],
    revocar: Revocar,
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
) -> None:
    """WR-01: el teléfono revocado no descarga la ruta, así que no pudo conocer un bulto asignado después;
    la hora que dice el teléfono no lo salva."""
    revocado_en = revocar()
    e = asignados(hoja_a, n=1)
    cuerpo = lote([item_json(e.bultos[0], hora=revocado_en - timedelta(minutes=1))])
    assert resultados(enviar(api, telefono_a, cuerpo)) == [("rechazado", "TELEFONO_DESACTIVADO")]
    assert eventos_del_bulto(sesion_lucg, e.bultos[0]) == []


def test_aceptado_antes_de_revocar_y_reenviado_despues_es_duplicado(
    api: TestClient,
    telefono_a: dict[str, str],
    revocar: Revocar,
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
) -> None:
    """WR-01: un ítem que ya dejó su evento (aceptado con el teléfono activo, respuesta perdida) se reenvía
    después de revocar: es `duplicado` aunque la hora del teléfono (reloj adelantado) quede después de
    `revocado_en`."""
    e = asignados(hoja_a, n=1)
    adelantado = datetime.now().astimezone() + timedelta(minutes=5)
    original = item_json(e.bultos[0], hora=adelantado)
    assert resultados(enviar(api, telefono_a, lote([original]))) == [("aceptado", None)]
    revocado_en = revocar()
    assert adelantado > revocado_en
    assert resultados(enviar(api, telefono_a, lote([original]))) == [("duplicado", None)]
    [ev] = eventos_del_bulto(sesion_lucg, e.bultos[0])
    assert "dispositivo_revocado" not in ev["payload"].get("_servidor", {})


def test_revocado_escribe_ultima_sincronizacion(
    api: TestClient, telefono_a: dict[str, str], revocar: Revocar, sesion_lucg: Session, actores: ActoresRutas
) -> None:
    revocar()
    assert _fila(sesion_lucg, actores, telefono_a)["ultima_sincronizacion_en"] is None
    resultados(enviar(api, telefono_a, lote([item_json(uuid.uuid4(), tipo="NOVEDAD")])))
    fila = _fila(sesion_lucg, actores, telefono_a)
    assert isinstance(fila["ultima_sincronizacion_en"], datetime)
    assert fila["estado"] == "REVOCADO"


def test_revocado_sube_la_cola_pero_no_descarga(
    api: TestClient, telefono_a: dict[str, str], revocar: Revocar, hoja_a: uuid.UUID, asignados: Asignados
) -> None:
    """D-02: la cola previa sube; la descarga y la lectura en línea exigen teléfono activo."""
    revocar()
    assert (
        api.get("/api/v1/hojas-ruta/mia/descarga", headers=telefono_a).json()["title"]
        == "DISPOSITIVO_REVOCADO"
    )
    r = enviar(api, telefono_a, lote([item_json(uuid.uuid4(), hora=datetime(2026, 1, 1).astimezone())]))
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
    e = asignados(hoja_a, n=1)
    nuevo = cabeceras_telefono("repartidor_a", sesion=str(uuid.uuid4()), dispositivo="tel-nuevo")
    assert api.post("/api/v1/dispositivos", json={"instalada": True}, headers=nuevo).status_code == 201
    revocado_en = _fila(sesion_lucg, actores, viejo)["revocado_en"]
    assert isinstance(revocado_en, datetime)
    cuerpo = lote([item_json(e.bultos[0], hora=revocado_en - timedelta(minutes=1))])
    assert resultados(enviar(api, viejo, cuerpo)) == [("aceptado", None)]
    [ev] = eventos_del_bulto(sesion_lucg, e.bultos[0])
    assert ev["payload"]["_servidor"] == {"dispositivo_revocado": True}
    assert ev["dispositivo_id"] == viejo["X-Dispositivo-Id"]


# --- conflicto del teléfono revocado (fase 3.5; D-02, Pitfall 2) ------------------------------------------


def _conflictos(s: Session, item_id: str) -> list[tuple[str, int]]:
    contexto_coordinador(s)
    return [(f.motivo, f.veces) for f in s.execute(_CONFLICTOS, {"i": item_id})]


def test_conflicto_por_el_corte_previo(
    api: TestClient,
    telefono_a: dict[str, str],
    revocar: Revocar,
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
) -> None:
    """`_posterior_a_revocar`: hora del teléfono posterior a `revocado_en` y sin evento previo."""
    e = asignados(hoja_a, n=1)
    revocado_en = revocar()
    i = item_json(e.bultos[0], hora=revocado_en + timedelta(seconds=1))
    r = enviar(api, telefono_a, lote([i]))
    assert [(x["resultado"], x["motivo"], x["conflicto"]) for x in r.json()["items"]] == [
        ("rechazado", "TELEFONO_DESACTIVADO", True)
    ]
    assert _conflictos(sesion_lucg, i["id"]) == [("TELEFONO_DESACTIVADO", 1)]
    assert eventos_del_bulto(sesion_lucg, e.bultos[0]) == []


def test_conflicto_por_el_corte_del_manejador(
    api: TestClient,
    telefono_a: dict[str, str],
    revocar: Revocar,
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
) -> None:
    """El manejador lanza TELEFONO_DESACTIVADO (bulto asignado después de revocar): conflicto tras el
    rollback."""
    revocado_en = revocar()
    e = asignados(hoja_a, n=1)
    i = item_json(e.bultos[0], hora=revocado_en - timedelta(minutes=1))
    r = enviar(api, telefono_a, lote([i]))
    assert [(x["resultado"], x["motivo"], x["conflicto"]) for x in r.json()["items"]] == [
        ("rechazado", "TELEFONO_DESACTIVADO", True)
    ]
    assert _conflictos(sesion_lucg, i["id"]) == [("TELEFONO_DESACTIVADO", 1)]
    assert eventos_del_bulto(sesion_lucg, e.bultos[0]) == []
