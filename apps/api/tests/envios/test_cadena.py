"""Cadena de custodia derivada de los eventos (D-14, D-15 de 2.2; R13): pura y GET /envios/{id}/custodia.

Las pruebas de la API redefinen `sesion_lucg` sobre la conexión `postgres` de `conexion` (transacción que
siempre se revierte) con `set local role lucg_api`, como test_custodia: así se siembra un envío IMILE legado.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.modules.envios import custodia
from app.modules.envios.cli_custodia import Guardado, difiere
from app.modules.envios.custodia import Tramo, cadena_custodia
from app.modules.envios.derivacion import EventoAplicable, derivar_envio
from app.modules.envios.errores import TransicionInvalida
from app.modules.envios.estados import ActorTipo, TipoCustodia, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    UBICACION,
    ZONA_PURA,
    Actores,
    bultos_detalle,
    comparar_con_derivacion,
    crear_actores,
    datos_envio,
    de_usuario,
    derivar_guardado,
    envio_dos_bultos,
    envio_imile_legado,
    hoja_de,
    llevar_a_ruta,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    zona_de_catalogo,
)
from tests.fabricas import CONTEXTO_COORDINADOR, crear_actor, crear_cuenta

_T = TipoEvento
USUARIO, CONECTOR = ActorTipo.USUARIO, ActorTipo.CONECTOR
BODEGA, REPARTIDOR, REMITENTE = TipoCustodia.BODEGA, TipoCustodia.REPARTIDOR, TipoCustodia.REMITENTE
NOMBRE_PRINCIPAL = "Bodega principal Apartadó"
PROBLEMA = "application/problem+json"

# --- pura -------------------------------------------------------------------------------------------

B1, B2 = uuid.uuid4(), uuid.uuid4()
BULTOS = [(B1, "A-1"), (B2, "A-2")]
ACTOR, OTRO_REPARTIDOR = uuid.uuid4(), uuid.uuid4()
T0 = datetime(2026, 12, 1, 12, tzinfo=UTC)
_CLASIFICADO = payload_bodega(_T.CLASIFICADO, ZONA_PURA)


class _Reloj:
    """Eventos con hora_servidor creciente (un minuto entre uno y otro)."""

    def __init__(self) -> None:
        self.n = 0

    def __call__(self, tipo: TipoEvento, actor_tipo: ActorTipo = USUARIO, **kw: Any) -> EventoAplicable:
        self.n += 1
        kw.setdefault("actor_id", ACTOR if actor_tipo is USUARIO else None)
        return EventoAplicable(
            id=uuid.uuid4(),
            tipo=tipo,
            actor_tipo=actor_tipo,
            hora_servidor=T0 + timedelta(minutes=self.n),
            **kw,
        )


def _claves(tramos: tuple[Tramo, ...]) -> list[tuple[TipoCustodia, uuid.UUID | None]]:
    return [(t.custodia_tipo, t.custodio_id) for t in tramos]


def _recibidos(ev: _Reloj) -> list[EventoAplicable]:
    """ENVIO_CREADO y la recepción en bodega de cada bulto."""
    return [
        ev(_T.ENVIO_CREADO),
        ev(_T.RECEPCION_ESCANEO, bulto_id=B1, ubicacion_id=UBICACION),
        ev(_T.RECEPCION_ESCANEO, bulto_id=B2, ubicacion_id=UBICACION),
    ]


def test_tramos_por_bulto_y_del_envio() -> None:
    ev = _Reloj()
    eventos = [
        *_recibidos(ev),
        ev(_T.CLASIFICADO, bulto_id=B1, payload=_CLASIFICADO),
        ev(_T.ASIGNADO, bulto_id=B1),
        ev(_T.CUSTODIA_REPARTIDOR, bulto_id=B1),
    ]
    c = cadena_custodia(
        BULTOS, list(reversed(eventos)), bodega_principal=UBICACION
    )  # el orden lo fija la hora

    primero, segundo = c.bultos
    assert (primero.bulto_id, segundo.bulto_id) == (B1, B2)
    assert _claves(primero.tramos) == [(REMITENTE, None), (BODEGA, UBICACION), (REPARTIDOR, ACTOR)]
    assert [t.evento_id for t in primero.tramos] == [eventos[0].id, eventos[1].id, eventos[5].id]
    assert [t.desde for t in primero.tramos] == [
        eventos[0].hora_servidor,
        eventos[1].hora_servidor,
        eventos[5].hora_servidor,
    ]
    assert [t.hasta for t in primero.tramos] == [eventos[1].hora_servidor, eventos[5].hora_servidor, None]
    assert primero.tramos[2].evento_tipo is _T.CUSTODIA_REPARTIDOR
    assert (primero.tramos[2].actor_tipo, primero.tramos[2].actor_id) == (USUARIO, ACTOR)
    assert _claves(segundo.tramos) == [(REMITENTE, None), (BODEGA, UBICACION)]
    assert segundo.tramos[1].evento_id == eventos[2].id
    assert not any(t.supuesto for b in c.bultos for t in b.tramos)

    # El envío sigue la custodia agregada: su último tramo es la de la derivación.
    derivada = derivar_envio(BULTOS, eventos, monto_recaudo=None)
    assert c.envio[0].custodia_tipo is REMITENTE
    assert _claves(c.envio)[-1] == (derivada.custodia_tipo, derivada.custodia_id)
    assert c.envio[-1].hasta is None


def test_eventos_sin_cambio_no_abren_tramo_y_transferencia_si() -> None:
    ev = _Reloj()
    hora = datetime(2026, 12, 1, 7, tzinfo=UTC)
    eventos = [
        *_recibidos(ev),
        ev(_T.CLASIFICADO, payload=_CLASIFICADO),
        ev(_T.ASIGNADO),
        ev(_T.CUSTODIA_REPARTIDOR),
        ev(_T.RECAUDO_COBRADO),
    ]
    transferencia = ev(_T.TRANSFERENCIA, actor_id=OTRO_REPARTIDOR)
    eventos.append(transferencia)
    c = cadena_custodia(
        BULTOS,
        eventos,
        bodega_principal=UBICACION,
        monto_recaudo=Decimal("10000"),
        horas_dispositivo={transferencia.id: hora},
    )
    for b in c.bultos:
        assert _claves(b.tramos) == [
            (REMITENTE, None),
            (BODEGA, UBICACION),
            (REPARTIDOR, ACTOR),
            (REPARTIDOR, OTRO_REPARTIDOR),
        ]
        assert b.tramos[-1].evento_id == transferencia.id
        assert b.tramos[-1].hora_dispositivo == hora
        assert b.tramos[0].hora_dispositivo is None
    assert _claves(c.envio)[-1] == (REPARTIDOR, OTRO_REPARTIDOR)
    tipos = {t.evento_tipo for t in c.envio}
    assert not tipos & {_T.CLASIFICADO, _T.ASIGNADO, _T.RECAUDO_COBRADO}


def test_tramo_hora_efectiva_con_hora_descartada_es_la_del_servidor() -> None:
    """D-17: el tramo muestra la hora efectiva y conserva aparte la hora cruda del teléfono."""
    ev = _Reloj()
    adelantada = datetime(2030, 1, 1, tzinfo=UTC)
    eventos = [
        *_recibidos(ev),
        ev(_T.CLASIFICADO, payload=_CLASIFICADO),
        ev(_T.ASIGNADO),
    ]
    descartada = ev(_T.CUSTODIA_REPARTIDOR, payload={"_servidor": {"hora_dispositivo_descartada": "FUTURA"}})
    eventos.append(descartada)
    transferencia = ev(_T.TRANSFERENCIA, actor_id=OTRO_REPARTIDOR)
    eventos.append(transferencia)
    hora = datetime(2026, 12, 1, 7, tzinfo=UTC)
    c = cadena_custodia(
        BULTOS,
        eventos,
        bodega_principal=UBICACION,
        horas_dispositivo={descartada.id: adelantada, transferencia.id: hora},
    )
    repartidor, otro = c.envio[-2], c.envio[-1]
    assert (repartidor.hora_dispositivo, repartidor.hora_efectiva) == (adelantada, descartada.hora_servidor)
    assert (otro.hora_dispositivo, otro.hora_efectiva) == (hora, hora)  # sin marca: la del teléfono
    assert c.envio[0].hora_efectiva is None


def test_llegada_sin_bodega_es_la_principal_supuesta() -> None:
    """D-15: IMILE_LLEGADA anterior a 0014 (ubicacion_id nulo) → la principal, supuesto = True."""
    ev = _Reloj()
    legada = cadena_custodia([(B1, "A-1")], [ev(_T.IMILE_LLEGADA, CONECTOR)], bodega_principal=UBICACION)
    (tramo,) = legada.bultos[0].tramos
    assert (tramo.custodia_tipo, tramo.custodio_id, tramo.supuesto) == (BODEGA, UBICACION, True)
    assert legada.envio[0].supuesto is True

    explicita = cadena_custodia(
        [(B1, "A-1")], [ev(_T.IMILE_LLEGADA, CONECTOR, ubicacion_id=UBICACION)], bodega_principal=UBICACION
    )
    (tramo,) = explicita.bultos[0].tramos
    assert (tramo.custodia_tipo, tramo.custodio_id, tramo.supuesto) == (BODEGA, UBICACION, False)


def test_conflicto_del_conector_no_abre_tramo() -> None:
    ev = _Reloj()
    eventos = [ev(_T.IMILE_LLEGADA, CONECTOR, ubicacion_id=UBICACION), ev(_T.IMILE_LLEGADA, CONECTOR)]
    c = cadena_custodia([(B1, "A-1")], eventos, bodega_principal=UBICACION)
    assert len(c.bultos[0].tramos) == 1 and len(c.envio) == 1


def test_eventos_que_no_derivan_lanzan() -> None:
    ev = _Reloj()
    with pytest.raises(TransicionInvalida):
        cadena_custodia([(B1, "A-1")], [ev(_T.CUSTODIA_REPARTIDOR)], bodega_principal=UBICACION)


# --- API --------------------------------------------------------------------------------------------


@pytest.fixture
def sesion_lucg(conexion: Connection) -> Iterator[Session]:
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    s = Session(bind=conexion, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def api(api_lectura: TestClient) -> TestClient:
    return api_lectura


@pytest.fixture
def interno(cabeceras_lectura: Callable[..., dict[str, str]]) -> dict[str, str]:
    return cabeceras_lectura(["coordinador"])


@pytest.fixture
def de_cuenta(cabeceras_lectura: Callable[..., dict[str, str]]) -> Callable[[uuid.UUID], dict[str, str]]:
    def _cabeceras(cuenta_id: uuid.UUID) -> dict[str, str]:
        return cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=cuenta_id)

    return _cabeceras


@pytest.fixture
def actores(sesion_lucg: Session) -> Actores:
    return crear_actores(sesion_lucg)


def _en_ruta(s: Session, actores: Actores) -> tuple[uuid.UUID, uuid.UUID, list[uuid.UUID]]:
    """(cuenta, envío, bultos): dos bultos en bodega; el primero queda en ruta con el repartidor."""
    cuenta = crear_cuenta(s)
    envio, bultos = envio_dos_bultos(s, cuenta)
    llevar_a_ruta(s, actores, envio, bultos[0])
    return cuenta, envio, bultos


def _problema(r: Any, status: int, codigo: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith(PROBLEMA)
    assert r.json()["title"] == codigo


def test_api_interna_coincide_con_la_proyeccion(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str], actores: Actores
) -> None:
    _, envio, bultos = _en_ruta(sesion_lucg, actores)
    r = api.get(f"/api/v1/envios/{envio}/custodia", headers=interno)
    assert r.status_code == 200, r.text
    cadena = r.json()
    assert cadena["envio_id"] == str(envio)
    assert [b["bulto_id"] for b in cadena["bultos"]] == [str(b) for b in bultos]

    guardados = bultos_detalle(sesion_lucg, envio)
    for b, g in zip(cadena["bultos"], guardados, strict=True):
        ultimo = b["tramos"][-1]
        assert (ultimo["custodia_tipo"], ultimo["custodio_id"]) == (g["custodia_tipo"], str(g["custodia_id"]))
        assert ultimo["hasta"] is None
        assert b["codigo"] == g["codigo"]

    primero = cadena["bultos"][0]["tramos"]
    assert [t["custodia_tipo"] for t in primero] == ["BODEGA", "REPARTIDOR"]
    bodega, repartidor = primero
    assert (bodega["custodio_nombre"], bodega["custodia_nombre"], bodega["supuesto"]) == (
        NOMBRE_PRINCIPAL,
        "Bodega",
        False,
    )
    assert bodega["hasta"] == repartidor["desde"] and bodega["desde"].endswith("Z")
    assert bodega["evento_tipo"] == "IMILE_LLEGADA" and bodega["actor_tipo"] == "CONECTOR"
    assert repartidor["custodio_id"] == repartidor["actor_id"] == str(actores["repartidor"])
    assert repartidor["custodio_nombre"] == "Repartidor de prueba"
    assert repartidor["evento_tipo"] == "CUSTODIA_REPARTIDOR"
    assert repartidor["hora_dispositivo"] is not None
    assert repartidor["hora_efectiva"] == repartidor["hora_dispositivo"]  # sin marca (D-17)


def test_api_un_bulto(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str], actores: Actores
) -> None:
    _, envio, bultos = _en_ruta(sesion_lucg, actores)
    r = api.get(f"/api/v1/envios/{envio}/custodia", params={"bulto_id": str(bultos[1])}, headers=interno)
    assert r.status_code == 200, r.text
    (bulto,) = r.json()["bultos"]
    assert bulto["bulto_id"] == str(bultos[1])
    assert [t["custodia_tipo"] for t in bulto["tramos"]] == ["BODEGA"]
    assert r.json()["envio"]  # el envío agregado se devuelve igual


def test_api_vista_de_cuenta(
    api: TestClient,
    sesion_lucg: Session,
    de_cuenta: Callable[[uuid.UUID], dict[str, str]],
    actores: Actores,
) -> None:
    cuenta, envio, _ = _en_ruta(sesion_lucg, actores)
    r = api.get(f"/api/v1/envios/{envio}/custodia", headers=de_cuenta(cuenta))
    assert r.status_code == 200, r.text
    cadena = r.json()
    tramos = [*cadena["envio"], *(t for b in cadena["bultos"] for t in b["tramos"])]
    assert {t["custodia_tipo"] for t in tramos} == {"BODEGA", "REPARTIDOR"}
    for t in tramos:
        assert (t["custodio_id"], t["actor_id"]) == (None, None)
        esperado = None if t["custodia_tipo"] == "REPARTIDOR" else NOMBRE_PRINCIPAL
        assert t["custodio_nombre"] == esperado
        assert {
            "evento_id",
            "evento_tipo",
            "actor_tipo",
            "hora_dispositivo",
            "hora_efectiva",
            "custodia_nombre",
        } <= set(t)


def test_api_404_uniforme(
    api: TestClient,
    sesion_lucg: Session,
    interno: dict[str, str],
    de_cuenta: Callable[[uuid.UUID], dict[str, str]],
    actores: Actores,
) -> None:
    _, envio, _ = _en_ruta(sesion_lucg, actores)
    otra = crear_cuenta(sesion_lucg)
    _problema(
        api.get(f"/api/v1/envios/{envio}/custodia", headers=de_cuenta(otra)), 404, "ENVIO_NO_ENCONTRADO"
    )
    _problema(api.get(f"/api/v1/envios/{uuid.uuid4()}/custodia", headers=interno), 404, "ENVIO_NO_ENCONTRADO")
    _, ajenos = envio_dos_bultos(sesion_lucg, crear_cuenta(sesion_lucg))
    r = api.get(f"/api/v1/envios/{envio}/custodia", params={"bulto_id": str(ajenos[0])}, headers=interno)
    _problema(r, 404, "ENVIO_NO_ENCONTRADO")


def test_api_sin_token_401(api: TestClient) -> None:
    assert api.get(f"/api/v1/envios/{uuid.uuid4()}/custodia").status_code == 401


def test_api_legado_se_presenta_como_la_principal(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str]
) -> None:
    envio = envio_imile_legado(sesion_lucg, crear_cuenta(sesion_lucg), [f"LEG{uuid.uuid4().hex[:8]}"])
    r = api.get(f"/api/v1/envios/{envio}/custodia", headers=interno)
    assert r.status_code == 200, r.text
    (tramo,) = r.json()["bultos"][0]["tramos"]
    assert (tramo["custodia_tipo"], tramo["custodio_id"], tramo["supuesto"]) == (
        "BODEGA",
        str(UBICACION),
        True,
    )
    assert tramo["custodio_nombre"] == NOMBRE_PRINCIPAL
    # La lectura no escribe: la proyección guardada sigue con custodia_id nulo.
    assert [b["custodia_id"] for b in bultos_detalle(sesion_lucg, envio)] == [None]


def _custodia_legada_para_otro(s: Session, actores: Actores) -> tuple[uuid.UUID, uuid.UUID]:
    """(envío, otro repartidor): envío ASIGNADO por el servicio y, insertado como `postgres` como lo dejaba
    el servicio antes de 2.2 (A5), un CUSTODIA_REPARTIDOR del repartidor de la fixture cuyo payload nombra
    a otro repartidor, con la proyección en ese otro (anunciando el evento, ADR-011)."""
    cuenta, guia = crear_cuenta(s), f"GUIA{uuid.uuid4().hex[:10].upper()}"
    r = registrar_evento(
        s,
        nuevo_evento(_T.IMILE_LLEGADA, CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(cuenta, guia),
    )
    zona = zona_de_catalogo(s)
    hoja = hoja_de(s, actores["repartidor"])
    for tipo in (_T.CLASIFICADO, _T.ASIGNADO):
        payload = payload_bodega(tipo, zona) | payload_rutas(tipo, hoja)
        registrar_evento(s, de_usuario(actores, tipo, envio_id=r.envio_id, payload=payload))
    otro = crear_actor(s, "repartidor")
    evento = uuid.uuid4()
    s.execute(text("reset role"))
    try:
        s.execute(
            text(
                "insert into app.eventos (id, envio_id, cuenta_id, tipo, hora_servidor, actor_tipo, actor_id,"
                " payload) values (:id, :e, :c, 'CUSTODIA_REPARTIDOR', clock_timestamp(), 'USUARIO', :a,"
                " cast(:p as jsonb))"
            ),
            {
                "id": evento,
                "e": r.envio_id,
                "c": cuenta,
                "a": actores["repartidor"],
                "p": f'{{"custodia_id": "{otro}"}}',
            },
        )
        s.execute(text("select set_config('app.evento_en_curso', :id, true)"), {"id": str(evento)})
        for sql in (
            "update app.envios set estado_operativo = 'EN_PODER_REPARTIDOR', custodia_tipo = 'REPARTIDOR',"
            " custodia_id = :o where id = :e",
            "update app.bultos set estado = 'EN_PODER_REPARTIDOR', custodia_tipo = 'REPARTIDOR',"
            " custodia_id = :o where envio_id = :e",
        ):
            s.execute(text(sql), {"o": otro, "e": r.envio_id})
        s.execute(text("select set_config('app.evento_en_curso', '', true)"))
    finally:
        s.execute(text("set local role lucg_api"))
    return r.envio_id, otro


def test_evento_legado_con_custodia_de_otro_sigue_derivando(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str], actores: Actores
) -> None:
    """WR-02: D-12 es del servicio; un evento guardado antes de 2.2 con un custodia_id distinto del actor se
    sigue derivando (proyección = derivación, como `comparar`) y la cadena responde 200, no 409."""
    envio, otro = _custodia_legada_para_otro(sesion_lucg, actores)
    comparar_con_derivacion(sesion_lucg, envio)
    [b] = bultos_detalle(sesion_lucg, envio)
    zona = sesion_lucg.execute(
        text("select zona_id from app.envios where id = :e"), {"e": envio}
    ).scalar_one()
    guardado = Guardado(
        ("EN_PODER_REPARTIDOR", "REPARTIDOR", otro),
        {b["id"]: (b["estado"], b["custodia_tipo"], b["custodia_id"], b["hoja_ruta_id"])},
        zona,
    )
    assert not difiere(guardado, derivar_guardado(sesion_lucg, envio))  # lo que mira `comparar`
    r = api.get(f"/api/v1/envios/{envio}/custodia", headers=interno)
    assert r.status_code == 200, r.text
    ultimo = r.json()["bultos"][0]["tramos"][-1]
    assert (ultimo["custodia_tipo"], ultimo["custodio_id"], ultimo["actor_id"]) == (
        "REPARTIDOR",
        str(otro),
        str(actores["repartidor"]),
    )


def test_api_cadena_no_derivable_409(
    api: TestClient,
    sesion_lucg: Session,
    interno: dict[str, str],
    actores: Actores,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, envio, _ = _en_ruta(sesion_lucg, actores)

    def _falla(*_: Any, **__: Any) -> Any:
        raise TransicionInvalida(None, _T.CLASIFICADO, USUARIO)

    avisos: list[str] = []
    monkeypatch.setattr(custodia, "cadena_custodia", _falla)
    monkeypatch.setattr(custodia.sentry_sdk, "capture_message", lambda m, **_: avisos.append(m))
    _problema(api.get(f"/api/v1/envios/{envio}/custodia", headers=interno), 409, "CADENA_NO_DERIVABLE")
    assert avisos == ["envios: cadena de custodia no deriva"]
