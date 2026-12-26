"""API de contratos versionados (fase 2.1, plan 06; D-05, D-07, D-08, D-10, D-21; ADR-021).

Las pruebas corren sobre `sesion_lucg` (transacción externa revertida). El trigger diferido de huecos solo
actúa al cerrar la transacción, así que `_cadena_continua` lo fuerza con `set constraints all immediate`.
«Hoy» es el de Bogotá y se compara con el reloj real salvo en las pruebas que inyectan `hora_actual`.
"""

import itertools
import json
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conectores.imile.calidad import UmbralesCalidad
from app.modules.cuentas import router as router_cuentas
from app.modules.cuentas.reglas import ReglasContrato
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.plazos import BOGOTA
from tests.fabricas import crear_contrato, crear_cuenta

Cabeceras = Callable[..., dict[str, str]]

OPERADOR = {"razon_social": "Operador Postal Confidencial SAS", "nit": "900123456-1"}
HOY = datetime.now(BOGOTA).date()


def dia(n: int) -> date:
    return HOY + timedelta(days=n)


def cuerpo(desde: date, **extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "vigente_desde": desde.isoformat(),
        "modalidad_legal": "SUBCONTRATISTA",
        "operador_responsable": OPERADOR,
    }
    return {**base, **extra}


def url(cuenta: uuid.UUID, contrato: str | None = None) -> str:
    return f"/api/v1/cuentas/{cuenta}/contratos" + (f"/{contrato}" if contrato else "")


class Ctx:
    """Cliente, cuenta y cabeceras de coordinador, con atajos para crear y editar."""

    def __init__(self, api: TestClient, s: Session, cabeceras: Cabeceras) -> None:
        self.api, self.s, self.cabeceras = api, s, cabeceras
        self.cuenta = crear_cuenta(s)
        self.h = cabeceras()

    def post(self, desde: date, **extra: Any) -> Any:
        return self.api.post(
            url(self.cuenta),
            json=cuerpo(desde, **extra),
            headers={**self.h, "Idempotency-Key": uuid.uuid4().hex},
        )

    def patch(self, contrato: str, cambios: dict[str, Any]) -> Any:
        return self.api.patch(
            url(self.cuenta, contrato),
            json=cambios,
            headers={**self.h, "Idempotency-Key": uuid.uuid4().hex},
        )

    def lista(self) -> list[dict[str, Any]]:
        r = self.api.get(url(self.cuenta), headers=self.h)
        assert r.status_code == 200, r.text
        return list(r.json())

    def cadena_continua(self) -> None:
        """La cadena queda sin huecos ni traslapes: valida el trigger diferido de 0012 y la lista."""
        self.s.execute(text("set constraints all immediate"))
        self.s.execute(text("set constraints all deferred"))  # como en la ruta: se valida solo al commit
        filas = sorted(self.lista(), key=lambda c: c["vigente_desde"])
        for ant, sig in itertools.pairwise(filas):
            assert ant["vigente_hasta"] is not None
            assert date.fromisoformat(ant["vigente_hasta"]) + timedelta(days=1) == date.fromisoformat(
                sig["vigente_desde"]
            )
        assert sum(1 for f in filas if f["vigente_hasta"] is None) <= 1

    def cadena_de_tres(self) -> tuple[str, str, str]:
        """Vigente V desde hoy, programado A desde mañana + 5 y programado B desde mañana + 10."""
        v = self.post(dia(0))
        a = self.post(dia(6))
        b = self.post(dia(11))
        for r in (v, a, b):
            assert r.status_code == 201, r.text
        return v.json()["id"], a.json()["id"], b.json()["id"]


@pytest.fixture
def ctx(api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras) -> Ctx:
    return Ctx(api_lectura, sesion_lucg, cabeceras_lectura)


def _auditoria(s: Session, cuenta: uuid.UUID) -> list[tuple[str, str]]:
    filas = s.execute(
        text(
            "select accion, coalesce(valor_nuevo::text, '') || coalesce(valor_anterior::text, '')"
            " from app.auditoria where accion like 'CONTRATO_%' and"
            " (valor_nuevo->>'cuenta_id' = :c) order by accion"
        ),
        {"c": str(cuenta)},
    ).all()
    return [(f[0], f[1]) for f in filas]


# --- fechas: retroactivo y cierre del anterior ----------------------------------------------------


def test_primer_contrato_hoy_y_retroactivo(ctx: Ctx) -> None:
    r = ctx.post(dia(-1))
    assert r.status_code == 422
    assert r.json()["title"] == "CONTRATO_RETROACTIVO"
    r = ctx.post(dia(0))
    assert r.status_code == 201, r.text
    assert r.json()["estado"] == "VIGENTE"
    assert r.json()["vigente_hasta"] is None


def test_segundo_contrato_cierra_el_anterior_y_audita_sin_datos_personales(ctx: Ctx) -> None:
    primero = ctx.post(dia(0)).json()
    r = ctx.post(dia(1))
    assert r.status_code == 201, r.text
    assert r.json()["estado"] == "PROGRAMADO"
    cerrado = next(c for c in ctx.lista() if c["id"] == primero["id"])
    assert cerrado["vigente_hasta"] == dia(0).isoformat()
    ctx.cadena_continua()
    audit = _auditoria(ctx.s, ctx.cuenta)
    assert {a for a, _ in audit} == {"CONTRATO_CREADO", "CONTRATO_CERRADO"}
    texto = " ".join(t for _, t in audit)
    assert "Confidencial" not in texto and "900123456" not in texto
    assert '"operador_responsable_presente": true' in texto
    # el segundo no puede empezar hoy (retroactivo para el que ya tiene contrato)
    r = ctx.post(dia(0))
    assert r.status_code == 422
    assert r.json()["title"] == "CONTRATO_RETROACTIVO"


def test_traslape_alta_antes_del_programado(ctx: Ctx) -> None:
    ctx.post(dia(0))
    programado = ctx.post(dia(11)).json()
    antes = ctx.lista()
    for desde in (dia(11), dia(4)):
        r = ctx.post(desde)
        assert r.status_code == 409, r.text
        assert r.json()["title"] == "CONTRATO_TRASLAPADO"
    assert ctx.lista() == antes
    assert len([a for a, _ in _auditoria(ctx.s, ctx.cuenta) if a == "CONTRATO_CREADO"]) == 2
    r = ctx.post(dia(12))
    assert r.status_code == 201, r.text
    cerrado = next(c for c in ctx.lista() if c["id"] == programado["id"])
    assert cerrado["vigente_hasta"] == dia(11).isoformat()
    ctx.cadena_continua()


def test_traslape_patch_antes_del_anterior(ctx: Ctx) -> None:
    _, _, b = ctx.cadena_de_tres()
    antes = ctx.lista()
    for desde in (dia(6), dia(3)):
        r = ctx.patch(b, {"vigente_desde": desde.isoformat()})
        assert r.status_code == 409, r.text
        assert r.json()["title"] == "CONTRATO_TRASLAPADO"
    assert ctx.lista() == antes


def test_traslape_patch_despues_del_siguiente(ctx: Ctx) -> None:
    _, a, _ = ctx.cadena_de_tres()
    antes = ctx.lista()
    acciones = len(_auditoria(ctx.s, ctx.cuenta))
    r = ctx.patch(a, {"vigente_desde": dia(13).isoformat()})
    assert r.status_code == 409, r.text
    assert r.json()["title"] == "CONTRATO_TRASLAPADO"
    assert ctx.lista() == antes
    assert len(_auditoria(ctx.s, ctx.cuenta)) == acciones
    r = ctx.patch(a, {"vigente_desde": dia(10).isoformat()})  # = su propio vigente_hasta
    assert r.status_code == 200, r.text
    ctx.cadena_continua()


# --- editar solo futuros --------------------------------------------------------------------------


def test_patch_futuro_mueve_inicio_y_recierra_el_anterior(ctx: Ctx) -> None:
    v = ctx.post(dia(0)).json()
    p = ctx.post(dia(6)).json()["id"]
    r = ctx.patch(p, {"reglas": {"intentos_max": 5}})
    assert r.status_code == 200, r.text
    assert r.json()["reglas"]["intentos_max"] == 5
    r = ctx.patch(p, {"vigente_desde": dia(11).isoformat()})  # más tarde
    assert r.status_code == 200, r.text
    assert next(c for c in ctx.lista() if c["id"] == v["id"])["vigente_hasta"] == dia(10).isoformat()
    ctx.cadena_continua()
    r = ctx.patch(p, {"vigente_desde": dia(1).isoformat()})  # más temprano
    assert r.status_code == 200, r.text
    assert next(c for c in ctx.lista() if c["id"] == v["id"])["vigente_hasta"] == dia(0).isoformat()
    ctx.cadena_continua()
    for desde in (dia(0), dia(-2)):
        r = ctx.patch(p, {"vigente_desde": desde.isoformat()})
        assert r.status_code == 422, r.text
        assert r.json()["title"] == "CONTRATO_RETROACTIVO"


def test_contrato_vigente_o_cerrado_es_inmutable(ctx: Ctx) -> None:
    v = ctx.post(dia(0)).json()["id"]
    r = ctx.patch(v, {"reglas": {"intentos_max": 4}})
    assert r.status_code == 409
    assert r.json()["title"] == "CONTRATO_VIGENTE_INMUTABLE"
    ctx.post(dia(1))
    r = ctx.patch(v, {"reglas": {"intentos_max": 4}})  # ahora además cerrado por el siguiente
    assert r.status_code == 409
    assert r.json()["title"] == "CONTRATO_VIGENTE_INMUTABLE"
    assert ctx.patch(str(uuid.uuid4()), {}).json()["title"] == "CONTRATO_NO_ENCONTRADO"


def test_patch_modalidad_y_operador_de_un_futuro(ctx: Ctx) -> None:
    ctx.post(dia(0))
    p = ctx.post(dia(2)).json()["id"]
    r = ctx.patch(p, {"operador_responsable": None})
    assert r.status_code == 422
    assert r.json()["title"] == "OPERADOR_RESPONSABLE_REQUERIDO"
    r = ctx.patch(p, {"operador_responsable": {"razon_social": "Otro SAS", "nit": "800000001-2"}})
    assert r.status_code == 200
    assert r.json()["operador_responsable"]["nit"] == "800000001-2"


# --- validación de reglas y catálogos -------------------------------------------------------------


def test_regla_desconocida_422_con_el_campo(ctx: Ctx) -> None:
    r = ctx.post(dia(0), reglas={"inventada": 1})
    assert r.status_code == 422
    assert any("inventada" in str(e["loc"]) for e in r.json()["detail"])
    r = ctx.post(dia(0), reglas={"intentos_max": 99})
    assert r.status_code == 422
    assert any("intentos_max" in str(e["loc"]) for e in r.json()["detail"])


def test_devolucion_facturable_422_al_crear_y_al_editar(ctx: Ctx) -> None:
    """D-12 de 4.2: ni un contrato nuevo ni la edición de uno programado cobran la devolución."""
    devolucion = {"evento_facturable": "DEVUELTO_REMITENTE"}
    nuevo = ctx.post(dia(0), reglas=devolucion)
    assert ctx.lista() == []
    ctx.post(dia(0))
    programado = ctx.post(dia(6)).json()["id"]
    editado = ctx.patch(programado, {"reglas": devolucion})
    for r in (nuevo, editado):
        assert r.status_code == 422, r.text
        assert [e["loc"] for e in r.json()["detail"]] == [["body", "reglas", "evento_facturable"]]


def test_contrato_guardado_con_devolucion_facturable_se_lee(ctx: Ctx) -> None:
    contrato = crear_contrato(ctx.s, ctx.cuenta, {"evento_facturable": "DEVUELTO_REMITENTE"})
    [leido] = ctx.lista()
    assert (leido["id"], leido["reglas"]["evento_facturable"]) == (str(contrato), "DEVUELTO_REMITENTE")


def test_receptor_no_valido(ctx: Ctx) -> None:
    r = ctx.post(dia(0), reglas={"receptores_permitidos": ["DESTINATARIO", "VECINO_INVENTADO"]})
    assert r.status_code == 422
    assert r.json()["title"] == "RECEPTOR_NO_VALIDO"
    assert r.json()["extra"] == {"campo": "receptores_permitidos"}
    ok = ctx.post(dia(0), reglas={"receptores_permitidos": ["DESTINATARIO", "VECINO"]})
    assert ok.status_code == 201


def test_receptor_inactivo_no_valido(ctx: Ctx) -> None:
    ctx.s.execute(text("update app.tipos_receptor set activo = false where codigo = 'VECINO'"))
    r = ctx.post(dia(0), reglas={"receptores_permitidos": ["VECINO"]})
    assert r.status_code == 422
    assert r.json()["title"] == "RECEPTOR_NO_VALIDO"


def test_montos_se_guardan_como_numero_json(ctx: Ctx) -> None:
    r = ctx.post(
        dia(0), reglas={"multa": {"tipo": "FIJO_POR_ENVIO", "valor": "5000.50"}, "flete_por_envio": 7000}
    )
    assert r.status_code == 201, r.text
    guardado = ctx.s.execute(
        text("select reglas from app.contratos where id = :i"), {"i": r.json()["id"]}
    ).scalar_one()
    assert guardado["multa"]["valor"] == 5000.5
    assert guardado["flete_por_envio"] == 7000


def test_envio_diario_nace_apagado_y_se_puede_encender(ctx: Ctx) -> None:
    """D-07 de 4.2: sin la clave (o sin `formato_reporte`) queda apagado."""
    sin = ctx.post(dia(0))
    vacio = ctx.post(dia(1), formato_reporte={})
    con = ctx.post(dia(2), formato_reporte={"envio_diario": True})
    for r in (sin, vacio, con):
        assert r.status_code == 201, r.text
    leidos = {c["id"]: c["formato_reporte"]["envio_diario"] for c in ctx.lista()}
    assert leidos == {sin.json()["id"]: False, vacio.json()["id"]: False, con.json()["id"]: True}


# --- modalidad legal (D-21) -------------------------------------------------------------------------


def test_modalidad_servicio_propio_sin_habilitacion(ctx: Ctx) -> None:
    cuerpo_propio = {"modalidad_legal": "SERVICIO_PROPIO", "operador_responsable": None}
    r = ctx.post(dia(0), **cuerpo_propio)
    assert r.status_code == 422
    assert r.json()["title"] == "HABILITACION_POSTAL_REQUERIDA"
    ctx.s.execute(
        text("update app.parametros set valor = cast(:v as jsonb) where clave = 'lucg_habilitacion_postal'"),
        {"v": json.dumps({"resolucion": "HP-0"})},
    )
    r = ctx.post(dia(0), **cuerpo_propio)
    assert r.status_code == 201, r.text
    assert r.json()["modalidad_legal"] == "SERVICIO_PROPIO"


def test_modalidad_subcontratista_sin_operador(ctx: Ctx) -> None:
    r = ctx.post(dia(0), operador_responsable=None)
    assert r.status_code == 422
    assert r.json()["title"] == "OPERADOR_RESPONSABLE_REQUERIDO"
    r = ctx.post(dia(0), operador_responsable={"razon_social": "", "nit": "900123456-1"})
    assert r.status_code == 422
    r = ctx.post(dia(0))
    assert r.status_code == 201, r.text
    assert r.json()["operador_responsable"] == OPERADOR


# --- cadena y errores de cuenta -------------------------------------------------------------------


def test_cuenta_inexistente_404(ctx: Ctx) -> None:
    ctx.cuenta = uuid.uuid4()
    assert ctx.post(dia(0)).json()["title"] == "CUENTA_NO_ENCONTRADA"
    r = ctx.api.get(url(ctx.cuenta), headers=ctx.h)
    assert r.status_code == 404


def test_cuenta_sin_contrato_abierto_exige_continuidad(ctx: Ctx) -> None:
    # El último contrato (cerrado, sin siguiente) todavía cubre hoy: el nuevo empieza justo después.
    crear_contrato(ctx.s, ctx.cuenta, vigente_desde=dia(-30), vigente_hasta=dia(5))
    for desde in (dia(0), dia(1), dia(7)):
        r = ctx.post(desde)
        assert r.status_code in (409, 422), r.text
        assert r.json()["title"] in ("CONTRATO_CON_HUECO", "CONTRATO_RETROACTIVO")
    assert ctx.post(dia(6)).status_code == 201
    ctx.cadena_continua()


@pytest.mark.parametrize("cierre", [-10, -1])
@pytest.mark.parametrize("desde", [0, 3])
def test_cuenta_con_ultimo_contrato_cerrado_en_el_pasado_se_reanuda(
    ctx: Ctx, cierre: int, desde: int
) -> None:
    """WR-02: un contrato heredado cerrado en el pasado sin siguiente no bloquea la cuenta para siempre."""
    crear_contrato(ctx.s, ctx.cuenta, vigente_desde=dia(-30), vigente_hasta=dia(cierre))
    assert ctx.post(dia(-1)).json()["title"] == "CONTRATO_RETROACTIVO"
    r = ctx.post(dia(desde))
    assert r.status_code == 201, r.text
    # El hueco queda entero antes de la creación del nuevo: el trigger diferido lo admite.
    ctx.s.execute(text("set constraints all immediate"))
    ctx.s.execute(text("set constraints all deferred"))
    # El reanudado se mueve sin re-cerrar el anterior (inmutable, ya terminó).
    if desde > 0:
        r = ctx.patch(r.json()["id"], {"vigente_desde": dia(0).isoformat()})
        assert r.status_code == 200, r.text
        anterior = [c for c in ctx.lista() if c["vigente_desde"] == dia(-30).isoformat()]
        assert anterior[0]["vigente_hasta"] == dia(cierre).isoformat()


def test_hueco_que_el_servicio_no_ve_es_409_y_no_500(ctx: Ctx) -> None:
    """IN-06: el trigger diferido se comprueba en la escritura y su falla sale como CONTRATO_CON_HUECO."""
    crear_contrato(ctx.s, ctx.cuenta, vigente_desde=dia(-30), vigente_hasta=dia(-20))
    crear_contrato(ctx.s, ctx.cuenta, vigente_desde=dia(-10))  # hueco heredado que el servicio no revisa
    r = ctx.post(dia(1))
    assert r.status_code == 409, r.text
    assert r.json()["title"] == "CONTRATO_CON_HUECO"


def test_no_hay_ruta_para_borrar(ctx: Ctx) -> None:
    v = ctx.post(dia(0)).json()["id"]
    r = ctx.api.delete(url(ctx.cuenta, v), headers=ctx.h)
    assert r.status_code == 405


# --- lectura --------------------------------------------------------------------------------------


def test_listado_con_estado_calculado_con_el_reloj_inyectado(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(router_cuentas, "hora_actual", lambda: datetime(2026, 12, 9, 17, 0, tzinfo=UTC))
    crear_contrato(ctx.s, ctx.cuenta, vigente_desde=date(2026, 1, 1), vigente_hasta=date(2026, 6, 30))
    crear_contrato(ctx.s, ctx.cuenta, vigente_desde=date(2026, 7, 1), vigente_hasta=date(2026, 12, 9))
    crear_contrato(ctx.s, ctx.cuenta, vigente_desde=date(2026, 12, 10))
    lista = ctx.lista()
    assert [c["vigente_desde"] for c in lista] == ["2026-12-10", "2026-07-01", "2026-01-01"]
    assert [c["estado"] for c in lista] == ["PROGRAMADO", "VIGENTE", "CERRADO"]


def test_hoy_es_el_dia_de_bogota_no_el_de_utc(ctx: Ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    # 2026-12-10 04:30 UTC = 2026-12-09 23:30 en Bogotá.
    monkeypatch.setattr(router_cuentas, "hora_actual", lambda: datetime(2026, 12, 10, 4, 30, tzinfo=UTC))
    assert ctx.post(date(2026, 12, 8)).status_code == 422
    r = ctx.post(date(2026, 12, 9))
    assert r.status_code == 201, r.text
    assert r.json()["estado"] == "VIGENTE"


def test_opciones_del_formulario(ctx: Ctx) -> None:
    r = ctx.api.get("/api/v1/cuentas/contratos/opciones", headers=ctx.h)
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["defecto"] == ReglasContrato().model_dump(mode="json")
    assert "intentos_max" in o["esquema"]["properties"]
    assert "DESTINATARIO" in {x["codigo"] for x in o["receptores"]}
    assert o["estados_facturables"] == [e.value for e in EstadoOperativo if e.value != "DEVUELTO_REMITENTE"]
    assert len(o["estados_facturables"]) == 20
    assert "ENTREGADO" in o["estados_facturables"]
    assert "FIJO_POR_ENVIO" in o["tipos_multa"]
    assert set(o["plantillas_formato"]) == {"LUCG_ESTANDAR", "IMILE_CIERRE"}
    assert o["modalidades"] == ["SUBCONTRATISTA", "SERVICIO_PROPIO"]
    # Umbrales del sistema (los que aplica `controles_calidad: null`) para mostrarlos en el formulario.
    assert o["defecto"]["controles_calidad"] is None
    assert o["umbrales_calidad"]["MISMO_PUNTO"] == {"activo": True, "max_por_dia": 5, "radio_m": 20}
    assert set(o["umbrales_calidad"]) == set(UmbralesCalidad.model_fields)


# --- permisos e idempotencia ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rol", "org"),
    [
        ("consulta", "cuenta"),
        ("operador", "cuenta"),
        ("administrador", "cuenta"),
        ("bodega", "lucg"),
        ("repartidor", "lucg"),
    ],
)
def test_roles_sin_permiso_403_en_escrituras(ctx: Ctx, rol: str, org: str) -> None:
    v = ctx.post(dia(0)).json()["id"]
    h = {**ctx.cabeceras(roles=[rol], org_tipo=org), "Idempotency-Key": uuid.uuid4().hex}
    assert ctx.api.post(url(ctx.cuenta), json=cuerpo(dia(1)), headers=h).status_code == 403
    assert ctx.api.patch(url(ctx.cuenta, v), json={}, headers=h).status_code == 403
    assert ctx.api.get(url(ctx.cuenta), headers=h).status_code == 403


@pytest.mark.parametrize("rol", ["coordinador", "superadministrador"])
def test_coordinador_y_superadministrador_crean(ctx: Ctx, rol: str) -> None:
    ctx.h = ctx.cabeceras(roles=[rol])
    assert ctx.post(dia(0)).status_code == 201


def test_reenviar_con_la_misma_clave_no_duplica(ctx: Ctx) -> None:
    h = {**ctx.h, "Idempotency-Key": "clave-contrato-1"}
    a = ctx.api.post(url(ctx.cuenta), json=cuerpo(dia(0)), headers=h)
    b = ctx.api.post(url(ctx.cuenta), json=cuerpo(dia(0)), headers=h)
    assert a.status_code == b.status_code == 201
    assert a.json() == b.json()
    assert len(ctx.lista()) == 1
    cambiado = ctx.api.post(url(ctx.cuenta), json=cuerpo(dia(5)), headers=h)
    assert cambiado.status_code == 422
    assert ctx.api.post(url(ctx.cuenta), json=cuerpo(dia(1)), headers=ctx.h).status_code == 400  # sin clave
