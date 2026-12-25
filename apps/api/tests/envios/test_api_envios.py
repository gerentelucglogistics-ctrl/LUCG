"""API de lectura de envíos (D-16, D-08; R10, R11): GET /envios/resolver y GET /envios/{envio_id}.

Los datos se siembran en `sesion_lucg` (transacción externa que se revierte) y los endpoints usan esa misma
sesión: `sesion_dep` se sustituye por un generador que fija el contexto de RLS del token, igual que
`sesion_con_contexto`, y al terminar devuelve el contexto interno de la siembra. Nada queda en la base.
"""

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.modules.envios.consulta import obtener_envio
from app.modules.envios.derivacion import EventoAplicable, derivar_estado
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.conectores.imile.conftest import importar_bytes, libro_de, valores_fila
from tests.envios.conftest import (
    UBICACION,
    Actores,
    actor_para,
    datos_envio,
    de_usuario,
    entregar_bulto,
    envio_dos_bultos,
    hoja_de,
    llevar_a_novedad,
    llevar_a_ruta,
    nuevo_evento,
    payload_rutas,
    retornar_bulto,
)
from tests.envios.test_resolver import (
    envio_con_etiquetas,
    guia_etiqueta,
    sembrar_envio,
    sembrar_relacion_bultos,
)
from tests.fabricas import BODEGA_PRINCIPAL, crear_contrato, crear_cuenta, crear_cuenta_imile, fijar_contexto

LLEGADA, ENTREGA = TipoEvento.IMILE_LLEGADA, TipoEvento.IMILE_ENTREGA
CONECTOR, USUARIO = ActorTipo.CONECTOR, ActorTipo.USUARIO
PROBLEMA = "application/problem+json"


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def api(api_lectura: TestClient) -> TestClient:
    """Cliente cuyos endpoints leen en `sesion_lucg` con el contexto de RLS del usuario del token."""
    return api_lectura


@pytest.fixture
def interno(cabeceras_lectura: Callable[..., dict[str, str]]) -> dict[str, str]:
    return cabeceras_lectura(["coordinador"])


@pytest.fixture
def de_cuenta(cabeceras_lectura: Callable[..., dict[str, str]]) -> Callable[[uuid.UUID], dict[str, str]]:
    def _cabeceras(cuenta_id: uuid.UUID) -> dict[str, str]:
        return cabeceras_lectura(["consulta"], org_tipo="cuenta", org_id=cuenta_id)

    return _cabeceras


def _guia() -> str:
    return f"IMAPI{uuid.uuid4().hex[:10].upper()}"


def _evento_llegada(**kw: Any) -> EventoNuevo:
    """IMILE_LLEGADA como la arma el conector: sin actor y con la bodega principal (D-15 de 2.2)."""
    return nuevo_evento(LLEGADA, CONECTOR, ubicacion_id=BODEGA_PRINCIPAL, **kw)


def _llegada(s: Session, cuenta: uuid.UUID, guia: str) -> uuid.UUID:
    r = registrar_evento(s, _evento_llegada(), envio_nuevo=datos_envio(cuenta, guia))
    return r.envio_id


def _guia_lucg(s: Session, envio_id: uuid.UUID) -> str:
    return str(
        s.execute(text("select guia_lucg from app.envios where id = :id"), {"id": envio_id}).scalar_one()
    )


def _problema(r: Any, status: int, codigo: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith(PROBLEMA)
    assert r.json()["title"] == codigo


# --- resolver (D-08) -------------------------------------------------------------------------------


def test_resolver_200_por_guia_lucg(api: TestClient, sesion_lucg: Session, interno: dict[str, str]) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    envio = _llegada(sesion_lucg, cuenta, _guia())
    guia_lucg = _guia_lucg(sesion_lucg, envio)

    r = api.get("/api/v1/envios/resolver", params={"ref": guia_lucg}, headers=interno)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["resultado"], cuerpo["nivel"]) == ("ENCONTRADO", "guia_lucg")
    assert cuerpo["candidatos"] == [
        {
            "envio_id": str(envio),
            "cuenta_id": str(cuenta),
            "guia_lucg": guia_lucg,
            "estado_operativo": "RECIBIDO_BODEGA",
            "bulto_id": None,
            "posicion": None,
        }
    ]


def test_resolver_200_por_etiqueta(api: TestClient, sesion_lucg: Session, interno: dict[str, str]) -> None:
    """D-07 de 2.4: la etiqueta `guía-posición` resuelve al bulto (nivel etiqueta, bulto_id y posición)."""
    cuenta = crear_cuenta(sesion_lucg)
    envio, guia, bultos = envio_con_etiquetas(sesion_lucg, cuenta, n=2)

    r = api.get("/api/v1/envios/resolver", params={"ref": f"{guia}-02"}, headers=interno)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["resultado"], cuerpo["nivel"]) == ("ENCONTRADO", "etiqueta")
    assert cuerpo["candidatos"][0]["envio_id"] == str(envio)
    assert (cuerpo["candidatos"][0]["bulto_id"], cuerpo["candidatos"][0]["posicion"]) == (str(bultos[1]), 2)


def test_resolver_etiqueta_imile_404(api: TestClient, sesion_lucg: Session, interno: dict[str, str]) -> None:
    """D-08: una cuenta con conector nunca resuelve por etiqueta, aunque tenga relacion_bultos."""
    cuenta = crear_cuenta_imile(sesion_lucg)
    guia = guia_etiqueta()
    envio, _ = sembrar_envio(sesion_lucg, cuenta, guia_lucg=guia, bultos=(_guia(),))
    sembrar_relacion_bultos(sesion_lucg, cuenta, envio)
    # La guía sola sí resuelve; con posición, el código no es ningún bulto ni referencia: 404.
    assert api.get("/api/v1/envios/resolver", params={"ref": guia}, headers=interno).status_code == 200
    _problema(
        api.get("/api/v1/envios/resolver", params={"ref": f"{guia}-01"}, headers=interno),
        404,
        "REFERENCIA_NO_ENCONTRADA",
    )


def test_resolver_ambiguo_entre_cuentas(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str]
) -> None:
    guia = _guia()
    a, b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    envios = {_llegada(sesion_lucg, a, guia), _llegada(sesion_lucg, b, guia)}

    r = api.get("/api/v1/envios/resolver", params={"ref": guia}, headers=interno)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["resultado"], cuerpo["nivel"]) == ("AMBIGUO", "bulto")
    assert {uuid.UUID(c["envio_id"]) for c in cuerpo["candidatos"]} == envios

    # El filtro explícito de cuenta deshace la ambigüedad.
    r = api.get("/api/v1/envios/resolver", params={"ref": guia, "cuenta_id": str(a)}, headers=interno)
    assert r.json()["resultado"] == "ENCONTRADO"


def test_resolver_404_problem_json(api: TestClient, interno: dict[str, str]) -> None:
    r = api.get("/api/v1/envios/resolver", params={"ref": _guia()}, headers=interno)
    _problema(r, 404, "REFERENCIA_NO_ENCONTRADA")


@pytest.mark.parametrize("ref", ["", "X" * 101, "   "])
def test_resolver_422_ref_vacia_o_larga(api: TestClient, interno: dict[str, str], ref: str) -> None:
    r = api.get("/api/v1/envios/resolver", params={"ref": ref}, headers=interno)
    assert r.status_code == 422, r.text


def test_resolver_422_sin_ref(api: TestClient, interno: dict[str, str]) -> None:
    assert api.get("/api/v1/envios/resolver", headers=interno).status_code == 422


def test_resolver_cuenta_no_ve_otra_cuenta(
    api: TestClient, sesion_lucg: Session, de_cuenta: Callable[[uuid.UUID], dict[str, str]]
) -> None:
    a, b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    guia_a, guia_b = _guia(), _guia()
    envio_a = _llegada(sesion_lucg, a, guia_a)
    _llegada(sesion_lucg, b, guia_b)

    _problema(
        api.get("/api/v1/envios/resolver", params={"ref": guia_b}, headers=de_cuenta(a)),
        404,
        "REFERENCIA_NO_ENCONTRADA",
    )
    propio = api.get("/api/v1/envios/resolver", params={"ref": guia_a}, headers=de_cuenta(a))
    assert propio.status_code == 200, propio.text
    assert propio.json()["candidatos"][0]["envio_id"] == str(envio_a)


# --- detalle (D-03, regla 7) -----------------------------------------------------------------------


def test_detalle_200_con_bultos_referencias_y_eventos(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str]
) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    llegada = _evento_llegada()
    envio = registrar_evento(sesion_lucg, llegada, envio_nuevo=datos_envio(cuenta, guia)).envio_id
    entrega = nuevo_evento(ENTREGA, CONECTOR, envio_id=envio)
    registrar_evento(sesion_lucg, entrega)

    r = api.get(f"/api/v1/envios/{envio}", headers=interno)
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["id"] == str(envio) and e["cuenta_id"] == str(cuenta)
    assert e["guia_lucg"] == _guia_lucg(sesion_lucg, envio)
    assert (e["estado_operativo"], e["custodia_tipo"]) == ("ENTREGADO", "DESTINATARIO")
    assert e["estado_facturacion"] == "FACTURABLE"
    assert [(b["codigo"], b["estado"]) for b in e["bultos"]] == [(guia, "ENTREGADO")]
    assert e["referencias"] == [{"tipo": "guia_aliado", "valor": guia}]
    assert [ev["id"] for ev in e["eventos"]] == [str(llegada.id), str(entrega.id)]
    assert [ev["tipo"] for ev in e["eventos"]] == ["IMILE_LLEGADA", "IMILE_ENTREGA"]
    horas = [ev["hora_servidor"] for ev in e["eventos"]]
    assert horas == sorted(horas)
    # Regla 7: las horas salen en UTC con zona explícita.
    for hora in [*horas, e["creado_en"], *(ev["hora_dispositivo"] for ev in e["eventos"])]:
        assert hora.endswith("Z"), hora
    assert all("coordenadas" not in ev for ev in e["eventos"])


def test_detalle_404_inexistente(api: TestClient, interno: dict[str, str]) -> None:
    _problema(api.get(f"/api/v1/envios/{uuid.uuid4()}", headers=interno), 404, "ENVIO_NO_ENCONTRADO")


def test_detalle_404_de_otra_cuenta(
    api: TestClient, sesion_lucg: Session, de_cuenta: Callable[[uuid.UUID], dict[str, str]]
) -> None:
    a, b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    envio_b = _llegada(sesion_lucg, b, _guia())
    _problema(api.get(f"/api/v1/envios/{envio_b}", headers=de_cuenta(a)), 404, "ENVIO_NO_ENCONTRADO")
    assert api.get(f"/api/v1/envios/{envio_b}", headers=de_cuenta(b)).status_code == 200


def test_detalle_422_id_no_uuid(api: TestClient, interno: dict[str, str]) -> None:
    assert api.get("/api/v1/envios/no-es-uuid", headers=interno).status_code == 422


def test_resolver_no_se_toma_como_id(api: TestClient, interno: dict[str, str]) -> None:
    # Si /{envio_id} se declarara antes, "resolver" daría 422 por uuid inválido y no 404 del resolvedor.
    r = api.get("/api/v1/envios/resolver", params={"ref": _guia()}, headers=interno)
    _problema(r, 404, "REFERENCIA_NO_ENCONTRADA")


# --- autenticación y solo lectura (D-16) -----------------------------------------------------------


@pytest.mark.parametrize(
    "ruta", ["/api/v1/envios/resolver?ref=X", "/api/v1/envios/00000000-0000-4000-8000-000000000000"]
)
def test_sin_token_401(api: TestClient, ruta: str) -> None:
    assert api.get(ruta).status_code == 401


def test_solo_lectura_en_openapi(client: TestClient) -> None:
    rutas = {
        k: v for k, v in client.get("/openapi.json").json()["paths"].items() if k.startswith("/api/v1/envios")
    }
    assert set(rutas) == {
        "/api/v1/envios/resolver",
        "/api/v1/envios/{envio_id}",
        "/api/v1/envios/{envio_id}/custodia",
        "/api/v1/envios/{envio_id}/entregas",  # prueba de entrega (fase 3.3, módulo `entregas`)
        "/api/v1/envios/{envio_id}/novedades",  # prueba de la novedad (fase 3.4, módulo `entregas`)
    }
    assert all(set(metodos) == {"get"} for metodos in rutas.values())


def test_detalle_en_una_sola_sentencia(sesion_lucg: Session) -> None:
    """Code-review ola 6: proyección, bultos, referencias y eventos salen de la MISMA instantánea.

    En READ COMMITTED cada sentencia toma su propia instantánea; con una sola sentencia el estado y los
    eventos no pueden venir de momentos distintos."""
    cuenta = crear_cuenta(sesion_lucg)
    envio = _llegada(sesion_lucg, cuenta, _guia())
    sentencias: list[str] = []

    def _contar(_con: Any, _cur: Any, sql: str, *_: Any) -> None:
        sentencias.append(sql)

    con = sesion_lucg.connection()
    event.listen(con, "before_cursor_execute", _contar)
    try:
        detalle = obtener_envio(sesion_lucg, envio, con_devolucion=True)
    finally:
        event.remove(con, "before_cursor_execute", _contar)
    assert len(sentencias) == 1, sentencias
    assert "coordenadas" not in sentencias[0]
    assert detalle["bultos"] and detalle["referencias"] and detalle["eventos"]


def test_detalle_estado_coherente_con_sus_eventos(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str]
) -> None:
    """El estado de la respuesta es la derivación de los eventos de la MISMA respuesta (D-03)."""
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    envio = _llegada(sesion_lucg, cuenta, guia)
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=envio))
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=envio))  # conflicto

    e = api.get(f"/api/v1/envios/{envio}", headers=interno).json()
    aplicables = [
        EventoAplicable(
            id=uuid.UUID(ev["id"]),
            tipo=TipoEvento(ev["tipo"]),
            actor_tipo=ActorTipo(ev["actor_tipo"]),
            hora_servidor=datetime.fromisoformat(ev["hora_servidor"]),
            actor_id=uuid.UUID(ev["actor_id"]) if ev["actor_id"] else None,
            ubicacion_id=uuid.UUID(ev["ubicacion_id"]) if ev["ubicacion_id"] else None,
            payload=ev["payload"],
        )
        for ev in e["eventos"]
    ]
    assert len(aplicables) == 3
    p = derivar_estado(aplicables, monto_recaudo=None)
    assert p.estado is not None
    assert e["estado_operativo"] == p.estado.value
    assert e["custodia_tipo"] == p.custodia_tipo.value


# --- vista reducida para cuentas (code-review ola 6, T-01.1-3x) -----------------------------------


def _envio_con_internos(s: Session, cuenta: uuid.UUID, actores: Actores) -> uuid.UUID:
    """Envío recibido en bodega por un actor real (custodia = UBICACION), con dispositivo y un conflicto
    del conector (`_servidor`). Actores reales con el permiso del tipo (Pitfall 1 de 2.2)."""
    creado = nuevo_evento(
        TipoEvento.ENVIO_CREADO, USUARIO, actor_id=actor_para(actores, TipoEvento.ENVIO_CREADO)
    )
    envio = registrar_evento(s, creado, envio_nuevo=datos_envio(cuenta, _guia())).envio_id
    recepcion = nuevo_evento(
        TipoEvento.RECEPCION_ESCANEO,
        USUARIO,
        envio_id=envio,
        actor_id=actor_para(actores, TipoEvento.RECEPCION_ESCANEO),
        ubicacion_id=UBICACION,
        dispositivo_id="SCAN-07",
    )
    registrar_evento(s, recepcion)
    registrar_evento(s, _evento_llegada(envio_id=envio, payload={"fila": 2}))  # conflicto
    return envio


def test_detalle_interno_ve_campos_internos(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str], actores: Actores
) -> None:
    envio = _envio_con_internos(sesion_lucg, crear_cuenta(sesion_lucg), actores)
    e = api.get(f"/api/v1/envios/{envio}", headers=interno).json()
    recepcion = e["eventos"][1]
    assert recepcion["tipo"] == "RECEPCION_ESCANEO"
    assert recepcion["actor_id"] == str(actores["bodega"])
    assert (recepcion["ubicacion_id"], recepcion["dispositivo_id"]) == (str(UBICACION), "SCAN-07")
    assert (e["custodia_tipo"], e["custodia_id"]) == ("BODEGA", str(UBICACION))
    assert any("_servidor" in ev["payload"] for ev in e["eventos"])


def test_detalle_cuenta_recibe_vista_reducida(
    api: TestClient,
    sesion_lucg: Session,
    de_cuenta: Callable[[uuid.UUID], dict[str, str]],
    actores: Actores,
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    envio = _envio_con_internos(sesion_lucg, cuenta, actores)
    r = api.get(f"/api/v1/envios/{envio}", headers=de_cuenta(cuenta))
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["custodia_tipo"] == "BODEGA" and e["custodia_id"] is None
    assert all(b["custodia_id"] is None for b in e["bultos"])
    for ev in e["eventos"]:
        assert (ev["actor_id"], ev["ubicacion_id"], ev["dispositivo_id"]) == (None, None, None)
        assert "_servidor" not in ev["payload"]
    assert {"fila": 2}.items() <= e["eventos"][2]["payload"].items()


def test_detalle_importado_queda_en_la_bodega_principal(
    api: TestClient,
    sesion_lucg: Session,
    interno: dict[str, str],
    de_cuenta: Callable[[uuid.UUID], dict[str, str]],
    storage_falso: dict[str, bytes],
) -> None:
    """D-15 de 2.2: un envío importado por el conector IMILE queda en custodia de la bodega principal; la
    vista de cuenta no ve el custodio."""
    cuenta = crear_cuenta_imile(sesion_lucg)
    imp = importar_bytes(sesion_lucg, cuenta, libro_de("llegada.xlsx", [valores_fila("llegada.xlsx")]))
    assert imp.conteos.creadas == 1
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    (envio,) = sesion_lucg.execute(
        text("select id from app.envios where cuenta_id = :c"), {"c": cuenta}
    ).scalars()

    e = api.get(f"/api/v1/envios/{envio}", headers=interno).json()
    assert (e["custodia_tipo"], e["custodia_id"]) == ("BODEGA", str(BODEGA_PRINCIPAL))
    assert [b["custodia_id"] for b in e["bultos"]] == [str(BODEGA_PRINCIPAL)]
    assert e["eventos"][0]["ubicacion_id"] == str(BODEGA_PRINCIPAL)

    reducida = api.get(f"/api/v1/envios/{envio}", headers=de_cuenta(cuenta)).json()
    assert (reducida["custodia_tipo"], reducida["custodia_id"]) == ("BODEGA", None)
    # Mismo esquema: los campos siguen presentes, solo en null (el OpenAPI no se bifurca).
    assert {"actor_id", "ubicacion_id", "dispositivo_id"} <= set(e["eventos"][0])


# --- resolver: normalización y tope (code-review ola 6) --------------------------------------------


def test_resolver_cien_caracteres_con_salto_de_linea(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str]
) -> None:
    """El escáner suele agregar «\\n»: el resolvedor recorta antes de medir; la Query no debe adelantarse."""
    guia = "Z" * 90 + uuid.uuid4().hex[:10].upper()
    envio = _llegada(sesion_lucg, crear_cuenta(sesion_lucg), guia)
    r = api.get("/api/v1/envios/resolver", params={"ref": guia + "\n"}, headers=interno)
    assert r.status_code == 200, r.text
    assert r.json()["candidatos"][0]["envio_id"] == str(envio)


def test_resolver_publica_truncado(api: TestClient, sesion_lucg: Session, interno: dict[str, str]) -> None:
    envio = _llegada(sesion_lucg, crear_cuenta(sesion_lucg), _guia())
    r = api.get("/api/v1/envios/resolver", params={"ref": _guia_lucg(sesion_lucg, envio)}, headers=interno)
    assert r.json()["truncado"] is False


def test_openapi_sin_nombres_de_esquema_repetidos(client: TestClient) -> None:
    # Dos modelos con el mismo nombre se publican como «app__modules__...»: el cliente TS perdería el nombre.
    esquemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert not [nombre for nombre in esquemas if "__" in nombre]


# --- zona del envío (ADR-028 §1) -------------------------------------------------------------------


def test_detalle_zona_null_sin_clasificar(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str]
) -> None:
    envio = _llegada(sesion_lucg, crear_cuenta(sesion_lucg), _guia())
    e = api.get(f"/api/v1/envios/{envio}", headers=interno).json()
    assert e["zona"] is None


def test_detalle_zona_con_id_codigo_y_nombre(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str], actores: Actores, zona_activa: uuid.UUID
) -> None:
    envio = _llegada(sesion_lucg, crear_cuenta(sesion_lucg), _guia())
    clasificado = nuevo_evento(
        TipoEvento.CLASIFICADO,
        USUARIO,
        actor_id=actor_para(actores, TipoEvento.CLASIFICADO),
        envio_id=envio,
        payload={"zona_id": str(zona_activa)},
    )
    registrar_evento(sesion_lucg, clasificado)
    codigo, nombre = sesion_lucg.execute(
        text("select codigo, nombre from app.zonas where id = :z"), {"z": zona_activa}
    ).one()
    e = api.get(f"/api/v1/envios/{envio}", headers=interno).json()
    assert e["zona"] == {"id": str(zona_activa), "codigo": codigo, "nombre": nombre}
    assert e["estado_operativo"] == "DISPONIBLE_ASIGNACION"


# --- prueba de la novedad fuera de /envios/{id} (fase 3.4; Hallazgo 5, Pitfall 9, ADR-033 §9) ---------------

NOTA_NOVEDAD = "Perro bravo en la entrada"
PRUEBA_NOVEDAD = ("nota", "evidencias", "gps", "ubicacion_falta")


def _envio_con_novedad(s: Session, actores: Actores, cuenta: uuid.UUID) -> uuid.UUID:
    """Envío con un INTENTO_FALLIDO como lo deja el ítem NOVEDAD (plan 08): causa, nota, fotos y GPS."""
    envio, _ = envio_dos_bultos(s, cuenta)
    llevar_a_ruta(s, actores, envio)
    repartidor = actores["repartidor"]
    payload = payload_rutas(TipoEvento.INTENTO_FALLIDO, hoja_de(s, repartidor)) | {
        "novedad_id": str(uuid.uuid4()),
        "causa": "AUSENTE",
        "nota": NOTA_NOVEDAD,
        "evidencias": [{"id": str(uuid.uuid4()), "clase": "FOTO", "sha256": "b" * 64}],
        "gps": {"precision_m": 12, "hora": "2026-12-18T15:00:00+00:00"},
    }
    ev = nuevo_evento(
        TipoEvento.INTENTO_FALLIDO,
        USUARIO,
        actor_id=repartidor,
        envio_id=envio,
        payload=payload,
        coordenadas=(7.8839, -76.6273),
    )
    registrar_evento(s, ev)
    return envio


def _fallidos(cuerpo: dict[str, Any]) -> list[dict[str, Any]]:
    fallidos = [ev["payload"] for ev in cuerpo["eventos"] if ev["tipo"] == "INTENTO_FALLIDO"]
    assert fallidos
    return fallidos


@pytest.mark.parametrize("rol", ["bodega", "coordinador"])
def test_novedad_detalle_interno_solo_la_causa(
    api: TestClient,
    sesion_lucg: Session,
    cabeceras_lectura: Callable[..., dict[str, str]],
    actores: Actores,
    rol: str,
) -> None:
    """Ningún rol con `envios.ver` ve en `/envios/{id}` la nota, las fotos ni el GPS de la novedad; la causa
    sí, y `novedad_id` queda como enlace neutro a `/envios/{id}/novedades` ({S, C})."""
    envio = _envio_con_novedad(sesion_lucg, actores, crear_cuenta(sesion_lucg))
    r = api.get(f"/api/v1/envios/{envio}", headers=cabeceras_lectura([rol]))
    assert r.status_code == 200, r.text
    assert NOTA_NOVEDAD not in r.text and "b" * 64 not in r.text
    for p in _fallidos(r.json()):
        assert p["causa"] == "AUSENTE"
        assert not set(PRUEBA_NOVEDAD) & set(p)


def test_novedad_detalle_de_cuenta_solo_la_causa(
    api: TestClient,
    sesion_lucg: Session,
    de_cuenta: Callable[[uuid.UUID], dict[str, str]],
    actores: Actores,
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    envio = _envio_con_novedad(sesion_lucg, actores, cuenta)
    r = api.get(f"/api/v1/envios/{envio}", headers=de_cuenta(cuenta))
    assert r.status_code == 200, r.text
    assert NOTA_NOVEDAD not in r.text
    for p in _fallidos(r.json()):
        assert p["causa"] == "AUSENTE"
        assert not (set(PRUEBA_NOVEDAD) | {"novedad_id", "hoja_ruta_id"}) & set(p)


@pytest.mark.parametrize("rol", ["bodega", "repartidor", "coordinador", "cuenta"])
def test_novedad_detalle_trae_el_nombre_vigente_de_la_causa(
    api: TestClient,
    sesion_lucg: Session,
    cabeceras_lectura: Callable[..., dict[str, str]],
    de_cuenta: Callable[[uuid.UUID], dict[str, str]],
    actores: Actores,
    rol: str,
) -> None:
    """WR-06 (revisión de 3.4, reglas 5 y 8): todo rol que ve el evento recibe `causa_nombre` del catálogo en
    cada INTENTO_FALLIDO, también sin `entregas.ver`; editar la descripción cambia lo que se lee. Los demás
    eventos lo traen en null. Nunca la nota ni las fotos."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio = _envio_con_novedad(s, actores, cuenta)
    editado = "No había nadie (editado)"
    s.execute(text("update app.causas_novedad set nombre = :n where codigo = 'AUSENTE'"), {"n": editado})
    cabeceras = de_cuenta(cuenta) if rol == "cuenta" else cabeceras_lectura([rol])
    r = api.get(f"/api/v1/envios/{envio}", headers=cabeceras)
    assert r.status_code == 200, r.text
    assert NOTA_NOVEDAD not in r.text
    eventos = r.json()["eventos"]
    fallidos = [ev for ev in eventos if ev["tipo"] == "INTENTO_FALLIDO"]
    assert fallidos and {ev["causa_nombre"] for ev in fallidos} == {editado}
    assert {ev["causa_nombre"] for ev in eventos if ev["tipo"] != "INTENTO_FALLIDO"} == {None}


OBSERVACION_FALTANTE = "No volvió con Pedro al cerrar la ruta"
MOTIVO_EXTRA = "Gerencia autoriza por queja del cliente"
MOTIVO_SINIESTRO = "Se perdió en el camión de Pedro"


def test_textos_internos_de_la_novedad_no_van_a_la_cuenta(
    api: TestClient,
    sesion_lucg: Session,
    interno: dict[str, str],
    de_cuenta: Callable[[uuid.UUID], dict[str, str]],
    actores: Actores,
) -> None:
    """IN-02 (revisión de 3.4): la observación del FALTANTE, el motivo del intento extra y el del siniestro
    (4.1) son texto libre interno. LUCG los ve; la cuenta ve los eventos (y la decisión) sin esos textos."""
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta, {"intentos_max": 1})
    faltante, _ = envio_dos_bultos(s, cuenta)
    llevar_a_ruta(s, actores, faltante)
    payload_faltante = {"observacion": OBSERVACION_FALTANTE}
    registrar_evento(s, de_usuario(actores, TipoEvento.FALTANTE, envio_id=faltante, payload=payload_faltante))
    extra, _ = envio_dos_bultos(s, cuenta)
    llevar_a_novedad(s, actores, extra)
    retornar_bulto(s, actores, extra, None, hoja_de(s, actores["repartidor"]))
    decision = {"decision": "INTENTO_EXTRA", "motivo": MOTIVO_EXTRA}
    registrar_evento(s, de_usuario(actores, TipoEvento.NOVEDAD_DECISION, envio_id=extra, payload=decision))
    perdido, _ = envio_dos_bultos(s, cuenta)
    llevar_a_ruta(s, actores, perdido)
    siniestro = {"valor_cobrado": "150000", "soporte": MOTIVO_SINIESTRO}
    registrar_evento(s, de_usuario(actores, TipoEvento.SINIESTRO, envio_id=perdido, payload=siniestro))

    for envio, tipo, clave, texto in (
        (perdido, "SINIESTRO", "soporte", MOTIVO_SINIESTRO),
        (faltante, "FALTANTE", "observacion", OBSERVACION_FALTANTE),
        (extra, "NOVEDAD_DECISION", "motivo", MOTIVO_EXTRA),
    ):
        de_lucg = api.get(f"/api/v1/envios/{envio}", headers=interno)
        assert next(ev["payload"][clave] for ev in de_lucg.json()["eventos"] if ev["tipo"] == tipo) == texto
        r = api.get(f"/api/v1/envios/{envio}", headers=de_cuenta(cuenta))
        assert r.status_code == 200, r.text
        assert texto not in r.text
        payloads = [ev["payload"] for ev in r.json()["eventos"] if ev["tipo"] == tipo]
        assert payloads and all(clave not in p for p in payloads)
    assert "INTENTO_EXTRA" in r.text  # la decisión sí la ve


@pytest.mark.parametrize("cuenta_externa", [False, True])
def test_novedad_custodia_sin_la_prueba(
    api: TestClient,
    sesion_lucg: Session,
    interno: dict[str, str],
    de_cuenta: Callable[[uuid.UUID], dict[str, str]],
    actores: Actores,
    cuenta_externa: bool,
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    envio = _envio_con_novedad(sesion_lucg, actores, cuenta)
    r = api.get(f"/api/v1/envios/{envio}/custodia", headers=de_cuenta(cuenta) if cuenta_externa else interno)
    assert r.status_code == 200, r.text
    assert NOTA_NOVEDAD not in r.text and "b" * 64 not in r.text and "7.8839" not in r.text


def test_novedad_y_luego_entrega_conserva_el_intento_fallido(
    api: TestClient, sesion_lucg: Session, interno: dict[str, str], actores: Actores
) -> None:
    """D-03: el historial de un envío entregado después de una novedad conserva el INTENTO_FALLIDO con su
    causa, antes del INTENTO_EXITOSO."""
    envio = _envio_con_novedad(sesion_lucg, actores, crear_cuenta(sesion_lucg))
    entregar_bulto(sesion_lucg, actores, envio)
    e = api.get(f"/api/v1/envios/{envio}", headers=interno).json()
    assert e["estado_operativo"] == "ENTREGADO"
    tipos = [ev["tipo"] for ev in e["eventos"]]
    assert tipos.index("INTENTO_FALLIDO") < tipos.index("INTENTO_EXITOSO")
    assert all(p["causa"] == "AUSENTE" for p in _fallidos(e))
