"""El conflicto desde `POST /api/v1/sync/eventos` (fase 3.5; D-01..D-03, D-10; ADR-034 §1-§4;
RESEARCH Patrones 1, 2 y 6, Pitfall 1; T-3.5-20..T-3.5-24).

Por HTTP con `api` (la sesión de la prueba se revierte) y el teléfono registrado del repartidor A. El caso
guía es la ENTREGA que sube después de que el coordinador cerró la hoja con los bultos en FALTANTE
(`item_entrega_cerrada`). Sentry se reemplaza por un mock que guarda los mensajes.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any

import pytest
import sentry_sdk
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conflictos import registro
from app.modules.envios import servicio as envios
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.sync import tipos
from app.modules.sync.comun import evento_id_sync
from app.modules.sync.esquemas import ItemSyncIn, ItemSyncOut
from tests.conflictos.conftest import EntregaCerrada, EntregaLista, FabricaEntrega
from tests.entregas.conftest import EnPoder, asignar
from tests.envios.conftest import Actores, retornar_bulto
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.novedades.conftest import item_novedad
from tests.sync.conftest import Asignados, Cabeceras, contexto_coordinador, enviar, item_json, lote

Registrado = Callable[[str], dict[str, str]]

_CONFLICTOS_DEL_ITEM = text("select count(*) from app.conflictos_sync where item_id = :i")
_CONFLICTO = text("select motivo, veces, estado from app.conflictos_sync where id = :id")
_EVENTOS_DEL_ENVIO = text("select count(*) from app.eventos where envio_id = :e")
_EVIDENCIAS_DEL_ITEM = text("select count(*) from app.evidencias_entrega where entrega_id = :i")
_RUTAS_DEL_BULTO = text("select count(*) from app.eventos where bulto_id = :b and tipo = 'RUTA_INICIADA'")


@pytest.fixture
def tel_a(telefono_registrado: Registrado) -> dict[str, str]:
    return telefono_registrado("repartidor_a")


@pytest.fixture
def sentry(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Mensajes enviados a Sentry durante la prueba (solo el texto)."""
    mensajes: list[str] = []

    def _capturar(mensaje: str, *_a: object, **_k: object) -> None:
        mensajes.append(mensaje)

    monkeypatch.setattr(sentry_sdk, "capture_message", _capturar)
    return mensajes


class _Ayer(datetime):
    """Reloj del servicio de eventos un día atrás (como en `tests/sync/test_ruta_iniciada.py`)."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> "_Ayer":
        hora = datetime.now(tz) - timedelta(days=1)
        return cls.fromtimestamp(hora.timestamp(), tz)


@pytest.fixture
def ruta_de_ayer(
    sesion_lucg: Session,
    actores: ActoresRutas,
    operacion: Actores,
    asignados: Asignados,
    en_poder: EnPoder,
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[], tuple[uuid.UUID, dict[str, Any]]]:
    """Un ítem RUTA_INICIADA válido del repartidor A: su bulto está en una hoja EN_CURSO de ayer (D-22 de
    3.3), porque la de hoy está CERRADA en el caso guía. Devuelve (bulto, ítem JSON)."""

    def _ruta() -> tuple[uuid.UUID, dict[str, Any]]:
        s = sesion_lucg
        hoja = crear_hoja(
            s,
            repartidor_id=actores.repartidor_a.repartidor_id,
            vehiculo_id=actores.vehiculo_a,
            fecha=hoy_bogota() - timedelta(days=1),
            estado="EN_CURSO",
        )
        e = asignados(None, n=1)
        with monkeypatch.context() as m:
            m.setattr(envios, "datetime", _Ayer)
            asignar(s, operacion, hoja, e.envio_id, e.bultos)
            en_poder(hoja, e.bultos)
        b = e.bultos[0]
        return b, item_json(tipo="RUTA_INICIADA", payload={"bulto_id": str(b)})

    return _ruta


def _items(r: Any) -> list[tuple[str, str | None, bool]]:
    assert r.status_code == 200, r.text
    return [(i["resultado"], i["motivo"], i["conflicto"]) for i in r.json()["items"]]


def _contar(s: Session, consulta: Any, **params: object) -> int:
    contexto_coordinador(s)
    n: int = s.execute(consulta, params).scalar_one()
    return n


def _conflicto(s: Session, c: EntregaCerrada) -> Any:
    contexto_coordinador(s)
    return s.execute(_CONFLICTO, {"id": evento_id_sync(c.ctx.actor, c.item.id)}).one()


def _guia(c: EntregaCerrada) -> dict[str, Any]:
    return c.item.model_dump(mode="json")


# --- rechazos de negocio → conflicto (D-02, Pitfall 1) ------------------------------------------------------


def test_caso_guia_hoja_cerrada_conflicto_y_el_resto_aceptado(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    item_entrega_cerrada: EntregaCerrada,
    ruta_de_ayer: Callable[[], tuple[uuid.UUID, dict[str, Any]]],
) -> None:
    s, c = sesion_lucg, item_entrega_cerrada
    bulto, ruta = ruta_de_ayer()
    eventos = _contar(s, _EVENTOS_DEL_ENVIO, e=c.lista.envio_id)
    r = enviar(api, tel_a, lote([_guia(c), ruta]))
    assert _items(r) == [("rechazado", "HOJA_CERRADA", True), ("aceptado", None, False)]
    assert _contar(s, _CONFLICTOS_DEL_ITEM, i=c.item.id) == 1
    assert tuple(_conflicto(s, c)) == ("HOJA_CERRADA", 1, "ABIERTO")
    assert _contar(s, _EVENTOS_DEL_ENVIO, e=c.lista.envio_id) == eventos  # 0 eventos del ítem rechazado
    assert _contar(s, _RUTAS_DEL_BULTO, b=bulto) == 1


def test_novedad_sobre_bulto_retornado_ya_en_bodega_conflicto(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    operacion: Actores,
    entrega_lista: FabricaEntrega,
) -> None:
    s = sesion_lucg
    lista: EntregaLista = entrega_lista(bultos=1)
    contexto_coordinador(s)
    retornar_bulto(s, operacion, lista.envio_id, lista.bultos[0])
    i, _ = item_novedad(lista)
    r = enviar(api, tel_a, lote([i.model_dump(mode="json")]))
    assert _items(r) == [("rechazado", "YA_EN_BODEGA", True)]
    assert _contar(s, _CONFLICTOS_DEL_ITEM, i=i.id) == 1


# --- rechazos técnicos → Sentry (D-01) ----------------------------------------------------------------------


def test_tecnico_payload_invalido_va_a_sentry_sin_payload(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
    sentry: list[str],
) -> None:
    e = asignados(hoja_a, n=1)
    secreto = "CODIGO-LEIDO-SECRETO"
    malo = item_json(payload={"bulto_id": str(e.bultos[0]), "leido_por": "nfc", "codigo_leido": secreto})
    r = enviar(api, tel_a, lote([malo]))
    assert _items(r) == [("rechazado", "PAYLOAD_INVALIDO", False)]
    assert _contar(sesion_lucg, _CONFLICTOS_DEL_ITEM, i=malo["id"]) == 0
    [mensaje] = sentry
    assert "PAYLOAD_INVALIDO" in mensaje and "CUSTODIA_REPARTIDOR" in mensaje and malo["id"] in mensaje
    assert secreto not in mensaje and str(e.bultos[0]) not in mensaje


def test_tecnico_tipo_no_admitido_va_a_sentry(
    api: TestClient, tel_a: dict[str, str], sesion_lucg: Session, sentry: list[str]
) -> None:
    i = item_json(uuid.uuid4(), tipo="TIPO_FUTURO")
    assert _items(enviar(api, tel_a, lote([i]))) == [("rechazado", "TIPO_NO_ADMITIDO", False)]
    assert _contar(sesion_lucg, _CONFLICTOS_DEL_ITEM, i=i["id"]) == 0
    assert sentry == [f"sync: rechazo técnico TIPO_NO_ADMITIDO (TIPO_FUTURO, {i['id']})"]


# --- reenvío desde el conflicto (D-03, RESEARCH Patrón 2) ---------------------------------------------------


def test_reenvio_tras_reabrir_la_causa_no_reprocesa(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    item_entrega_cerrada: EntregaCerrada,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La causa deja de existir (artificial: el manejador de ENTREGA ahora aceptaría todo; la hoja CERRADA no
    puede reabrirse por el trigger de transiciones) y aun así el ítem con conflicto no se reprocesa
    (T-3.5-21)."""
    s, c = sesion_lucg, item_entrega_cerrada
    assert _items(enviar(api, tel_a, lote([_guia(c)]))) == [("rechazado", "HOJA_CERRADA", True)]
    eventos = _contar(s, _EVENTOS_DEL_ENVIO, e=c.lista.envio_id)
    llamadas: list[object] = []

    def _aceptaria(_s: Session, _ctx: object, item: ItemSyncIn) -> ItemSyncOut:
        llamadas.append(item.id)
        return ItemSyncOut(id=item.id, resultado="aceptado")

    monkeypatch.setitem(tipos.MANEJADORES, "ENTREGA", _aceptaria)
    assert _items(enviar(api, tel_a, lote([_guia(c)]))) == [("rechazado", "HOJA_CERRADA", True)]
    assert llamadas == []
    assert tuple(_conflicto(s, c)) == ("HOJA_CERRADA", 2, "ABIERTO")
    assert _contar(s, _EVENTOS_DEL_ENVIO, e=c.lista.envio_id) == eventos


def test_reenvio_con_el_conflicto_aplicado_responde_el_motivo_original(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    operacion: Actores,
    item_entrega_cerrada: EntregaCerrada,
) -> None:
    s, c = sesion_lucg, item_entrega_cerrada
    enviar(api, tel_a, lote([_guia(c)]))
    contexto_coordinador(s)
    s.execute(
        text(
            "update app.conflictos_sync set estado = 'APLICADO', resuelto_por = :u, resuelto_en = now()"
            " where id = :id"
        ),
        {"u": operacion["coordinador"], "id": evento_id_sync(c.ctx.actor, c.item.id)},
    )
    eventos = _contar(s, _EVENTOS_DEL_ENVIO, e=c.lista.envio_id)
    assert _items(enviar(api, tel_a, lote([_guia(c)]))) == [("rechazado", "HOJA_CERRADA", True)]
    assert _contar(s, _EVENTOS_DEL_ENVIO, e=c.lista.envio_id) == eventos
    assert _conflicto(s, c).estado == "APLICADO"


def test_reutilizado_mismo_id_con_otro_contenido(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    item_entrega_cerrada: EntregaCerrada,
    sentry: list[str],
) -> None:
    s, c = sesion_lucg, item_entrega_cerrada
    enviar(api, tel_a, lote([_guia(c)]))
    otro = _guia(c)
    otro["payload"] = {**otro["payload"], "recaudo": "1000.00"}
    assert _items(enviar(api, tel_a, lote([otro]))) == [("rechazado", "ITEM_REUTILIZADO", False)]
    assert tuple(_conflicto(s, c)) == ("HOJA_CERRADA", 1, "ABIERTO")  # el conflicto no se toca
    assert any("ITEM_REUTILIZADO" in m for m in sentry)


def test_reenvio_del_mismo_lote_devuelve_lo_guardado(
    api: TestClient, tel_a: dict[str, str], sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada
) -> None:
    s, c = sesion_lucg, item_entrega_cerrada
    cuerpo = lote([_guia(c)])
    r1 = enviar(api, tel_a, cuerpo)
    r2 = enviar(api, tel_a, cuerpo)
    assert r2.json() == r1.json()
    assert _items(r2) == [("rechazado", "HOJA_CERRADA", True)]
    assert _conflicto(s, c).veces == 1


# --- falla del registro (T-3.5-24) --------------------------------------------------------------------------


def test_registro_que_falla_no_tumba_el_lote(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    item_entrega_cerrada: EntregaCerrada,
    ruta_de_ayer: Callable[[], tuple[uuid.UUID, dict[str, Any]]],
    sentry: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s, c = sesion_lucg, item_entrega_cerrada
    bulto, ruta = ruta_de_ayer()

    def _rompe(*_a: object) -> bool:
        s.execute(text("select 1/0"))  # deja la transacción en error: solo se deshace su SAVEPOINT
        return True

    monkeypatch.setattr(registro, "registrar", _rompe)
    r = enviar(api, tel_a, lote([_guia(c), ruta]))
    assert _items(r) == [("rechazado", "HOJA_CERRADA", False), ("aceptado", None, False)]
    assert _contar(s, _CONFLICTOS_DEL_ITEM, i=c.item.id) == 0
    assert _contar(s, _RUTAS_DEL_BULTO, b=bulto) == 1
    assert any("no se pudo registrar el conflicto HOJA_CERRADA (DataError)" in m for m in sentry)


def test_registro_sin_envio_resoluble_responde_sin_conflicto(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    item_entrega_cerrada: EntregaCerrada,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    c = item_entrega_cerrada
    monkeypatch.setattr(registro, "registrar", lambda *_a: False)
    assert _items(enviar(api, tel_a, lote([_guia(c)]))) == [("rechazado", "HOJA_CERRADA", False)]
    assert _contar(sesion_lucg, _CONFLICTOS_DEL_ITEM, i=c.item.id) == 0


def test_evidencias_sin_declarar_no_se_promete_el_conflicto(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    item_entrega_cerrada: EntregaCerrada,
    sentry: list[str],
) -> None:
    """WR-02: si las fotos del ítem no se pudieron declarar contra el conflicto (aquí, sus ids ya son de otro
    ítem), el ítem responde `conflicto = false`: el teléfono las retiene y las borra como en un rechazo
    técnico en vez de subirlas para siempre con 404 EVIDENCIA_NO_DECLARADA. El conflicto queda en la
    bandeja y el caso va a Sentry (sin payload)."""
    s, c = sesion_lucg, item_entrega_cerrada
    assert _items(enviar(api, tel_a, lote([_guia(c)]))) == [("rechazado", "HOJA_CERRADA", True)]
    otro = {**_guia(c), "id": str(uuid.uuid4())}  # mismas evidencias, otro ítem
    assert _items(enviar(api, tel_a, lote([otro]))) == [("rechazado", "HOJA_CERRADA", False)]
    assert _contar(s, _CONFLICTOS_DEL_ITEM, i=uuid.UUID(otro["id"])) == 1
    assert any("evidencias sin declarar" in m and otro["id"] in m for m in sentry)
    assert all(c.item.payload["receptor"]["documento"] not in m for m in sentry)


def test_telefono_revocado_conflicto_sin_evidencias(
    api: TestClient,
    tel_a: dict[str, str],
    cabeceras: Cabeceras,
    actores: ActoresRutas,
    sesion_lucg: Session,
    item_entrega_cerrada: EntregaCerrada,
    sentry: list[str],
) -> None:
    """WR-05 (opción 2): la ENTREGA de un teléfono revocado, con hora posterior a la revocación, se rechaza
    TELEFONO_DESACTIVADO y deja su conflicto en la bandeja, pero sin declarar las fotos: el ítem responde
    `conflicto = false` (ruta de WR-02) y una subida de esas fotos responde 404 EVIDENCIA_NO_DECLARADA."""
    s, c = sesion_lucg, item_entrega_cerrada
    r = api.post(
        f"/api/v1/repartidores/{actores.repartidor_a.repartidor_id}/telefono/revocar",
        json={"motivo": "Teléfono perdido en ruta"},
        headers=cabeceras("coordinador"),
    )
    assert r.status_code == 200, r.text
    guia = _guia(c)
    guia["hora_dispositivo"] = (datetime.now(UTC) + timedelta(seconds=1)).isoformat()
    assert _items(enviar(api, tel_a, lote([guia]))) == [("rechazado", "TELEFONO_DESACTIVADO", False)]
    contexto_coordinador(s)
    fila = s.execute(_CONFLICTO, {"id": evento_id_sync(c.ctx.actor, c.item.id)}).one()
    assert tuple(fila) == ("TELEFONO_DESACTIVADO", 1, "ABIERTO")
    assert _contar(s, _EVIDENCIAS_DEL_ITEM, i=c.item.id) == 0
    assert any("evidencias sin declarar TELEFONO_DESACTIVADO" in m for m in sentry)
    foto, datos = next(iter(c.archivos.items()))
    subida = api.post(
        f"/api/v1/evidencias/{foto}",
        files={"archivo": ("foto.jpg", datos, "image/jpeg")},
        headers={**tel_a, "Idempotency-Key": str(foto)},
    )
    assert subida.status_code == 404, subida.text


def test_carrera_mismo_item_otro_contenido_es_item_reutilizado(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    item_entrega_cerrada: EntregaCerrada,
    sentry: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WR-06: dos lotes concurrentes con el mismo ítem y otro contenido (el segundo no ve el conflicto en
    `previo`): el segundo responde ITEM_REUTILIZADO técnico, sin `conflicto`, como en el camino secuencial."""
    s, c = sesion_lucg, item_entrega_cerrada
    assert _items(enviar(api, tel_a, lote([_guia(c)]))) == [("rechazado", "HOJA_CERRADA", True)]
    monkeypatch.setattr(registro, "previo", lambda *_a: None)  # el otro lote aún no lo veía
    otro = _guia(c)
    otro["payload"] = {**otro["payload"], "observaciones": "otro contenido"}
    assert _items(enviar(api, tel_a, lote([otro]))) == [("rechazado", "ITEM_REUTILIZADO", False)]
    assert tuple(_conflicto(s, c)) == ("HOJA_CERRADA", 1, "ABIERTO")
    assert any("ITEM_REUTILIZADO" in m for m in sentry)
