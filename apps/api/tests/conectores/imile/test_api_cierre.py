"""API del cierre de mes IMILE (fase 1.5, plan 05; D-06..D-10, R14).

Todo corre en el SAVEPOINT de `sesion_compartida` (cada prueba se revierte): el periodo, los reportes y la
auditoría son inmutables y no se podrían limpiar. El cierre es global, así que cada prueba que cierra
despeja primero los bloqueos de todas las cuentas visibles (fixture `cierre_sin_bloqueos`) y después arma el
bloqueo que quiere probar. El actor sale del `sub` del token y se valida contra `app.usuarios`.
"""

import io
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.modules.conectores.imile import cierre_mes
from app.modules.liquidacion import router as router_liquidacion
from tests.conectores.imile.conftest import (
    importar_bytes,
    importar_todas,
    libro_de,
    valores_fila,
)
from tests.fabricas import crear_cuenta, crear_cuenta_imile, crear_usuario, sesion_en
from tests.liquidacion.conftest import confirmar_da, crear_repartidor, sufijo

CIERRES = "/api/v1/cierres/imile"
AHORA_NOV = datetime(2026, 11, 15, 12, 0, tzinfo=UTC)
AHORA_DIC = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)

Cabeceras = Callable[..., dict[str, str]]


@pytest.fixture(scope="module")
def cuenta(conexion_compartida: Connection, storage_compartido: dict[str, bytes]) -> uuid.UUID:
    """Cuenta IMILE con llegada y entregas de octubre y noviembre (transacción del módulo)."""
    with sesion_en(conexion_compartida) as s:
        cuenta = crear_cuenta_imile(s)
        importar_todas(s, cuenta, "llegada.xlsx", "entregas_mes.xlsx")
    return cuenta


@pytest.fixture
def sesion_lucg(sesion_compartida: Session) -> Session:
    return sesion_compartida


@pytest.fixture
def api(api_lectura: TestClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(router_liquidacion, "hora_actual", lambda: AHORA_NOV)
    return api_lectura


@pytest.fixture
def cabeceras(emitir_token: Callable[..., str], sesion_lucg: Session) -> Cabeceras:
    """Cabeceras con `sub` (el actor); por defecto crea un coordinador interno con fila en app.usuarios.

    Con `sub` el token es de ese usuario (que ya existe, o no: así se prueba el 401 de D-01).
    """

    def _cabeceras(
        sub: uuid.UUID | None = None,
        roles: list[str] | None = None,
        org_tipo: str = "lucg",
        org_id: uuid.UUID | None = None,
    ) -> dict[str, str]:
        if sub is None:
            if org_tipo == "cuenta" and org_id is None:
                org_id = crear_cuenta(sesion_lucg)
            sub = crear_usuario(sesion_lucg, roles or ["coordinador"], org_tipo=org_tipo, cuenta_id=org_id)
        return {"Authorization": f"Bearer {emitir_token(sub=str(sub))}"}

    return _cabeceras


@pytest.fixture
def coordinador(sesion_lucg: Session, cabeceras: Cabeceras) -> dict[str, str]:
    """Cabeceras de un coordinador con fila activa en app.usuarios."""
    return cabeceras(crear_usuario(sesion_lucg, ["coordinador"]))


def _importar_entrega(s: Session, cuenta: uuid.UUID, *, da: str | None, hora: str) -> None:
    fila = valores_fila("entregas_mes.xlsx")
    fila.update(
        {
            "Waybill No.": f"77{uuid.uuid4().int % 10**11:011d}",
            "DA": da,
            "Delivered time": hora,
            "Offline Delivered time": None,
        }
    )
    importar_bytes(s, cuenta, libro_de("entregas_mes.xlsx", [fila]))


def _estado_periodo(s: Session, periodo: str) -> str | None:
    return s.execute(
        text("select estado from app.periodos_liquidacion where periodo = :p"), {"p": periodo}
    ).scalar_one_or_none()


def _auditorias(s: Session, actor: uuid.UUID) -> list[Any]:
    return list(
        s.execute(
            text(
                "select objeto, valor_nuevo from app.auditoria"
                " where accion = 'MES_IMILE_CERRADO' and actor_id = :a"
            ),
            {"a": actor},
        ).mappings()
    )


# --- bloqueos (D-09) -----------------------------------------------------------------------------------


def test_bloqueo_da_pendiente_en_otra_cuenta(
    api: TestClient,
    coordinador: dict[str, str],
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    storage_compartido: dict[str, bytes],
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    s = sesion_lucg
    cierre_sin_bloqueos(s)  # A (la cuenta del módulo) y todas las demás, sin pendientes
    b = crear_cuenta_imile(s)
    _importar_entrega(s, b, da=f"Repartidor bloqueo {sufijo()}", hora="2026-10-20 10:00:00")

    r = api.post(f"{CIERRES}/2026-10/cerrar", headers=coordinador)
    assert r.status_code == 409, r.text
    cuerpo = r.json()
    assert cuerpo["title"] == "CIERRE_BLOQUEADO"
    assert cuerpo["extra"]["bloqueos"] == [{"codigo": "DAS_PENDIENTES", "cuenta_id": str(b), "conteo": 1}]
    assert _estado_periodo(s, "2026-10") in (None, "ABIERTO")
    assert "Repartidor" not in r.text  # sin nombres ni DA en el cuerpo (T-01.5-19)


@pytest.mark.parametrize("estado", ["PENDIENTE", "PROCESANDO"])
def test_bloqueo_importacion_en_curso(
    api: TestClient,
    coordinador: dict[str, str],
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    estado: str,
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    s = sesion_lucg
    cierre_sin_bloqueos(s)
    s.execute(
        text(
            "insert into app.importaciones (cuenta_id, tipo, sha256, ruta_storage, origen, estado)"
            " values (:c, 'ENTREGAS', :h, 'prueba/atascada.xlsx', 'API', :e)"
        ),
        {"c": cuenta, "h": "a" * 64, "e": estado},
    )
    r = api.post(f"{CIERRES}/2026-10/cerrar", headers=coordinador)
    assert r.status_code == 409, r.text
    assert r.json()["extra"]["bloqueos"] == [
        {"codigo": "IMPORTACIONES_EN_CURSO", "cuenta_id": str(cuenta), "conteo": 1}
    ]
    assert _estado_periodo(s, "2026-10") in (None, "ABIERTO")


def test_bloqueo_los_avisos_no_bloquean(
    api: TestClient,
    coordinador: dict[str, str],
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    storage_compartido: dict[str, bytes],
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    s = sesion_lucg
    # Repartidor sin documento y sin tarifa con un DA de la cuenta; una entrega sin DA; multa en null.
    rep = crear_repartidor(s, f"Repartidor aviso {sufijo()}")
    confirmar_da(s, cuenta, "repartidor 02", rep)
    _importar_entrega(s, cuenta, da=None, hora="2026-10-21 10:00:00")
    cierre_sin_bloqueos(s)

    v = cierre_mes.verificar(s, "2026-10", ahora=AHORA_NOV)
    mios = {i.codigo: i for i in v.items if i.cuenta_id == cuenta}
    for codigo in ("ENTREGAS_SIN_TARIFA", "MULTA_POR_CONFIRMAR", "ENTREGAS_SIN_DA"):
        assert not mios[codigo].cumplido and not mios[codigo].bloquea and mios[codigo].conteo > 0
    assert mios["ENTREGAS_SIN_DA"].conteo == 1
    (sin_doc,) = [i for i in v.items if i.codigo == "REPARTIDORES_SIN_DOCUMENTO"]
    assert not sin_doc.cumplido and not sin_doc.bloquea and sin_doc.cuenta_id is None
    assert v.puede_cerrar

    r = api.post(f"{CIERRES}/2026-10/cerrar", headers=coordinador)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "CERRADO"


def test_bloqueo_se_decide_con_la_misma_verificacion(
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    """El POST usa los ítems de `verificar`: un ítem bloqueante no cumplido basta para el 409."""
    from app.modules.conectores.imile.errores import CierreBloqueado

    s = sesion_lucg
    actor = crear_usuario(s, ["coordinador"])
    cierre_sin_bloqueos(s)
    v = cierre_mes.verificar(s, "2026-10", ahora=AHORA_NOV)
    assert v.puede_cerrar and {i.codigo for i in v.items if i.bloquea} == {
        "IMPORTACIONES_EN_CURSO",
        "DAS_PENDIENTES",
        "MES_NO_TERMINADO",
        "PERIODO_ANTERIOR_ABIERTO",
    }
    real = cierre_mes._items

    def con_bloqueo(*a: Any, **kw: Any) -> list[Any]:
        items = real(*a, **kw)
        return [
            i.model_copy(update={"cumplido": False, "conteo": 2}) if i.codigo == "DAS_PENDIENTES" else i
            for i in items
        ]

    monkeypatch.setattr(cierre_mes, "_items", con_bloqueo)
    with pytest.raises(CierreBloqueado):
        cierre_mes.cerrar_mes(s, "2026-10", actor_id=actor, ahora=AHORA_NOV)


def test_bloqueo_verificacion_de_periodo_cerrado_no_tiene_items(
    sesion_lucg: Session, cierre_sin_bloqueos: Callable[[Session], None]
) -> None:
    s = sesion_lucg
    actor = crear_usuario(s, ["coordinador"])
    cierre_sin_bloqueos(s)
    cierre_mes.cerrar_mes(s, "2026-10", actor_id=actor, ahora=AHORA_NOV)
    v = cierre_mes.verificar(s, "2026-10", ahora=AHORA_NOV)
    assert (v.estado, v.puede_cerrar, v.items) == ("CERRADO", False, [])


def test_bloqueo_mes_no_terminado_y_anterior_abierto_con_sus_errores(
    api: TestClient,
    coordinador: dict[str, str],
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    s = sesion_lucg
    cierre_sin_bloqueos(s)
    v = cierre_mes.verificar(s, "2026-11", ahora=AHORA_NOV)
    item = {i.codigo: i for i in v.items}
    assert not item["MES_NO_TERMINADO"].cumplido and not v.puede_cerrar
    r = api.post(f"{CIERRES}/2026-11/cerrar", headers=coordinador)
    assert (r.status_code, r.json()["title"]) == (409, "PERIODO_NO_TERMINADO")

    monkeypatch.setattr(router_liquidacion, "hora_actual", lambda: AHORA_DIC)
    v = cierre_mes.verificar(s, "2026-11", ahora=AHORA_DIC)
    item = {i.codigo: i for i in v.items}
    assert item["MES_NO_TERMINADO"].cumplido and not item["PERIODO_ANTERIOR_ABIERTO"].cumplido
    r = api.post(f"{CIERRES}/2026-11/cerrar", headers=coordinador)
    assert (r.status_code, r.json()["title"]) == (409, "PERIODO_ANTERIOR_ABIERTO")


# --- permisos (D-10, R14) ------------------------------------------------------------------------------

_ID = "00000000-0000-4000-8000-000000000001"
_RUTAS: list[tuple[str, str]] = [
    ("get", f"{CIERRES}/2026-10/verificacion"),
    ("get", f"{CIERRES}/2026-10?cuenta_id={_ID}"),
    ("get", f"{CIERRES}/2026-10/reporte.xlsx?cuenta_id={_ID}"),
    ("post", f"{CIERRES}/2026-10/cerrar"),
]


@pytest.mark.parametrize(("metodo", "url"), _RUTAS)
def test_permiso_por_ruta(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, metodo: str, url: str
) -> None:
    def llamar(h: dict[str, str]) -> int:
        return api.request(metodo, url, headers=h).status_code

    assert llamar({}) == 401
    assert llamar(cabeceras(roles=["consulta"], org_tipo="cuenta")) == 403
    assert llamar(cabeceras(roles=["repartidor"])) == 403
    for roles in (["coordinador"], ["superadministrador"]):
        assert llamar(cabeceras(roles=roles)) not in (401, 403)


def test_permiso_actor_sin_fila_en_usuarios(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    s = sesion_lucg
    cierre_sin_bloqueos(s)
    # D-01: sin fila o inactivo, la API corta en la autenticación (antes era ACTOR_SIN_PERMISO del servicio).
    r = api.post(f"{CIERRES}/2026-10/cerrar", headers=cabeceras(uuid.uuid4()))
    assert r.status_code == 401
    inactivo = crear_usuario(s, ["coordinador"], estado="INACTIVO")
    r = api.post(f"{CIERRES}/2026-10/cerrar", headers=cabeceras(inactivo))
    assert r.status_code == 403
    assert _estado_periodo(s, "2026-10") in (None, "ABIERTO")

    superadmin = crear_usuario(s, ["superadministrador"])
    r = api.post(f"{CIERRES}/2026-10/cerrar", headers=cabeceras(superadmin))
    assert r.status_code == 200, r.text
    assert r.json()["cerrado_por"] == str(superadmin)


# --- auditoría (R14) -----------------------------------------------------------------------------------


def test_auditoria_mes_imile_cerrado_con_huellas_e_idempotente(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    s = sesion_lucg
    actor = crear_usuario(s, ["coordinador"])
    h = cabeceras(actor)
    cierre_sin_bloqueos(s)
    r = api.post(f"{CIERRES}/2026-10/cerrar", headers=h)
    assert r.status_code == 200, r.text
    cerrado = r.json()
    (mio,) = [x for x in cerrado["reportes"] if x["cuenta_id"] == str(cuenta)]
    assert cerrado["estado"] == "CERRADO" and cerrado["cerrado_por"] == str(actor)

    (fila,) = _auditorias(s, actor)
    assert fila["objeto"] == "reportes_cierre_imile"
    assert fila["valor_nuevo"]["periodo"] == "2026-10"
    assert fila["valor_nuevo"]["huellas"][str(cuenta)] == mio["huella"]
    assert set(fila["valor_nuevo"]["huellas"]) == {x["cuenta_id"] for x in cerrado["reportes"]}
    assert set(fila["valor_nuevo"]) == {"periodo", "huellas"}  # sin nombres

    assert api.post(f"{CIERRES}/2026-10/cerrar", headers=h).json() == cerrado
    assert len(_auditorias(s, actor)) == 1


# --- verificación previa y reporte (Task 2) -------------------------------------------------------------


def test_verificacion_por_http_nombra_la_cuenta_del_da_pendiente(
    api: TestClient,
    coordinador: dict[str, str],
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    storage_compartido: dict[str, bytes],
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    s = sesion_lucg
    cierre_sin_bloqueos(s)
    _importar_entrega(s, cuenta, da=f"Repartidor nuevo {sufijo()}", hora="2026-10-20 10:00:00")
    s.execute(
        text(
            "insert into app.importaciones (cuenta_id, tipo, sha256, ruta_storage, origen, estado)"
            " values (:c, 'LLEGADA', :h, 'prueba/atascada.xlsx', 'API', 'PENDIENTE')"
        ),
        {"c": cuenta, "h": "b" * 64},
    )
    r = api.get(f"{CIERRES}/2026-10/verificacion", headers=coordinador)
    assert r.status_code == 200, r.text
    v = r.json()
    assert (v["periodo"], v["estado"], v["puede_cerrar"]) == ("2026-10", "ABIERTO", False)
    das = [i for i in v["items"] if i["codigo"] == "DAS_PENDIENTES"]
    assert das == [
        {
            "codigo": "DAS_PENDIENTES",
            "cumplido": False,
            "bloquea": True,
            "conteo": 1,
            "cuenta_id": str(cuenta),
            "detalle": None,
        }
    ]
    (imp,) = [i for i in v["items"] if i["codigo"] == "IMPORTACIONES_EN_CURSO"]
    assert (imp["cumplido"], imp["bloquea"], imp["cuenta_id"]) == (False, True, str(cuenta))
    assert [(d["tipo"], d["estado"]) for d in imp["detalle"]] == [("LLEGADA", "PENDIENTE")]
    assert set(imp["detalle"][0]) == {"id", "tipo", "estado", "creado_en"}
    # Los mismos ítems que decide el POST.
    r = api.post(f"{CIERRES}/2026-10/cerrar", headers=coordinador)
    assert r.status_code == 409
    assert {(b["codigo"], b["cuenta_id"], b["conteo"]) for b in r.json()["extra"]["bloqueos"]} == {
        ("DAS_PENDIENTES", str(cuenta), 1),
        ("IMPORTACIONES_EN_CURSO", str(cuenta), 1),
    }


def test_reporte_borrador_cerrado_y_congelado_tras_importar(
    api: TestClient,
    coordinador: dict[str, str],
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    storage_compartido: dict[str, bytes],
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    s = sesion_lucg
    cierre_sin_bloqueos(s)
    url = f"{CIERRES}/2026-10?cuenta_id={cuenta}"
    borrador = api.get(url, headers=coordinador)
    assert borrador.status_code == 200, borrador.text
    b = borrador.json()
    assert (b["estado"], b["huella"], b["mes_terminado"]) == ("BORRADOR", None, True)
    assert b["reporte"]["entregas"]["total"] > 0

    cerrado = api.post(f"{CIERRES}/2026-10/cerrar", headers=coordinador)
    assert cerrado.status_code == 200, cerrado.text
    (mio,) = [x for x in cerrado.json()["reportes"] if x["cuenta_id"] == str(cuenta)]
    leido = api.get(url, headers=coordinador).json()
    assert (leido["estado"], leido["huella"]) == ("CERRADO", mio["huella"])
    assert leido["reporte"]["entregas"] == b["reporte"]["entregas"]

    # Una entrega de octubre importada después del cierre no cambia lo congelado.
    _importar_entrega(s, cuenta, da="Repartidor 02", hora="2026-10-25 10:00:00")
    assert api.get(url, headers=coordinador).json() == leido
    v = api.get(f"{CIERRES}/2026-10/verificacion", headers=coordinador).json()
    assert (v["estado"], v["puede_cerrar"], v["items"]) == ("CERRADO", False, [])


def test_reporte_periodo_invalido_422(
    api: TestClient, coordinador: dict[str, str], cuenta: uuid.UUID
) -> None:
    for malo in ("2026-13x", "26-10", "octubre", "0000-01"):
        assert api.get(f"{CIERRES}/{malo}/verificacion", headers=coordinador).status_code == 422
        assert api.get(f"{CIERRES}/{malo}?cuenta_id={cuenta}", headers=coordinador).status_code == 422
        reporte = f"{CIERRES}/{malo}/reporte.xlsx?cuenta_id={cuenta}"
        assert api.get(reporte, headers=coordinador).status_code == 422
    # El primer año válido de cuatro cifras pasa el patrón.
    assert router_liquidacion.FORMATO_PERIODO.match("1000-01")
    assert api.get(f"{CIERRES}/2026-10", headers=coordinador).status_code == 422  # sin cuenta_id


def test_ahora_es_utc() -> None:
    assert router_liquidacion.hora_actual().tzinfo is not None


# --- .xlsx (Task 3) -------------------------------------------------------------------------------------


def _resumen_xlsx(contenido: bytes) -> dict[str, Any]:
    return {f[0]: f[1] for f in load_workbook(io.BytesIO(contenido))["resumen"].iter_rows(values_only=True)}


def test_xlsx_borrador_y_cerrado(
    api: TestClient,
    coordinador: dict[str, str],
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    s = sesion_lucg
    cierre_sin_bloqueos(s)
    url = f"{CIERRES}/2026-10/reporte.xlsx?cuenta_id={cuenta}"
    r = api.get(url, headers=coordinador)
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"] == 'attachment; filename="cierre-imile-2026-10-borrador.xlsx"'
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    borrador = _resumen_xlsx(r.content)
    assert (borrador["estado"], borrador["huella"]) == ("BORRADOR", None)

    cerrado = api.post(f"{CIERRES}/2026-10/cerrar", headers=coordinador).json()
    (mio,) = [x for x in cerrado["reportes"] if x["cuenta_id"] == str(cuenta)]
    r = api.get(url, headers=coordinador)
    assert r.headers["content-disposition"] == 'attachment; filename="cierre-imile-2026-10.xlsx"'
    resumen = _resumen_xlsx(r.content)
    assert (resumen["estado"], resumen["huella"]) == ("CERRADO", mio["huella"])
    assert resumen["entregas del mes"] == borrador["entregas del mes"] > 0


def test_verificacion_con_multa_mal_formada_da_409_sin_valores(
    sesion_lucg: Session, storage_compartido: dict[str, bytes]
) -> None:
    from app.modules.envios.errores import ReglasContratoInvalidas
    from tests.fabricas import PLAZO_IMILE, crear_contrato

    s = sesion_lucg
    # Lectura en la fecha del corte de noviembre: la cuenta nace con el contrato mal formado (D-07).
    mala = crear_cuenta(s, f"IMILE {uuid.uuid4().hex[:8]}")
    crear_contrato(
        s,
        mala,
        {**PLAZO_IMILE, "multa": {"tipo": "FIJO_POR_DIA", "valor": "mil"}},
        vigente_desde=date(2026, 11, 1),
    )
    importar_todas(s, mala, "llegada.xlsx", "entregas_mes.xlsx")
    with pytest.raises(ReglasContratoInvalidas) as e:  # contrato vigente en la fecha del corte de noviembre
        cierre_mes.verificar(s, "2026-11", ahora=AHORA_DIC)
    assert "mil" not in e.value.detalle
