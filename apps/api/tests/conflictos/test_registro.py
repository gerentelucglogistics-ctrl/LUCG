"""Registro del conflicto de un ítem rechazado (fase 3.5; D-02, D-03, D-07, D-09; ADR-034 §2, §3, §5;
T-3.5-15..T-3.5-19).

Se llama `registrar` y `previo` directamente dentro de la sesión de prueba (el gancho en `/sync/eventos` es
del plan 07). Las fotos declaradas contra el conflicto se suben por `POST /evidencias/{id}` con
`storage_falso`.
"""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
import sentry_sdk
from fastapi.testclient import TestClient
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.conflictos.registro import PrevioConflicto, huella, previo, registrar
from app.modules.sync.comun import evento_id_sync
from app.modules.sync.errores import ITEM_REUTILIZADO, RechazoSync
from tests.conflictos.conftest import (
    DOCUMENTO,
    EntregaCerrada,
    FabricaEntrega,
    item_entrega,
)
from tests.conftest import StorageFalso
from tests.sync.conftest import Contexto, item

_CONFLICTO = text("select * from app.conflictos_sync where id = :id")
_EVIDENCIAS = text(
    "select id, evento_id, conflicto_id, declarada_por, subida_en from app.evidencias_entrega"
    " where entrega_id = :e order by id"
)
_EVENTOS = text("select count(*) from app.eventos where envio_id = :e")
_CONFLICTOS_DEL_ITEM = text("select count(*) from app.conflictos_sync where item_id = :i")


def _conflicto(s: Session, conflicto_id: uuid.UUID) -> RowMapping:
    return s.execute(_CONFLICTO, {"id": conflicto_id}).mappings().one()


def _id(c: EntregaCerrada) -> uuid.UUID:
    return evento_id_sync(c.ctx.actor, c.item.id)


def test_registrar_entrega_sobre_hoja_cerrada(
    sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada
) -> None:
    c = item_entrega_cerrada
    s = sesion_lucg
    eventos = s.execute(_EVENTOS, {"e": c.lista.envio_id}).scalar_one()
    assert registrar(s, c.ctx, c.item, "HOJA_CERRADA") is True
    f = _conflicto(s, _id(c))
    assert (f["item_id"], f["cuenta_id"], f["envio_id"]) == (c.item.id, c.lista.cuenta_id, c.lista.envio_id)
    assert f["bultos"] == c.lista.bultos
    assert f["hoja_ruta_id"] == c.lista.hoja_id
    assert (f["tipo"], f["motivo"], f["estado"], f["veces"]) == ("ENTREGA", "HOJA_CERRADA", "ABIERTO", 1)
    assert (f["repartidor_usuario_id"], f["dispositivo_id"], f["lote_id"]) == (
        c.ctx.actor,
        c.ctx.dispositivo_id,
        c.ctx.lote_id,
    )
    assert f["hora_dispositivo"] == c.item.hora_dispositivo
    assert f["huella"] == huella(c.item)
    assert f["payload"]["recaudo"] == c.item.payload["recaudo"]
    assert f["payload"]["evidencias"] == c.item.payload["evidencias"]
    evidencias = s.execute(_EVIDENCIAS, {"e": c.item.id}).all()
    assert sorted(e.id for e in evidencias) == sorted(c.archivos)
    assert {(e.evento_id, e.conflicto_id, e.declarada_por) for e in evidencias} == {
        (None, _id(c), c.ctx.actor)
    }
    assert s.execute(_EVENTOS, {"e": c.lista.envio_id}).scalar_one() == eventos  # no es un evento (regla 2)


def test_registrar_payload_sin_documento_del_receptor(
    sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada
) -> None:
    c = item_entrega_cerrada
    registrar(sesion_lucg, c.ctx, c.item, "HOJA_CERRADA")
    f = _conflicto(sesion_lucg, _id(c))
    assert "documento" not in f["payload"]["receptor"]
    assert "documento_tipo" not in f["payload"]["receptor"]
    assert f["payload"]["receptor"]["nombre"] == "Ana Pérez"
    assert (f["receptor_documento_tipo"], f["receptor_documento"]) == ("CC", DOCUMENTO)
    assert DOCUMENTO not in str(f["payload"])
    assert c.item.payload["receptor"]["documento"] == DOCUMENTO  # el ítem recibido no se toca


def test_registrar_custodia_toma_el_envio_del_bulto(
    sesion_lucg: Session, entrega_lista: FabricaEntrega, contexto: Contexto
) -> None:
    lista = entrega_lista(bultos=2)
    ctx = contexto("repartidor_a", hoja=None)
    i = item(lista.bultos[1])
    assert registrar(sesion_lucg, ctx, i, "NO_EN_TU_HOJA") is True
    f = _conflicto(sesion_lucg, evento_id_sync(ctx.actor, i.id))
    assert (f["envio_id"], f["cuenta_id"], f["bultos"]) == (
        lista.envio_id,
        lista.cuenta_id,
        [lista.bultos[1]],
    )
    assert f["hoja_ruta_id"] == lista.hoja_id
    assert (f["receptor_documento_tipo"], f["receptor_documento"]) == (None, None)


def test_registrar_sin_envio_resoluble_no_escribe(sesion_lucg: Session, contexto: Contexto) -> None:
    ctx = contexto("repartidor_a", hoja=None)
    casos: list[dict[str, Any]] = [
        {},  # sin ids
        {"bulto_id": "no-es-uuid"},
        {"bulto_id": str(uuid.uuid4())},  # bulto inexistente
        {"envio_id": str(uuid.uuid4()), "bultos": [str(uuid.uuid4())]},  # envío inexistente
    ]
    for payload in casos:
        i = item(id=uuid.uuid4(), payload=payload)
        assert registrar(sesion_lucg, ctx, i, "NO_EN_TU_HOJA") is False, payload
        assert sesion_lucg.execute(_CONFLICTOS_DEL_ITEM, {"i": i.id}).scalar_one() == 0


def test_registrar_cuenta_y_bultos_del_envio_real(
    sesion_lucg: Session, entrega_lista: FabricaEntrega, contexto: Contexto
) -> None:
    """T-3.5-15: un bulto de otro envío (de otra cuenta) en el payload no entra al conflicto."""
    propia = entrega_lista(bultos=1)
    ajena = entrega_lista(bultos=1)
    assert propia.cuenta_id != ajena.cuenta_id
    ctx = contexto("repartidor_a", hoja=None)
    con = item_entrega(propia, bultos=[str(ajena.bultos[0]), str(propia.bultos[0])])
    assert registrar(sesion_lucg, ctx, con.item, "HOJA_CERRADA") is True
    f = _conflicto(sesion_lucg, evento_id_sync(ctx.actor, con.item.id))
    assert (f["cuenta_id"], f["envio_id"], f["bultos"]) == (propia.cuenta_id, propia.envio_id, propia.bultos)
    solo_ajenos = item_entrega(propia, bultos=[str(ajena.bultos[0])])
    assert registrar(sesion_lucg, ctx, solo_ajenos.item, "HOJA_CERRADA") is False


def test_registrar_dos_veces_el_mismo_id_una_fila(
    sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada
) -> None:
    """Carrera de dos lotes con el mismo ítem: el upsert deja una sola fila y no redeclara las evidencias."""
    c = item_entrega_cerrada
    assert registrar(sesion_lucg, c.ctx, c.item, "HOJA_CERRADA") is True
    assert registrar(sesion_lucg, c.ctx, c.item, "HOJA_CERRADA") is True
    assert sesion_lucg.execute(_CONFLICTOS_DEL_ITEM, {"i": c.item.id}).scalar_one() == 1
    assert _conflicto(sesion_lucg, _id(c))["veces"] == 2
    assert len(sesion_lucg.execute(_EVIDENCIAS, {"e": c.item.id}).all()) == 2


def test_registrar_evidencias_invalidas_deja_el_conflicto_sin_ellas(
    sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada
) -> None:
    c = item_entrega_cerrada
    invalidas = c.item.model_copy(update={"payload": {**c.item.payload, "evidencias": [{"id": "x"}]}})
    assert registrar(sesion_lucg, c.ctx, invalidas, "HOJA_CERRADA") is False  # WR-02: no se promete
    assert _conflicto(sesion_lucg, _id(c))["estado"] == "ABIERTO"
    assert sesion_lucg.execute(_EVIDENCIAS, {"e": c.item.id}).all() == []
    vacias = c.item.model_copy(update={"id": uuid.uuid4(), "payload": {**c.item.payload, "evidencias": []}})
    assert registrar(sesion_lucg, c.ctx, vacias, "HOJA_CERRADA") is True
    assert sesion_lucg.execute(_EVIDENCIAS, {"e": vacias.id}).all() == []


def test_registrar_evidencia_ya_usada_por_otro_item(
    sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada
) -> None:
    """Un id de evidencia ya declarado por otro ítem: el conflicto se registra igual, sin sus evidencias."""
    c = item_entrega_cerrada
    registrar(sesion_lucg, c.ctx, c.item, "HOJA_CERRADA")
    otro = c.item.model_copy(update={"id": uuid.uuid4()})
    assert registrar(sesion_lucg, c.ctx, otro, "HOJA_CERRADA") is False  # WR-02: no se promete
    assert _conflicto(sesion_lucg, evento_id_sync(c.ctx.actor, otro.id))["estado"] == "ABIERTO"
    assert sesion_lucg.execute(_EVIDENCIAS, {"e": otro.id}).all() == []
    assert len(sesion_lucg.execute(_EVIDENCIAS, {"e": c.item.id}).all()) == 2


def test_registrar_telefono_desactivado_sin_declarar_evidencias(
    sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WR-05 (opción 2): el conflicto de un teléfono revocado se registra (hecho de la calle, ADR-034 §1) pero
    sin declarar sus evidencias; con WR-02 el ítem responde `conflicto = false` y el teléfono trata sus fotos
    como las de un rechazo técnico. La carrera de dos lotes tampoco lo promete; solo el primero va a
    Sentry."""
    mensajes: list[str] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda m, *_a, **_k: mensajes.append(m))
    c = item_entrega_cerrada
    s = sesion_lucg
    assert registrar(s, c.ctx, c.item, "TELEFONO_DESACTIVADO") is False
    f = _conflicto(s, _id(c))
    assert (f["motivo"], f["estado"], f["veces"]) == ("TELEFONO_DESACTIVADO", "ABIERTO", 1)
    assert f["payload"]["evidencias"] == c.item.payload["evidencias"]  # el payload queda completo
    assert s.execute(_EVIDENCIAS, {"e": c.item.id}).all() == []
    assert registrar(s, c.ctx, c.item, "TELEFONO_DESACTIVADO") is False
    assert _conflicto(s, _id(c))["veces"] == 2
    assert len(mensajes) == 1 and "TELEFONO_DESACTIVADO" in mensajes[0] and str(c.item.id) in mensajes[0]
    sin_fotos = c.item.model_copy(
        update={"id": uuid.uuid4(), "payload": {**c.item.payload, "evidencias": []}}
    )
    assert registrar(s, c.ctx, sin_fotos, "TELEFONO_DESACTIVADO") is True  # nada que retener


def test_previo_sin_conflicto(sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada) -> None:
    c = item_entrega_cerrada
    assert previo(sesion_lucg, c.ctx, c.item) is None


def test_previo_mismo_item_cuenta_el_reenvio(
    sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada
) -> None:
    c = item_entrega_cerrada
    registrar(sesion_lucg, c.ctx, c.item, "HOJA_CERRADA")
    sesion_lucg.execute(
        text("update app.conflictos_sync set ultimo_en = ultimo_en - interval '1 minute' where id = :id"),
        {"id": _id(c)},
    )
    antes = _conflicto(sesion_lucg, _id(c))["ultimo_en"]
    assert previo(sesion_lucg, c.ctx, c.item) == PrevioConflicto("HOJA_CERRADA", reutilizado=False)
    f = _conflicto(sesion_lucg, _id(c))
    assert f["veces"] == 2
    assert f["ultimo_en"] > antes


def test_previo_mismo_id_otro_contenido_item_reutilizado(
    sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada
) -> None:
    c = item_entrega_cerrada
    registrar(sesion_lucg, c.ctx, c.item, "HOJA_CERRADA")
    otro = c.item.model_copy(update={"payload": {**c.item.payload, "observaciones": "otro contenido"}})
    assert previo(sesion_lucg, c.ctx, otro) == PrevioConflicto(ITEM_REUTILIZADO, reutilizado=True)
    assert _conflicto(sesion_lucg, _id(c))["veces"] == 1


def test_previo_con_documento_borrado_sigue_reconociendo_el_item(
    sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada
) -> None:
    """La huella se guarda aparte: borrar el documento al resolver (D-07) no cambia la comparación."""
    c = item_entrega_cerrada
    registrar(sesion_lucg, c.ctx, c.item, "HOJA_CERRADA")
    sesion_lucg.execute(
        text(
            "update app.conflictos_sync set receptor_documento = null, receptor_documento_tipo = null"
            " where id = :id"
        ),
        {"id": _id(c)},
    )
    assert previo(sesion_lucg, c.ctx, c.item) == PrevioConflicto("HOJA_CERRADA", reutilizado=False)


def test_sube_la_foto_declarada_contra_el_conflicto(
    api: TestClient,
    sesion_lucg: Session,
    item_entrega_cerrada: EntregaCerrada,
    telefono_registrado: Callable[[str], dict[str, str]],
    storage_falso: StorageFalso,
) -> None:
    c = item_entrega_cerrada
    registrar(sesion_lucg, c.ctx, c.item, "HOJA_CERRADA")
    tel = telefono_registrado("repartidor_a")
    foto, datos = next(iter(c.archivos.items()))
    r = api.post(
        f"/api/v1/evidencias/{foto}",
        files={"archivo": ("foto.jpg", datos, "image/jpeg")},
        headers={**tel, "Idempotency-Key": str(foto)},
    )
    assert r.status_code == 200, r.text
    subidas = {e.id: e.subida_en for e in sesion_lucg.execute(_EVIDENCIAS, {"e": c.item.id})}
    assert subidas[foto] is not None
    otra = next(i for i in c.archivos if i != foto)
    r = api.post(
        f"/api/v1/evidencias/{otra}",
        files={"archivo": ("foto.jpg", datos, "image/jpeg")},
        headers={**tel, "Idempotency-Key": str(otra)},
    )
    assert (r.status_code, r.json()["title"]) == (422, "EVIDENCIA_DISTINTA")


def test_registrar_hoja_de_otro_repartidor_queda_sin_hoja(
    sesion_lucg: Session, entrega_lista: FabricaEntrega, contexto: Contexto
) -> None:
    """CR-01: la hoja del conflicto es la del repartidor que reportó; si el bulto ya está en la hoja de otro
    (LO_TIENE_OTRO, NO_EN_TU_HOJA...), el conflicto queda sin hoja: el recaudo no va a la custodia ajena."""
    lista = entrega_lista(bultos=1)  # en la hoja del repartidor A
    ctx_b = contexto("repartidor_b", hoja=None)
    con = item_entrega(lista)
    assert registrar(sesion_lucg, ctx_b, con.item, "LO_TIENE_OTRO") is True
    f = _conflicto(sesion_lucg, evento_id_sync(ctx_b.actor, con.item.id))
    assert (f["repartidor_usuario_id"], f["hoja_ruta_id"]) == (ctx_b.actor, None)


def test_registrar_mismo_id_otro_contenido_item_reutilizado(
    sesion_lucg: Session, item_entrega_cerrada: EntregaCerrada
) -> None:
    """WR-06: la red de seguridad de dos lotes concurrentes (el upsert, sin pasar por `previo`) compara la
    huella: el mismo ítem con otro contenido es ITEM_REUTILIZADO y no suma `veces` (el segundo contenido no
    se pierde en silencio con `conflicto = true`)."""
    c = item_entrega_cerrada
    assert registrar(sesion_lucg, c.ctx, c.item, "HOJA_CERRADA") is True
    otro = c.item.model_copy(update={"payload": {**c.item.payload, "observaciones": "otro contenido"}})
    with pytest.raises(RechazoSync) as exc:
        registrar(sesion_lucg, c.ctx, otro, "HOJA_CERRADA")
    assert exc.value.codigo == ITEM_REUTILIZADO
    assert _conflicto(sesion_lucg, _id(c))["veces"] == 1
