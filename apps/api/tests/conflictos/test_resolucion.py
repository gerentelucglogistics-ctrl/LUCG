"""Resolución de conflictos desde la bandeja: aplicar y descartar (fase 3.5, plan 09; D-05..D-08; ADR-034 §7,
§9; Pitfalls 5, 6 y 7; T-3.5-29..T-3.5-34).

Por HTTP (`POST /api/v1/conflictos/{id}/resolucion`) con `api` (la sesión de la prueba se revierte). Los
conflictos se crean con el gancho real del lote (`ayudas_consola`); lo que se comprueba en la base se lee con
el contexto del coordinador.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conflictos import registro
from app.modules.conflictos.resolucion import NAMESPACE_CONFLICTOS
from app.modules.envios.estados import TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.sync.comun import evento_id_sync, hora_absurda
from tests.conflictos.ayudas_consola import Registrado, conflicto_entrega, conflicto_novedad, envio_en_bodega
from tests.conflictos.conftest import DOCUMENTO, RECAUDO, Cabeceras, EntregaLista, item_entrega
from tests.entregas.conftest import FabricaEntrega, asignar
from tests.envios.conftest import Actores, de_usuario
from tests.fabricas import crear_contrato, crear_cuenta
from tests.fabricas_bodega import crear_envio_bultos
from tests.novedades.conftest import CerrarHoja
from tests.recepcion.conftest import REGLAS_RELACION
from tests.sync.conftest import Contexto, contexto_coordinador

URL = "/api/v1/conflictos"
MOTIVO = "Entregó sin señal; confirmado con el destinatario"
_CON_RECAUDO = {"recaudo_permitido": True}

_EVENTOS = text(
    "select id, tipo, bulto_id, payload, corrige_evento_id, hora_dispositivo, dispositivo_id, actor_id"
    " from app.eventos where envio_id = :e order by hora_servidor, id"
)
_ENVIO = text(
    "select estado_operativo::text as estado, estado_recaudo::text as recaudo from app.envios where id = :e"
)
_BULTOS = text(
    "select id, estado::text as estado, custodia_tipo::text as custodia from app.bultos where envio_id = :e"
)
_CONFLICTO = text(
    "select estado, resuelto_por, resuelto_en, motivo_resolucion, receptor_documento,"
    " receptor_documento_tipo, payload from app.conflictos_sync where id = :id"
)
_EVIDENCIAS = text("select count(*) from app.evidencias_entrega where conflicto_id = :c")
_HOJA_DEL_CONFLICTO = text("select hoja_ruta_id from app.conflictos_sync where id = :id")
_AUDITORIA = text(
    "select count(*) from app.auditoria where accion = 'CORRECCION' and objeto = 'envios' and objeto_id = :e"
)


def _resolver(
    api: TestClient,
    cabeceras: Cabeceras,
    conflicto_id: uuid.UUID,
    accion: str = "APLICAR",
    *,
    motivo: str = MOTIVO,
    rol: str = "coordinador",
    clave: str | None = "",
) -> Any:
    return api.post(
        f"{URL}/{conflicto_id}/resolucion",
        json={"accion": accion, "motivo": motivo},
        headers=cabeceras(rol, clave),
    )


def _filas(s: Session, consulta: Any, **params: object) -> list[Any]:
    contexto_coordinador(s)
    return list(s.execute(consulta, params).mappings().all())


def _uno(s: Session, consulta: Any, **params: object) -> Any:
    [fila] = _filas(s, consulta, **params)
    return fila


def _correcciones(s: Session, envio_id: uuid.UUID) -> list[Any]:
    return [e for e in _filas(s, _EVENTOS, e=envio_id) if e["tipo"] == "CORRECCION"]


def _id_aplicar(conflicto_id: uuid.UUID, sufijo: object) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE_CONFLICTOS, f"aplicar:{conflicto_id}:{sufijo}")


# --- fixtures -------------------------------------------------------------------------------------------


@pytest.fixture
def cerrada(
    sesion_lucg: Session, entrega_lista: FabricaEntrega, hoja_cerrada: CerrarHoja, contexto: Contexto
) -> tuple[EntregaLista, Registrado]:
    """Envío con recaudo de 2 bultos: el primero FALTANTE y el segundo EN_RUTA en la hoja CERRADA; el
    conflicto HOJA_CERRADA de la entrega de los dos (2 fotos, documento y el recaudo igual al monto)."""
    lista = entrega_lista(bultos=2, reglas=_CON_RECAUDO, monto_recaudo=RECAUDO)
    hoja_cerrada(lista, lista.bultos[:1])
    return lista, conflicto_entrega(sesion_lucg, contexto("repartidor_a", hoja=None), lista)


def _entregar_por_correccion(s: Session, operacion: Actores, lista: EntregaLista, bulto: uuid.UUID) -> None:
    """El bulto ya ENTREGADO (otra vía) antes de aplicar."""
    contexto_coordinador(s)
    registrar_evento(
        s,
        de_usuario(
            operacion,
            TipoEvento.CORRECCION,
            envio_id=lista.envio_id,
            bulto_id=bulto,
            payload={
                "estado_destino": "ENTREGADO",
                "custodia": {"tipo": "DESTINATARIO"},
                "motivo": "Otra vía",
            },
        ),
    )


# --- descartar ------------------------------------------------------------------------------------------


def test_descartar_borra_el_documento_sin_eventos(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cerrada: tuple[EntregaLista, Registrado]
) -> None:
    s, (lista, c) = sesion_lucg, cerrada
    eventos = len(_filas(s, _EVENTOS, e=lista.envio_id))
    r = _resolver(api, cabeceras, c.id, "DESCARTAR", motivo="  Duplicado  ")
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["estado"], cuerpo["accion"], cuerpo["recaudo_cobrado"]) == (
        "DESCARTADO",
        "DESCARTAR",
        False,
    )
    assert cuerpo["aviso_recaudo"] is None
    assert [b["estado"] for b in cuerpo["bultos"]] == ["FALTANTE", "EN_RUTA"]
    f = _uno(s, _CONFLICTO, id=c.id)
    assert (f["estado"], f["motivo_resolucion"]) == ("DESCARTADO", "Duplicado")
    assert f["resuelto_por"] is not None and f["resuelto_en"] is not None
    assert (f["receptor_documento"], f["receptor_documento_tipo"]) == (None, None)  # D-07
    assert f["payload"]["receptor"]["nombre"] == "Ana Pérez"  # nota, causa y receptor se conservan
    assert len(_filas(s, _EVENTOS, e=lista.envio_id)) == eventos  # sin eventos
    assert _uno(s, _EVIDENCIAS, c=c.id)["count"] == 2  # las fotos se conservan con el conflicto
    assert DOCUMENTO not in r.text


def test_descartar_una_novedad(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    contexto: Contexto,
) -> None:
    envio = envio_en_bodega(sesion_lucg, operacion)
    c = conflicto_novedad(sesion_lucg, contexto("repartidor_a", hoja=None), envio)
    r = _resolver(api, cabeceras, c.id, "DESCARTAR", rol="superadministrador")
    assert (r.status_code, r.json()["estado"]) == (200, "DESCARTADO")


# --- aplicar: errores -----------------------------------------------------------------------------------


def test_aplicar_novedad_no_aplicable(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, operacion: Actores, contexto: Contexto
) -> None:
    envio = envio_en_bodega(sesion_lucg, operacion)
    c = conflicto_novedad(sesion_lucg, contexto("repartidor_a", hoja=None), envio)
    r = _resolver(api, cabeceras, c.id)
    assert (r.status_code, r.json()["title"]) == (409, "NO_APLICABLE")
    assert _uno(sesion_lucg, _CONFLICTO, id=c.id)["estado"] == "ABIERTO"


def test_aplicar_ya_resuelto_conflicto_resuelto(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cerrada: tuple[EntregaLista, Registrado]
) -> None:
    lista, c = cerrada
    assert _resolver(api, cabeceras, c.id, "DESCARTAR").status_code == 200
    eventos = len(_filas(sesion_lucg, _EVENTOS, e=lista.envio_id))
    for accion in ("APLICAR", "DESCARTAR"):
        r = _resolver(api, cabeceras, c.id, accion)  # otra clave
        assert (r.status_code, r.json()["title"]) == (409, "CONFLICTO_RESUELTO")
    assert len(_filas(sesion_lucg, _EVENTOS, e=lista.envio_id)) == eventos


def test_aplicar_payload_invalido_no_aplicable(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,
    contexto: Contexto,
) -> None:
    """Un ítem ENTREGA que no valida (aquí, sin receptor) no se puede aplicar: solo descartar."""
    lista = entrega_lista(bultos=1)
    c = conflicto_entrega(sesion_lucg, contexto("repartidor_a", hoja=None), lista, receptor=None)
    r = _resolver(api, cabeceras, c.id)
    assert (r.status_code, r.json()["title"]) == (409, "NO_APLICABLE")
    assert _correcciones(sesion_lucg, lista.envio_id) == []


def test_aplicar_inexistente_404(api: TestClient, cabeceras: Cabeceras) -> None:
    r = _resolver(api, cabeceras, uuid.uuid4())
    assert (r.status_code, r.json()["title"]) == (404, "CONFLICTO_NO_ENCONTRADO")


# --- aplicar: la entrega --------------------------------------------------------------------------------


def test_aplicar_dos_bultos_entregado_con_prueba_y_documento(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cerrada: tuple[EntregaLista, Registrado]
) -> None:
    s, (lista, c) = sesion_lucg, cerrada
    [faltante] = [e for e in _filas(s, _EVENTOS, e=lista.envio_id) if e["tipo"] == "FALTANTE"]
    r = _resolver(api, cabeceras, c.id)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["estado"], cuerpo["accion"], cuerpo["avisos"]) == ("APLICADO", "APLICAR", [])
    assert [b["estado"] for b in cuerpo["bultos"]] == ["ENTREGADO", "ENTREGADO"]
    assert DOCUMENTO not in r.text

    correcciones = _correcciones(s, lista.envio_id)
    assert [e["id"] for e in correcciones] == [_id_aplicar(c.id, b) for b in lista.bultos]
    for e, b in zip(correcciones, lista.bultos, strict=True):
        p = e["payload"]
        assert e["bulto_id"] == b and e["actor_id"] is not None
        assert (p["estado_destino"], p["custodia"], p["motivo"]) == (
            "ENTREGADO",
            {"tipo": "DESTINATARIO"},
            MOTIVO,
        )
        assert (p["conflicto_id"], p["entrega_id"]) == (str(c.id), str(c.item.id))
        assert p["hoja_ruta_id"] == str(lista.hoja_id)
        assert (p["receptor_documento_tipo"], p["receptor_documento"]) == ("CC", DOCUMENTO)
        assert (p["receptor_tipo"], p["receptor_nombre"]) == ("DESTINATARIO", "Ana Pérez")
        assert len(p["evidencias"]) == 2 and p["gps"]["precision_m"] == 12
        assert e["hora_dispositivo"] == c.item.hora_dispositivo  # la hora del teléfono (regla 7)
        assert e["dispositivo_id"]
    # El bulto FALTANTE corrige su FALTANTE; el que seguía EN_RUTA no corrige nada.
    assert [e["corrige_evento_id"] for e in correcciones] == [faltante["id"], None]

    assert _uno(s, _ENVIO, e=lista.envio_id)["estado"] == "ENTREGADO"
    assert {b["custodia"] for b in _filas(s, _BULTOS, e=lista.envio_id)} == {"DESTINATARIO"}
    assert _uno(s, _AUDITORIA, e=lista.envio_id)["count"] >= 2
    f = _uno(s, _CONFLICTO, id=c.id)
    assert (f["estado"], f["motivo_resolucion"]) == ("APLICADO", MOTIVO)
    # D-07: el documento pasó a la CORRECCION y no queda copiado en la bandeja.
    assert (f["receptor_documento"], f["receptor_documento_tipo"]) == (None, None)


def test_aplicar_un_bulto_de_dos_entregado_parcial_sin_recaudo(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,
    hoja_cerrada: CerrarHoja,
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=2)
    hoja_cerrada(lista, lista.bultos)
    uno = EntregaLista(lista.cuenta_id, lista.envio_id, lista.bultos[:1], lista.hoja_id, lista.actor)
    c = conflicto_entrega(
        sesion_lucg,
        contexto("repartidor_a", hoja=None),
        uno,
        recaudo=None,
        ubicacion=None,
        ubicacion_falta="SIN_PERMISO",
        observaciones="Portería",
    )
    r = _resolver(api, cabeceras, c.id)
    assert r.status_code == 200, r.text
    assert (r.json()["recaudo_cobrado"], r.json()["aviso_recaudo"]) == (False, None)
    assert [b["estado"] for b in r.json()["bultos"]] == ["ENTREGADO"]
    assert _uno(sesion_lucg, _ENVIO, e=lista.envio_id)["estado"] == "ENTREGADO_PARCIAL"
    [e] = _correcciones(sesion_lucg, lista.envio_id)
    assert (e["payload"]["ubicacion_falta"], e["payload"]["observaciones"]) == ("SIN_PERMISO", "Portería")
    assert "gps" not in e["payload"]


def test_aplicar_omite_el_bulto_ya_entregado(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    cerrada: tuple[EntregaLista, Registrado],
) -> None:
    s, (lista, c) = sesion_lucg, cerrada
    _entregar_por_correccion(s, operacion, lista, lista.bultos[1])
    r = _resolver(api, cabeceras, c.id)
    assert r.status_code == 200, r.text
    assert [(a["bulto_id"], a["codigo"]) for a in r.json()["avisos"]] == [
        (str(lista.bultos[1]), "YA_ENTREGADO")
    ]
    ids = [e["id"] for e in _correcciones(s, lista.envio_id)]
    assert _id_aplicar(c.id, lista.bultos[0]) in ids and _id_aplicar(c.id, lista.bultos[1]) not in ids
    assert _uno(s, _ENVIO, e=lista.envio_id)["estado"] == "ENTREGADO"


def test_aplicar_todos_entregados_nada_que_aplicar(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    cerrada: tuple[EntregaLista, Registrado],
) -> None:
    s, (lista, c) = sesion_lucg, cerrada
    for b in lista.bultos:
        _entregar_por_correccion(s, operacion, lista, b)
    antes = len(_filas(s, _EVENTOS, e=lista.envio_id))
    r = _resolver(api, cabeceras, c.id)
    assert (r.status_code, r.json()["title"]) == (409, "NADA_QUE_APLICAR")
    assert len(_filas(s, _EVENTOS, e=lista.envio_id)) == antes
    assert _uno(s, _CONFLICTO, id=c.id)["estado"] == "ABIERTO"


# --- recaudo (D-08, Pitfall 7) --------------------------------------------------------------------------


def _cobros(s: Session, envio_id: uuid.UUID) -> list[Any]:
    return [e for e in _filas(s, _EVENTOS, e=envio_id) if e["tipo"] == "RECAUDO_COBRADO"]


def test_aplicar_recaudo_igual_se_cobra_en_la_hoja(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cerrada: tuple[EntregaLista, Registrado]
) -> None:
    s, (lista, c) = sesion_lucg, cerrada
    r = _resolver(api, cabeceras, c.id)
    assert (r.json()["recaudo_cobrado"], r.json()["aviso_recaudo"]) == (True, None)
    [cobro] = _cobros(s, lista.envio_id)
    assert cobro["id"] == _id_aplicar(c.id, "RECAUDO_COBRADO")
    p = cobro["payload"]
    assert (p["hoja_ruta_id"], p["valor"], p["medio"]) == (str(lista.hoja_id), str(RECAUDO), "EFECTIVO")
    assert (p["entrega_id"], p["conflicto_id"]) == (str(c.item.id), str(c.id))
    assert _uno(s, _ENVIO, e=lista.envio_id)["recaudo"] == "COBRADO"


def test_recaudo_distinto_se_cobra_lo_reportado_y_avisa(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,
    hoja_cerrada: CerrarHoja,
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1, reglas=_CON_RECAUDO, monto_recaudo=RECAUDO)
    hoja_cerrada(lista, lista.bultos)
    c = conflicto_entrega(sesion_lucg, contexto("repartidor_a", hoja=None), lista, recaudo="80000.00")
    r = _resolver(api, cabeceras, c.id)
    assert r.status_code == 200, r.text
    assert r.json()["recaudo_cobrado"] is True and "80000.00" in r.json()["aviso_recaudo"]
    [cobro] = _cobros(sesion_lucg, lista.envio_id)
    assert cobro["payload"]["valor"] == "80000.00"


def test_recaudo_ya_cobrado_no_se_cobra_y_avisa(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    cerrada: tuple[EntregaLista, Registrado],
) -> None:
    s, (lista, c) = sesion_lucg, cerrada
    contexto_coordinador(s)
    registrar_evento(
        s,
        de_usuario(
            operacion,
            TipoEvento.RECAUDO_COBRADO,
            envio_id=lista.envio_id,
            payload={"hoja_ruta_id": str(lista.hoja_id), "valor": str(RECAUDO), "medio": "EFECTIVO"},
        ),
    )
    r = _resolver(api, cabeceras, c.id)
    assert r.status_code == 200, r.text
    assert r.json()["recaudo_cobrado"] is False and "COBRADO" in r.json()["aviso_recaudo"]
    assert len(_cobros(s, lista.envio_id)) == 1  # solo el anterior


def test_recaudo_sin_hoja_no_se_cobra_y_avisa(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, operacion: Actores, contexto: Contexto
) -> None:
    """El bulto no estaba en ninguna hoja al rechazar el ítem: el cobro no tiene en poder de quién quedar."""
    s = sesion_lucg
    contexto_coordinador(s)
    cuenta = crear_cuenta(s, tipo="DIRECTO")
    crear_contrato(s, cuenta, REGLAS_RELACION | _CON_RECAUDO)
    e = crear_envio_bultos(
        s, cuenta, n=1, estado="DISPONIBLE_ASIGNACION", actores=operacion, datos={"monto_recaudo": RECAUDO}
    )
    sin_hoja = EntregaLista(cuenta, e.envio_id, e.bultos, uuid.uuid4(), uuid.uuid4())
    c = conflicto_entrega(s, contexto("repartidor_a", hoja=None), sin_hoja, motivo="NO_EN_TU_HOJA")
    r = _resolver(api, cabeceras, c.id)
    assert r.status_code == 200, r.text
    assert r.json()["recaudo_cobrado"] is False and "hoja" in r.json()["aviso_recaudo"]
    assert _cobros(s, e.envio_id) == []
    assert _correcciones(s, e.envio_id)[0]["payload"]["hoja_ruta_id"] is None


# --- idempotencia, motivo y permisos (D-05, regla 4) ----------------------------------------------------


def test_misma_clave_misma_respuesta_sin_eventos(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cerrada: tuple[EntregaLista, Registrado]
) -> None:
    lista, c = cerrada
    clave = str(uuid.uuid4())
    primera = _resolver(api, cabeceras, c.id, clave=clave)
    assert primera.status_code == 200, primera.text
    eventos = len(_filas(sesion_lucg, _EVENTOS, e=lista.envio_id))
    segunda = _resolver(api, cabeceras, c.id, clave=clave)
    assert (segunda.status_code, segunda.json()) == (200, primera.json())
    assert len(_filas(sesion_lucg, _EVENTOS, e=lista.envio_id)) == eventos
    otra = _resolver(api, cabeceras, c.id, "DESCARTAR", clave=clave)
    assert otra.status_code == 422, otra.text  # misma clave, otro cuerpo


def test_motivo_en_blanco_422(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cerrada: tuple[EntregaLista, Registrado]
) -> None:
    _, c = cerrada
    for motivo in ("   ", ""):
        assert _resolver(api, cabeceras, c.id, motivo=motivo).status_code == 422
    r = api.post(f"{URL}/{c.id}/resolucion", json={"accion": "APLICAR"}, headers=cabeceras())
    assert r.status_code == 422
    assert _uno(sesion_lucg, _CONFLICTO, id=c.id)["estado"] == "ABIERTO"


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_bodega_y_repartidor_no_resuelven(
    api: TestClient, cabeceras: Cabeceras, cerrada: tuple[EntregaLista, Registrado], rol: str
) -> None:
    _, c = cerrada
    for accion in ("APLICAR", "DESCARTAR"):
        assert _resolver(api, cabeceras, c.id, accion, rol=rol).status_code == 403


def test_sin_idempotency_key_400(
    api: TestClient, cabeceras: Cabeceras, cerrada: tuple[EntregaLista, Registrado]
) -> None:
    _, c = cerrada
    r = _resolver(api, cabeceras, c.id, clave=None)
    assert (r.status_code, r.json()["title"]) == (400, "IDEMPOTENCY_KEY_REQUERIDA")


def test_recaudo_de_bulto_en_hoja_ajena_no_se_cobra_y_avisa_otra_hoja(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,
    contexto: Contexto,
) -> None:
    """CR-01: B reporta la entrega de un bulto que ya está en la hoja de A (LO_TIENE_OTRO). Aplicar no cobra
    en la hoja de A (el dinero lo tiene B), la CORRECCION no queda atribuida a la hoja de A y la bandeja
    avisa OTRA_HOJA antes de aplicar."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1, reglas=_CON_RECAUDO, monto_recaudo=RECAUDO)
    c = conflicto_entrega(s, contexto("repartidor_b", hoja=None), lista, motivo="LO_TIENE_OTRO")
    detalle = api.get(f"{URL}/{c.id}", headers=cabeceras("coordinador"))
    assert detalle.status_code == 200, detalle.text
    # WR-05: B nunca tuvo el bulto asignado → también SIN_RELACION (informativo, Aplicar sigue permitido).
    assert [a["codigo"] for a in detalle.json()["avisos"]] == ["OTRA_HOJA", "SIN_RELACION"]
    r = _resolver(api, cabeceras, c.id)
    assert r.status_code == 200, r.text
    assert r.json()["recaudo_cobrado"] is False and "hoja" in r.json()["aviso_recaudo"]
    assert _cobros(s, lista.envio_id) == []
    assert _correcciones(s, lista.envio_id)[0]["payload"]["hoja_ruta_id"] is None


_HOJA_VIGENTE_ANTERIOR = text(
    "select b.id, b.hoja_ruta_id from unnest(cast(:b as uuid[])) with ordinality as p(id, n)"
    " join app.bultos b on b.id = p.id where b.envio_id = :e order by p.n"
)


def test_recaudo_conflicto_con_hoja_de_otro_repartidor_no_se_cobra(
    monkeypatch: pytest.MonkeyPatch,
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,
    contexto: Contexto,
) -> None:
    """CR-01 (defensa para conflictos registrados antes de la corrección): si la hoja guardada no es del
    repartidor que reportó, aplicar no cobra en ella y avisa."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1, reglas=_CON_RECAUDO, monto_recaudo=RECAUDO)
    # Como lo dejaba el registro anterior: la hoja vigente del bulto (la de A), sin mirar de quién es.
    with monkeypatch.context() as m:
        m.setattr(registro, "_HOJA_VIGENTE", _HOJA_VIGENTE_ANTERIOR)
        c = conflicto_entrega(s, contexto("repartidor_b", hoja=None), lista, motivo="LO_TIENE_OTRO")
    assert _uno(s, _HOJA_DEL_CONFLICTO, id=c.id)["hoja_ruta_id"] == lista.hoja_id
    r = _resolver(api, cabeceras, c.id)
    assert r.status_code == 200, r.text
    assert r.json()["recaudo_cobrado"] is False and "otro repartidor" in r.json()["aviso_recaudo"]
    assert _cobros(s, lista.envio_id) == []


def test_aplicar_sin_recaudo_reportado_con_recaudo_pendiente_avisa(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,
    hoja_cerrada: CerrarHoja,
    contexto: Contexto,
) -> None:
    """WR-01: el teléfono no reportó el cobro (RECAUDO_REQUERIDO) y el envío lo tiene PENDIENTE: aplicar no
    cobra y la respuesta lo avisa (nadie se enteraría de que falta cobrar)."""
    lista = entrega_lista(bultos=1, reglas=_CON_RECAUDO, monto_recaudo=RECAUDO)
    hoja_cerrada(lista, lista.bultos)
    c = conflicto_entrega(
        sesion_lucg, contexto("repartidor_a", hoja=None), lista, recaudo=None, motivo="RECAUDO_REQUERIDO"
    )
    r = _resolver(api, cabeceras, c.id)
    assert r.status_code == 200, r.text
    assert r.json()["recaudo_cobrado"] is False
    assert "no lo reportó" in r.json()["aviso_recaudo"] and "PENDIENTE" in r.json()["aviso_recaudo"]
    assert _cobros(sesion_lucg, lista.envio_id) == []
    assert _uno(sesion_lucg, _ENVIO, e=lista.envio_id)["recaudo"] == "PENDIENTE"


# --- hora del teléfono (WR-04, regla 7) -----------------------------------------------------------------


_HORA_EFECTIVA = text(
    "select app.hora_efectiva(e) as hora, e.payload -> '_servidor' as servidor"
    " from app.eventos e where e.id = :id"
)


def test_aplicar_tras_reasignar_conserva_la_hora_del_telefono(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    hoja_b: uuid.UUID,
    contexto: Contexto,
) -> None:
    """WR-04: el bulto se asigna a una hoja después del rechazo. Aplicar juzga la hora del teléfono como al
    rechazar: la asignación posterior no la descarta y la entrega conserva la hora real (no la del clic del
    coordinador)."""
    s = sesion_lucg
    e = envio_en_bodega(s, operacion)
    lista = EntregaLista(uuid.uuid4(), e.envio_id, list(e.bultos), hoja_b, uuid.uuid4())  # cuenta: no se usa
    hora = datetime.now(UTC) - timedelta(minutes=30)
    con = item_entrega(lista, recaudo=None)
    i = con.item.model_copy(update={"hora_dispositivo": hora})
    ctx = contexto("repartidor_a", hoja=None)
    assert registro.registrar(s, ctx, i, "NO_EN_TU_HOJA") is True
    asignar(s, operacion, hoja_b, lista.envio_id, lista.bultos)  # después del rechazo
    c_id = evento_id_sync(ctx.actor, i.id)
    r = _resolver(api, cabeceras, c_id)
    assert r.status_code == 200, r.text
    [e] = _correcciones(s, lista.envio_id)
    f = _uno(s, _HORA_EFECTIVA, id=e["id"])
    assert f["servidor"] is None or "hora_dispositivo_descartada" not in f["servidor"]
    assert f["hora"] == hora


def test_hora_absurda_hasta_solo_cuenta_las_asignaciones_conocidas(
    sesion_lucg: Session, entrega_lista: FabricaEntrega
) -> None:
    """WR-04: con `hasta`, ANTERIOR_A_ASIGNACION solo mira los ASIGNADO registrados hasta esa hora."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    b = lista.bultos[0]
    antes = datetime.now(UTC) - timedelta(hours=1)
    despues = datetime.now(UTC) + timedelta(hours=1)
    absurda = {"hora_dispositivo_descartada": "ANTERIOR_A_ASIGNACION"}
    assert hora_absurda(s, antes, b, despues) == absurda
    assert hora_absurda(s, antes, b, despues, hasta=despues) == absurda
    assert hora_absurda(s, antes, b, despues, hasta=antes) == {}
    assert hora_absurda(s, despues + timedelta(hours=1), b, despues, hasta=antes) == {
        "hora_dispositivo_descartada": "FUTURA"
    }
