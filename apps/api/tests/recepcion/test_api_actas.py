"""API del acta: cierre de la recepción, cierre de la relación, consulta, PDF, objeción, resolución y reenvío
(D-11, D-12, D-13; R31; T-2.3-57, T-2.3-60).

Los endpoints usan `sesion_lucg` (transacción externa que se revierte): se sustituyen `sesion_dep` y
`sesion_importacion`; el Storage es `storage_falso`, el reloj de la API es fijo y `encolar_acta` /
`encolar_notificacion_async` se reemplazan por un registro de llamadas.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
import sentry_sdk
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.recepcion import actas, lecturas
from app.modules.recepcion import router as router_recepcion
from app.modules.recepcion.esquemas import RelacionOut
from tests.conftest import StorageFalso
from tests.fabricas import crear_usuario, fijar_contexto
from tests.recepcion.conftest import fila_csv, importar_relacion, principal

RELACIONES = "/api/v1/relaciones"
ACTAS = "/api/v1/actas"
PROBLEMA = "application/problem+json"
HORA = datetime(2026, 12, 9, 14, 30, tzinfo=UTC)
AHORA = datetime(2026, 12, 9, 18, 0, tzinfo=UTC)
CORREO = "actas@cuenta.example.test"
Cabeceras = Callable[..., dict[str, str]]


@pytest.fixture
def encolados(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[uuid.UUID]]:
    """Llamadas a `encolar_acta` y `encolar_notificacion_async` desde las rutas."""
    registro: dict[str, list[uuid.UUID]] = {"actas": [], "notificaciones": []}

    async def _acta(acta_id: uuid.UUID) -> None:
        registro["actas"].append(acta_id)

    async def _notificacion(notificacion_id: uuid.UUID) -> bool:
        registro["notificaciones"].append(notificacion_id)
        return True

    monkeypatch.setattr(router_recepcion, "encolar_acta", _acta)
    monkeypatch.setattr(router_recepcion, "encolar_notificacion_async", _notificacion)
    return registro


@pytest.fixture
def api(
    api_lectura: TestClient,
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    encolados: dict[str, list[uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    from app.main import app

    monkeypatch.setattr(router_recepcion, "hora_actual", lambda: AHORA)

    def _sesion_sin_transaccion() -> Iterator[Session]:
        try:
            yield sesion_lucg
        finally:
            fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    app.dependency_overrides[router_recepcion.sesion_importacion] = _sesion_sin_transaccion
    try:
        yield api_lectura
    finally:
        app.dependency_overrides.pop(router_recepcion.sesion_importacion, None)


@pytest.fixture
def cabeceras(emitir_token: Callable[..., str], sesion_lucg: Session) -> Cabeceras:
    """Token de un usuario nuevo con los roles dados e Idempotency-Key nueva (o la dada; None la omite)."""

    def _cabeceras(
        roles: list[str] | None = None,
        org_tipo: str = "lucg",
        org_id: uuid.UUID | None = None,
        clave: str | None = "",
    ) -> dict[str, str]:
        usuario = crear_usuario(sesion_lucg, roles or ["bodega"], org_tipo=org_tipo, cuenta_id=org_id)
        h = {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}
        if clave is not None:
            h["Idempotency-Key"] = clave or str(uuid.uuid4())
        return h

    return _cabeceras


def _con_correo(s: Session, cuenta: uuid.UUID) -> None:
    s.execute(
        text("update app.cuentas set correos_notificacion = :c where id = :i"), {"c": [CORREO], "i": cuenta}
    )


@pytest.fixture
def relacion(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> RelacionOut:
    """A1 (1 bulto) recibido y A2 (2 bultos) por recibir; la cuenta NO tiene a quién avisar todavía."""
    rel = importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("A1"), fila_csv("A2", 2)
    )
    _recibir(sesion_lucg, usuario_bodega, rel, "A1")
    return rel


def _recibir(s: Session, usuario: uuid.UUID, relacion: RelacionOut, codigo: str) -> None:
    r = lecturas.recibir(
        s,
        principal=principal(usuario),
        relacion_id=relacion.id,
        codigo=codigo,
        danado=None,
        hora_dispositivo=HORA,
    )
    assert r.resultado == "RECIBIDO", r.resultado


def _problema(r: Any, status: int, codigo: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith(PROBLEMA)
    assert r.json()["title"] == codigo


def _cerrar(api: TestClient, relacion_id: uuid.UUID, h: dict[str, str]) -> Any:
    return api.post(f"{RELACIONES}/{relacion_id}/cierres", headers=h)


def _acta(api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras) -> dict[str, Any]:
    r = _cerrar(api, relacion.id, cabeceras())
    assert r.status_code == 201, r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


def _contar(s: Session, sql: str, **params: Any) -> int:
    return int(s.execute(text(sql), params).scalar_one())


def _auditorias(s: Session, objeto_id: uuid.UUID | str, accion: str) -> int:
    return _contar(
        s, "select count(*) from app.auditoria where objeto_id = :o and accion = :a", o=objeto_id, a=accion
    )


# --- cierre de la recepción ----------------------------------------------------------------------------


def test_cierre_de_bodega_emite_el_acta_y_encola_su_job(
    api: TestClient,
    sesion_lucg: Session,
    relacion: RelacionOut,
    cabeceras: Cabeceras,
    encolados: dict[str, list[uuid.UUID]],
) -> None:
    h = cabeceras()
    r = _cerrar(api, relacion.id, h)
    assert r.status_code == 201, r.text
    acta = r.json()
    assert (acta["numero"], acta["tipo"], acta["estado"]) == (1, "PRINCIPAL", "EMITIDA")
    assert acta["totales"]["recibidos"] == 1 and acta["totales"]["faltantes"] == 2
    assert acta["vence_en"] is None and acta["pdf_listo"] is False
    assert encolados["actas"] == [uuid.UUID(acta["id"])]

    # Misma clave: la misma acta (releída), sin otra emisión; el job se vuelve a encolar (idempotente).
    otra = _cerrar(api, relacion.id, h)
    assert otra.status_code == 201, otra.text
    assert otra.json()["id"] == acta["id"]
    assert (
        _contar(sesion_lucg, "select count(*) from app.actas_recepcion where relacion_id = :r", r=relacion.id)
        == 1
    )
    assert encolados["actas"] == [uuid.UUID(acta["id"])] * 2


def test_cierre_sin_clave_es_400_y_sin_nada_nuevo_409(
    api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras, encolados: dict[str, list[uuid.UUID]]
) -> None:
    _problema(_cerrar(api, relacion.id, cabeceras(clave=None)), 400, "IDEMPOTENCY_KEY_REQUERIDA")
    _acta(api, relacion, cabeceras)
    _problema(_cerrar(api, relacion.id, cabeceras()), 409, "NADA_QUE_CERRAR")
    _problema(_cerrar(api, uuid.uuid4(), cabeceras()), 404, "RELACION_NO_ENCONTRADA")
    assert len(encolados["actas"]) == 1


def test_cierre_de_administrador_de_cuenta_es_403(
    api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    h = cabeceras(["administrador"], org_tipo="cuenta", org_id=cuenta_directo)
    assert _cerrar(api, relacion.id, h).status_code == 403


# --- cierre de la relación por el coordinador ----------------------------------------------------------


def _cerrar_relacion(
    api: TestClient, relacion_id: uuid.UUID, h: dict[str, str], motivo: str = "No llegó"
) -> Any:
    return api.post(f"{RELACIONES}/{relacion_id}/cierre", json={"motivo": motivo}, headers=h)


def test_cierre_de_relacion_bodega_403_y_acta_pendiente_409(
    api: TestClient,
    sesion_lucg: Session,
    relacion: RelacionOut,
    cabeceras: Cabeceras,
) -> None:
    assert _cerrar_relacion(api, relacion.id, cabeceras()).status_code == 403
    # A1 recibido y aún fuera de un acta.
    _problema(_cerrar_relacion(api, relacion.id, cabeceras(["coordinador"])), 409, "ACTA_PENDIENTE")
    _problema(
        _cerrar_relacion(api, relacion.id, cabeceras(["coordinador"], clave=None)),
        400,
        "IDEMPOTENCY_KEY_REQUERIDA",
    )


def test_cierre_de_relacion_misma_clave_una_sola_auditoria(
    api: TestClient,
    sesion_lucg: Session,
    relacion: RelacionOut,
    cabeceras: Cabeceras,
) -> None:
    _acta(api, relacion, cabeceras)
    h = cabeceras(["coordinador"])
    primera = _cerrar_relacion(api, relacion.id, h)
    assert primera.status_code == 200, primera.text
    assert primera.json()["estado"] == "CERRADA"
    segunda = _cerrar_relacion(api, relacion.id, h)
    assert segunda.status_code == 200, segunda.text
    assert segunda.json()["id"] == str(relacion.id)
    assert _auditorias(sesion_lucg, relacion.id, "RELACION_CERRADA") == 1
    # La misma clave con otro motivo es otro cuerpo.
    _problema(_cerrar_relacion(api, relacion.id, h, "Otro motivo"), 422, "IDEMPOTENCY_KEY_REUTILIZADA")
    # La respuesta guardada es solo el id (WR-05): el motivo no queda en app.idempotencia.
    guardadas = sesion_lucg.execute(
        text("select respuesta from app.idempotencia where clave like 'recepcion.cierres_relacion:%'")
    ).scalars()
    assert all(set(r) == {"id"} for r in guardadas)


# --- consulta y PDF ------------------------------------------------------------------------------------


def test_lista_y_detalle_del_acta(
    api: TestClient, relacion: RelacionOut, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    acta = _acta(api, relacion, cabeceras)
    h = cabeceras(clave=None)
    pagina = api.get(ACTAS, params={"relacion_id": str(relacion.id)}, headers=h)
    assert pagina.status_code == 200, pagina.text
    assert pagina.json()["total"] == 1 and pagina.json()["items"][0]["id"] == acta["id"]
    vacia = api.get(ACTAS, params={"relacion_id": str(relacion.id), "estado": "OBJETADA"}, headers=h)
    assert vacia.json()["total"] == 0

    detalle = api.get(f"{ACTAS}/{acta['id']}", headers=h)
    assert detalle.status_code == 200, detalle.text
    cuerpo = detalle.json()
    assert cuerpo["huella_verificada"] is True
    assert [x["tipo"] for x in cuerpo["renglones"]].count("FALTANTE") == 2
    assert cuerpo["notificacion"]["estado"] == "FALLIDA"  # la cuenta no tiene a quién avisar
    assert cuerpo["notificacion"]["codigo_error"] == "SIN_DESTINATARIOS"
    assert set(cuerpo["notificacion"]) == {"estado", "enviada_en", "codigo_error"}  # sin destinatarios
    assert all("foto_id" in x for x in cuerpo["renglones"])
    _problema(api.get(f"{ACTAS}/{uuid.uuid4()}", headers=h), 404, "ACTA_NO_ENCONTRADA")


def test_administrador_de_cuenta_no_ve_actas(
    api: TestClient, cabeceras: Cabeceras, cuenta_directo: uuid.UUID
) -> None:
    h = cabeceras(["administrador"], org_tipo="cuenta", org_id=cuenta_directo, clave=None)
    assert api.get(ACTAS, headers=h).status_code == 403


def test_detalle_con_huella_alterada_es_500_sin_valores(
    api: TestClient,
    relacion: RelacionOut,
    cabeceras: Cabeceras,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    acta = _acta(api, relacion, cabeceras)
    monkeypatch.setattr(actas, "huella", lambda _contenido: "0" * 64)
    avisos: list[dict[str, Any]] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda _m, **kw: avisos.append(kw))
    r = api.get(f"{ACTAS}/{acta['id']}", headers=cabeceras(clave=None))
    _problema(r, 500, "INTEGRIDAD_ACTA")
    assert [a["tags"] for a in avisos] == [{"acta_id": acta["id"]}]
    assert acta["huella"] not in r.text
    assert "A1" not in r.text and "renglones" not in r.text


def test_pdf_antes_409_y_despues_url_firmada(
    api: TestClient, sesion_lucg: Session, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    acta = _acta(api, relacion, cabeceras)
    h = cabeceras(clave=None)
    _problema(api.get(f"{ACTAS}/{acta['id']}/pdf", headers=h), 409, "PDF_ACTA_NO_LISTO")

    actas.procesar_acta(sesion_lucg, uuid.UUID(acta["id"]))
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    r = api.get(f"{ACTAS}/{acta['id']}/pdf", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["expira_en_segundos"] == 300
    assert f"{acta['id']}.pdf" in r.json()["url"]
    _problema(api.get(f"{ACTAS}/{uuid.uuid4()}/pdf", headers=h), 404, "ACTA_NO_ENCONTRADA")


# --- objeción y resolución -----------------------------------------------------------------------------

_OBJECION = {"recibida_en": "2026-12-09T12:30:00-05:00", "motivo": "Faltan dos cajas"}


def test_objecion_bodega_403_coordinador_200_e_idempotente(
    api: TestClient, sesion_lucg: Session, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    acta = _acta(api, relacion, cabeceras)
    url = f"{ACTAS}/{acta['id']}/objecion"
    assert api.post(url, json=_OBJECION, headers=cabeceras()).status_code == 403

    h = cabeceras(["coordinador"])
    r = api.post(url, json=_OBJECION, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "OBJETADA"
    otra = api.post(url, json=_OBJECION, headers=h)
    assert otra.status_code == 200, otra.text
    assert otra.json()["estado"] == "OBJETADA"
    assert _auditorias(sesion_lucg, acta["id"], "ACTA_OBJETADA") == 1

    futura = {**_OBJECION, "recibida_en": "2026-12-10T12:00:00-05:00"}
    _problema(api.post(url, json=futura, headers=cabeceras(["coordinador"])), 422, "OBJECION_FUTURA")


def test_resolucion_bodega_403_coordinador_200_e_idempotente(
    api: TestClient, sesion_lucg: Session, relacion: RelacionOut, cabeceras: Cabeceras
) -> None:
    acta = _acta(api, relacion, cabeceras)
    url = f"{ACTAS}/{acta['id']}/resolucion"
    cuerpo = {"resolucion": "Se reconocen las dos cajas"}
    _problema(api.post(url, json=cuerpo, headers=cabeceras(["coordinador"])), 409, "TRANSICION_ACTA_INVALIDA")

    assert (
        api.post(
            f"{ACTAS}/{acta['id']}/objecion", json=_OBJECION, headers=cabeceras(["coordinador"])
        ).status_code
        == 200
    )
    assert api.post(url, json=cuerpo, headers=cabeceras()).status_code == 403
    h = cabeceras(["coordinador"])
    for _ in range(2):
        r = api.post(url, json=cuerpo, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["estado"] == "RESUELTA"
    assert _auditorias(sesion_lucg, acta["id"], "ACTA_RESUELTA") == 1


# --- reenvío -------------------------------------------------------------------------------------------


def test_reenvio_misma_clave_una_sola_notificacion_y_un_solo_encolado(
    api: TestClient,
    sesion_lucg: Session,
    relacion: RelacionOut,
    cabeceras: Cabeceras,
    cuenta_directo: uuid.UUID,
    encolados: dict[str, list[uuid.UUID]],
) -> None:
    acta = _acta(api, relacion, cabeceras)  # sin destinatarios: su notificación queda FALLIDA
    url = f"{ACTAS}/{acta['id']}/reenvio"
    assert api.post(url, headers=cabeceras()).status_code == 403
    _problema(api.post(url, headers=cabeceras(["coordinador"])), 409, "SIN_DESTINATARIOS")

    _con_correo(sesion_lucg, cuenta_directo)
    h = cabeceras(["coordinador"])
    primera = api.post(url, headers=h)
    assert primera.status_code == 201, primera.text
    segunda = api.post(url, headers=h)
    assert segunda.status_code == 201, segunda.text
    assert segunda.json() == primera.json()
    assert primera.json()["acta_id"] == acta["id"]

    nid = uuid.UUID(primera.json()["id"])
    assert encolados["notificaciones"] == [nid]
    assert (
        _contar(sesion_lucg, "select count(*) from app.notificaciones where acta_id = :a", a=acta["id"]) == 2
    )
    assert _auditorias(sesion_lucg, acta["id"], "ACTA_NOTIFICACION_REENVIADA") == 1
    assert CORREO not in primera.text
