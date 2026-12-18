"""Lote idempotente de `POST /api/v1/sync/eventos` (fase 3.2, D-13; ADR-030 §3; T-3.2-33, -37, -38).

HTTP con `api` (la sesión de la prueba se revierte) y el teléfono registrado del repartidor; la prueba del
commit fallido usa la app real con datos confirmados que limpia al terminar.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.modules.sync import tipos
from tests.fabricas_rutas import ActoresRutas
from tests.sync.conftest import (
    URL,
    Asignados,
    Cabeceras,
    enviar,
    eventos_del_bulto,
    item_json,
    lote,
    resultados,
)

Registrado = Callable[[str], dict[str, str]]


@pytest.fixture
def tel_a(telefono_registrado: Registrado) -> dict[str, str]:
    return telefono_registrado("repartidor_a")


def _eventos(s: Session, bultos: list[uuid.UUID]) -> int:
    n: int = s.execute(
        text("select count(*) from app.eventos where bulto_id = any(:b) and tipo = 'CUSTODIA_REPARTIDOR'"),
        {"b": bultos},
    ).scalar_one()
    return n


# --- forma del lote (422 del lote) ------------------------------------------------------------------------


def test_clave_distinta_del_lote_422(api: TestClient, tel_a: dict[str, str]) -> None:
    r = enviar(api, tel_a, lote([item_json(uuid.uuid4())]), clave=str(uuid.uuid4()))
    assert r.status_code == 422
    assert r.json()["title"] == "IDEMPOTENCY_KEY_DISTINTA_DEL_LOTE"


def test_sin_clave_400(api: TestClient, tel_a: dict[str, str]) -> None:
    assert api.post(URL, json=lote([item_json(uuid.uuid4())]), headers=tel_a).status_code == 400


@pytest.mark.parametrize(
    "cuerpo",
    [
        lote([item_json(uuid.uuid4()) for _ in range(51)]),
        lote([]),
        lote([{**item_json(uuid.uuid4()), "hora_dispositivo": "2026-12-16T10:00:00"}]),  # sin zona
        lote([{**item_json(uuid.uuid4()), "tipo": "X" * 41}]),
        lote([{**item_json(uuid.uuid4()), "payload": {"x": "a" * 9000}}]),
        lote([{**item_json(uuid.uuid4()), "otra": 1}]),
        {**lote([item_json(uuid.uuid4())]), "dispositivo_id": "x"},
    ],
    ids=["51-items", "vacio", "hora-sin-zona", "tipo-largo", "payload-grande", "item-extra", "lote-extra"],
)
def test_forma_invalida_422(api: TestClient, tel_a: dict[str, str], cuerpo: dict[str, object]) -> None:
    assert enviar(api, tel_a, cuerpo).status_code == 422


def test_sin_telefono_y_coordinador_403(
    api: TestClient, cabeceras: Cabeceras, cabeceras_telefono: Cabeceras
) -> None:
    cuerpo = lote([item_json(uuid.uuid4())])
    sin_telefono = enviar(api, cabeceras_telefono("repartidor_a", clave=None), cuerpo)
    assert sin_telefono.status_code == 403
    assert sin_telefono.json()["title"] == "DISPOSITIVO_NO_REGISTRADO"
    for rol in ("coordinador", "bodega"):
        assert enviar(api, cabeceras(rol, clave=None), cuerpo).status_code == 403


# --- idempotencia del lote y del ítem ---------------------------------------------------------------------


def test_lote_valido_reenvio_y_duplicados(
    api: TestClient, tel_a: dict[str, str], sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados
) -> None:
    s = sesion_lucg
    e = asignados(hoja_a)
    cuerpo = lote([item_json(b) for b in e.bultos])

    r1 = enviar(api, tel_a, cuerpo)
    assert resultados(r1) == [("aceptado", None)] * 3
    assert all(i["hora_servidor"] for i in r1.json()["items"])
    assert [i["id"] for i in r1.json()["items"]] == [i["id"] for i in cuerpo["items"]]  # orden recibido
    assert _eventos(s, e.bultos) == 3

    r2 = enviar(api, tel_a, cuerpo)  # misma clave y cuerpo: lo guardado
    assert r2.json() == r1.json()
    assert _eventos(s, e.bultos) == 3

    r3 = enviar(api, tel_a, {**cuerpo, "lote_id": str(uuid.uuid4())})  # mismos ítems, lote nuevo
    assert resultados(r3) == [("duplicado", None)] * 3
    assert [i["hora_servidor"] for i in r3.json()["items"]] == [
        i["hora_servidor"] for i in r1.json()["items"]
    ]
    assert _eventos(s, e.bultos) == 3

    otro = {**cuerpo, "items": cuerpo["items"][:2]}  # mismo lote_id, otro cuerpo
    r4 = enviar(api, tel_a, otro)
    assert r4.status_code == 422
    assert r4.json()["title"] == "IDEMPOTENCY_KEY_REUTILIZADA"


def test_rechazo_por_item_no_deshace_los_aceptados(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
    asignados: Asignados,
) -> None:
    """T-3.2-37: un tipo nuevo, un payload malo o un bulto ajeno rechazan solo su ítem (SAVEPOINT)."""
    s = sesion_lucg
    e = asignados(hoja_a, n=3)
    ajeno = asignados(hoja_b, n=1)
    items = [
        item_json(e.bultos[0]),
        item_json(e.bultos[1], tipo="TIPO_FUTURO"),
        item_json(payload={"bulto_id": str(e.bultos[1]), "leido_por": "nfc"}),
        item_json(ajeno.bultos[0]),
        item_json(e.bultos[2]),
    ]
    assert resultados(enviar(api, tel_a, lote(items))) == [
        ("aceptado", None),
        ("rechazado", "TIPO_NO_ADMITIDO"),
        ("rechazado", "PAYLOAD_INVALIDO"),
        ("rechazado", "NO_EN_TU_HOJA"),
        ("aceptado", None),
    ]
    assert len(eventos_del_bulto(s, e.bultos[0])) == len(eventos_del_bulto(s, e.bultos[2])) == 1
    assert eventos_del_bulto(s, e.bultos[1]) == eventos_del_bulto(s, ajeno.bultos[0]) == []


def test_sin_hoja_rechaza_cada_item(
    api: TestClient, tel_a: dict[str, str], hoja_b: uuid.UUID, asignados: Asignados
) -> None:
    e = asignados(hoja_b, n=2)
    cuerpo = lote([item_json(b) for b in e.bultos])
    assert resultados(enviar(api, tel_a, cuerpo)) == [("rechazado", "SIN_HOJA")] * 2


def test_mismo_lote_id_de_dos_usuarios_no_comparte_respuesta(
    api: TestClient,
    telefono_registrado: Registrado,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
    asignados: Asignados,
) -> None:
    """Ámbito por usuario (`sync.eventos:<usuario>`)."""
    tel_b = telefono_registrado("repartidor_b")
    de_a, de_b = asignados(hoja_a, n=1), asignados(hoja_b, n=1)
    lote_id = str(uuid.uuid4())
    r_a = enviar(api, tel_a, lote([item_json(de_a.bultos[0])], lote_id))
    r_b = enviar(api, tel_b, lote([item_json(de_b.bultos[0])], lote_id))
    assert resultados(r_a) == resultados(r_b) == [("aceptado", None)]
    assert r_a.json() != r_b.json()
    assert len(eventos_del_bulto(sesion_lucg, de_b.bultos[0])) == 1


def test_respuesta_guardada_sin_datos(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    actores: ActoresRutas,
    hoja_a: uuid.UUID,
    asignados: Asignados,
) -> None:
    """T-3.2-38 (WR-05): `app.idempotencia` solo guarda ids, resultados, códigos y horas."""
    s = sesion_lucg
    e = asignados(hoja_a, n=1)
    leido = "CODIGO-LEIDO-SECRETO"
    payload = {"bulto_id": str(e.bultos[0]), "leido_por": "teclado", "codigo_leido": leido}
    cuerpo = lote([item_json(payload=payload), item_json(e.bultos[0], tipo="TIPO_FUTURO")])
    enviar(api, tel_a, cuerpo)
    clave = f"sync.eventos:{actores.repartidor_a.usuario_id}:{cuerpo['lote_id']}"
    guardada = s.execute(
        text("select respuesta from app.idempotencia where clave = :c"), {"c": clave}
    ).scalar_one()
    nombre = s.execute(
        text("select nombre from app.repartidores where id = :r"), {"r": actores.repartidor_a.repartidor_id}
    ).scalar_one()
    assert leido not in str(guardada) and nombre not in str(guardada)
    assert set(guardada) == {"lote_id", "items"}
    assert all(
        set(i) == {"id", "resultado", "motivo", "hora_servidor", "conflicto"} for i in guardada["items"]
    )


def test_respuesta_guardada_con_conflicto_sin_datos_personales(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    actores: ActoresRutas,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
    asignados: Asignados,
) -> None:
    """T-3.5-23 (WR-05 ampliado): con un conflicto, lo guardado sigue siendo ids, resultados, códigos, horas y
    el booleano `conflicto`; el payload del ítem (y lo que traiga) queda solo en `app.conflictos_sync`."""
    s = sesion_lucg
    ajeno = asignados(hoja_b, n=1)
    leido = "CODIGO-LEIDO-SECRETO"
    payload = {"bulto_id": str(ajeno.bultos[0]), "leido_por": "teclado", "codigo_leido": leido}
    cuerpo = lote([item_json(payload=payload)])
    r = enviar(api, tel_a, cuerpo)
    assert [(i["resultado"], i["motivo"], i["conflicto"]) for i in r.json()["items"]] == [
        ("rechazado", "NO_EN_TU_HOJA", True)
    ]
    clave = f"sync.eventos:{actores.repartidor_a.usuario_id}:{cuerpo['lote_id']}"
    guardada = s.execute(
        text("select respuesta from app.idempotencia where clave = :c"), {"c": clave}
    ).scalar_one()
    nombre = s.execute(
        text("select nombre from app.repartidores where id = :r"), {"r": actores.repartidor_a.repartidor_id}
    ).scalar_one()
    texto = str(guardada)
    assert leido not in texto and nombre not in texto and str(ajeno.bultos[0]) not in texto
    for prohibida in ("receptor", "documento", "nombre", "payload"):
        assert prohibida not in texto
    [i] = guardada["items"]
    assert set(i) == {"id", "resultado", "motivo", "hora_servidor", "conflicto"} and i["conflicto"] is True


def test_conflicto_es_opcional_en_el_contrato(api: TestClient) -> None:
    """ADR-030 §3: el campo es aditivo; un cliente de 3.4 que no lo conoce sigue validando la respuesta."""
    esquema = api.get("/openapi.json").json()["components"]["schemas"]["ItemSyncOut"]
    assert esquema["properties"]["conflicto"]["default"] is False
    assert "conflicto" not in esquema.get("required", [])
    assert set(esquema["required"]) == {"id", "resultado"}


def test_ultima_sincronizacion_se_escribe(
    api: TestClient, tel_a: dict[str, str], sesion_lucg: Session, actores: ActoresRutas
) -> None:
    consulta = text("select ultima_sincronizacion_en from app.dispositivos_repartidor where usuario_id = :u")
    usuario = actores.repartidor_a.usuario_id
    assert sesion_lucg.execute(consulta, {"u": usuario}).scalar_one() is None
    resultados(enviar(api, tel_a, lote([item_json(uuid.uuid4(), tipo="TIPO_FUTURO")])))
    assert isinstance(sesion_lucg.execute(consulta, {"u": usuario}).scalar_one(), datetime)


# --- cola restante del teléfono (D-11) ----------------------------------------------------------------------

_PENDIENTES = text(
    "select pendientes_reportados, ultima_sincronizacion_en from app.dispositivos_repartidor"
    " where usuario_id = :u"
)


def _pendientes(s: Session, actores: ActoresRutas) -> tuple[int | None, datetime | None]:
    f = s.execute(_PENDIENTES, {"u": actores.repartidor_a.usuario_id}).one()
    return f[0], f[1]


def _con_cola(h: dict[str, str], n: str) -> dict[str, str]:
    return {**h, "X-Cola-Restante": n}


def test_cola_restante_se_guarda(
    api: TestClient, tel_a: dict[str, str], sesion_lucg: Session, actores: ActoresRutas
) -> None:
    assert _pendientes(sesion_lucg, actores) == (None, None)
    resultados(enviar(api, _con_cola(tel_a, "4"), lote([item_json(uuid.uuid4(), tipo="DESCONOCIDO")])))
    pendientes, ultima = _pendientes(sesion_lucg, actores)
    assert pendientes == 4
    assert isinstance(ultima, datetime)


def test_cola_restante_en_reenvio_actualiza_sin_cambiar_respuesta(
    api: TestClient, tel_a: dict[str, str], sesion_lucg: Session, actores: ActoresRutas
) -> None:
    cuerpo = lote([item_json(uuid.uuid4(), tipo="DESCONOCIDO")])
    r1 = enviar(api, _con_cola(tel_a, "4"), cuerpo)
    r2 = enviar(api, _con_cola(tel_a, "0"), cuerpo)
    assert r2.status_code == 200
    assert r2.json() == r1.json()
    assert _pendientes(sesion_lucg, actores)[0] == 0


def test_cola_restante_sin_cabecera_conserva_el_valor(
    api: TestClient, tel_a: dict[str, str], sesion_lucg: Session, actores: ActoresRutas
) -> None:
    resultados(enviar(api, _con_cola(tel_a, "7"), lote([item_json(uuid.uuid4(), tipo="DESCONOCIDO")])))
    resultados(enviar(api, tel_a, lote([item_json(uuid.uuid4(), tipo="DESCONOCIDO")])))
    assert _pendientes(sesion_lucg, actores)[0] == 7


@pytest.mark.parametrize("valor", ["-1", "10001", "abc"])
def test_cola_restante_fuera_de_rango_422(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    actores: ActoresRutas,
    hoja_a: uuid.UUID,
    asignados: Asignados,
    valor: str,
) -> None:
    e = asignados(hoja_a, n=1)
    r = enviar(api, _con_cola(tel_a, valor), lote([item_json(e.bultos[0])]))
    assert r.status_code == 422
    assert eventos_del_bulto(sesion_lucg, e.bultos[0]) == []
    assert _pendientes(sesion_lucg, actores) == (None, None)


def test_error_inesperado_falla_el_lote_entero(
    api: TestClient,
    tel_a: dict[str, str],
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un error que no es de dominio no se convierte en rechazo: falla la petición (la app reintenta) y no
    queda nada del lote, ni los aceptados antes ni la respuesta guardada."""
    s = sesion_lucg
    e = asignados(hoja_a, n=1)

    def _rompe(*_a: object) -> None:
        raise RuntimeError("fallo inesperado")

    monkeypatch.setitem(tipos.MANEJADORES, "ROMPE", _rompe)
    cuerpo = lote([item_json(e.bultos[0]), item_json(uuid.uuid4(), tipo="ROMPE")])
    with pytest.raises(RuntimeError):
        enviar(api, tel_a, cuerpo)
    assert eventos_del_bulto(s, e.bultos[0]) == []
    guardadas = s.execute(
        text("select count(*) from app.idempotencia where clave like :c"), {"c": f"%{cuerpo['lote_id']}"}
    ).scalar_one()
    assert guardadas == 0


# --- commit antes de responder ----------------------------------------------------------------------------


@pytest.fixture
def telefono_confirmado(
    usuario_confirmado: Callable[..., uuid.UUID],
    engine_admin: Engine,
    emitir_token: Callable[..., str],
    jwks_falso: Callable[..., None],
) -> Iterator[dict[str, str]]:
    """Repartidor y teléfono confirmados de verdad (para la app real); se borran al terminar."""
    jwks_falso()
    usuario = usuario_confirmado(["repartidor"])
    sesion = uuid.uuid4()
    with engine_admin.begin() as con:
        con.execute(
            text(
                "insert into app.dispositivos_repartidor (usuario_id, dispositivo_id, sesion_id)"
                " values (:u, 'tel-commit', :s)"
            ),
            {"u": usuario, "s": sesion},
        )
    token = emitir_token(sub=str(usuario), session_id=str(sesion))
    yield {"Authorization": f"Bearer {token}", "X-Dispositivo-Id": "tel-commit"}
    with engine_admin.begin() as con:
        con.execute(text("delete from app.dispositivos_repartidor where usuario_id = :u"), {"u": usuario})
        con.execute(
            text("delete from app.idempotencia where clave like :c"), {"c": f"sync.eventos:{usuario}:%"}
        )


def test_commit_fallido_no_responde(
    telefono_confirmado: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """El commit ocurre antes de enviar la respuesta: si falla, la app no recibe resultados (no borra la
    cola)."""
    from sqlalchemy.orm import SessionTransaction

    from app.main import app

    def _falla(self: SessionTransaction) -> None:
        raise RuntimeError("commit fallido")

    cuerpo = lote([item_json(uuid.uuid4(), tipo="TIPO_FUTURO")])
    with TestClient(app, raise_server_exceptions=False) as c:
        ok = enviar(c, telefono_confirmado, lote([item_json(uuid.uuid4(), tipo="TIPO_FUTURO")]))
        assert resultados(ok) == [("rechazado", "TIPO_NO_ADMITIDO")]  # la app real responde
        with monkeypatch.context() as m:
            m.setattr(SessionTransaction, "commit", _falla)
            r = enviar(c, telefono_confirmado, cuerpo)
    assert r.status_code == 500
    assert "rechazado" not in r.text and "aceptado" not in r.text
