"""Cerrar el lote de devolución y emitir su acta (fase 4.1, D-03, D-08, D-10, D-15; ADR-035 §4 y §5; T-4.1-23,
T-4.1-24, T-4.1-25 y T-4.1-27).

Por HTTP con la sesión que se revierte: la ruta del cierre usa su propia sesión, que aquí se reemplaza por la
de la prueba. Los envíos y los intentos salen de eventos reales; el lote abierto, de
`tests/fabricas_devoluciones.py`. Las carreras están en `test_concurrencia.py`.
"""

import json
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
import sentry_sdk
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.devoluciones import decisiones
from app.modules.devoluciones import router as router_devoluciones
from app.modules.devoluciones.contenido import ContenidoActaDevolucion
from app.modules.devoluciones.esquemas import DevolverIn
from app.modules.devoluciones.lotes import NAMESPACE_DEVOLUCIONES
from app.modules.envios.devolucion import ADMITE_DEVOLVER
from app.modules.envios.errores import EventoSinPermiso
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.recepcion.contenido import huella
from tests.devoluciones.test_consulta_lote import entrega_imile, imile_por_devolver
from tests.envios.conftest import UBICACION, Actores, hoja_de, nuevo_evento, payload_bodega, retornar_bulto
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_devoluciones import (
    cancelar_por_devolver,
    llevar_bulto,
    sembrar_lote,
    sembrar_por_devolver,
    sembrar_recibo,
)
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras, principal
from tests.novedades.ayudas_consola import con_novedad, cuenta

E = EstadoOperativo
T = TipoEvento
URL = "/api/v1/devoluciones/lotes"
DESTINATARIO = {"nombre": "Zuleima Destinataria", "telefono": "3009998877"}
DIRECCION = "Calle Secreta 45"
OBSERVACION = "Lo pidió la vecina Marleny"

Post = Callable[..., httpx.Response]


@pytest.fixture
def cerrar(api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session) -> Iterator[Post]:
    from app.main import app

    app.dependency_overrides[router_devoluciones.sesion_sin_transaccion] = lambda: sesion_lucg

    def _cerrar(lote: uuid.UUID, *, rol: str = "bodega", clave: str = "") -> httpx.Response:
        r: httpx.Response = api.post(f"{URL}/{lote}/cierre", headers=cabeceras(rol, clave))
        return r

    try:
        yield _cerrar
    finally:
        app.dependency_overrides.pop(router_devoluciones.sesion_sin_transaccion, None)


@pytest.fixture
def ficha(api: TestClient, cabeceras: Cabeceras) -> Callable[[uuid.UUID], httpx.Response]:
    def _ficha(lote: uuid.UUID) -> httpx.Response:
        r: httpx.Response = api.get(f"{URL}/{lote}", headers=cabeceras("bodega", None))
        return r

    return _ficha


Ficha = Callable[[uuid.UUID], httpx.Response]


def _envio(
    s: Session,
    actores: Actores,
    cuenta_id: uuid.UUID,
    *,
    n: int = 1,
    estado: E = E.RECIBIDO_BODEGA,
    motivo: str = "SOLICITADO_POR_CUENTA",
) -> EnvioBultos:
    contexto_coordinador(s)
    datos = {"destinatario": DESTINATARIO, "direccion": DIRECCION}
    e = crear_envio_bultos(s, cuenta_id, n=n, estado=estado, actores=actores, datos=datos)
    sembrar_por_devolver(s, e.envio_id, actores["coordinador"], motivo)
    return e


def _lote(s: Session, actores: Actores, cuenta_id: uuid.UUID, bultos: list[uuid.UUID]) -> uuid.UUID:
    contexto_coordinador(s)
    return sembrar_lote(s, cuenta_id, bultos, actor=actores["coordinador"])


def _fila(s: Session, lote: uuid.UUID) -> dict[str, Any]:
    contexto_coordinador(s)
    fila = s.execute(text("select * from app.lotes_devolucion where id = :l"), {"l": lote}).mappings()
    return dict(fila.one())


def _eventos(s: Session, lote: uuid.UUID) -> list[Any]:
    """Los LOTE_DEVOLUCION del lote."""
    contexto_coordinador(s)
    return list(
        s.execute(
            text(
                "select * from app.eventos where tipo = 'LOTE_DEVOLUCION' and payload ->> 'lote_id' = :l"
                " order by hora_servidor"
            ),
            {"l": str(lote)},
        ).all()
    )


def _auditoria(s: Session, lote: uuid.UUID) -> list[Any]:
    s.execute(text("reset role"))
    try:
        return list(
            s.execute(text("select * from app.auditoria where objeto_id = :l"), {"l": str(lote)}).all()
        )
    finally:
        s.execute(text("set local role lucg_api"))


def _foto(s: Session, lote: uuid.UUID) -> dict[str, Any]:
    """Todo lo que un cierre escribe: los eventos, el lote con sus bultos, las decisiones, los estados y la
    auditoría."""
    fila = _fila(s, lote)
    p = {"l": lote, "c": fila["cuenta_id"]}
    return {
        "lote": fila,
        "eventos": s.execute(text("select count(*) from app.eventos")).scalar_one(),
        "bultos": s.execute(
            text("select * from app.lote_devolucion_bultos where lote_id = :l order by id"), p
        ).all(),
        "decisiones": s.execute(
            text("select * from app.devoluciones where cuenta_id = :c order by id"), p
        ).all(),
        "estados": s.execute(
            text(
                "select id, estado, custodia_tipo, custodia_id from app.bultos where cuenta_id = :c"
                " order by id"
            ),
            p,
        ).all(),
        "auditoria": len(_auditoria(s, lote)),
    }


def _rechazado(r: httpx.Response, codigo: str) -> dict[str, Any]:
    assert (r.status_code, r.json()["title"]) == (409, codigo), r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


# --- el cierre --------------------------------------------------------------------------------------------


def test_cerrar_registra_un_evento_por_bulto_y_congela_el_acta(
    sesion_lucg: Session, actores: Actores, cerrar: Post, ficha: Ficha, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    uno, dos = _envio(s, actores, c, n=2), _envio(s, actores, c)
    bultos = [*uno.bultos, *dos.bultos]
    fuera = _envio(s, actores, c)
    lote = _lote(s, actores, c, bultos)
    commits: list[bool] = []
    confirmar = s.commit
    monkeypatch.setattr(s, "commit", lambda: (commits.append(True), confirmar())[1])

    r = cerrar(lote)
    assert r.status_code == 200, r.text
    assert (r.json()["id"], r.json()["estado"]) == (str(lote), "CERRADO")
    assert commits == [True]  # la ruta confirma antes de responder

    fila = _fila(s, lote)
    eventos = _eventos(s, lote)
    assert {(e.id, e.bulto_id) for e in eventos} == {
        (uuid.uuid5(NAMESPACE_DEVOLUCIONES, f"{lote}:{b}"), b) for b in bultos
    }
    for e in eventos:
        assert (e.actor_tipo, e.actor_id, e.hora_dispositivo) == ("USUARIO", actores["bodega"], None)
        assert e.payload == {
            "lote_id": str(lote),
            "lote_numero": fila["numero"],
            "motivo": "Solicitado por la cuenta",
            "motivo_crc": "Otros",
        }

    estados = s.execute(
        text("select estado::text, custodia_tipo::text, custodia_id from app.bultos where id = any(:b)"),
        {"b": bultos},
    ).all()
    assert [tuple(f) for f in estados] == [("EN_DEVOLUCION", "BODEGA", UBICACION)] * 3
    decisiones_lote = dict(
        s.execute(
            text("select envio_id, (estado, lote_id)::text from app.devoluciones where cuenta_id = :c"),
            {"c": c},
        ).all()
    )
    # Lo que no se escaneó sigue por devolver.
    assert decisiones_lote == {
        uno.envio_id: f"(EN_LOTE,{lote})",
        dos.envio_id: f"(EN_LOTE,{lote})",
        fuera.envio_id: "(POR_DEVOLVER,)",
    }

    contenido = fila["contenido"]
    assert (fila["estado"], fila["cerrado_por"]) == ("CERRADO", actores["bodega"])
    assert fila["huella"] == huella(contenido)
    acta = ContenidoActaDevolucion.model_validate(contenido)
    assert acta.model_dump(mode="json") == contenido
    assert (acta.version, acta.numero, acta.cuenta.id, acta.cerrada_en) == (
        1,
        fila["numero"],
        c,
        fila["cerrado_en"],
    )
    assert (acta.totales.envios, acta.totales.bultos) == (2, 3)
    assert sorted(x.bulto for x in acta.renglones) == sorted([*uno.codigos, *dos.codigos])
    assert [(x.guia, x.bulto) for x in acta.renglones] == sorted((x.guia, x.bulto) for x in acta.renglones)
    assert all(x.referencia for x in acta.renglones)

    [auditado] = _auditoria(s, lote)
    assert (auditado.accion, auditado.valor_nuevo) == (
        "LOTE_DEVOLUCION_CERRADO",
        {"estado": "CERRADO", "huella": fila["huella"], "totales": {"envios": 2, "bultos": 3}},
    )

    detalle = ficha(lote).json()
    nombre = s.execute(
        text("select nombre from app.usuarios where id = :u"), {"u": actores["bodega"]}
    ).scalar_one()
    assert detalle["acta"] == {
        "numero": fila["numero"],
        "cerrada_en": contenido["cerrada_en"],
        "cerrada_por_nombre": nombre,
        "envios": 2,
        "bultos": 3,
        "huella": fila["huella"],
    }
    assert detalle["acciones_permitidas"] == ["REGISTRAR_SALIDA", "EDITAR_REFERENCIA"]


def test_el_acta_no_lleva_datos_personales(sesion_lucg: Session, actores: Actores, cerrar: Post) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, motivo="OTRO")
    s.execute(
        text("update app.lotes_devolucion set referencia_aliado = 'DEV-ALIADO-9' where id = :l"),
        {"l": (lote := _lote(s, actores, c, e.bultos))},
    )
    assert cerrar(lote).status_code == 200
    guardado = json.dumps(_fila(s, lote)["contenido"], ensure_ascii=False)
    [evento] = _eventos(s, lote)
    for texto in (guardado, json.dumps(evento.payload, ensure_ascii=False)):
        for dato in (*DESTINATARIO.values(), DIRECCION, "Preparación de prueba", "DEV-ALIADO-9"):
            assert dato not in texto
        assert "Otro motivo" in texto


@pytest.mark.parametrize("estado", sorted(ADMITE_DEVOLVER))
def test_cerrar_desde_cada_estado_devolvible(
    sesion_lucg: Session, actores: Actores, cerrar: Post, estado: str
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, estado=E(estado))
    r = cerrar(_lote(s, actores, c, e.bultos))
    assert r.status_code == 200, r.text
    contexto_coordinador(s)
    actual = s.execute(
        text("select estado_operativo::text from app.envios where id = :e"), {"e": e.envio_id}
    ).scalar_one()
    assert actual == "EN_DEVOLUCION"


def test_cerrar_un_envio_de_imile_recibido_en_bodega(
    sesion_lucg: Session, actores: Actores, cerrar: Post
) -> None:
    s = sesion_lucg
    c, envio, bulto = imile_por_devolver(s, actores)
    lote = _lote(s, actores, c, [bulto])
    assert cerrar(lote).status_code == 200
    [evento] = _eventos(s, lote)
    assert (evento.envio_id, evento.bulto_id) == (envio, bulto)
    codigo = s.execute(text("select codigo from app.bultos where id = :b"), {"b": bulto}).scalar_one()
    [renglon] = _fila(s, lote)["contenido"]["renglones"]
    assert (renglon["bulto"], renglon["referencia"]) == (codigo, codigo)


def test_el_motivo_y_el_motivo_crc_van_separados(
    sesion_lucg: Session, actores: Actores, cerrar: Post
) -> None:
    """D-04: el del intento fallido y el del catálogo con observación, que no viaja a ningún lado."""
    s = sesion_lucg
    c = cuenta(s)
    contexto_coordinador(s)
    rechazado = con_novedad(s, actores, c, causa="RECHAZADO")
    hoja = hoja_de(s, actores["repartidor"])
    retornar_bulto(s, actores, rechazado.envio_id, rechazado.bultos[0], hoja)
    otro = crear_envio_bultos(s, c, n=1, actores=actores)
    p = principal(actores, "coordinador")
    for envio, datos in (
        (rechazado.envio_id, DevolverIn()),
        (otro.envio_id, DevolverIn(motivo_codigo="OTRO", observacion=OBSERVACION)),
    ):
        decisiones.decidir(s, p, envio_id=envio, datos=datos, clave=str(uuid.uuid4()))
    lote = _lote(s, actores, c, [*rechazado.bultos, *otro.bultos])
    assert cerrar(lote).status_code == 200

    esperado = {
        rechazado.codigos[0]: ("Rechazado", "Rehusado"),
        otro.codigos[0]: ("Otro motivo", "Otros"),
    }
    contenido = _fila(s, lote)["contenido"]
    assert {r["bulto"]: (r["motivo"], r["motivo_crc"]) for r in contenido["renglones"]} == esperado
    codigos = dict(zip([*rechazado.bultos, *otro.bultos], [*rechazado.codigos, *otro.codigos], strict=True))
    eventos = _eventos(s, lote)
    assert {codigos[e.bulto_id]: (e.payload["motivo"], e.payload["motivo_crc"]) for e in eventos} == esperado
    for guardado in (contenido, *(e.payload for e in eventos)):
        assert "Marleny" not in json.dumps(guardado, ensure_ascii=False)


def test_bloquear_despues_de_leer_no_impide_cerrar(
    sesion_lucg: Session, actores: Actores, cerrar: Post, zona_activa: uuid.UUID
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    lote = _lote(s, actores, c, e.bultos)
    ev = nuevo_evento(
        T.BLOQUEADO,
        ActorTipo.USUARIO,
        actor_id=actores["coordinador"],
        envio_id=e.envio_id,
        payload=payload_bodega(T.BLOQUEADO, zona_activa),
    )
    registrar_evento(s, ev)
    assert cerrar(lote).status_code == 200


def test_dos_entregados_y_uno_devuelto_y_recibido_termina_entregado(
    sesion_lucg: Session, actores: Actores, cerrar: Post, ficha: Ficha
) -> None:
    """D-03: la decisión del envío solo abarca lo que se puede devolver."""
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, n=3)
    for bulto in e.bultos[:2]:
        llevar_bulto(s, actores, e.envio_id, bulto, E.ENTREGADO)
    lote = _lote(s, actores, c, [e.bultos[2]])
    assert cerrar(lote).status_code == 200
    contexto_coordinador(s)
    sembrar_recibo(s, lote, [e.bultos[2]], actores["coordinador"])
    ev = nuevo_evento(
        T.DEVUELTO,
        ActorTipo.USUARIO,
        actor_id=actores["coordinador"],
        envio_id=e.envio_id,
        bulto_id=e.bultos[2],
        hora_dispositivo=None,
    )
    assert registrar_evento(s, ev).estado_operativo == "ENTREGADO"
    assert ficha(lote).json()["estado"] == "RECIBIDO"


def test_bodega_cierra_y_no_confirma_el_recibo(sesion_lucg: Session, actores: Actores, cerrar: Post) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    assert cerrar(_lote(s, actores, c, e.bultos), rol="bodega").status_code == 200
    ev = nuevo_evento(
        T.DEVUELTO,
        ActorTipo.USUARIO,
        actor_id=actores["bodega"],
        envio_id=e.envio_id,
        bulto_id=e.bultos[0],
        hora_dispositivo=None,
    )
    contexto_coordinador(s)
    with pytest.raises(EventoSinPermiso):
        registrar_evento(s, ev)


# --- los rechazos no escriben nada ------------------------------------------------------------------------


def test_lote_vacio(sesion_lucg: Session, actores: Actores, cerrar: Post) -> None:
    s = sesion_lucg
    c = cuenta(s)
    _envio(s, actores, c)
    lote = _lote(s, actores, c, [])
    antes = _foto(s, lote)
    _rechazado(cerrar(lote), "LOTE_VACIO")
    assert _foto(s, lote) == antes


def test_envio_incompleto_dice_que_bulto_falta(sesion_lucg: Session, actores: Actores, cerrar: Post) -> None:
    s = sesion_lucg
    c = cuenta(s)
    completo, a_medias = _envio(s, actores, c), _envio(s, actores, c, n=2)
    lote = _lote(s, actores, c, [*completo.bultos, a_medias.bultos[0]])
    antes = _foto(s, lote)
    [impedimento] = _rechazado(cerrar(lote), "LOTE_CAMBIO")["extra"]["bultos"]
    assert impedimento["guia"].startswith("LUCG")
    assert (impedimento["bulto_id"], impedimento["codigo_mostrado"], impedimento["razon"]) == (
        str(a_medias.bultos[1]),
        a_medias.codigos[1],
        "POR_ESCANEAR",
    )
    assert _foto(s, lote) == antes


def test_lo_que_imile_entrego_impide_cerrar_hasta_quitarlo(
    sesion_lucg: Session, actores: Actores, cerrar: Post, api: TestClient, cabeceras: Cabeceras
) -> None:
    """D-15."""
    s = sesion_lucg
    c, envio, bulto = imile_por_devolver(s, actores)
    otro = _envio(s, actores, c)
    lote = _lote(s, actores, c, [bulto, *otro.bultos])
    entrega_imile(s, envio)
    antes = _foto(s, lote)
    [impedimento] = _rechazado(cerrar(lote), "LOTE_CAMBIO")["extra"]["bultos"]
    assert (impedimento["bulto_id"], impedimento["razon"]) == (str(bulto), "CAMBIO")
    assert _foto(s, lote) == antes

    r = api.post(f"{URL}/{lote}/bultos/{bulto}/retiro", headers=cabeceras("bodega"))
    assert r.status_code == 200, r.text
    assert cerrar(lote).status_code == 200
    assert [e.bulto_id for e in _eventos(s, lote)] == otro.bultos


def test_decision_cancelada_con_el_bulto_aun_en_el_lote(
    sesion_lucg: Session, actores: Actores, cerrar: Post
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    lote = _lote(s, actores, c, e.bultos)
    decision = s.execute(
        text("select id from app.devoluciones where envio_id = :e"), {"e": e.envio_id}
    ).scalar_one()
    cancelar_por_devolver(s, decision, actores["coordinador"])
    antes = _foto(s, lote)
    [impedimento] = _rechazado(cerrar(lote), "LOTE_CAMBIO")["extra"]["bultos"]
    assert (impedimento["bulto_id"], impedimento["razon"]) == (str(e.bultos[0]), "CAMBIO")
    assert _foto(s, lote) == antes


def test_un_bulto_de_otra_cuenta_no_entra_al_acta(
    sesion_lucg: Session, actores: Actores, cerrar: Post, ficha: Ficha
) -> None:
    """T-4.1-24: la lectura lo impide; si aun así hubiera uno, el cierre se niega y la ficha lo dice."""
    s = sesion_lucg
    c = cuenta(s)
    propio, ajeno = _envio(s, actores, c), _envio(s, actores, cuenta(s))
    lote = _lote(s, actores, c, [*propio.bultos, *ajeno.bultos])
    antes = _foto(s, lote)
    [impedimento] = _rechazado(cerrar(lote), "LOTE_CAMBIO")["extra"]["bultos"]
    assert impedimento["bulto_id"] == str(ajeno.bultos[0])
    assert _foto(s, lote) == antes
    detalle = ficha(lote).json()
    assert (detalle["puede_cerrar"], [b["bulto_id"] for b in detalle["cambiaron"]]) == (
        False,
        [str(ajeno.bultos[0])],
    )


def test_lote_inexistente_o_anulado(sesion_lucg: Session, actores: Actores, cerrar: Post) -> None:
    r = cerrar(uuid.uuid4())
    assert (r.status_code, r.json()["title"]) == (404, "LOTE_NO_ENCONTRADO")
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    contexto_coordinador(s)
    lote = sembrar_lote(s, c, e.bultos, "ANULADO", actor=actores["coordinador"])
    _rechazado(cerrar(lote), "LOTE_NO_ABIERTO")


# --- idempotencia e integridad ----------------------------------------------------------------------------


def test_reenviar_el_cierre_no_duplica_ni_con_otra_clave(
    sesion_lucg: Session, actores: Actores, cerrar: Post
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, n=2)
    lote = _lote(s, actores, c, e.bultos)
    clave = str(uuid.uuid4())
    primero = cerrar(lote, clave=clave)
    assert primero.status_code == 200, primero.text
    antes = _foto(s, lote)
    segundo = cerrar(lote, clave=clave)
    assert (segundo.status_code, segundo.json()) == (200, primero.json())
    _rechazado(cerrar(lote), "LOTE_NO_ABIERTO")
    assert _foto(s, lote) == antes
    assert len(_eventos(s, lote)) == 2


def test_un_acta_alterada_no_se_muestra_y_avisa_sin_valores(
    sesion_lucg: Session,
    actores: Actores,
    cerrar: Post,
    ficha: Ficha,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T-4.1-25: solo el dueño de la tabla, sin el trigger, puede cambiarla; la lectura lo detecta."""
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    lote = _lote(s, actores, c, e.bultos)
    assert cerrar(lote).status_code == 200
    assert ficha(lote).status_code == 200
    s.execute(text("reset role"))
    s.execute(text("alter table app.lotes_devolucion disable trigger t_lotes_devolucion_congelado"))
    s.execute(
        text(
            "update app.lotes_devolucion"
            " set contenido = jsonb_set(contenido, '{renglones,0,motivo}', '\"Alterado\"') where id = :l"
        ),
        {"l": lote},
    )
    s.execute(text("alter table app.lotes_devolucion enable trigger t_lotes_devolucion_congelado"))
    s.execute(text("set local role lucg_api"))
    avisos: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda m, **kw: avisos.append((m, kw)))
    r = ficha(lote)
    assert (r.status_code, r.json()["title"]) == (500, "INTEGRIDAD_LOTE")
    assert "Alterado" not in r.text
    assert avisos == [
        ("devoluciones: huella de lote no coincide", {"level": "error", "tags": {"lote_id": str(lote)}})
    ]
