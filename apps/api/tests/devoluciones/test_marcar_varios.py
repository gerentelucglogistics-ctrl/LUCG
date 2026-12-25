"""Consultar y marcar varios envíos (fase 4.1; D-04, D-05; ADR-035 §1-§2).

Por HTTP con las cabeceras por rol y la sesión que se revierte.
"""

import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo
from tests.envios.conftest import Actores
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_devoluciones import sembrar_lote, sembrar_por_devolver
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras
from tests.novedades.ayudas_consola import cuenta, devuelto

E = EstadoOperativo
CONSULTA = "/api/v1/devoluciones/consulta"
MARCAS = "/api/v1/devoluciones/marcas"

Post = Callable[..., httpx.Response]


@pytest.fixture
def consultar(api: TestClient, cabeceras: Cabeceras) -> Post:
    def _consultar(codigos: list[str], *, rol: str = "coordinador") -> httpx.Response:
        r: httpx.Response = api.post(CONSULTA, json={"codigos": codigos}, headers=cabeceras(rol, None))
        return r

    return _consultar


@pytest.fixture
def marcar(api: TestClient, cabeceras: Cabeceras) -> Post:
    def _marcar(
        envios: list[uuid.UUID], *, rol: str = "coordinador", clave: str = "", **cuerpo: str
    ) -> httpx.Response:
        r: httpx.Response = api.post(
            MARCAS, json={"envios": [str(e) for e in envios], **cuerpo}, headers=cabeceras(rol, clave)
        )
        return r

    return _marcar


def _envio(
    s: Session,
    actores: Actores,
    *,
    estado: E = E.RECIBIDO_BODEGA,
    cuenta_id: uuid.UUID | None = None,
    n: int = 1,
) -> EnvioBultos:
    contexto_coordinador(s)
    return crear_envio_bultos(s, cuenta_id or cuenta(s), n=n, estado=estado, actores=actores)


def _guia(s: Session, envio: uuid.UUID) -> str:
    contexto_coordinador(s)
    guia: str = s.execute(text("select guia_lucg from app.envios where id = :e"), {"e": envio}).scalar_one()
    return guia


def _referencia(s: Session, envio: uuid.UUID) -> str:
    contexto_coordinador(s)
    valor: str = s.execute(
        text("select valor from app.referencias_externas where envio_id = :e"), {"e": envio}
    ).scalar_one()
    return valor


def _filas(s: Session) -> dict[str, int]:
    """Filas de lo que la consulta no debe tocar."""
    contexto_coordinador(s)
    s.execute(text("reset role"))
    try:
        return {
            t: s.execute(text(f"select count(*) from app.{t}")).scalar_one()  # noqa: S608
            for t in ("devoluciones", "eventos", "auditoria", "idempotencia", "lote_devolucion_bultos")
        }
    finally:
        s.execute(text("set local role lucg_api"))


def _decision(s: Session, envio: uuid.UUID) -> list[tuple[Any, ...]]:
    contexto_coordinador(s)
    filas = s.execute(
        text(
            "select estado, motivo_origen, causa_codigo, motivo_codigo, observacion"
            " from app.devoluciones where envio_id = :e"
        ),
        {"e": envio},
    )
    return [tuple(f) for f in filas]


def _resultados(r: httpx.Response) -> list[str]:
    assert r.status_code == 200, r.text
    return [x["resultado"] for x in r.json()["envios"]]


# --- consultar --------------------------------------------------------------------------------------------


def test_consulta_un_codigo_por_resultado_sin_escribir(
    sesion_lucg: Session, actores: Actores, consultar: Post
) -> None:
    s = sesion_lucg
    contexto_coordinador(s)
    cuenta_id = cuenta(s)
    puede = _envio(s, actores, cuenta_id=cuenta_id, n=2)
    ya = _envio(s, actores, cuenta_id=cuenta_id)
    sembrar_por_devolver(s, ya.envio_id, actores["coordinador"])
    en_lote = _envio(s, actores, cuenta_id=cuenta_id)
    lote = sembrar_lote(s, cuenta_id, en_lote.bultos, "CERRADO", actor=actores["coordinador"])
    numero = s.execute(
        text("select numero from app.lotes_devolucion where id = :l"), {"l": lote}
    ).scalar_one()
    entregado = _envio(s, actores, cuenta_id=cuenta_id, estado=E.ENTREGADO)
    # La misma referencia en dos cuentas: ambiguo.
    repetida = f"REP{uuid.uuid4().hex[:10].upper()}"
    for _ in range(2):
        otro = _envio(s, actores)
        s.execute(
            text("update app.referencias_externas set valor = :v where envio_id = :e"),
            {"v": repetida, "e": otro.envio_id},
        )
    codigos = [
        _guia(s, puede.envio_id),
        _guia(s, ya.envio_id),
        _guia(s, en_lote.envio_id),
        _guia(s, entregado.envio_id),
        repetida,
        "NO-EXISTE-123",
    ]
    antes = _filas(s)
    r = consultar(codigos)
    assert r.status_code == 200, r.text
    filas = r.json()["resultados"]
    assert [f["codigo"] for f in filas] == codigos
    assert [f["resultado"] for f in filas] == [
        "SE_PUEDE",
        "YA_POR_DEVOLVER",
        "EN_DEVOLUCION",
        "NO_DEVOLVIBLE",
        "AMBIGUO",
        "NO_ENCONTRADO",
    ]
    nombre = s.execute(text("select nombre from app.cuentas where id = :c"), {"c": cuenta_id}).scalar_one()
    assert filas[0] == {
        "codigo": codigos[0],
        "resultado": "SE_PUEDE",
        "envio_id": str(puede.envio_id),
        "guia": codigos[0],
        "cuenta": nombre,
        "bultos": 2,
        "motivo": None,
        "estado_nombre": "Recibido en bodega",
        "lote_numero": None,
    }
    assert filas[2]["lote_numero"] == numero
    assert (filas[3]["estado_nombre"], filas[3]["bultos"]) == ("Entregado", 0)
    assert filas[4]["envio_id"] is None and filas[5]["envio_id"] is None
    assert _filas(s) == antes


def test_consulta_motivo_derivado(sesion_lucg: Session, actores: Actores, consultar: Post) -> None:
    s = sesion_lucg
    contexto_coordinador(s)
    e = devuelto(s, actores, cuenta(s))
    r = consultar([_guia(s, e.envio_id)])
    assert r.json()["resultados"][0]["motivo"] == "Destinatario ausente"


def test_consulta_codigo_mas_largo_que_una_referencia(sesion_lucg: Session, consultar: Post) -> None:
    """Un renglón largo pegado no tumba la consulta de los demás."""
    r = consultar(["X" * 150])
    assert r.status_code == 200, r.text
    assert r.json()["resultados"][0]["resultado"] == "NO_ENCONTRADO"


@pytest.mark.parametrize("codigos", [[], ["A"] * 201, ["X" * 201], ["  "], ["AB\x00C"]])
def test_consulta_entrada_invalida_422(sesion_lucg: Session, consultar: Post, codigos: list[str]) -> None:
    r = consultar(codigos)
    assert r.status_code == 422, r.text


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_solo_quien_decide(sesion_lucg: Session, consultar: Post, marcar: Post, rol: str) -> None:
    assert consultar(["A"], rol=rol).status_code == 403
    assert marcar([uuid.uuid4()], rol=rol).status_code == 403


# --- marcar -----------------------------------------------------------------------------------------------


def test_marca_los_que_se_pueden(sesion_lucg: Session, actores: Actores, marcar: Post) -> None:
    """D-05: el que no se puede devolver no impide marcar los demás."""
    s = sesion_lucg
    uno = _envio(s, actores)
    entregado = _envio(s, actores, estado=E.ENTREGADO)
    dos = _envio(s, actores)
    antes = _filas(s)
    r = marcar(
        [uno.envio_id, entregado.envio_id, dos.envio_id], motivo_codigo="OTRO", observacion="Pedido por IMILE"
    )
    assert _resultados(r) == ["MARCADO", "NO_DEVOLVIBLE", "MARCADO"]
    assert r.json()["marcados"] == 2
    assert r.json()["envios"][1]["estado_nombre"] == "Entregado"
    fila = ("POR_DEVOLVER", "CATALOGO", None, "OTRO", "Pedido por IMILE")
    assert _decision(s, uno.envio_id) == [fila]
    assert _decision(s, dos.envio_id) == [fila]
    assert _decision(s, entregado.envio_id) == []
    despues = _filas(s)
    assert despues["eventos"] == antes["eventos"]
    assert despues["auditoria"] == antes["auditoria"] + 2


def test_marca_las_demas_razones(sesion_lucg: Session, actores: Actores, marcar: Post) -> None:
    s = sesion_lucg
    contexto_coordinador(s)
    cuenta_id = cuenta(s)
    ya = _envio(s, actores, cuenta_id=cuenta_id)
    sembrar_por_devolver(s, ya.envio_id, actores["coordinador"])
    en_lote = _envio(s, actores, cuenta_id=cuenta_id)
    sembrar_lote(s, cuenta_id, en_lote.bultos, "CERRADO", actor=actores["coordinador"])
    # Ninguno se marca: no hace falta motivo.
    r = marcar([ya.envio_id, en_lote.envio_id, uuid.uuid4()])
    assert _resultados(r) == ["YA_POR_DEVOLVER", "EN_DEVOLUCION", "NO_ENCONTRADO"]
    assert r.json()["marcados"] == 0
    assert r.json()["envios"][1]["lote_numero"] is not None


def test_con_intento_conserva_su_causa(sesion_lucg: Session, actores: Actores, marcar: Post) -> None:
    """D-04: el motivo del catálogo solo vale para los que no tienen intento fallido."""
    s = sesion_lucg
    contexto_coordinador(s)
    con = devuelto(s, actores, cuenta(s))
    sin = _envio(s, actores)
    r = marcar([con.envio_id, sin.envio_id], motivo_codigo="DANADO", observacion="Caja rota")
    assert _resultados(r) == ["MARCADO", "MARCADO"]
    assert _decision(s, con.envio_id) == [("POR_DEVOLVER", "INTENTO", "AUSENTE", None, None)]
    assert _decision(s, sin.envio_id) == [("POR_DEVOLVER", "CATALOGO", None, "DANADO", "Caja rota")]


def test_todos_con_intento_no_piden_motivo(sesion_lucg: Session, actores: Actores, marcar: Post) -> None:
    s = sesion_lucg
    contexto_coordinador(s)
    con = devuelto(s, actores, cuenta(s))
    assert _resultados(marcar([con.envio_id])) == ["MARCADO"]


@pytest.mark.parametrize(
    ("cuerpo", "codigo"),
    [
        ({}, "MOTIVO_REQUERIDO"),
        ({"motivo_codigo": "NO_EXISTE"}, "MOTIVO_INVALIDO"),
        ({"motivo_codigo": "OTRO"}, "OBSERVACION_REQUERIDA"),
    ],
)
def test_motivo_invalido_no_marca_ninguno(
    sesion_lucg: Session, actores: Actores, marcar: Post, cuerpo: dict[str, str], codigo: str
) -> None:
    s = sesion_lucg
    contexto_coordinador(s)
    con = devuelto(s, actores, cuenta(s))
    sin = _envio(s, actores)
    r = marcar([con.envio_id, sin.envio_id], **cuerpo)
    assert (r.status_code, r.json()["title"]) == (422, codigo)
    assert _decision(s, con.envio_id) == _decision(s, sin.envio_id) == []


def test_dos_codigos_del_mismo_envio_cuentan_una_vez(
    sesion_lucg: Session, actores: Actores, consultar: Post, marcar: Post
) -> None:
    s = sesion_lucg
    e = _envio(s, actores)
    r = consultar([_guia(s, e.envio_id), _referencia(s, e.envio_id)])
    ids = [uuid.UUID(f["envio_id"]) for f in r.json()["resultados"]]
    assert ids == [e.envio_id, e.envio_id]
    r = marcar(ids, motivo_codigo="DANADO")
    assert _resultados(r) == ["MARCADO"]
    assert r.json()["marcados"] == 1


def test_reenvio_con_la_misma_clave(sesion_lucg: Session, actores: Actores, marcar: Post) -> None:
    s = sesion_lucg
    e = _envio(s, actores)
    clave = str(uuid.uuid4())
    primera = marcar([e.envio_id], clave=clave, motivo_codigo="DANADO")
    antes = _filas(s)
    segunda = marcar([e.envio_id], clave=clave, motivo_codigo="DANADO")
    assert (segunda.status_code, segunda.json()) == (200, primera.json())
    assert _filas(s) == antes
    otra = marcar([e.envio_id], clave=clave, motivo_codigo="FUERA_COBERTURA")
    assert (otra.status_code, otra.json()["title"]) == (422, "IDEMPOTENCY_KEY_REUTILIZADA")


def test_sin_clave_400(sesion_lucg: Session, api: TestClient, cabeceras: Cabeceras) -> None:
    r = api.post(MARCAS, json={"envios": [str(uuid.uuid4())]}, headers=cabeceras("coordinador", None))
    assert r.status_code == 400, r.text


@pytest.mark.parametrize("cuantos", [0, 201])
def test_tope_de_envios(sesion_lucg: Session, marcar: Post, cuantos: int) -> None:
    assert marcar([uuid.uuid4() for _ in range(cuantos)]).status_code == 422
