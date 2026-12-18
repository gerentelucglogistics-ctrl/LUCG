"""Legalización del recaudo en el cierre de ruta (fase 3.4, D-13, D-14; ADR-033 §9).

Quien recibe el efectivo en caja confirma, por envío, lo que el repartidor cobró en la hoja: RECAUDO_LEGALIZADO
del envío (sin bulto) por `registrar_evento`, y el envío sale del recaudo en poder. Lo no confirmado sigue en
poder. Los cobros se registran como en la app (ítem ENTREGA con recaudo, `tests/entregas/conftest.py`).
"""

import uuid
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.entregas.recaudo import recaudo_en_poder_por_hoja
from app.modules.envios.estados import TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.cierre import legalizar, resumen_cierre
from app.modules.hojas_ruta.esquemas_cierre import LegalizacionIn
from tests.entregas.conftest import (  # noqa: F401 (fixtures de pytest)
    EntregaLista,
    FabricaEntrega,
    en_poder,
    entrega_lista,
    entregar,
    registrar_salida,
)
from tests.envios.conftest import Actores, comparar_con_derivacion, de_usuario
from tests.sync.conftest import (  # noqa: F401 (fixtures de pytest)
    Cabeceras,
    Contexto,
    actores,
    api,
    cabeceras,
    contexto,
    contexto_coordinador,
    hoja_a,
    hoja_ayer_a,
    hoja_b,
    operacion,
    principal_de,
    sesion_lucg,
    sesiones_por_rol,
    vehiculo_a,
    vehiculo_b,
)

URL = "/api/v1/hojas-ruta"
_CON_RECAUDO = {"recaudo_permitido": True}

Cobrada = Callable[[str], EntregaLista]


@pytest.fixture
def cobrada(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,  # noqa: F811
) -> Cobrada:
    def _cobrada(valor: str) -> EntregaLista:
        """Envío de un bulto con recaudo `valor`, entregado y cobrado por el repartidor A en su hoja de hoy."""
        lista = entrega_lista(bultos=1, reglas=_CON_RECAUDO, monto_recaudo=Decimal(valor))
        entregar(sesion_lucg, contexto(hoja=None), lista, recaudo=valor)
        return lista

    return _cobrada


@pytest.fixture
def coordinador(principal_de: Callable[..., Principal]) -> Principal:  # noqa: F811
    return principal_de("coordinador")


@pytest.fixture
def bodega(principal_de: Callable[..., Principal]) -> Principal:  # noqa: F811
    return principal_de("bodega")


def cobro_en_hoja(s: Session, operacion: Actores, lista: EntregaLista, hoja: uuid.UUID, valor: str) -> None:  # noqa: F811
    """RECAUDO_COBRADO del envío con `hoja` en el payload (un cobro de otra hoja del repartidor)."""
    contexto_coordinador(s)
    payload = {"hoja_ruta_id": str(hoja), "entrega_id": str(uuid.uuid4()), "valor": valor, "medio": "EFECTIVO"}
    registrar_evento(
        s, de_usuario(operacion, TipoEvento.RECAUDO_COBRADO, envio_id=lista.envio_id, payload=payload)
    )


def _legalizados(s: Session, envio_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select bulto_id, actor_id, payload from app.eventos where envio_id = :e"
            " and tipo = 'RECAUDO_LEGALIZADO' order by hora_servidor, id"
        ),
        {"e": envio_id},
    ).mappings()
    return [dict(f) for f in filas]


def _estado_recaudo(s: Session, envio_id: uuid.UUID) -> str:
    valor: str = s.execute(
        text("select estado_recaudo::text from app.envios where id = :e"), {"e": envio_id}
    ).scalar_one()
    return valor


def _legalizar(s: Session, p: Principal, hoja: uuid.UUID, envios: list[uuid.UUID], clave: str | None = None) -> Any:
    return legalizar(s, p, hoja, LegalizacionIn(envios=envios), clave or str(uuid.uuid4()))


def _resultados(r: Any) -> dict[uuid.UUID, str]:
    return {x.envio_id: x.resultado for x in r.resultados}


# --- resumen del cierre -----------------------------------------------------------------------------------


def test_resumen_lista_los_cobrados_de_la_hoja_con_el_total(
    sesion_lucg: Session, cobrada: Cobrada, coordinador: Principal, bodega: Principal
) -> None:
    """D-13: tres envíos COBRADO (10 000, 20 000, 30 000) → tres filas y total 60 000; bodega no ve nada."""
    s = sesion_lucg
    listas = [cobrada(v) for v in ("10000", "20000", "30000")]
    r = resumen_cierre(s, coordinador, listas[0].hoja_id)
    assert r.recaudo is not None
    assert {x.envio_id: x.valor for x in r.recaudo} == {
        listas[0].envio_id: Decimal("10000"),
        listas[1].envio_id: Decimal("20000"),
        listas[2].envio_id: Decimal("30000"),
    }
    assert all(x.guia for x in r.recaudo)
    assert r.recaudo_total == Decimal("60000")
    sin_ver = resumen_cierre(s, bodega, listas[0].hoja_id)
    assert sin_ver.recaudo is None and sin_ver.recaudo_total is None


# --- legalización (servicio) ------------------------------------------------------------------------------


def test_legaliza_dos_de_tres_y_el_tercero_sigue_en_poder(
    sesion_lucg: Session, cobrada: Cobrada, coordinador: Principal, actores: Any  # noqa: F811
) -> None:
    s = sesion_lucg
    a, b, c = (cobrada(v) for v in ("10000", "20000", "30000"))
    hoja = a.hoja_id
    r = _legalizar(s, coordinador, hoja, [a.envio_id, b.envio_id])
    assert [x.resultado for x in r.resultados] == ["LEGALIZADO", "LEGALIZADO"]
    assert [x.envio_id for x in r.resultados] == [a.envio_id, b.envio_id]  # en el orden pedido
    assert r.total_legalizado == Decimal("30000")
    assert r.en_poder_restante == Decimal("30000")
    for lista, valor in ((a, "10000"), (b, "20000")):
        (ev,) = _legalizados(s, lista.envio_id)
        assert ev["bulto_id"] is None  # evento del envío
        assert ev["actor_id"] == actores.coordinador  # quien recibe el dinero
        assert {k: ev["payload"][k] for k in ("hoja_ruta_id", "valor", "medio")} == {
            "hoja_ruta_id": str(hoja),
            "valor": valor,
            "medio": "EFECTIVO",
        }
        assert _estado_recaudo(s, lista.envio_id) == "LEGALIZADO"
        comparar_con_derivacion(s, lista.envio_id)
    assert _estado_recaudo(s, c.envio_id) == "COBRADO"
    assert recaudo_en_poder_por_hoja(s, [hoja])[hoja] == Decimal("30000")
    assert [x.envio_id for x in resumen_cierre(s, coordinador, hoja).recaudo or []] == [c.envio_id]


def test_legalizar_otra_vez_es_ya_legalizado_sin_evento(
    sesion_lucg: Session, cobrada: Cobrada, coordinador: Principal
) -> None:
    s = sesion_lucg
    a = cobrada("10000")
    _legalizar(s, coordinador, a.hoja_id, [a.envio_id])
    r = _legalizar(s, coordinador, a.hoja_id, [a.envio_id])  # otra clave
    assert _resultados(r) == {a.envio_id: "YA_LEGALIZADO"}
    assert r.total_legalizado == Decimal(0)
    assert len(_legalizados(s, a.envio_id)) == 1


def test_legalizar_lo_que_no_es_de_esta_hoja(
    sesion_lucg: Session,
    cobrada: Cobrada,
    entrega_lista: FabricaEntrega,  # noqa: F811
    coordinador: Principal,
    operacion: Actores,  # noqa: F811
    hoja_ayer_a: uuid.UUID,  # noqa: F811
) -> None:
    """Un envío cobrado en otra hoja, uno sin cobro y un id que no existe: NO_ES_DE_ESTA_HOJA, sin eventos."""
    s = sesion_lucg
    a = cobrada("10000")
    de_ayer = entrega_lista(bultos=1, reglas=_CON_RECAUDO, monto_recaudo=Decimal("20000"))
    cobro_en_hoja(s, operacion, de_ayer, hoja_ayer_a, "20000")
    sin_cobro = entrega_lista(bultos=1)
    inexistente = uuid.uuid4()
    r = _legalizar(s, coordinador, a.hoja_id, [de_ayer.envio_id, sin_cobro.envio_id, inexistente, a.envio_id])
    assert _resultados(r) == {
        de_ayer.envio_id: "NO_ES_DE_ESTA_HOJA",
        sin_cobro.envio_id: "NO_ES_DE_ESTA_HOJA",
        inexistente: "NO_ES_DE_ESTA_HOJA",
        a.envio_id: "LEGALIZADO",
    }
    assert _legalizados(s, de_ayer.envio_id) == [] and _estado_recaudo(s, de_ayer.envio_id) == "COBRADO"
    assert r.en_poder_restante == Decimal(0)


def test_legalizar_reenvio_con_la_misma_clave(
    sesion_lucg: Session, cobrada: Cobrada, coordinador: Principal
) -> None:
    s = sesion_lucg
    a, b = cobrada("10000"), cobrada("20000")
    clave = str(uuid.uuid4())
    primera = _legalizar(s, coordinador, a.hoja_id, [a.envio_id], clave)
    _legalizar(s, coordinador, a.hoja_id, [b.envio_id])  # cambia lo que queda en poder
    segunda = _legalizar(s, coordinador, a.hoja_id, [a.envio_id], clave)
    assert segunda == primera
    assert len(_legalizados(s, a.envio_id)) == 1


def test_legalizar_hoja_abierta_es_hoja_no_en_curso(
    sesion_lucg: Session, coordinador: Principal, hoja_b: uuid.UUID  # noqa: F811
) -> None:
    with pytest.raises(ErrorDominio) as exc:
        _legalizar(sesion_lucg, coordinador, hoja_b, [uuid.uuid4()])
    assert (exc.value.codigo, exc.value.status) == ("HOJA_NO_EN_CURSO", 409)


# --- HTTP -------------------------------------------------------------------------------------------------


def test_legalizar_por_http_coordinador(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cobrada: Cobrada  # noqa: F811
) -> None:
    a = cobrada("10000")
    r = api.post(f"{URL}/{a.hoja_id}/legalizaciones", json={"envios": [str(a.envio_id)]}, headers=cabeceras())
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["resultados"] == [{"envio_id": str(a.envio_id), "resultado": "LEGALIZADO"}]
    assert Decimal(cuerpo["total_legalizado"]) == Decimal("10000")
    assert Decimal(cuerpo["en_poder_restante"]) == Decimal(0)


@pytest.mark.parametrize("rol", ["bodega", "repartidor_a"])
def test_legalizar_bodega_y_repartidor_403(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, cobrada: Cobrada, rol: str  # noqa: F811
) -> None:
    """T-3.4-37: solo superadministrador y coordinador reciben el dinero."""
    a = cobrada("10000")
    r = api.post(
        f"{URL}/{a.hoja_id}/legalizaciones", json={"envios": [str(a.envio_id)]}, headers=cabeceras(rol)
    )
    assert r.status_code == 403, r.text
    assert _legalizados(sesion_lucg, a.envio_id) == []


def test_legalizar_envios_repetidos_o_vacios_422(
    api: TestClient, cabeceras: Cabeceras, hoja_a: uuid.UUID  # noqa: F811
) -> None:
    repetido = str(uuid.uuid4())
    for envios in ([repetido, repetido], []):
        r = api.post(f"{URL}/{hoja_a}/legalizaciones", json={"envios": envios}, headers=cabeceras())
        assert r.status_code == 422, r.text
