"""Abrir, anular y cambiar la referencia del lote de devolución (fase 4.1, D-07, D-17; ADR-035 §4).

Por HTTP con las cabeceras por rol y la sesión que se revierte. Los envíos se arman con eventos reales; la
decisión, los lotes en otros estados y el recibo, con `tests/fabricas_devoluciones.py`.
"""

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.errors import ErrorDominio
from app.modules.devoluciones import lotes
from app.modules.devoluciones.esquemas import AbrirLoteIn
from app.modules.envios.estados import EstadoOperativo
from tests.envios.conftest import ROLES_ACTOR, Actores
from tests.fabricas import CONTEXTO_COORDINADOR, crear_actor
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_devoluciones import llevar_bulto, sembrar_lote, sembrar_por_devolver, sembrar_recibo
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras, principal
from tests.novedades.ayudas_consola import cuenta

E = EstadoOperativo
URL = "/api/v1/devoluciones/lotes"
ANULACION = {"motivo": "Se abrió por error esta mañana"}

Post = Callable[..., httpx.Response]


@pytest.fixture
def post(api: TestClient, cabeceras: Cabeceras) -> Post:
    def _post(
        ruta: str, cuerpo: dict[str, object], *, rol: str = "bodega", clave: str = ""
    ) -> httpx.Response:
        r: httpx.Response = api.post(f"{URL}{ruta}", json=cuerpo, headers=cabeceras(rol, clave))
        return r

    return _post


def _por_devolver(s: Session, actores: Actores, cuenta_id: uuid.UUID, n: int = 1) -> EnvioBultos:
    contexto_coordinador(s)
    e = crear_envio_bultos(s, cuenta_id, n=n, actores=actores)
    sembrar_por_devolver(s, e.envio_id, actores["coordinador"])
    return e


def _lote(s: Session, lote_id: str | uuid.UUID) -> dict[str, object]:
    contexto_coordinador(s)
    fila = s.execute(text("select * from app.lotes_devolucion where id = :l"), {"l": lote_id}).mappings()
    return dict(fila.one())


def _bultos(s: Session, lote_id: str | uuid.UUID) -> int:
    contexto_coordinador(s)
    total: int = s.execute(
        text("select count(*) from app.lote_devolucion_bultos where lote_id = :l"), {"l": lote_id}
    ).scalar_one()
    return total


def _auditoria(s: Session, lote_id: str | uuid.UUID) -> list[dict[str, object]]:
    s.execute(text("reset role"))
    try:
        filas = s.execute(
            text("select * from app.auditoria where objeto_id = :i order by accion"), {"i": str(lote_id)}
        ).mappings()
        return [dict(f) for f in filas]
    finally:
        s.execute(text("set local role lucg_api"))


def _titulo(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json()["title"]


# --- abrir ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["bodega", "coordinador"])
def test_abrir_crea_un_lote_abierto_con_numero(
    sesion_lucg: Session, actores: Actores, post: Post, rol: str
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    _por_devolver(s, actores, c)
    r = post("", {"cuenta_id": str(c), "referencia_aliado": "  DEV-77  "}, rol=rol)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["estado"], cuerpo["cuenta_id"], cuerpo["referencia_aliado"]) == (
        "ABIERTO",
        str(c),
        "DEV-77",
    )
    fila = _lote(s, cuerpo["id"])
    assert (fila["numero"], fila["abierto_por"]) == (cuerpo["numero"], actores[rol])
    [auditado] = _auditoria(s, cuerpo["id"])
    assert auditado["accion"] == "LOTE_DEVOLUCION_ABIERTO"


def test_abrir_sin_envios_por_devolver_ni_cuenta(sesion_lucg: Session, actores: Actores, post: Post) -> None:
    s = sesion_lucg
    c = cuenta(s)
    contexto_coordinador(s)
    crear_envio_bultos(s, c, n=1, actores=actores)
    assert _titulo(post("", {"cuenta_id": str(c)})) == (409, "CUENTA_SIN_DEVOLUCIONES")
    assert _titulo(post("", {"cuenta_id": str(uuid.uuid4())})) == (404, "CUENTA_NO_ENCONTRADA")


def test_abrir_con_lo_decidido_ya_entregado_no_cuenta(
    sesion_lucg: Session, actores: Actores, post: Post
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _por_devolver(s, actores, c)
    llevar_bulto(s, actores, e.envio_id, e.bultos[0], E.ENTREGADO)
    assert _titulo(post("", {"cuenta_id": str(c)})) == (409, "CUENTA_SIN_DEVOLUCIONES")


def test_segundo_lote_de_la_cuenta_dice_cual_esta_abierto(
    sesion_lucg: Session, actores: Actores, post: Post
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    _por_devolver(s, actores, c)
    abierto = post("", {"cuenta_id": str(c)}).json()
    r = post("", {"cuenta_id": str(c)})
    assert _titulo(r) == (409, "LOTE_YA_ABIERTO")
    assert r.json()["extra"] == {"lote_id": abierto["id"], "numero": abierto["numero"]}


def test_abrir_repetido_con_la_misma_clave_no_crea_otro(
    sesion_lucg: Session, actores: Actores, post: Post
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    _por_devolver(s, actores, c)
    clave = str(uuid.uuid4())
    primero = post("", {"cuenta_id": str(c)}, clave=clave)
    segundo = post("", {"cuenta_id": str(c)}, clave=clave)
    assert (segundo.status_code, segundo.json()) == (200, primero.json())


def confirmados(engine_admin: Engine, n: int = 1) -> tuple[uuid.UUID, Actores, EnvioBultos]:
    """Una cuenta nueva con un envío de `n` bultos por devolver, confirmados de verdad: las pruebas con dos
    conexiones necesitan verlos."""
    with Session(engine_admin) as s:
        s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
        # Sin repartidor: su ficha activa quedaría confirmada y la liquidación exige que no haya ninguna.
        actores = {rol: crear_actor(s, rol) for rol in ROLES_ACTOR if rol != "repartidor"}
        c = cuenta(s)
        e = _por_devolver(s, actores, c, n=n)
        s.commit()
    return c, actores, e


@pytest.mark.parametrize("vuelta", range(3))
def test_dos_aperturas_a_la_vez_dejan_un_lote(engine_admin: Engine, vuelta: int) -> None:
    """Las dos pasan la consulta previa o la segunda la ve: siempre un 409 con el id del que quedó."""
    c, actores, _e = confirmados(engine_admin)
    salida = threading.Barrier(2)

    def abrir(rol: str) -> tuple[str, str]:
        with SessionLocal() as s, s.begin():
            s.execute(text("set local lock_timeout = '10s'"))
            salida.wait(timeout=10)
            try:
                lote = lotes.abrir_lote(
                    s,
                    principal(actores, rol),
                    datos=AbrirLoteIn(cuenta_id=c),
                    clave=str(uuid.uuid4()),
                )
            except ErrorDominio as error:
                assert error.extra is not None
                return error.codigo, str(error.extra["lote_id"])
            return "ABIERTO", str(lote.id)

    with ThreadPoolExecutor(max_workers=2) as hilos:
        resultados = sorted(hilos.map(abrir, ["bodega", "coordinador"]))
    assert [r for r, _ in resultados] == ["ABIERTO", "LOTE_YA_ABIERTO"]
    assert resultados[0][1] == resultados[1][1]


# --- anular -----------------------------------------------------------------------------------------------


def test_anular_quita_los_bultos_y_los_envios_siguen_por_devolver(
    sesion_lucg: Session, actores: Actores, post: Post
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _por_devolver(s, actores, c, n=2)
    lote = sembrar_lote(s, c, e.bultos, actor=actores["coordinador"])
    r = post(f"/{lote}/anulacion", ANULACION)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "ANULADO"
    assert _bultos(s, lote) == 0
    fila = _lote(s, lote)
    assert (fila["estado"], fila["motivo_anulacion"], fila["anulado_por"]) == (
        "ANULADO",
        ANULACION["motivo"],
        actores["bodega"],
    )
    estado = s.execute(
        text("select estado from app.devoluciones where envio_id = :e"), {"e": e.envio_id}
    ).scalar_one()
    assert estado == "POR_DEVOLVER"
    [auditado] = _auditoria(s, lote)
    assert auditado["accion"] == "LOTE_DEVOLUCION_ANULADO"
    assert auditado["valor_nuevo"] == {"estado": "ANULADO", "bultos_quitados": 2}


@pytest.mark.parametrize("estado", ["CERRADO", "CON_SALIDA", "ANULADO"])
def test_anular_un_lote_que_no_esta_abierto(
    sesion_lucg: Session, actores: Actores, post: Post, estado: str
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _por_devolver(s, actores, c)
    lote = sembrar_lote(s, c, e.bultos, estado, actor=actores["coordinador"])
    assert _titulo(post(f"/{lote}/anulacion", ANULACION)) == (409, "LOTE_NO_ABIERTO")


def test_anular_exige_motivo_y_lote(sesion_lucg: Session, actores: Actores, post: Post) -> None:
    assert post(f"/{uuid.uuid4()}/anulacion", {"motivo": "corto"}).status_code == 422
    assert _titulo(post(f"/{uuid.uuid4()}/anulacion", ANULACION)) == (404, "LOTE_NO_ENCONTRADO")


# --- referencia del aliado --------------------------------------------------------------------------------


@pytest.mark.parametrize("estado", ["ABIERTO", "CERRADO", "LISTO_PARA_RECOGER", "CON_SALIDA"])
def test_cambiar_y_borrar_la_referencia(
    sesion_lucg: Session, actores: Actores, post: Post, estado: str
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _por_devolver(s, actores, c)
    lote = sembrar_lote(s, c, e.bultos, estado, actor=actores["coordinador"])
    huella = _lote(s, lote)["huella"]
    r = post(f"/{lote}/referencia", {"referencia_aliado": " IM-1 "})
    assert r.status_code == 200, r.text
    assert (r.json()["referencia_aliado"], r.json()["estado"]) == ("IM-1", estado)
    r = post(f"/{lote}/referencia", {"referencia_aliado": None})
    assert (r.status_code, r.json()["referencia_aliado"]) == (200, None)
    fila = _lote(s, lote)
    assert (fila["referencia_aliado"], fila["huella"]) == (None, huella)
    assert [a["accion"] for a in _auditoria(s, lote)] == ["LOTE_DEVOLUCION_REFERENCIA"] * 2


@pytest.mark.parametrize("terminado", ["RECIBIDO", "SIN_RECIBO", "ANULADO"])
def test_la_referencia_de_un_lote_terminado_no_cambia(
    sesion_lucg: Session, actores: Actores, post: Post, terminado: str
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _por_devolver(s, actores, c)
    actor = actores["coordinador"]
    lote = sembrar_lote(s, c, e.bultos, "ANULADO" if terminado == "ANULADO" else "CON_SALIDA", actor=actor)
    if terminado == "RECIBIDO":
        sembrar_recibo(s, lote, e.bultos, actor)
        llevar_bulto(s, actores, e.envio_id, e.bultos[0], E.DEVUELTO_REMITENTE)
    elif terminado == "SIN_RECIBO":
        llevar_bulto(s, actores, e.envio_id, e.bultos[0], E.SINIESTRADO)
    assert _titulo(post(f"/{lote}/referencia", {"referencia_aliado": "X"})) == (409, "LOTE_TERMINADO")


def test_referencia_demasiado_larga_o_ausente(post: Post) -> None:
    assert post(f"/{uuid.uuid4()}/referencia", {"referencia_aliado": "x" * 101}).status_code == 422
    assert post(f"/{uuid.uuid4()}/referencia", {}).status_code == 422
