"""Tope de bultos por lote y la medición que lo fija (fase 4.1, A1, D-07; ADR-035 §4; T-4.1-26).

`test_medir_cierre` se salta sin `MEDIR_LOTE=1`; con él, imprime segundos y sentencias SQL del cierre:

    MEDIR_LOTE=1 uv run pytest -q -s tests/devoluciones/test_tope_lote.py -k medir

Cada bulto va en su propio envío, que es el caso más caro: `registrar_evento` bloquea y proyecta un envío por
bulto. La medición se revierte; no cuenta el commit.
"""

import os
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, text
from sqlalchemy.orm import Session

from app.modules.devoluciones import lecturas, lotes
from tests.devoluciones.test_concurrencia import SALIDAS, Accion, Escena, correr, preparar
from tests.envios.conftest import Actores
from tests.fabricas_bodega import crear_envio_bultos
from tests.fabricas_devoluciones import sembrar_lote
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras, principal
from tests.novedades.ayudas_consola import cuenta

#: Ida y vuelta estimada entre la API y la base de dev, por sentencia. El plan 04.1-21 la contrasta en dev.
IDA_Y_VUELTA = 0.003


@pytest.mark.skipif(os.environ.get("MEDIR_LOTE") != "1", reason="medición: MEDIR_LOTE=1")
@pytest.mark.parametrize("bultos", [100, 250, 500])
def test_medir_cierre(
    sesion_lucg: Session, actores: Actores, capsys: pytest.CaptureFixture[str], bultos: int
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    leidos = [crear_envio_bultos(s, c, n=1, actores=actores).bultos[0] for _ in range(bultos)]
    lote = sembrar_lote(s, c, leidos, actor=actores["coordinador"])
    contexto_coordinador(s)

    sentencias = 0

    def contar(*_: Any) -> None:
        nonlocal sentencias
        sentencias += 1

    conexion = s.connection()
    event.listen(conexion, "before_cursor_execute", contar)
    try:
        inicio = time.perf_counter()
        r = lotes.cerrar_lote(s, principal(actores, "bodega"), lote_id=lote, clave=str(uuid.uuid4()))
        segundos = time.perf_counter() - inicio
    finally:
        event.remove(conexion, "before_cursor_execute", contar)
    assert r.estado == "CERRADO"
    estimado = segundos + sentencias * IDA_Y_VUELTA
    with capsys.disabled():
        print(
            f"\nbultos={bultos} segundos={segundos:.2f} sentencias={sentencias}"
            f" por_bulto={sentencias / bultos:.1f} estimado_dev={estimado:.1f}"
        )


# --- el tope ----------------------------------------------------------------------------------------------


@pytest.fixture
def tope(monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(lotes, "MAX_BULTOS_LOTE", 3)
    return 3


def _en_lote(s: Session, lote: uuid.UUID) -> set[uuid.UUID]:
    contexto_coordinador(s)
    filas = s.execute(text("select bulto_id from app.lote_devolucion_bultos where lote_id = :l"), {"l": lote})
    return set(filas.scalars())


def test_con_el_tope_alcanzado_no_entra_otro_bulto(
    sesion_lucg: Session, actores: Actores, api: TestClient, cabeceras: Cabeceras, tope: int
) -> None:
    s = sesion_lucg
    c = cuenta(s)
    e = crear_envio_bultos(s, c, n=tope + 1, actores=actores)
    ajeno = crear_envio_bultos(s, cuenta(s), n=1, actores=actores)
    lote = sembrar_lote(s, c, e.bultos[: tope - 1], actor=actores["coordinador"])

    def leer(codigo: str) -> httpx.Response:
        r: httpx.Response = api.post(
            f"/api/v1/devoluciones/lotes/{lote}/lecturas",
            json={"codigo": codigo, "hora_dispositivo": "2026-12-24T15:00:00Z"},
            headers=cabeceras("bodega"),
        )
        return r

    assert leer(e.codigos[tope - 1]).json()["resultado"] == "AGREGADO"  # el tope exacto entra
    lleno = leer(e.codigos[tope])
    assert (lleno.status_code, lleno.json()["title"], lleno.json()["extra"]) == (
        409,
        "LOTE_LLENO",
        {"tope": tope},
    )
    assert _en_lote(s, lote) == set(e.bultos[:tope])
    # Lo que no iba a entrar conserva su resultado: el tope solo habla de lo que sí podía.
    assert leer(e.codigos[0]).json()["resultado"] == "YA_EN_LOTE"
    assert leer(ajeno.codigos[0]).json()["resultado"] == "OTRA_CUENTA"

    r = api.post(
        f"/api/v1/devoluciones/lotes/{lote}/bultos/{e.bultos[0]}/retiro", headers=cabeceras("bodega")
    )
    assert r.status_code == 200, r.text
    assert leer(e.codigos[tope]).json()["resultado"] == "AGREGADO"
    assert _en_lote(s, lote) == set(e.bultos[1:])


def test_dos_lectores_a_un_bulto_del_tope(engine_admin: Engine, tope: int) -> None:
    """T-4.1-26: contar antes del candado dejaría pasar a los dos."""
    for ventajas in SALIDAS:
        e = preparar(engine_admin, envios=tope + 1, leidos=tope - 1)

        def leer(i: int, rol: str, e: Escena = e) -> Accion:
            return lambda s: (
                lecturas.leer_en_lote(
                    s,
                    principal(e.actores, rol),
                    lote_id=e.lote,
                    codigo=e.envios[i].codigos[0],
                    hora_dispositivo=datetime.now(UTC),
                    clave=str(uuid.uuid4()),
                ).resultado
            )

        resultado = correr(ventajas, leer(tope - 1, "bodega"), leer(tope, "coordinador"))
        assert sorted(resultado) == ["AGREGADO", "LOTE_LLENO"]
        entro = tope - 1 if resultado[0] == "AGREGADO" else tope
        with Session(engine_admin) as s:
            assert _en_lote(s, e.lote) == {x.bultos[0] for x in [*e.envios[: tope - 1], e.envios[entro]]}
