"""Plazo y PQR en `GET /envios/{envio_id}` (fase 4.3; D-03, D-14; T-4.3-34, T-4.3-69).

El nivel usa el umbral del contrato de la cuenta; la hora de entrega es la menor entre la propia y la de IMILE.
El número de PQR sin cerrar solo sale con `pqr.ver` y el valor declarado solo con `pqr.gestionar`.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.consulta import obtener_envio
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from tests.envios.conftest import Actores, EventoSembrado, sembrar_envio
from tests.fabricas import crear_contrato, crear_cuenta
from tests.fabricas_bodega import crear_envio_bultos

E = EstadoOperativo
T = TipoEvento
LIMITE = datetime(2026, 12, 9, 18, 0, tzinfo=BOGOTA)
ANTES = LIMITE - timedelta(hours=2)
DESPUES = LIMITE + timedelta(hours=5)

Cabeceras = Callable[..., dict[str, str]]
Leer = Callable[..., dict[str, Any]]


@pytest.fixture(autouse=True)
def _jwks(jwks_falso: Callable[..., None]) -> None:
    jwks_falso()


@pytest.fixture
def leer(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> Leer:
    def _leer(envio_id: uuid.UUID, rol: str = "coordinador", **kw: Any) -> dict[str, Any]:
        r = api_lectura.get(f"/api/v1/envios/{envio_id}", headers=cabeceras_lectura([rol], **kw))
        assert r.status_code == 200, r.text
        cuerpo: dict[str, Any] = r.json()
        return cuerpo

    return _leer


def _sembrar(
    s: Session,
    *eventos: EventoSembrado,
    estado: EstadoOperativo,
    limite: datetime | None = LIMITE,
    bultos: int = 1,
    cuenta: uuid.UUID | None = None,
) -> uuid.UUID:
    cuenta = cuenta or crear_cuenta(s)
    return sembrar_envio(s, cuenta, list(eventos), estado=estado, fecha_limite=limite, bultos=bultos)


def _exito(hora: datetime, bulto: int = 0) -> EventoSembrado:
    return EventoSembrado(T.INTENTO_EXITOSO, hora, bulto)


def _hora(valor: str | None) -> datetime | None:
    return None if valor is None else datetime.fromisoformat(valor)


# --- nivel ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("horas", "falta", "nivel"),
    [(24, 100, "ok"), (24, 12, "alerta"), (6, 12, "ok"), (24, -1, "error")],
)
def test_nivel_con_el_umbral_de_la_cuenta(
    sesion_lucg: Session, leer: Leer, horas: int, falta: int, nivel: str
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {"semaforo_amarillo_horas": horas})
    limite = datetime.now(UTC) + timedelta(hours=falta)
    envio = _sembrar(sesion_lucg, estado=E.EN_RUTA, limite=limite, cuenta=cuenta)
    antes = datetime.now(UTC)
    d = leer(envio)
    assert d["nivel"] == nivel
    assert antes <= _hora(d["calculado_en"]) <= datetime.now(UTC)  # type: ignore[operator]
    assert (d["entregado_en"], d["entregado_a_tiempo"]) == (None, None)


def test_sin_limite_no_hay_nivel(sesion_lucg: Session, leer: Leer) -> None:
    d = leer(_sembrar(sesion_lucg, estado=E.EN_RUTA, limite=None))
    assert d["nivel"] is None and d["calculado_en"] is not None


def test_la_cuenta_ve_el_nivel_de_su_envio(sesion_lucg: Session, leer: Leer) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {"semaforo_amarillo_horas": 6})
    limite = datetime.now(UTC) + timedelta(hours=12)
    envio = _sembrar(sesion_lucg, estado=E.EN_RUTA, limite=limite, cuenta=cuenta)
    assert leer(envio, "consulta", org_tipo="cuenta", org_id=cuenta)["nivel"] == "ok"


def test_ahora_es_parametro_de_la_consulta(sesion_lucg: Session) -> None:
    envio = _sembrar(sesion_lucg, estado=E.EN_RUTA)
    d = obtener_envio(sesion_lucg, envio, ahora=LIMITE - timedelta(hours=1))
    assert (d["nivel"], d["calculado_en"]) == ("alerta", LIMITE - timedelta(hours=1))


# --- entregado y otros terminales -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hora", "a_tiempo"), [(ANTES, True), (LIMITE, True), (LIMITE + timedelta(seconds=1), False)]
)
def test_entregado_dice_si_fue_a_tiempo(
    sesion_lucg: Session, leer: Leer, hora: datetime, a_tiempo: bool
) -> None:
    d = leer(_sembrar(sesion_lucg, _exito(hora), estado=E.ENTREGADO))
    assert (d["nivel"], d["entregado_a_tiempo"], _hora(d["entregado_en"])) == (None, a_tiempo, hora)


def test_entregado_sin_limite(sesion_lucg: Session, leer: Leer) -> None:
    d = leer(_sembrar(sesion_lucg, _exito(ANTES), estado=E.ENTREGADO, limite=None))
    assert (d["nivel"], d["entregado_a_tiempo"], _hora(d["entregado_en"])) == (None, None, ANTES)


def test_entrega_propia_confirmada_despues_por_imile_usa_la_menor(
    sesion_lucg: Session, leer: Leer
) -> None:
    imile = EventoSembrado(T.IMILE_ENTREGA, DESPUES)
    d = leer(_sembrar(sesion_lucg, _exito(ANTES), imile, estado=E.ENTREGADO))
    assert (_hora(d["entregado_en"]), d["entregado_a_tiempo"]) == (ANTES, True)


def test_varios_bultos_cuenta_el_ultimo_entregado(sesion_lucg: Session, leer: Leer) -> None:
    eventos = (_exito(ANTES, 0), _exito(DESPUES, 1))
    d = leer(_sembrar(sesion_lucg, *eventos, estado=E.ENTREGADO, bultos=2))
    assert (_hora(d["entregado_en"]), d["entregado_a_tiempo"]) == (DESPUES, False)


@pytest.mark.parametrize(
    "estado", [E.DEVUELTO_REMITENTE, E.ANULADO, E.SINIESTRADO, E.ENTREGADO_TRANSPORTADOR_TERCERO]
)
def test_otro_terminal_no_tiene_semaforo(
    sesion_lucg: Session, leer: Leer, estado: EstadoOperativo
) -> None:
    d = leer(_sembrar(sesion_lucg, estado=estado))
    assert (d["nivel"], d["entregado_a_tiempo"], d["entregado_en"]) == (None, None, None)


# --- PQR sin cerrar y valor declarado ---------------------------------------------------------------


def _pqr(s: Session, envio: uuid.UUID, responsable: uuid.UUID, estado: str) -> None:
    s.execute(
        text(
            "insert into app.pqr (cuenta_id, envio_id, clase, descripcion, nombre, relacion, telefono, canal,"
            " recibida_en, inicio_plazo, plazo_habiles, vence_en, registrado_por, estado, cerrada_en)"
            " select cuenta_id, id, 'PETICION', 'Prueba', 'Persona Ficticia', 'OTRA', '3000000000',"
            " 'TELEFONO', '2026-12-07', '2026-12-09', 15, '2026-12-30', :u, :s,"
            " case when :s = 'CERRADA' then now() end from app.envios where id = :e"
        ),
        {"e": envio, "u": responsable, "s": estado},
    )


def test_cuenta_las_pqr_abiertas_y_reabiertas(sesion_lucg: Session, actores: Actores, leer: Leer) -> None:
    envio = _sembrar(sesion_lucg, estado=E.EN_RUTA)
    assert leer(envio)["pqr_sin_cerrar"] == 0
    for estado in ("ABIERTA", "REABIERTA", "CERRADA"):
        _pqr(sesion_lucg, envio, actores["coordinador"], estado)
    _pqr(sesion_lucg, _sembrar(sesion_lucg, estado=E.EN_RUTA), actores["coordinador"], "ABIERTA")
    assert leer(envio)["pqr_sin_cerrar"] == 2


@pytest.mark.parametrize(("declarado", "esperado"), [("120000", "120000.00"), ("0", "0.00"), (None, None)])
def test_valor_declarado_para_quien_gestiona_pqr(
    sesion_lucg: Session, actores: Actores, leer: Leer, declarado: str | None, esperado: str | None
) -> None:
    datos = {} if declarado is None else {"valor_declarado": declarado}
    envio = crear_envio_bultos(sesion_lucg, crear_cuenta(sesion_lucg), n=1, actores=actores, datos=datos)
    assert leer(envio.envio_id)["valor_declarado"] == esperado


@pytest.mark.parametrize(
    ("rol", "org_tipo"),
    [("bodega", "lucg"), ("repartidor", "lucg"), ("administrador", "cuenta"), ("consulta", "cuenta")],
)
def test_sin_permiso_no_ve_pqr_ni_valor_declarado(
    sesion_lucg: Session, actores: Actores, leer: Leer, rol: str, org_tipo: str
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    datos = {"valor_declarado": "120000"}
    envio = crear_envio_bultos(sesion_lucg, cuenta, n=1, actores=actores, datos=datos).envio_id
    _pqr(sesion_lucg, envio, actores["coordinador"], "ABIERTA")
    d = leer(envio, rol, org_tipo=org_tipo, org_id=cuenta if org_tipo == "cuenta" else None)
    assert (d["pqr_sin_cerrar"], d["valor_declarado"]) == (None, None)
    control = leer(envio)
    assert (control["pqr_sin_cerrar"], control["valor_declarado"]) == (1, "120000.00")
