"""Caso guía de la fase 3.5 de punta a punta por HTTP (CONTEXT, Specific Ideas; D-05..D-09, D-14; ADR-034).

Entrega hecha sin señal → bodega confirma el FALTANTE de los dos bultos y registra el regreso (hoja CERRADA) →
el lote sube la ENTREGA guardada (2 fotos, firma y el recaudo) → rechazo HOJA_CERRADA con conflicto → el
teléfono sube las 3 evidencias contra el conflicto → el coordinador aplica con motivo → envío ENTREGADO con su
prueba de entrega (documento enmascarado), `entregado_en` con la hora del teléfono, la marca de entrega propia
y el recaudo en poder del repartidor en la hoja CERRADA, que se legaliza sin reabrirla. Reenviar después el
mismo ítem (mismo lote u otro) no registra nada.
"""

import hashlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios import seguimiento
from app.modules.envios.consulta import PAYLOAD_PRUEBA, PAYLOAD_SENSIBLE
from app.modules.envios.derivacion import MARCA_ENTREGA_PROPIA
from app.modules.sync.comun import evento_id_sync
from app.modules.sync.esquemas import ItemSyncIn
from tests.conflictos.conftest import DOCUMENTO, RECAUDO, Cabeceras, item_entrega
from tests.conftest import StorageFalso
from tests.entregas.conftest import FabricaEntrega, jpeg
from tests.sync.conftest import contexto_coordinador, enviar, lote

API = "/api/v1"
MOTIVO = "Entregó sin señal antes del cierre; el destinatario lo confirma"

_EVENTOS = text("select count(*) from app.eventos where envio_id = :e")


def _contar(s: Session, envio_id: uuid.UUID) -> int:
    contexto_coordinador(s)
    n: int = s.execute(_EVENTOS, {"e": envio_id}).scalar_one()
    return n


def _ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _con_firma(
    item: ItemSyncIn, archivos: dict[uuid.UUID, bytes]
) -> tuple[ItemSyncIn, dict[uuid.UUID, bytes]]:
    """El mismo ítem con una firma además de las 2 fotos."""
    firma_id, firma = uuid.uuid4(), jpeg()
    evidencia = {
        "id": str(firma_id),
        "clase": "FIRMA",
        "sha256": hashlib.sha256(firma).hexdigest(),
        "bytes": len(firma),
    }
    payload = {**item.payload, "evidencias": [*item.payload["evidencias"], evidencia]}
    return item.model_copy(update={"payload": payload}), {**archivos, firma_id: firma}


def test_caso_guia_entrega_sin_senal_tras_el_cierre(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_lectura: Callable[..., dict[str, str]],
    telefono_registrado: Callable[[str], dict[str, str]],
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,
    storage_falso: StorageFalso,
) -> None:
    s = sesion_lucg
    tel = telefono_registrado("repartidor_a")
    lista = entrega_lista(
        bultos=2, reglas={"recaudo_permitido": True, "plazo_dias": 2}, monto_recaudo=RECAUDO
    )
    hoja = f"{API}/hojas-ruta/{lista.hoja_id}"
    # La entrega se hizo en la calle, sin señal: el ítem queda en la cola del teléfono.
    con = item_entrega(lista)
    item, archivos = _con_firma(con.item, con.archivos)

    # 1. Bodega no ve volver los bultos: confirma el FALTANTE de los dos y registra el regreso (CERRADA).
    for b in lista.bultos:
        _ok(
            api.post(
                f"{hoja}/faltantes",
                json={"bulto_id": str(b), "observacion": "No volvió"},
                headers=cabeceras(),
            )
        )
    regreso = {"hora_dispositivo": datetime.now(UTC).isoformat()}
    assert _ok(api.post(f"{hoja}/regreso", json=regreso, headers=cabeceras()))["estado"] == "CERRADA"

    # 2. Vuelve la señal: el lote sube la ENTREGA y se rechaza con conflicto, sin eventos.
    antes = _contar(s, lista.envio_id)
    cuerpo = lote([item.model_dump(mode="json")])
    [res] = _ok(enviar(api, tel, cuerpo))["items"]
    assert (res["resultado"], res["motivo"], res["conflicto"]) == ("rechazado", "HOJA_CERRADA", True)
    assert _contar(s, lista.envio_id) == antes
    conflicto_id = evento_id_sync(lista.actor, item.id)
    conflicto = f"{API}/conflictos/{conflicto_id}"

    # 3. Las 3 evidencias suben ligadas al conflicto (D-09) y la bandeja ya no espera ninguna.
    for evidencia_id, datos in archivos.items():
        r = api.post(
            f"{API}/evidencias/{evidencia_id}",
            files={"archivo": ("e.jpg", datos, "image/jpeg")},
            headers={**tel, "Idempotency-Key": str(evidencia_id)},
        )
        _ok(r)
    detalle = _ok(api.get(conflicto, headers=cabeceras(clave=None)))
    assert (detalle["evidencias_pendientes"], len(detalle["evidencias"])) == (0, 3)
    assert detalle["acciones_permitidas"] == ["APLICAR", "DESCARTAR"]
    assert detalle["documento"] == f"CC ••••{DOCUMENTO[-4:]}"

    # 4. El coordinador aplica con motivo: envío ENTREGADO y recaudo cobrado sin aviso.
    resuelto = _ok(
        api.post(f"{conflicto}/resolucion", json={"accion": "APLICAR", "motivo": MOTIVO}, headers=cabeceras())
    )
    assert (resuelto["estado"], resuelto["recaudo_cobrado"], resuelto["aviso_recaudo"]) == (
        "APLICADO",
        True,
        None,
    )
    assert {b["estado"] for b in resuelto["bultos"]} == {"ENTREGADO"}
    envio = _ok(api.get(f"{API}/envios/{lista.envio_id}", headers=cabeceras(clave=None)))
    assert envio["estado_operativo"] == "ENTREGADO" and envio["estado_recaudo"] == "COBRADO"
    assert MARCA_ENTREGA_PROPIA in envio["marcas"]

    # 5. La prueba de entrega: los dos bultos, 3 evidencias subidas y el documento solo enmascarado.
    [prueba] = _ok(api.get(f"{API}/envios/{lista.envio_id}/entregas", headers=cabeceras(clave=None)))
    assert prueba["entrega_id"] == str(item.id) and sorted(prueba["bultos"]) == sorted(map(str, lista.bultos))
    assert prueba["documento"] == f"CC ••••{DOCUMENTO[-4:]}"
    assert len(prueba["evidencias"]) == 3 and all(e["subida"] and e["url"] for e in prueba["evidencias"])
    assert prueba["evidencias_pendientes"] == 0
    assert datetime.fromisoformat(prueba["hora_dispositivo"]) == item.hora_dispositivo

    # 6. La cuenta ve el envío sin la prueba ni el documento.
    h_cuenta = cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=lista.cuenta_id)
    r = api.get(f"{API}/envios/{lista.envio_id}", headers=h_cuenta)
    assert r.status_code == 200, r.text
    assert DOCUMENTO not in r.text and "conflicto_id" not in r.text
    for ev in r.json()["eventos"]:
        assert not set(ev.get("payload") or {}) & {*PAYLOAD_PRUEBA, *PAYLOAD_SENSIBLE}

    # 7. Seguimiento: `entregado_en` es la hora del teléfono del ítem y lleva la marca de entrega propia.
    contexto_coordinador(s)
    [hecho] = [h for h in seguimiento._hechos(s, lista.cuenta_id) if h.envio_id == lista.envio_id]
    assert hecho.entregado_en == item.hora_dispositivo
    assert MARCA_ENTREGA_PROPIA in hecho.marcas

    # 8. El recaudo queda en poder del repartidor en la hoja CERRADA y se legaliza sin reabrirla (D-08).
    cierre = _ok(api.get(f"{hoja}/cierre", headers=cabeceras(clave=None)))
    assert cierre["hoja"]["estado"] == "CERRADA"
    assert [(c["envio_id"], c["valor"]) for c in cierre["recaudo"]] == [(str(lista.envio_id), str(RECAUDO))]
    legal = _ok(
        api.post(f"{hoja}/legalizaciones", json={"envios": [str(lista.envio_id)]}, headers=cabeceras())
    )
    assert legal["resultados"] == [{"envio_id": str(lista.envio_id), "resultado": "LEGALIZADO"}]
    assert legal["en_poder_restante"] == "0"
    cierre = _ok(api.get(f"{hoja}/cierre", headers=cabeceras(clave=None)))
    assert cierre["hoja"]["estado"] == "CERRADA" and cierre["recaudo"] == []

    # 9. Reenviar el mismo lote, o el mismo ítem en otro lote, no registra nada (D-03).
    despues = _contar(s, lista.envio_id)
    for otro in (cuerpo, lote([item.model_dump(mode="json")])):
        [res] = _ok(enviar(api, tel, otro))["items"]
        assert res["resultado"] == "rechazado" and res["conflicto"] is True
    assert _contar(s, lista.envio_id) == despues
