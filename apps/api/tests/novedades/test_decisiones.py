"""Decisiones del coordinador desde la consola (fase 3.4, D-06, D-08, D-15, D-16; T-3.4-40..43b).

Por HTTP (`POST /api/v1/novedades/decisiones`) con las cabeceras por rol y la sesión que se revierte; los
escenarios se arman con eventos reales (`tests/novedades/ayudas_consola.py`). La lectura de asignación
(`leer_para_asignar`) comprueba la salida del bloqueo de intentos agotados.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.intentos import PoliticaIntentos, politica_del_envio
from app.modules.hojas_ruta.asignacion import leer_para_asignar
from app.modules.novedades.consulta import listar_novedades
from app.modules.novedades.decisiones import decisiones_permitidas
from tests.envios.conftest import entregar_bulto, hoja_de, llevar_a_novedad, retornar_bulto
from tests.fabricas_bodega import EnvioBultos
from tests.fabricas_devoluciones import cancelar_por_devolver, sembrar_por_devolver
from tests.fabricas_rutas import ActoresRutas
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador, operacion_de
from tests.novedades.ayudas_consola import (
    MOTIVO,
    con_novedad,
    cuenta,
    devuelto,
    disponible_tras_novedad,
    envio,
    estado,
    eventos,
    hace_dias,
    hoy,
    principal,
    reprogramado_por_repartidor,
)
from tests.novedades.conftest import Cabeceras

URL = "/api/v1/novedades/decisiones"
Operacion = dict[str, uuid.UUID]


@pytest.fixture
def operacion(actores: ActoresRutas) -> Operacion:
    return operacion_de(actores)


@pytest.fixture
def decidir(api: TestClient, cabeceras: Cabeceras) -> Callable[..., httpx.Response]:
    def _decidir(
        e: EnvioBultos, decision: str, *, rol: str = "coordinador", clave: str = "", **extra: Any
    ) -> httpx.Response:
        cuerpo = {"envio_id": str(e.envio_id), "decision": decision, **extra}
        r: httpx.Response = api.post(URL, json=cuerpo, headers=cabeceras(rol, clave))
        return r

    return _decidir


Decidir = Callable[..., httpx.Response]


def _titulo(r: httpx.Response) -> str:
    titulo: str = r.json()["title"]
    return titulo


def _fecha(dias: int) -> str:
    return (hoy() + timedelta(days=dias)).isoformat()


def _lectura(s: Session, actores: ActoresRutas, operacion: Operacion, bulto: uuid.UUID) -> str:
    """Resultado de la lectura de asignación del bulto para la hoja de hoy del repartidor A."""
    codigo = s.execute(text("select codigo from app.bultos where id = :b"), {"b": bulto}).scalar_one()
    hoja = hoja_de(s, operacion["repartidor"]).id
    resultado: str = leer_para_asignar(s, principal(actores, "coordinador"), hoja, codigo=codigo).resultado
    return resultado


def _total_eventos(s: Session, e: EnvioBultos) -> int:
    contexto_coordinador(s)
    total: int = s.execute(
        text("select count(*) from app.eventos where envio_id = :e"), {"e": e.envio_id}
    ).scalar_one()
    return total


def _politica_agotada(s: Session, e: EnvioBultos) -> bool:
    return politica_del_envio(s, e.envio_id, datetime.now(UTC)).agotado


# --- REINTENTAR -----------------------------------------------------------------------------------------


def test_reintentar_devuelto_queda_disponible(
    sesion_lucg: Session, operacion: Operacion, actores: ActoresRutas, decidir: Decidir
) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s))
    r = decidir(e, "REINTENTAR")
    assert r.status_code == 200, r.text
    assert r.json() == {
        "envio_id": str(e.envio_id),
        "decision": "REINTENTAR",
        "bultos": [{"bulto_id": str(e.bultos[0]), "estado": "DISPONIBLE_ASIGNACION"}],
    }
    [ev] = eventos(s, e.envio_id, "NOVEDAD_DECISION")
    assert ev["payload"]["decision"] == "REINTENTAR" and ev["actor_id"] == actores.coordinador
    assert _lectura(s, actores, operacion, e.bultos[0]) == "ASIGNABLE"


def test_reintentar_agotado_409(sesion_lucg: Session, operacion: Operacion, decidir: Decidir) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s, intentos_max=1))
    r = decidir(e, "REINTENTAR")
    assert r.status_code == 409 and _titulo(r) == "INTENTOS_AGOTADOS"
    assert eventos(s, e.envio_id, "NOVEDAD_DECISION") == [] and estado(s, e.bultos[0]) == "DEVUELTO_BODEGA"


def test_reintentar_con_novedad_no_reintentable(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir
) -> None:
    """Hallazgo 3, T-3.4-43: el bulto sigue con el repartidor; se reintenta cuando vuelva a bodega."""
    s = sesion_lucg
    e = con_novedad(s, operacion, cuenta(s))
    for decision, extra in (("REINTENTAR", {}), ("INTENTO_EXTRA", {"motivo": MOTIVO})):
        r = decidir(e, decision, **extra)
        assert r.status_code == 409 and _titulo(r) == "NO_REINTENTABLE", decision
    assert eventos(s, e.envio_id, "NOVEDAD_DECISION") == [] and estado(s, e.bultos[0]) == "CON_NOVEDAD"


def test_reprogramar_lo_ya_reprogramado_no_reintentable(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir
) -> None:
    """WR-08 (revisión de 3.4): el bulto REPROGRAMADO sigue con el repartidor; REPROGRAMAR otra vez da
    NO_REINTENTABLE (antes, un SIN_NOVEDAD falso: la fila está en la lista justamente por su novedad)."""
    s = sesion_lucg
    e = con_novedad(s, operacion, cuenta(s))
    reprogramado_por_repartidor(s, operacion, e, hoy() + timedelta(days=1))
    r = decidir(e, "REPROGRAMAR", fecha_acordada=_fecha(2))
    assert r.status_code == 409 and _titulo(r) == "NO_REINTENTABLE", r.text
    assert estado(s, e.bultos[0]) == "REPROGRAMADO"


def _politica(*, usados: int = 1, agotado: bool = False) -> PoliticaIntentos:
    return PoliticaIntentos(
        usados=usados, maximo=3, primer_intento=None, ventana_vence=None, agotado=agotado, fecha_acordada=None
    )


@pytest.mark.parametrize(
    ("estados", "politica", "esperadas"),
    [
        (["DEVUELTO_BODEGA"], _politica(usados=0), []),  # sin intento: nada que decidir
        (["CON_NOVEDAD", "DEVUELTO_BODEGA"], _politica(), ["REINTENTAR", "REPROGRAMAR"]),
        (["REPROGRAMADO", "DISPONIBLE_ASIGNACION"], _politica(), ["REPROGRAMAR"]),
        (["REPROGRAMADO", "DISPONIBLE_ASIGNACION"], _politica(agotado=True), ["INTENTO_EXTRA"]),
        (["ENTREGADO", "CON_NOVEDAD"], _politica(agotado=True), []),
    ],
)
def test_decisiones_permitidas_puras(
    estados: list[str], politica: PoliticaIntentos, esperadas: list[str]
) -> None:
    """WR-08: la misma validación que el POST, sin base (bultos mezclados, envío sin intentos)."""
    assert decisiones_permitidas(estados, politica) == esperadas


def _escenario(s: Session, operacion: Operacion, nombre: str) -> EnvioBultos:
    if nombre == "con_novedad":
        return con_novedad(s, operacion, cuenta(s))
    if nombre == "con_novedad_agotado":
        return con_novedad(s, operacion, cuenta(s, intentos_max=1))
    if nombre == "reprogramado":
        e = con_novedad(s, operacion, cuenta(s))
        reprogramado_por_repartidor(s, operacion, e, hoy() + timedelta(days=1))
        return e
    if nombre == "devuelto":
        return devuelto(s, operacion, cuenta(s))
    if nombre == "devuelto_agotado":
        return devuelto(s, operacion, cuenta(s, intentos_max=1))
    assert nombre == "disponible_agotado_por_ventana"
    return disponible_tras_novedad(s, operacion, cuenta(s, intentos_ventana_dias=1), hora=hace_dias(1))


_PERMITIDAS = {
    "con_novedad": ["REPROGRAMAR"],
    "con_novedad_agotado": [],
    "reprogramado": [],
    "devuelto": ["REINTENTAR", "REPROGRAMAR"],
    "devuelto_agotado": ["INTENTO_EXTRA"],
    "disponible_agotado_por_ventana": ["INTENTO_EXTRA"],
}
_CUERPO: dict[str, dict[str, Any]] = {
    "REINTENTAR": {},
    "INTENTO_EXTRA": {"motivo": MOTIVO},
    "REPROGRAMAR": {"fecha_acordada": _fecha(1)},
}


@pytest.mark.parametrize("decision", list(_CUERPO))
@pytest.mark.parametrize("nombre", list(_PERMITIDAS))
def test_la_lista_ofrece_exactamente_lo_que_el_post_acepta(
    sesion_lucg: Session,
    operacion: Operacion,
    actores: ActoresRutas,
    decidir: Decidir,
    nombre: str,
    decision: str,
) -> None:
    """WR-08 (revisión de 3.4, regla 5): `decisiones_permitidas` de `GET /novedades` sale de la misma
    validación que el POST. La decisión ofrecida se acepta; la no ofrecida se rechaza sin eventos."""
    s = sesion_lucg
    e = _escenario(s, operacion, nombre)
    [fila] = [n for n in listar_novedades(s, principal(actores, "coordinador")) if n.envio_id == e.envio_id]
    assert fila.decisiones_permitidas == _PERMITIDAS[nombre]

    def de_la_consola() -> int:
        return len(eventos(s, e.envio_id, "NOVEDAD_DECISION")) + len(eventos(s, e.envio_id, "REPROGRAMADO"))

    antes = de_la_consola()
    r = decidir(e, decision, **_CUERPO[decision])
    if decision in fila.decisiones_permitidas:
        assert r.status_code == 200, r.text
    else:
        assert r.status_code in (409, 422), r.text
        assert de_la_consola() == antes


# --- INTENTO_EXTRA --------------------------------------------------------------------------------------


@pytest.mark.parametrize("motivo", [None, "", "   "])
def test_intento_extra_sin_motivo_422(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir, motivo: str | None
) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s, intentos_max=1))
    extra = {} if motivo is None else {"motivo": motivo}
    assert decidir(e, "INTENTO_EXTRA", **extra).status_code == 422
    assert eventos(s, e.envio_id, "NOVEDAD_DECISION") == []


def test_intento_extra_saca_del_bloqueo_al_devuelto_agotado(
    sesion_lucg: Session, operacion: Operacion, actores: ActoresRutas, decidir: Decidir
) -> None:
    """D-06: tras el intento extra el envío deja de estar agotado y la lectura vuelve a ASIGNABLE."""
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s, intentos_max=1))
    assert _lectura(s, actores, operacion, e.bultos[0]) == "INTENTOS_AGOTADOS"
    r = decidir(e, "INTENTO_EXTRA", motivo=f"  {MOTIVO} ")
    assert r.status_code == 200, r.text
    assert r.json()["bultos"] == [{"bulto_id": str(e.bultos[0]), "estado": "DISPONIBLE_ASIGNACION"}]
    [ev] = eventos(s, e.envio_id, "NOVEDAD_DECISION")
    assert ev["payload"]["decision"] == "INTENTO_EXTRA" and ev["payload"]["motivo"] == MOTIVO
    assert not _politica_agotada(s, e)
    assert _lectura(s, actores, operacion, e.bultos[0]) == "ASIGNABLE"


def test_intento_extra_sobre_disponible_agotado_por_ventana(
    sesion_lucg: Session, operacion: Operacion, actores: ActoresRutas, decidir: Decidir
) -> None:
    """Agotado por la ventana (un día, intento de ayer): evento sin cambio de estado; ya no está agotado."""
    s = sesion_lucg
    e = disponible_tras_novedad(s, operacion, cuenta(s, intentos_ventana_dias=1), hora=hace_dias(1))
    assert _politica_agotada(s, e) and estado(s, e.bultos[0]) == "DISPONIBLE_ASIGNACION"
    r = decidir(e, "INTENTO_EXTRA", motivo=MOTIVO)
    assert r.status_code == 200, r.text
    assert estado(s, e.bultos[0]) == "DISPONIBLE_ASIGNACION"
    assert [ev["payload"]["decision"] for ev in eventos(s, e.envio_id, "NOVEDAD_DECISION")] == [
        "REINTENTAR",
        "INTENTO_EXTRA",
    ]
    assert not _politica_agotada(s, e)
    assert _lectura(s, actores, operacion, e.bultos[0]) == "ASIGNABLE"


def test_intento_extra_de_varios_bultos_cuenta_uno(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir
) -> None:
    """Un evento por bulto con la misma hora del hecho: la política suma un solo intento extra (plan 04)."""
    s = sesion_lucg
    e = envio(s, cuenta(s, intentos_max=1), operacion, n=2)
    llevar_a_novedad(s, operacion, e.envio_id)
    hoja = hoja_de(s, operacion["repartidor"])
    for b in e.bultos:
        retornar_bulto(s, operacion, e.envio_id, b, hoja)
    r = decidir(e, "INTENTO_EXTRA", motivo=MOTIVO)
    assert r.status_code == 200, r.text
    assert {b["estado"] for b in r.json()["bultos"]} == {"DISPONIBLE_ASIGNACION"} and len(
        r.json()["bultos"]
    ) == 2
    assert len(eventos(s, e.envio_id, "NOVEDAD_DECISION")) == 2
    assert politica_del_envio(s, e.envio_id, datetime.now(UTC)).maximo == 2


def test_intento_extra_sobre_envio_no_agotado_409(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir
) -> None:
    """WR-02 (revisión de 3.4): el extra es la salida del bloqueo, no un aumento general del máximo."""
    s = sesion_lucg
    for e in (devuelto(s, operacion, cuenta(s)), disponible_tras_novedad(s, operacion, cuenta(s))):
        antes = len(eventos(s, e.envio_id, "NOVEDAD_DECISION"))
        r = decidir(e, "INTENTO_EXTRA", motivo=MOTIVO)
        assert r.status_code == 409 and _titulo(r) == "NO_AGOTADO", r.text
        assert len(eventos(s, e.envio_id, "NOVEDAD_DECISION")) == antes
        assert politica_del_envio(s, e.envio_id, datetime.now(UTC)).maximo == 3


def test_intento_extra_dos_veces_con_otra_clave_no_se_acumula(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir
) -> None:
    """WR-02: el coordinador pulsa dos veces (la consola genera otra clave): la segunda decisión ya ve el
    envío no agotado (el envío se bloquea antes de leer la política) y el máximo sube una sola vez."""
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s, intentos_max=1))
    assert decidir(e, "INTENTO_EXTRA", motivo=MOTIVO).status_code == 200
    segunda = decidir(e, "INTENTO_EXTRA", motivo=MOTIVO)
    assert segunda.status_code == 409 and _titulo(segunda) == "NO_AGOTADO"
    assert len(eventos(s, e.envio_id, "NOVEDAD_DECISION")) == 1
    assert politica_del_envio(s, e.envio_id, datetime.now(UTC)).maximo == 2


# --- REPROGRAMAR ----------------------------------------------------------------------------------------


def test_reprogramar_con_novedad_registra_reprogramado_del_coordinador(
    sesion_lucg: Session, operacion: Operacion, actores: ActoresRutas, decidir: Decidir
) -> None:
    """D-08: el coordinador reprograma sin custodia; el payload lleva la hoja vigente del bulto."""
    s = sesion_lucg
    e = con_novedad(s, operacion, cuenta(s))
    hoja = hoja_de(s, operacion["repartidor"]).id
    r = decidir(e, "REPROGRAMAR", fecha_acordada=_fecha(2), motivo=MOTIVO)
    assert r.status_code == 200, r.text
    assert r.json()["bultos"] == [{"bulto_id": str(e.bultos[0]), "estado": "REPROGRAMADO"}]
    [ev] = eventos(s, e.envio_id, "REPROGRAMADO")
    assert ev["actor_id"] == actores.coordinador
    assert ev["payload"]["hoja_ruta_id"] == str(hoja) and ev["payload"]["fecha_acordada"] == _fecha(2)
    assert "decision" not in ev["payload"] and "vehiculo_id" not in ev["payload"]
    assert eventos(s, e.envio_id, "NOVEDAD_DECISION") == []


def test_la_consola_no_inventa_la_hora_del_dispositivo(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir
) -> None:
    """WR-04 (revisión de 3.4, regla 7): la decisión y el REPROGRAMADO de la consola se guardan sin
    `hora_dispositivo`; la política los toma con la hora del servidor (la fecha acordada sigue vigente)."""
    s = sesion_lucg
    reprogramado = con_novedad(s, operacion, cuenta(s))
    assert decidir(reprogramado, "REPROGRAMAR", fecha_acordada=_fecha(1)).status_code == 200
    extra = devuelto(s, operacion, cuenta(s, intentos_max=1))
    assert decidir(extra, "INTENTO_EXTRA", motivo=MOTIVO).status_code == 200
    filas = [
        *eventos(s, reprogramado.envio_id, "REPROGRAMADO"),
        *eventos(s, extra.envio_id, "NOVEDAD_DECISION"),
    ]
    assert len(filas) == 2
    for ev in filas:
        hora = s.execute(text("select hora_dispositivo from app.eventos where id = :i"), {"i": ev["id"]})
        assert hora.scalar_one() is None
    p = politica_del_envio(s, reprogramado.envio_id, datetime.now(UTC))
    assert p.fecha_acordada == date.fromisoformat(_fecha(1))
    assert not _politica_agotada(s, extra)


def test_reprogramar_devuelto_no_agotado_queda_disponible_con_fecha(
    sesion_lucg: Session, operacion: Operacion, actores: ActoresRutas, decidir: Decidir
) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s))
    r = decidir(e, "REPROGRAMAR", fecha_acordada=_fecha(1))
    assert r.status_code == 200, r.text
    assert estado(s, e.bultos[0]) == "DISPONIBLE_ASIGNACION"
    [ev] = eventos(s, e.envio_id, "NOVEDAD_DECISION")
    assert ev["payload"] == {"decision": "REPROGRAMAR", "fecha_acordada": _fecha(1)}
    filas = {n.envio_id: n for n in listar_novedades(s, principal(actores, "coordinador"))}
    assert filas[e.envio_id].fecha_acordada == date.fromisoformat(_fecha(1))


@pytest.mark.parametrize("dias", [-1, 8])
def test_reprogramar_fecha_fuera_de_rango_422(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir, dias: int
) -> None:
    s = sesion_lucg
    e = con_novedad(s, operacion, cuenta(s))
    r = decidir(e, "REPROGRAMAR", fecha_acordada=_fecha(dias))
    assert r.status_code == 422 and _titulo(r) == "FECHA_ACORDADA_INVALIDA"
    assert eventos(s, e.envio_id, "REPROGRAMADO") == [] and estado(s, e.bultos[0]) == "CON_NOVEDAD"


def test_reprogramar_fecha_fuera_de_la_ventana_422(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir
) -> None:
    """WR-03 (revisión de 3.4): con 3 días de ventana y el primer intento hoy, la ventana vence en 2 días. Una
    fecha a 3 días está en el horizonte (A6) pero la asignación de ese día la rechazaría: 422 con la ventana,
    sin eventos, igual sobre CON_NOVEDAD (REPROGRAMADO) y DEVUELTO_BODEGA (NOVEDAD_DECISION)."""
    s = sesion_lucg
    for e, tipo in (
        (con_novedad(s, operacion, cuenta(s)), "REPROGRAMADO"),
        (devuelto(s, operacion, cuenta(s)), "NOVEDAD_DECISION"),
    ):
        antes = len(eventos(s, e.envio_id, tipo))
        r = decidir(e, "REPROGRAMAR", fecha_acordada=_fecha(3))
        assert r.status_code == 422 and _titulo(r) == "FECHA_FUERA_DE_VENTANA", r.text
        assert r.json()["extra"] == {"ventana_vence": _fecha(2)}
        assert len(eventos(s, e.envio_id, tipo)) == antes
        assert decidir(e, "REPROGRAMAR", fecha_acordada=_fecha(2)).status_code == 200


def test_reprogramar_exige_fecha_y_solo_el_la_lleva(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir
) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s))
    assert decidir(e, "REPROGRAMAR").status_code == 422
    assert decidir(e, "REINTENTAR", fecha_acordada=_fecha(1)).status_code == 422
    assert eventos(s, e.envio_id, "NOVEDAD_DECISION") == []


def test_reprogramar_devuelto_agotado_409_sin_eventos(
    sesion_lucg: Session, operacion: Operacion, actores: ActoresRutas, decidir: Decidir
) -> None:
    """D-16, T-3.4-43b: el agotado sigue DEVUELTO_BODEGA hasta el intento extra con motivo."""
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s, intentos_max=1))
    r = decidir(e, "REPROGRAMAR", fecha_acordada=_fecha(1))
    assert r.status_code == 409 and _titulo(r) == "INTENTOS_AGOTADOS"
    assert eventos(s, e.envio_id, "NOVEDAD_DECISION") == [] and estado(s, e.bultos[0]) == "DEVUELTO_BODEGA"
    assert _lectura(s, actores, operacion, e.bultos[0]) == "INTENTOS_AGOTADOS"


def test_reprogramar_disponible_agotado_por_ventana_409(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir
) -> None:
    s = sesion_lucg
    e = disponible_tras_novedad(s, operacion, cuenta(s, intentos_ventana_dias=1), hora=hace_dias(1))
    r = decidir(e, "REPROGRAMAR", fecha_acordada=_fecha(1))
    assert r.status_code == 409 and _titulo(r) == "INTENTOS_AGOTADOS"
    assert len(eventos(s, e.envio_id, "NOVEDAD_DECISION")) == 1  # solo el REINTENTAR de la preparación


def test_reprogramar_agotado_se_acepta_tras_intento_extra(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir
) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s, intentos_max=1))
    assert decidir(e, "REPROGRAMAR", fecha_acordada=_fecha(1)).status_code == 409
    assert decidir(e, "INTENTO_EXTRA", motivo=MOTIVO).status_code == 200
    r = decidir(e, "REPROGRAMAR", fecha_acordada=_fecha(1))
    assert r.status_code == 200, r.text
    decisiones = [ev["payload"]["decision"] for ev in eventos(s, e.envio_id, "NOVEDAD_DECISION")]
    assert decisiones == ["INTENTO_EXTRA", "REPROGRAMAR"]


# --- sin novedad, idempotencia, permisos ------------------------------------------------------------------


def test_sin_novedad_409(sesion_lucg: Session, operacion: Operacion, decidir: Decidir) -> None:
    s = sesion_lucg
    sin_intentos = envio(s, cuenta(s), operacion)  # RECIBIDO_BODEGA, sin INTENTO_FALLIDO
    entregado = con_novedad(s, operacion, cuenta(s))
    entregar_bulto(s, operacion, entregado.envio_id)
    for e in (sin_intentos, entregado):
        for decision, extra in (
            ("REINTENTAR", {}),
            ("INTENTO_EXTRA", {"motivo": MOTIVO}),
            ("REPROGRAMAR", {"fecha_acordada": _fecha(1)}),
        ):
            r = decidir(e, decision, **extra)
            assert r.status_code == 409 and _titulo(r) == "SIN_NOVEDAD", (decision, r.text)


@pytest.mark.parametrize(
    ("escenario", "decision"),
    [("devuelto", "REINTENTAR"), ("devuelto", "REPROGRAMAR"), ("devuelto_agotado", "INTENTO_EXTRA")],
)
def test_por_devolver_409_sin_eventos(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir, escenario: str, decision: str
) -> None:
    """D-01 de 4.1, ADR-035 §3: ninguna decisión lo devuelve a la ruta; cancelada la devolución (D-06), la
    misma decisión se acepta."""
    s = sesion_lucg
    e = _escenario(s, operacion, escenario)
    devolucion = sembrar_por_devolver(s, e.envio_id, operacion["coordinador"])
    extra = {"REPROGRAMAR": {"fecha_acordada": _fecha(1)}, "INTENTO_EXTRA": {"motivo": MOTIVO}}
    cuerpo = extra.get(decision, {})
    antes = _total_eventos(s, e)
    r = decidir(e, decision, **cuerpo)
    assert (r.status_code, _titulo(r)) == (409, "POR_DEVOLVER"), r.text
    assert _total_eventos(s, e) == antes and estado(s, e.bultos[0]) == "DEVUELTO_BODEGA"
    contexto_coordinador(s)
    cancelar_por_devolver(s, devolucion, operacion["coordinador"])
    r = decidir(e, decision, **cuerpo)
    assert r.status_code == 200, r.text
    assert estado(s, e.bultos[0]) == "DISPONIBLE_ASIGNACION"


def test_envio_inexistente_404(api: TestClient, cabeceras: Cabeceras) -> None:
    cuerpo = {"envio_id": str(uuid.uuid4()), "decision": "REINTENTAR"}
    r = api.post(URL, json=cuerpo, headers=cabeceras("coordinador"))
    assert r.status_code == 404 and _titulo(r) == "ENVIO_NO_ENCONTRADO"


def test_reenvio_misma_clave_no_duplica(sesion_lucg: Session, operacion: Operacion, decidir: Decidir) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s, intentos_max=1))
    clave = str(uuid.uuid4())
    r = decidir(e, "INTENTO_EXTRA", motivo=MOTIVO, clave=clave)
    assert r.status_code == 200, r.text
    otra = decidir(e, "INTENTO_EXTRA", motivo=MOTIVO, clave=clave)
    assert otra.status_code == 200 and otra.json() == r.json()
    assert len(eventos(s, e.envio_id, "NOVEDAD_DECISION")) == 1
    distinta = decidir(e, "INTENTO_EXTRA", motivo="Otro motivo", clave=clave)
    assert distinta.status_code == 422 and _titulo(distinta) == "IDEMPOTENCY_KEY_REUTILIZADA"
    assert len(eventos(s, e.envio_id, "NOVEDAD_DECISION")) == 1


def test_sin_clave_400(
    sesion_lucg: Session, operacion: Operacion, api: TestClient, cabeceras: Cabeceras
) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s))
    cuerpo = {"envio_id": str(e.envio_id), "decision": "REINTENTAR"}
    assert api.post(URL, json=cuerpo, headers=cabeceras("coordinador", None)).status_code == 400


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_bodega_y_repartidor_no_deciden(
    sesion_lucg: Session, operacion: Operacion, decidir: Decidir, rol: str
) -> None:
    """T-3.4-40: bodega ve la lista pero no decide; el repartidor tampoco."""
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s, intentos_max=1))
    assert decidir(e, "INTENTO_EXTRA", rol=rol, motivo=MOTIVO).status_code == 403
    assert eventos(s, e.envio_id, "NOVEDAD_DECISION") == []


def test_superadministrador_decide(sesion_lucg: Session, operacion: Operacion, decidir: Decidir) -> None:
    s = sesion_lucg
    e = devuelto(s, operacion, cuenta(s))
    assert decidir(e, "REINTENTAR", rol="superadministrador").status_code == 200


def test_usuario_de_cuenta_403(api: TestClient, cabeceras_lectura: Callable[..., dict[str, str]]) -> None:
    cuerpo = {"envio_id": str(uuid.uuid4()), "decision": "REINTENTAR"}
    for rol in ("administrador", "operador", "consulta"):
        h = {**cabeceras_lectura([rol], org_tipo="cuenta"), "Idempotency-Key": str(uuid.uuid4())}
        assert api.post(URL, json=cuerpo, headers=h).status_code == 403
