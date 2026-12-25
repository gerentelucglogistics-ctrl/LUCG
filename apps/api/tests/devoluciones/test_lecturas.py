"""Leer y quitar bultos del lote de devolución (fase 4.1, D-07, D-08; ADR-035 §4; T-4.1-20, T-4.1-21).

Por HTTP con la sesión que se revierte, salvo la carrera, que usa dos conexiones sobre datos confirmados.
"""

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.modules.devoluciones.lecturas import leer_en_lote
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.devoluciones.test_lotes import confirmados
from tests.envios.conftest import UBICACION, Actores, datos_envio, nuevo_evento
from tests.fabricas import CONTEXTO_COORDINADOR, crear_cuenta_imile
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos, crear_rotulo_repetido
from tests.fabricas_devoluciones import llevar_bulto, sembrar_lote, sembrar_por_devolver
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras, principal
from tests.novedades.ayudas_consola import cuenta

E = EstadoOperativo
URL = "/api/v1/devoluciones/lotes"
HORA = "2026-12-24T15:00:00Z"

Leer = Callable[..., httpx.Response]
Quitar = Callable[..., httpx.Response]


@pytest.fixture
def leer(api: TestClient, cabeceras: Cabeceras) -> Leer:
    def _leer(
        lote: uuid.UUID, codigo: str, *, rol: str = "bodega", clave: str = "", hora: str = HORA
    ) -> httpx.Response:
        r: httpx.Response = api.post(
            f"{URL}/{lote}/lecturas",
            json={"codigo": codigo, "hora_dispositivo": hora},
            headers=cabeceras(rol, clave),
        )
        return r

    return _leer


@pytest.fixture
def quitar(api: TestClient, cabeceras: Cabeceras) -> Quitar:
    def _quitar(lote: uuid.UUID, bulto: uuid.UUID, *, clave: str = "") -> httpx.Response:
        r: httpx.Response = api.post(
            f"{URL}/{lote}/bultos/{bulto}/retiro", headers=cabeceras("bodega", clave)
        )
        return r

    return _quitar


def _envio(
    s: Session,
    actores: Actores,
    cuenta_id: uuid.UUID,
    *,
    n: int = 1,
    por_devolver: bool = True,
    codigo_propio: bool = True,
) -> EnvioBultos:
    contexto_coordinador(s)
    e = crear_envio_bultos(s, cuenta_id, n=n, codigo_propio=codigo_propio, actores=actores)
    if por_devolver:
        sembrar_por_devolver(s, e.envio_id, actores["coordinador"])
    return e


def _abierto(s: Session, actores: Actores, cuenta_id: uuid.UUID) -> uuid.UUID:
    contexto_coordinador(s)
    return sembrar_lote(s, cuenta_id, [], actor=actores["coordinador"])


def _guia(s: Session, envio: uuid.UUID) -> str:
    contexto_coordinador(s)
    guia: str = s.execute(text("select guia_lucg from app.envios where id = :e"), {"e": envio}).scalar_one()
    return guia


def _filas(s: Session, lote: uuid.UUID) -> list[tuple[uuid.UUID, datetime | None, uuid.UUID]]:
    contexto_coordinador(s)
    filas = s.execute(
        text(
            "select bulto_id, hora_dispositivo, leido_por from app.lote_devolucion_bultos"
            " where lote_id = :l order by leido_en, bulto_id"
        ),
        {"l": lote},
    )
    return [(f.bulto_id, f.hora_dispositivo, f.leido_por) for f in filas]


def _eventos(s: Session) -> int:
    contexto_coordinador(s)
    total: int = s.execute(text("select count(*) from app.eventos")).scalar_one()
    return total


def _titulo(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json()["title"]


# --- los ocho resultados ----------------------------------------------------------------------------------


def test_agregado_deja_una_fila_y_ningun_evento(sesion_lucg: Session, actores: Actores, leer: Leer) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, n=2)
    lote = _abierto(s, actores, c)
    antes = _eventos(s)
    r = leer(lote, e.codigos[0])
    assert r.status_code == 200, r.text
    nombre = s.execute(text("select nombre from app.cuentas where id = :c"), {"c": c}).scalar_one()
    assert r.json() == {
        "resultado": "AGREGADO",
        "guia": _guia(s, e.envio_id),
        "codigo_mostrado": e.codigos[0],
        "cuenta": nombre,
        "estado_nombre": "Recibido en bodega",
        "en_lote": 1,
        "por_escanear": 1,
        "envios_incompletos": 1,
    }
    assert _filas(s, lote) == [(e.bultos[0], datetime(2026, 12, 24, 15, tzinfo=UTC), actores["bodega"])]
    assert _eventos(s) == antes


def test_ya_en_lote(sesion_lucg: Session, actores: Actores, leer: Leer) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    lote = _abierto(s, actores, c)
    leer(lote, e.codigos[0])
    r = leer(lote, e.codigos[0])
    assert (r.json()["resultado"], r.json()["en_lote"]) == ("YA_EN_LOTE", 1)
    assert len(_filas(s, lote)) == 1


def test_otra_cuenta_la_nombra_y_no_entra(sesion_lucg: Session, actores: Actores, leer: Leer) -> None:
    s = sesion_lucg
    c, otra = cuenta(s), cuenta(s)
    e = _envio(s, actores, otra)
    lote = _abierto(s, actores, c)
    r = leer(lote, e.codigos[0])
    nombre = s.execute(text("select nombre from app.cuentas where id = :c"), {"c": otra}).scalar_one()
    assert (r.json()["resultado"], r.json()["cuenta"], r.json()["en_lote"]) == ("OTRA_CUENTA", nombre, 0)
    assert _filas(s, lote) == []


def test_no_por_devolver(sesion_lucg: Session, actores: Actores, leer: Leer) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, por_devolver=False)
    lote = _abierto(s, actores, c)
    assert leer(lote, e.codigos[0]).json()["resultado"] == "NO_POR_DEVOLVER"
    assert _filas(s, lote) == []


def test_bulto_entregado_de_un_envio_por_devolver_es_no_devolvible(
    sesion_lucg: Session, actores: Actores, leer: Leer
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, n=2)
    contexto_coordinador(s)
    llevar_bulto(s, actores, e.envio_id, e.bultos[0], E.ENTREGADO)
    lote = _abierto(s, actores, c)
    r = leer(lote, e.codigos[0])
    assert (r.json()["resultado"], r.json()["estado_nombre"]) == ("NO_DEVOLVIBLE", "Entregado")
    assert _filas(s, lote) == []


def test_ambiguo(sesion_lucg: Session, actores: Actores, leer: Leer) -> None:
    s = sesion_lucg
    c = cuenta(s)
    contexto_coordinador(s)
    codigo, _envios = crear_rotulo_repetido(s, c, actores=actores)
    lote = _abierto(s, actores, c)
    r = leer(lote, codigo)
    assert (r.json()["resultado"], r.json()["guia"]) == ("AMBIGUO", None)
    assert _filas(s, lote) == []


@pytest.mark.parametrize("codigo_propio", [True, False])
def test_la_guia_de_un_envio_de_varios_bultos_pide_el_codigo_del_bulto(
    sesion_lucg: Session, actores: Actores, leer: Leer, codigo_propio: bool
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, n=2, codigo_propio=codigo_propio)
    lote = _abierto(s, actores, c)
    assert leer(lote, _guia(s, e.envio_id)).json()["resultado"] == "LEER_CODIGO_BULTO"
    assert _filas(s, lote) == []


def test_no_encontrado(sesion_lucg: Session, actores: Actores, leer: Leer) -> None:
    s = sesion_lucg
    lote = _abierto(s, actores, cuenta(s))
    assert leer(lote, "NADA-123").json()["resultado"] == "NO_ENCONTRADO"
    assert _filas(s, lote) == []


def test_imile_recibido_en_bodega_leido_por_su_guia(
    sesion_lucg: Session, actores: Actores, leer: Leer
) -> None:
    s = sesion_lucg
    contexto_coordinador(s)
    c = crear_cuenta_imile(s)
    guia = f"IM{uuid.uuid4().hex[:10].upper()}"
    creado = registrar_evento(
        s,
        nuevo_evento(TipoEvento.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(c, guia),
    )
    sembrar_por_devolver(s, creado.envio_id, actores["coordinador"])
    lote = _abierto(s, actores, c)
    r = leer(lote, guia)
    assert (r.json()["resultado"], r.json()["codigo_mostrado"]) == ("AGREGADO", guia)


# --- idempotencia y estado del lote ------------------------------------------------------------------------


def test_reenviar_la_lectura_con_la_misma_clave(sesion_lucg: Session, actores: Actores, leer: Leer) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    lote = _abierto(s, actores, c)
    clave = str(uuid.uuid4())
    primero = leer(lote, e.codigos[0], clave=clave)
    segundo = leer(lote, e.codigos[0], clave=clave, hora="2026-12-24T16:00:00Z")
    assert segundo.json() == primero.json()
    assert segundo.json()["resultado"] == "AGREGADO"
    assert len(_filas(s, lote)) == 1


@pytest.mark.parametrize("estado", ["CERRADO", "ANULADO"])
def test_lote_no_abierto(
    sesion_lucg: Session, actores: Actores, leer: Leer, quitar: Quitar, estado: str
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    contexto_coordinador(s)
    lote = sembrar_lote(s, c, e.bultos, estado, actor=actores["coordinador"])
    assert _titulo(leer(lote, e.codigos[0])) == (409, "LOTE_NO_ABIERTO")
    assert _titulo(quitar(lote, e.bultos[0])) == (409, "LOTE_NO_ABIERTO")


def test_lote_inexistente(leer: Leer, quitar: Quitar) -> None:
    assert _titulo(leer(uuid.uuid4(), "X")) == (404, "LOTE_NO_ENCONTRADO")
    assert _titulo(quitar(uuid.uuid4(), uuid.uuid4())) == (404, "LOTE_NO_ENCONTRADO")


# --- quitar -----------------------------------------------------------------------------------------------


def test_quitar_borra_la_fila_sin_eventos_y_el_envio_sigue_por_devolver(
    sesion_lucg: Session, actores: Actores, leer: Leer, quitar: Quitar
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c, n=2)
    lote = _abierto(s, actores, c)
    for codigo in e.codigos:
        leer(lote, codigo)
    antes = _eventos(s)
    clave = str(uuid.uuid4())
    r = quitar(lote, e.bultos[0], clave=clave)
    assert r.status_code == 200, r.text
    assert r.json() == {"en_lote": 1, "por_escanear": 1, "envios_incompletos": 1}
    assert quitar(lote, e.bultos[0], clave=clave).json() == r.json()
    assert [f[0] for f in _filas(s, lote)] == [e.bultos[1]]
    assert _eventos(s) == antes
    assert leer(lote, e.codigos[0]).json()["resultado"] == "AGREGADO"


def test_quitar_un_bulto_que_no_esta(sesion_lucg: Session, actores: Actores, quitar: Quitar) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = _envio(s, actores, c)
    lote = _abierto(s, actores, c)
    assert _titulo(quitar(lote, e.bultos[0])) == (404, "BULTO_NO_ESTA_EN_LOTE")


# --- carrera ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("vuelta", range(3))
def test_dos_lecturas_simultaneas_del_mismo_bulto(engine_admin: Engine, vuelta: int) -> None:
    c, actores, e = confirmados(engine_admin)
    with Session(engine_admin) as s:
        s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
        lote = sembrar_lote(s, c, [], actor=actores["coordinador"])
        s.commit()
    salida = threading.Barrier(2)

    def leer_una(rol: str) -> str:
        with SessionLocal() as s, s.begin():
            s.execute(text("set local lock_timeout = '10s'"))
            salida.wait(timeout=10)
            return leer_en_lote(
                s,
                principal(actores, rol),
                lote_id=lote,
                codigo=e.codigos[0],
                hora_dispositivo=datetime.now(UTC),
                clave=str(uuid.uuid4()),
            ).resultado

    with ThreadPoolExecutor(max_workers=2) as hilos:
        resultados = sorted(hilos.map(leer_una, ["bodega", "coordinador"]))
    assert resultados == ["AGREGADO", "YA_EN_LOTE"]
