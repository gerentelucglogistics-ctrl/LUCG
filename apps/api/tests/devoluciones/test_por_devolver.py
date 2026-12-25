"""Lista «Por devolver», motivos y cuentas (fase 4.1; D-05; ADR-035 §1).

Por HTTP, como bodega salvo que se diga otra cosa. La base local puede traer filas de otras corridas: cada
prueba mira lo de sus propias cuentas.
"""

import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.paginacion import MAX_BIGINT
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import UBICACION, Actores, hoja_de, nuevo_evento, retornar_bulto
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_devoluciones import cancelar_por_devolver, sembrar_lote, sembrar_por_devolver
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras
from tests.novedades.ayudas_consola import con_novedad, cuenta

E = EstadoOperativo
URL = "/api/v1/devoluciones"

Get = Callable[..., httpx.Response]


@pytest.fixture
def pedir(api: TestClient, cabeceras: Cabeceras) -> Get:
    def _pedir(ruta: str = "", *, rol: str = "bodega", **params: Any) -> httpx.Response:
        r: httpx.Response = api.get(f"{URL}{ruta}", params=params, headers=cabeceras(rol, None))
        return r

    return _pedir


def _envio(s: Session, actores: Actores, cuenta_id: uuid.UUID, *, n: int = 1) -> EnvioBultos:
    contexto_coordinador(s)
    return crear_envio_bultos(s, cuenta_id, n=n, actores=actores)


def _marcado(
    s: Session,
    actores: Actores,
    cuenta_id: uuid.UUID,
    motivo: str = "SOLICITADO_POR_CUENTA",
    *,
    n: int = 1,
) -> EnvioBultos:
    e = _envio(s, actores, cuenta_id, n=n)
    sembrar_por_devolver(s, e.envio_id, actores["coordinador"], motivo)
    return e


def _cuenta(s: Session) -> uuid.UUID:
    contexto_coordinador(s)
    return cuenta(s)


def _por_intento(s: Session, actores: Actores, cuenta_id: uuid.UUID, causa: str) -> EnvioBultos:
    """Envío devuelto a bodega tras un intento fallido, marcado con la causa como motivo."""
    contexto_coordinador(s)
    e = con_novedad(s, actores, cuenta_id, causa=causa)
    retornar_bulto(s, actores, e.envio_id, e.bultos[0], hoja_de(s, actores["repartidor"]))
    contexto_coordinador(s)
    s.execute(
        text(
            "insert into app.devoluciones (cuenta_id, envio_id, motivo_origen, causa_codigo, decidido_por)"
            " values (:c, :e, 'INTENTO', :m, :u)"
        ),
        {"c": cuenta_id, "e": e.envio_id, "m": causa, "u": actores["coordinador"]},
    )
    return e


def _ids(r: httpx.Response) -> list[str]:
    assert r.status_code == 200, r.text
    return [i["envio_id"] for i in r.json()["items"]]


# --- lista ------------------------------------------------------------------------------------------------


def test_lista_el_decidido_antes_primero(sesion_lucg: Session, actores: Actores, pedir: Get) -> None:
    s = sesion_lucg
    cuenta_id = _cuenta(s)
    primero = _marcado(s, actores, cuenta_id, n=2)
    # `decidido_en` es la hora de la transacción: la segunda se inserta como decidida un día antes.
    segundo = _envio(s, actores, cuenta_id)
    s.execute(
        text(
            "insert into app.devoluciones (cuenta_id, envio_id, motivo_origen, motivo_codigo, decidido_por,"
            " decidido_en) values (:c, :e, 'CATALOGO', 'DANADO', :u, now() - interval '1 day')"
        ),
        {"c": cuenta_id, "e": segundo.envio_id, "u": actores["coordinador"]},
    )
    r = pedir(cuenta_id=str(cuenta_id))
    assert _ids(r) == [str(segundo.envio_id), str(primero.envio_id)]
    cuerpo = r.json()
    assert (cuerpo["total"], cuerpo["posicion"], cuerpo["limite"]) == (2, 0, 50)
    item = cuerpo["items"][1]
    fila = s.execute(
        text(
            "select e.guia_lucg, c.nombre, u.nombre as usuario from app.envios e"
            " join app.cuentas c on c.id = e.cuenta_id join app.usuarios u on u.id = :u where e.id = :e"
        ),
        {"e": primero.envio_id, "u": actores["coordinador"]},
    ).one()
    assert item.pop("decidido_en").endswith("Z")
    assert item == {
        "envio_id": str(primero.envio_id),
        "guia": fila.guia_lucg,
        "referencia": primero.codigos[0].rsplit("-", 1)[0][1:],
        "cuenta_id": str(cuenta_id),
        "cuenta": fila.nombre,
        "bultos": 2,
        "motivo": "Solicitado por la cuenta",
        "decidido_por_nombre": fila.usuario,
        "estado_operativo": "RECIBIDO_BODEGA",
        "estado_nombre": "Recibido en bodega",
        "grupo_panel": item["grupo_panel"],
        "grupo_nombre": item["grupo_nombre"],
        "lote": None,
        "acciones_devolucion": ["CANCELAR"],
    }
    pagina = pedir(cuenta_id=str(cuenta_id), posicion=1, limite=1)
    assert _ids(pagina) == [str(primero.envio_id)]
    assert pagina.json()["total"] == 2


def test_sin_los_entregados_y_con_el_lote_abierto(sesion_lucg: Session, actores: Actores, pedir: Get) -> None:
    s = sesion_lucg
    cuenta_id = _cuenta(s)
    entregado = _marcado(s, actores, cuenta_id)
    en_lote = _marcado(s, actores, cuenta_id, n=2)
    lote = sembrar_lote(s, cuenta_id, en_lote.bultos[:1], actor=actores["coordinador"])
    numero = s.execute(
        text("select numero from app.lotes_devolucion where id = :l"), {"l": lote}
    ).scalar_one()
    contexto_coordinador(s)
    ev = nuevo_evento(
        TipoEvento.IMILE_ENTREGA, ActorTipo.CONECTOR, envio_id=entregado.envio_id, ubicacion_id=UBICACION
    )
    registrar_evento(s, ev)
    r = pedir(cuenta_id=str(cuenta_id))
    assert _ids(r) == [str(en_lote.envio_id)]
    assert r.json()["total"] == 1
    assert r.json()["items"][0]["lote"] == {"id": str(lote), "numero": numero}


def test_ni_canceladas_ni_en_lote_cerrado(sesion_lucg: Session, actores: Actores, pedir: Get) -> None:
    s = sesion_lucg
    cuenta_id = _cuenta(s)
    cancelado = _envio(s, actores, cuenta_id)
    decision = sembrar_por_devolver(s, cancelado.envio_id, actores["coordinador"])
    cancelar_por_devolver(s, decision, actores["coordinador"])
    cerrado = _envio(s, actores, cuenta_id)
    sembrar_lote(s, cuenta_id, cerrado.bultos, "CERRADO", actor=actores["coordinador"])
    assert _ids(pedir(cuenta_id=str(cuenta_id))) == []


def test_filtro_de_motivo_distingue_el_origen(sesion_lucg: Session, actores: Actores, pedir: Get) -> None:
    """OTRO existe como causa de novedad y como motivo del catálogo."""
    s = sesion_lucg
    cuenta_id = _cuenta(s)
    intento = _por_intento(s, actores, cuenta_id, "OTRO")
    catalogo = _marcado(s, actores, cuenta_id, "OTRO")
    for valor, e in (("INTENTO:OTRO", intento), ("CATALOGO:OTRO", catalogo)):
        r = pedir(cuenta_id=str(cuenta_id), motivo=valor)
        assert _ids(r) == [str(e.envio_id)]
        assert r.json()["total"] == 1


def test_cuenta_inexistente_lista_vacia(sesion_lucg: Session, pedir: Get) -> None:
    r = pedir(cuenta_id=str(uuid.uuid4()))
    assert r.status_code == 200, r.text
    assert (r.json()["total"], r.json()["items"]) == (0, [])


@pytest.mark.parametrize(
    "params",
    [
        {"motivo": "OTRO"},
        {"motivo": "OTRA:OTRO"},
        {"motivo": "INTENTO:"},
        {"motivo": "CATALOGO:OTRO'--"},
        {"posicion": MAX_BIGINT + 1},
        {"limite": 0},
    ],
)
def test_filtros_mal_formados_422(sesion_lucg: Session, pedir: Get, params: dict[str, Any]) -> None:
    assert pedir(**params).status_code == 422


# --- motivos y cuentas ------------------------------------------------------------------------------------


def test_motivos_del_catalogo(sesion_lucg: Session, pedir: Get) -> None:
    r = pedir("/motivos")
    assert r.status_code == 200, r.text
    motivos = r.json()
    assert {m["codigo"] for m in motivos} >= {"SOLICITADO_POR_CUENTA", "DANADO", "FUERA_COBERTURA", "OTRO"}
    otro = motivos[-1]
    assert otro == {
        "codigo": "OTRO",
        "nombre": "Otro motivo",
        "exige_observacion": True,
        "valor": "CATALOGO:OTRO",
    }


def test_motivos_en_uso_incluyen_las_causas(sesion_lucg: Session, actores: Actores, pedir: Get) -> None:
    s = sesion_lucg
    cuenta_id = _cuenta(s)
    _por_intento(s, actores, cuenta_id, "AUSENTE")
    _marcado(s, actores, cuenta_id, "DANADO")
    r = pedir("/motivos", en_uso=True)
    assert r.status_code == 200, r.text
    valores = [m["valor"] for m in r.json()]
    assert {"INTENTO:AUSENTE", "CATALOGO:DANADO"} <= set(valores)
    assert len(valores) == len(set(valores))


def test_cuentas_con_envios_por_devolver(sesion_lucg: Session, actores: Actores, pedir: Get) -> None:
    s = sesion_lucg
    con_envios, solo_lotes, sin_nada = _cuenta(s), _cuenta(s), _cuenta(s)
    _marcado(s, actores, con_envios)
    _marcado(s, actores, con_envios, n=2)
    cerrado = _envio(s, actores, solo_lotes)
    sembrar_lote(s, solo_lotes, cerrado.bultos, "CERRADO", actor=actores["coordinador"])
    propias = {str(c) for c in (con_envios, solo_lotes, sin_nada)}

    def conteos(**params: Any) -> dict[str, int]:
        r = pedir("/cuentas", **params)
        assert r.status_code == 200, r.text
        assert all(set(c) == {"id", "nombre", "envios_por_devolver"} for c in r.json())
        return {c["id"]: c["envios_por_devolver"] for c in r.json() if c["id"] in propias}

    assert conteos() == {str(con_envios): 2}
    assert conteos(con_lotes=True) == {str(con_envios): 2, str(solo_lotes): 0}


@pytest.mark.parametrize("ruta", ["", "/motivos", "/cuentas"])
def test_el_repartidor_no_ve(sesion_lucg: Session, pedir: Get, ruta: str) -> None:
    assert pedir(ruta, rol="repartidor").status_code == 403
