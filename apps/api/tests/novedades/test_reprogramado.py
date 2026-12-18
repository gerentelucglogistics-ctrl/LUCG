"""Ítem REPROGRAMADO de la cola del teléfono (fase 3.4; D-08, D-12, D-17; ADR-033 §4).

Se llama al manejador directo con un `ContextoLote`; la atomicidad y el orden del lote se prueban por
`sync.servicio._procesar` y por `POST /sync/eventos`.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.envios.errores import EventoIdReutilizado
from app.modules.hojas_ruta.comun import NAMESPACE_SYNC
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.novedades import servicio as novedades
from app.modules.novedades.servicio import reprogramar
from app.modules.sync.comun import ContextoLote
from app.modules.sync.esquemas import ItemSyncIn
from app.modules.sync.servicio import _procesar
from tests.envios.conftest import Actores, retornar_bulto
from tests.novedades.conftest import (  # noqa: F401 (fixtures de pytest)
    CerrarHoja,
    Contexto,
    EntregaLista,
    FabricaEntrega,
    con_novedad,
    en_poder,
    entrega_lista,
    entregar,
    hoja_cerrada,
    item_novedad,
    novedad,
    registrar_salida,
)
from tests.sync.conftest import contexto_coordinador, enviar, estado_bulto, lote, resultados


def _item(
    lista: EntregaLista,
    bultos: list[uuid.UUID] | None = None,
    *,
    fecha: date | None = None,
    id: uuid.UUID | None = None,
    hora: datetime | None = None,
    **extra: Any,
) -> ItemSyncIn:
    p: dict[str, Any] = {
        "envio_id": str(lista.envio_id),
        "bultos": [str(b) for b in (lista.bultos if bultos is None else bultos)],
    }
    if fecha is not None:
        p["fecha_acordada"] = fecha.isoformat()
    p.update(extra)
    return ItemSyncIn(
        id=id or uuid.uuid4(), tipo="REPROGRAMADO", hora_dispositivo=hora or datetime.now(UTC), payload=p
    )


def _codigo(s: Session, ctx: ContextoLote, i: ItemSyncIn) -> str:
    with pytest.raises(ErrorDominio) as exc:
        reprogramar(s, ctx, i)
    return exc.value.codigo


def _reprogramados(s: Session, envio_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select id, bulto_id, actor_id, hora_dispositivo, payload from app.eventos"
            " where envio_id = :e and tipo = 'REPROGRAMADO' order by hora_servidor, id"
        ),
        {"e": envio_id},
    )
    return [dict(f) for f in filas.mappings()]


def _manana() -> date:
    return hoy_bogota() + timedelta(days=1)


# --- reprogramar con y sin fecha (D-08) --------------------------------------------------------------------


def test_reprogramado_con_fecha_un_evento_por_bulto(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    n = novedad(s, ctx, lista)
    i = _item(lista, fecha=_manana(), novedad_id=str(n.novedad_id))
    out = reprogramar(s, ctx, i)
    assert (out.id, out.resultado, out.motivo) == (i.id, "aceptado", None)
    ordenados = sorted(lista.bultos)
    evs = _reprogramados(s, lista.envio_id)
    assert [e["bulto_id"] for e in evs] == ordenados
    assert [e["id"] for e in evs] == [
        uuid.uuid5(NAMESPACE_SYNC, f"{ctx.actor}:{i.id}"),
        uuid.uuid5(NAMESPACE_SYNC, f"{ctx.actor}:{i.id}:{ordenados[1]}"),
    ]
    for e in evs:
        assert e["actor_id"] == ctx.actor and e["hora_dispositivo"] == i.hora_dispositivo
        assert e["payload"] == {
            "hoja_ruta_id": str(lista.hoja_id),
            "fecha_acordada": _manana().isoformat(),
            "novedad_id": str(n.novedad_id),
        }
    assert {estado_bulto(s, b)[0] for b in lista.bultos} == {"REPROGRAMADO"}


def test_reprogramado_sin_fecha(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    con_novedad(s, ctx, lista)
    assert reprogramar(s, ctx, _item(lista)).resultado == "aceptado"
    [e] = _reprogramados(s, lista.envio_id)
    assert e["payload"] == {"hoja_ruta_id": str(lista.hoja_id)}
    assert estado_bulto(s, lista.bultos[0])[0] == "REPROGRAMADO"


@pytest.mark.parametrize("dias", [-1, 8], ids=["ayer", "fuera-del-horizonte"])
def test_fecha_acordada_fuera_de_rango(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    dias: int,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    con_novedad(s, ctx, lista)
    out = _procesar(s, ctx, _item(lista, fecha=hoy_bogota() + timedelta(days=dias)))
    assert (out.resultado, out.motivo) == ("rechazado", "FECHA_ACORDADA_INVALIDA")
    assert _reprogramados(s, lista.envio_id) == []
    assert {estado_bulto(s, b)[0] for b in lista.bultos} == {"CON_NOVEDAD"}


def test_fecha_acordada_fuera_de_la_ventana_del_contrato(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """WR-03 (revisión de 3.4): con la ventana de 3 días que empieza hoy, una fecha a 5 días está en el
    horizonte (A6) pero fuera de la ventana: el ítem se rechaza entero; a 2 días se acepta."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    con_novedad(s, ctx, lista)
    out = _procesar(s, ctx, _item(lista, fecha=hoy_bogota() + timedelta(days=5)))
    assert (out.resultado, out.motivo) == ("rechazado", "FECHA_FUERA_DE_VENTANA")
    assert _reprogramados(s, lista.envio_id) == []
    assert {estado_bulto(s, b)[0] for b in lista.bultos} == {"CON_NOVEDAD"}
    aceptado = _procesar(s, ctx, _item(lista, fecha=hoy_bogota() + timedelta(days=2)))
    assert aceptado.resultado == "aceptado"


def test_bulto_en_ruta_sin_novedad_transicion_invalida(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1)
    assert _codigo(sesion_lucg, contexto(hoja=None), _item(lista)) == "TRANSICION_INVALIDA"


@pytest.mark.parametrize(
    "cambio",
    [{"fecha_acordada": "mañana"}, {"otra": 1}, {"bultos": []}, {"novedad_id": "x"}],
    ids=["fecha-texto", "clave-extra", "sin-bultos", "novedad-id-invalido"],
)
def test_payload_invalido(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    cambio: dict[str, Any],
) -> None:
    lista = entrega_lista(bultos=1)
    assert _codigo(sesion_lucg, contexto(hoja=None), _item(lista, **cambio)) == "PAYLOAD_INVALIDO"


def test_bultos_repetidos_payload_invalido(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1)
    i = _item(lista, [lista.bultos[0], lista.bultos[0]])
    assert _codigo(sesion_lucg, contexto(hoja=None), i) == "PAYLOAD_INVALIDO"


# --- reenvío, ítem reutilizado y teléfono revocado (D-17) --------------------------------------------------


def test_reenvio_es_duplicado_tambien_tras_el_retorno(
    sesion_lucg: Session,
    operacion: Actores,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    con_novedad(s, ctx, lista)
    i = _item(lista, fecha=_manana())
    primero = reprogramar(s, ctx, i)
    otra_vez = reprogramar(s, ctx, i)
    assert (otra_vez.resultado, otra_vez.hora_servidor) == ("duplicado", primero.hora_servidor)
    contexto_coordinador(s)
    retornar_bulto(s, operacion, lista.envio_id, lista.bultos[0])
    ctx = contexto(hoja=None)
    assert estado_bulto(s, lista.bultos[0])[0] == "DEVUELTO_BODEGA"
    assert reprogramar(s, ctx, i).resultado == "duplicado"
    assert len(_reprogramados(s, lista.envio_id)) == 1


def test_reutilizado_mismo_id_con_otro_bulto(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    con_novedad(s, ctx, lista)
    b1, b2 = sorted(lista.bultos)
    i = _item(lista, [b1])
    reprogramar(s, ctx, i)
    assert _codigo(s, ctx, _item(lista, [b2], id=i.id, hora=i.hora_dispositivo)) == "ITEM_REUTILIZADO"
    assert estado_bulto(s, b2)[0] == "CON_NOVEDAD"


def test_reutilizado_carrera_evento_id_reutilizado(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    con_novedad(s, ctx, lista)

    def _reutilizado(*_a: object, **_k: object) -> None:
        raise EventoIdReutilizado(uuid.uuid4())

    monkeypatch.setattr(novedades, "registrar_evento", _reutilizado)
    assert _codigo(s, ctx, _item(lista)) == "ITEM_REUTILIZADO"


def test_revocado_bulto_asignado_despues(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    con_novedad(s, contexto(hoja=None), lista)
    revocado_en = datetime.now(UTC) - timedelta(hours=1)
    ctx = contexto(hoja=None, revocado_en=revocado_en)
    assert _codigo(s, ctx, _item(lista, hora=revocado_en - timedelta(minutes=5))) == "TELEFONO_DESACTIVADO"


def test_revocado_despues_del_asignado_anota(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    con_novedad(s, contexto(hoja=None), lista)
    ctx = contexto(hoja=None, revocado_en=datetime.now(UTC) + timedelta(minutes=1))
    reprogramar(s, ctx, _item(lista))
    [e] = _reprogramados(s, lista.envio_id)
    assert e["payload"]["_servidor"] == {"dispositivo_revocado": True}


# --- bultos que ya no están en la calle --------------------------------------------------------------------


def test_retornado_sin_reprogramar_ya_en_bodega(
    sesion_lucg: Session,
    operacion: Actores,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """El ítem sube después de que bodega recibió el bulto en el cierre: YA_EN_BODEGA, no
    TRANSICION_INVALIDA."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    con_novedad(s, contexto(hoja=None), lista)
    contexto_coordinador(s)
    retornar_bulto(s, operacion, lista.envio_id, lista.bultos[0])
    assert _codigo(s, contexto(hoja=None), _item(lista)) == "YA_EN_BODEGA"


def test_bulto_entregado_ya_entregado(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    con_novedad(s, ctx, lista)
    entregar(s, ctx, lista)
    assert _codigo(s, ctx, _item(lista)) == "YA_ENTREGADO"


def test_cerrada_faltante_rechazado_y_reenvio_duplicado(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    hoja_cerrada: CerrarHoja,  # noqa: F811
) -> None:
    """D-12: el bulto FALTANTE de la hoja cerrada → HOJA_CERRADA; el reprogramado de antes del cierre que se
    reenvía sigue siendo duplicado."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    b1, b2 = sorted(lista.bultos)
    con_novedad(s, ctx, lista)
    antes = _item(lista, [b1])
    reprogramar(s, ctx, antes)
    hoja_cerrada(lista, [b1, b2])
    ctx = contexto(hoja=None)
    out = _procesar(s, ctx, _item(lista, [b2]))
    assert (out.resultado, out.motivo) == ("rechazado", "HOJA_CERRADA")
    assert reprogramar(s, ctx, antes).resultado == "duplicado"
    assert len(_reprogramados(s, lista.envio_id)) == 1


# --- lote: novedad y reprogramación consecutivas -----------------------------------------------------------


def test_lote_novedad_y_reprogramado_en_orden(
    api: TestClient,
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    telefono_registrado: Any,
) -> None:
    """La app encola la novedad y la reprogramación con `seq` consecutivos: el servidor las procesa en
    orden."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    h = telefono_registrado("repartidor_a")
    nov, _ = item_novedad(lista, fotos=0, causa="REPROGRAMADO_DESTINATARIO")
    rep = _item(lista, fecha=_manana(), novedad_id=str(nov.id))
    cuerpo = lote([nov.model_dump(mode="json"), rep.model_dump(mode="json")])
    assert resultados(enviar(api, h, cuerpo)) == [("aceptado", None), ("aceptado", None)]
    assert {estado_bulto(s, b)[0] for b in lista.bultos} == {"REPROGRAMADO"}
    assert len(_reprogramados(s, lista.envio_id)) == 2
