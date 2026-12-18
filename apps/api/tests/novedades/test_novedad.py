"""Ítem NOVEDAD de la cola del teléfono (fase 3.4; D-01, D-02, D-12, D-17; ADR-033 §3; T-3.4-25..28).

Se llama al manejador directo con un `ContextoLote` (un rechazo es un `ErrorDominio` cuyo `codigo` es el
motivo); la atomicidad (D-08 de 3.3) se prueba por `sync.servicio._procesar`, que abre el SAVEPOINT del ítem.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.entregas.servicio import iniciar_ruta, registrar_entrega
from app.modules.envios.errores import EventoIdReutilizado
from app.modules.envios.estados import TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.comun import NAMESPACE_SYNC
from app.modules.novedades import servicio as novedades
from app.modules.novedades.servicio import registrar_novedad
from app.modules.sync.comun import ContextoLote
from app.modules.sync.esquemas import ItemSyncIn
from app.modules.sync.servicio import _procesar
from tests.envios.conftest import Actores, de_usuario, retornar_bulto
from tests.novedades.conftest import (  # noqa: F401 (fixtures de pytest)
    DISPOSITIVO,
    OBSERVACION_FALTANTE,
    Asignados,
    CerrarHoja,
    Contexto,
    EnPoder,
    EntregaLista,
    FabricaEntrega,
    Salida,
    asignar,
    con_novedad,
    en_poder,
    entrega_lista,
    entregar,
    hoja_cerrada,
    item_novedad,
    novedad,
    registrar_salida,
)
from tests.sync.conftest import contexto_coordinador, estado_bulto, item


def _codigo(s: Session, ctx: ContextoLote, i: ItemSyncIn) -> str:
    with pytest.raises(ErrorDominio) as exc:
        registrar_novedad(s, ctx, i)
    return exc.value.codigo


def _eventos(s: Session, envio_id: uuid.UUID, tipo: str = "INTENTO_FALLIDO") -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select id, bulto_id, actor_id, dispositivo_id, hora_dispositivo, payload,"
            " coordenadas[0] as lat, coordenadas[1] as lon"
            " from app.eventos where envio_id = :e and tipo = cast(:t as app.tipo_evento)"
            " order by hora_servidor, id"
        ),
        {"e": envio_id, "t": tipo},
    )
    return [dict(f) for f in filas.mappings()]


def _evidencias(s: Session, envio_id: uuid.UUID) -> list[dict[str, Any]]:
    """Evidencias de novedades; las de un rechazo quedan en su conflicto (3.5, D-09) y no se cuentan."""
    filas = s.execute(
        text(
            "select id, entrega_id, evento_id, clase, declarada_por, subida_en from app.evidencias_entrega"
            " where envio_id = :e and conflicto_id is null order by id"
        ),
        {"e": envio_id},
    )
    return [dict(f) for f in filas.mappings()]


def _envio(s: Session, envio_id: uuid.UUID) -> tuple[str, str]:
    consulta = text("select estado_operativo::text, estado_recaudo::text from app.envios where id = :e")
    f = s.execute(consulta, {"e": envio_id}).one()
    return f[0], f[1]


def _id_base(actor: uuid.UUID, item_id: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE_SYNC, f"{actor}:{item_id}")


def _id_bulto(actor: uuid.UUID, item_id: uuid.UUID, bulto: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE_SYNC, f"{actor}:{item_id}:{bulto}")


# --- novedad completa y parcial (D-01) ---------------------------------------------------------------------


def test_novedad_un_intento_fallido_por_bulto(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    i, archivos = item_novedad(lista, nota="  Portón cerrado  ")
    out = registrar_novedad(s, ctx, i)
    assert (out.id, out.resultado, out.motivo) == (i.id, "aceptado", None)
    ordenados = sorted(lista.bultos)
    evs = _eventos(s, lista.envio_id)
    assert [e["bulto_id"] for e in evs] == ordenados
    assert [e["id"] for e in evs] == [_id_base(ctx.actor, i.id), _id_bulto(ctx.actor, i.id, ordenados[1])]
    [foto] = archivos
    for e in evs:
        assert e["actor_id"] == ctx.actor and e["dispositivo_id"] == DISPOSITIVO
        assert e["hora_dispositivo"] == i.hora_dispositivo
        assert (e["lat"], e["lon"]) == (7.8839, -76.6273)
        p = e["payload"]
        assert p["hoja_ruta_id"] == str(lista.hoja_id) and p["novedad_id"] == str(i.id)
        assert (p["causa"], p["nota"]) == ("AUSENTE", "Portón cerrado")
        assert [ev["id"] for ev in p["evidencias"]] == [str(foto)]
        assert p["gps"]["precision_m"] == 12 and "ubicacion_falta" not in p
    assert {estado_bulto(s, b)[0] for b in lista.bultos} == {"CON_NOVEDAD"}
    assert _envio(s, lista.envio_id)[0] == "CON_NOVEDAD"
    [ev] = _evidencias(s, lista.envio_id)
    assert (ev["id"], ev["entrega_id"], ev["evento_id"], ev["clase"]) == (
        foto,
        i.id,
        _id_base(ctx.actor, i.id),
        "FOTO",
    )
    assert ev["declarada_por"] == ctx.actor and ev["subida_en"] is None


def test_parcial_novedad_de_los_bultos_restantes(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """Tras entregar 1 de 2 bultos, la novedad del restante deja un solo INTENTO_FALLIDO."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    b1, b2 = lista.bultos
    entregar(s, ctx, lista, bultos=[b1])
    novedad(s, ctx, lista, bultos=[b2])
    assert [e["bulto_id"] for e in _eventos(s, lista.envio_id)] == [b2]
    assert (estado_bulto(s, b1)[0], estado_bulto(s, b2)[0]) == ("ENTREGADO", "CON_NOVEDAD")


def test_segunda_novedad_del_mismo_dia_autobucle(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """CON_NOVEDAD · INTENTO_FALLIDO → CON_NOVEDAD (fila de ADR-033 §1)."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    con_novedad(s, ctx, lista)
    novedad(s, ctx, lista, causa="NO_CONTACTABLE")
    assert [e["payload"]["causa"] for e in _eventos(s, lista.envio_id)] == ["AUSENTE", "NO_CONTACTABLE"]
    assert estado_bulto(s, lista.bultos[0])[0] == "CON_NOVEDAD"


def test_recaudo_incompleto_no_cobra(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """Pitfall 10: la novedad RECAUDO_INCOMPLETO no registra RECAUDO_COBRADO ni cambia el recaudo."""

    s = sesion_lucg
    lista = entrega_lista(bultos=1, reglas={"recaudo_permitido": True}, monto_recaudo=Decimal("50000"))
    ctx = contexto(hoja=None)
    novedad(s, ctx, lista, causa="RECAUDO_INCOMPLETO", fotos=0)
    assert _eventos(s, lista.envio_id, "RECAUDO_COBRADO") == []
    assert _envio(s, lista.envio_id) == ("CON_NOVEDAD", "PENDIENTE")


# --- atomicidad (D-08 de 3.3) ------------------------------------------------------------------------------


def test_atomica_bulto_de_otro_repartidor_rechaza_todo(
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
    operacion: Actores,
    asignados: Asignados,
    en_poder: EnPoder,  # noqa: F811
    registrar_salida: Salida,  # noqa: F811
    contexto: Contexto,
) -> None:
    """Un bulto del envío en ruta con A y otro con B: la novedad de A sobre los dos no deja nada."""
    s = sesion_lucg
    e = asignados(None, n=2)
    b_a, b_b = e.bultos
    asignar(s, operacion, hoja_a, e.envio_id, [b_a])
    asignar(s, operacion, hoja_b, e.envio_id, [b_b])
    en_poder(hoja_a, [b_a])
    en_poder(hoja_b, [b_b], "repartidor_b")
    registrar_salida(hoja_a)
    registrar_salida(hoja_b)
    ctx_b = contexto("repartidor_b", hoja=None)
    iniciar_ruta(s, ctx_b, item(tipo="RUTA_INICIADA", payload={"bulto_id": str(b_b)}))
    ctx = contexto(hoja=None)
    iniciar_ruta(s, ctx, item(tipo="RUTA_INICIADA", payload={"bulto_id": str(b_a)}))
    lista = EntregaLista(uuid.uuid4(), e.envio_id, [b_a, b_b], hoja_a, ctx.actor)
    out = _procesar(s, ctx, item_novedad(lista)[0])
    assert (out.resultado, out.motivo) == ("rechazado", "LO_TIENE_OTRO")
    assert _eventos(s, e.envio_id) == [] and _evidencias(s, e.envio_id) == []
    assert estado_bulto(s, b_a)[0] == "EN_RUTA"


def test_atomica_bulto_sin_ruta_deshace_el_primero(
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
    en_poder: EnPoder,  # noqa: F811
    registrar_salida: Salida,  # noqa: F811
    contexto: Contexto,
) -> None:
    """El primer bulto (EN_RUTA) se registra y el segundo (sin ruta iniciada) lo rechaza la matriz: el
    SAVEPOINT deshace el primero y la foto declarada."""
    s = sesion_lucg
    e = asignados(hoja_a, n=2)
    en_poder(hoja_a, e.bultos)
    registrar_salida(hoja_a)
    primero, segundo = sorted(e.bultos)
    ctx = contexto(hoja=None)
    iniciar_ruta(s, ctx, item(tipo="RUTA_INICIADA", payload={"bulto_id": str(primero)}))
    lista = EntregaLista(uuid.uuid4(), e.envio_id, [primero, segundo], hoja_a, ctx.actor)
    out = _procesar(s, ctx, item_novedad(lista)[0])
    assert (out.resultado, out.motivo) == ("rechazado", "TRANSICION_INVALIDA")
    assert _eventos(s, e.envio_id) == [] and _evidencias(s, e.envio_id) == []
    assert estado_bulto(s, primero)[0] == "EN_RUTA"


def test_atomica_por_lote_aceptada(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    out = _procesar(s, contexto(hoja=None), item_novedad(lista)[0])
    assert (out.resultado, out.motivo) == ("aceptado", None)
    assert len(_eventos(s, lista.envio_id)) == 2 and len(_evidencias(s, lista.envio_id)) == 1


# --- causa y evidencia (D-02, A10) -------------------------------------------------------------------------


def test_causa_inexistente(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1)
    assert _codigo(sesion_lucg, contexto(hoja=None), item_novedad(lista, causa="NO_EXISTE")[0]) == (
        "CAUSA_INVALIDA"
    )


def test_causa_inactiva_en_el_catalogo(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """La exigencia se lee del catálogo vigente: una causa desactivada no se acepta aunque la app la
    ofrezca."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    contexto_coordinador(s)
    s.execute(text("update app.causas_novedad set activo = false where codigo = 'CLIMA'"))
    ctx = contexto(hoja=None)
    assert _codigo(s, ctx, item_novedad(lista, causa="CLIMA", nota="Lluvia")[0]) == "CAUSA_INVALIDA"
    assert _eventos(s, lista.envio_id) == []


def test_evidencia_foto_exigida_por_la_causa(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1)
    assert _codigo(sesion_lucg, contexto(hoja=None), item_novedad(lista, fotos=0)[0]) == "EVIDENCIA_REQUERIDA"


@pytest.mark.parametrize("nota", [None, "   "], ids=["sin-nota", "nota-en-blanco"])
def test_causa_otro_exige_nota(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    nota: str | None,
) -> None:
    lista = entrega_lista(bultos=1)
    i = item_novedad(lista, causa="OTRO", fotos=0, nota=nota)[0]
    assert _codigo(sesion_lucg, contexto(hoja=None), i) == "NOTA_REQUERIDA"


def test_causa_otro_con_nota_aceptada(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    novedad(s, contexto(hoja=None), lista, causa="OTRO", fotos=0, nota="Perro bravo")
    [e] = _eventos(s, lista.envio_id)
    assert e["payload"]["nota"] == "Perro bravo" and e["payload"]["evidencias"] == []


def test_causa_sin_exigencias_aceptada_sin_foto_ni_nota(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    novedad(s, contexto(hoja=None), lista, causa="REPROGRAMADO_DESTINATARIO", fotos=0)
    [e] = _eventos(s, lista.envio_id)
    assert "nota" not in e["payload"]
    assert _evidencias(s, lista.envio_id) == []


def _foto(clase: str = "FOTO") -> dict[str, Any]:
    return {"id": str(uuid.uuid4()), "clase": clase, "sha256": "a" * 64, "bytes": 2048}


@pytest.mark.parametrize(
    "cambio",
    [
        {"evidencias": [_foto() for _ in range(4)]},
        {"evidencias": [_foto("FIRMA")]},
        {"evidencias": [_foto()] * 2},
        {"bultos": []},
        {"causa": ""},
        {"causa": "X" * 41},
        {"nota": "n" * 501},
        {"ubicacion_falta": "SIN_POSICION"},  # con ubicacion también
        {"otra": 1},
    ],
    ids=[
        "cuatro-fotos",
        "firma",
        "foto-repetida",
        "sin-bultos",
        "causa-vacia",
        "causa-larga",
        "nota-larga",
        "dos-ubicaciones",
        "clave-extra",
    ],
)
def test_evidencia_y_payload_invalidos(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    cambio: dict[str, Any],
) -> None:
    lista = entrega_lista(bultos=1)
    i = item_novedad(lista)[0]
    i = item(tipo="NOVEDAD", payload={**i.payload, **cambio})
    assert _codigo(sesion_lucg, contexto(hoja=None), i) == "PAYLOAD_INVALIDO"


def test_bultos_repetidos_payload_invalido(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1)
    i = item_novedad(lista, bultos=[lista.bultos[0]] * 2)[0]
    assert _codigo(sesion_lucg, contexto(hoja=None), i) == "PAYLOAD_INVALIDO"


# --- ubicación (D-02: nunca rechaza) -----------------------------------------------------------------------


def test_ubicacion_invalida_se_acepta_sin_posicion(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    malo = {"lat": 200, "lon": -76.6, "precision_m": 10, "hora": datetime.now(UTC).isoformat()}
    novedad(s, contexto(hoja=None), lista, ubicacion=malo)
    [e] = _eventos(s, lista.envio_id)
    assert e["payload"]["ubicacion_falta"] == "SIN_POSICION" and "gps" not in e["payload"]
    assert (e["lat"], e["lon"]) == (None, None)


def test_ubicacion_falta_sin_permiso(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    novedad(s, contexto(hoja=None), lista, ubicacion=None, ubicacion_falta="SIN_PERMISO")
    [e] = _eventos(s, lista.envio_id)
    assert e["payload"]["ubicacion_falta"] == "SIN_PERMISO" and e["lat"] is None


# --- reenvío, ítem reutilizado y teléfono revocado (D-17) --------------------------------------------------


def test_reenvio_es_duplicado(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    i = item_novedad(lista)[0]
    primero = registrar_novedad(s, ctx, i)
    otra_vez = registrar_novedad(s, ctx, i)
    assert (otra_vez.resultado, otra_vez.hora_servidor) == ("duplicado", primero.hora_servidor)
    por_lote = _procesar(s, ctx, i)
    assert (por_lote.resultado, por_lote.motivo) == ("duplicado", None)
    assert len(_eventos(s, lista.envio_id)) == 2 and len(_evidencias(s, lista.envio_id)) == 1


def test_reenvio_tras_el_retorno_a_bodega_es_duplicado(
    sesion_lucg: Session,
    operacion: Actores,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """Pitfall 2: el previo se busca antes de validar; el bulto ya devuelto no vuelve el reenvío un
    rechazo."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    i = item_novedad(lista)[0]
    registrar_novedad(s, ctx, i)
    contexto_coordinador(s)
    retornar_bulto(s, operacion, lista.envio_id, lista.bultos[0])
    ctx = contexto(hoja=None)
    assert estado_bulto(s, lista.bultos[0])[0] == "DEVUELTO_BODEGA"
    assert registrar_novedad(s, ctx, i).resultado == "duplicado"


def test_reutilizado_mismo_id_con_otra_causa_u_otra_hora(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    b1, b2 = sorted(lista.bultos)
    i = item_novedad(lista, bultos=[b1])[0]
    registrar_novedad(s, ctx, i)
    otro_bulto = item_novedad(lista, bultos=[b2], id=i.id, hora=i.hora_dispositivo)[0]
    assert _codigo(s, ctx, otro_bulto) == "ITEM_REUTILIZADO"
    otra_hora = item_novedad(lista, bultos=[b1], id=i.id, hora=datetime(2026, 1, 1, tzinfo=UTC))[0]
    assert _codigo(s, ctx, otra_hora) == "ITEM_REUTILIZADO"
    assert estado_bulto(s, b2)[0] == "EN_RUTA"


def test_reutilizado_mismo_id_de_otro_tipo(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """El id de una ENTREGA ya aceptada usado por una NOVEDAD (mismo bulto y hora) → ITEM_REUTILIZADO."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    b1 = sorted(lista.bultos)[0]
    hora = datetime.now(UTC)
    entregada = entregar(s, ctx, lista, bultos=[b1], hora=hora)
    i = item_novedad(lista, bultos=[b1], id=entregada.entrega_id, hora=hora)[0]
    assert _codigo(s, ctx, i) == "ITEM_REUTILIZADO"


def test_reutilizado_carrera_evento_id_reutilizado(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lista = entrega_lista(bultos=1)

    def _reutilizado(*_a: object, **_k: object) -> None:
        raise EventoIdReutilizado(uuid.uuid4())

    monkeypatch.setattr(novedades, "registrar_evento", _reutilizado)
    assert _codigo(sesion_lucg, contexto(hoja=None), item_novedad(lista)[0]) == "ITEM_REUTILIZADO"


def test_reutilizado_foto_de_otra_novedad_deshace_los_eventos(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    b1, b2 = lista.bultos
    primera = novedad(s, ctx, lista, bultos=[b1])
    foto = primera.item.payload["evidencias"]
    out = _procesar(s, ctx, item_novedad(lista, bultos=[b2], evidencias=foto)[0])
    assert (out.resultado, out.motivo) == ("rechazado", "ITEM_REUTILIZADO")
    assert [e["bulto_id"] for e in _eventos(s, lista.envio_id)] == [b1]
    assert estado_bulto(s, b2)[0] == "EN_RUTA"


def test_revocado_bulto_asignado_despues(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """WR-01: el ASIGNADO (hora del servidor) es posterior a `revocado_en`."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    revocado_en = datetime.now(UTC) - timedelta(hours=1)
    ctx = contexto(hoja=None, revocado_en=revocado_en)
    hora = revocado_en - timedelta(minutes=5)
    assert _codigo(s, ctx, item_novedad(lista, hora=hora)[0]) == "TELEFONO_DESACTIVADO"
    assert _eventos(s, lista.envio_id) == []


def test_revocado_despues_del_asignado_anota_cada_evento(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None, revocado_en=datetime.now(UTC) + timedelta(minutes=1))
    novedad(s, ctx, lista)
    evs = _eventos(s, lista.envio_id)
    assert len(evs) == 2
    assert all(e["payload"]["_servidor"] == {"dispositivo_revocado": True} for e in evs)


def test_hora_futura_anotada(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    novedad(s, ctx, lista, hora=ctx.ahora + timedelta(hours=1))
    [e] = _eventos(s, lista.envio_id)
    assert e["payload"]["_servidor"] == {"hora_dispositivo_descartada": "FUTURA"}


# --- bultos que ya no están en la calle (Pitfall 1) --------------------------------------------------------


def test_retornado_devuelto_bodega_ya_en_bodega(
    sesion_lucg: Session,
    operacion: Actores,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    contexto_coordinador(s)
    retornar_bulto(s, operacion, lista.envio_id, lista.bultos[1])
    ctx = contexto(hoja=None)
    out = _procesar(s, ctx, item_novedad(lista)[0])
    assert (out.resultado, out.motivo) == ("rechazado", "YA_EN_BODEGA")
    assert _eventos(s, lista.envio_id) == [] and _evidencias(s, lista.envio_id) == []


def test_retornado_disponible_asignacion_ya_en_bodega(
    sesion_lucg: Session,
    operacion: Actores,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """Un bulto que volvió a bodega y quedó DISPONIBLE_ASIGNACION (custodia BODEGA) tampoco admite la
    novedad."""

    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    contexto_coordinador(s)
    retornar_bulto(s, operacion, lista.envio_id, lista.bultos[0])
    decision = {"decision": "REINTENTAR"}
    registrar_evento(
        s, de_usuario(operacion, TipoEvento.NOVEDAD_DECISION, envio_id=lista.envio_id, payload=decision)
    )
    ctx = contexto(hoja=None)
    assert estado_bulto(s, lista.bultos[0])[0] == "DISPONIBLE_ASIGNACION"
    assert _codigo(s, ctx, item_novedad(lista)[0]) == "YA_EN_BODEGA"


def test_bulto_entregado_ya_entregado(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    entregar(s, ctx, lista)
    assert _codigo(s, ctx, item_novedad(lista)[0]) == "YA_ENTREGADO"


def test_bulto_asignado_sin_recoger_sigue_en_bodega(
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
    contexto: Contexto,
) -> None:
    """ASIGNADO no mueve la custodia: el bulto que el repartidor no recogió sigue en bodega."""
    e = asignados(hoja_a, n=1)
    ctx = contexto(hoja=None)
    lista = EntregaLista(uuid.uuid4(), e.envio_id, e.bultos, hoja_a, ctx.actor)
    assert _codigo(sesion_lucg, ctx, item_novedad(lista)[0]) == "YA_EN_BODEGA"


def test_bulto_faltante_de_una_hoja_ajena_no_en_tu_hoja(
    sesion_lucg: Session,
    hoja_b: uuid.UUID,
    operacion: Actores,
    asignados: Asignados,
    en_poder: EnPoder,  # noqa: F811
    contexto: Contexto,
) -> None:
    """Sin custodia (FALTANTE de la hoja abierta de B): A no registra la novedad de un bulto de otra hoja."""

    s = sesion_lucg
    e = asignados(hoja_b, n=1)
    en_poder(hoja_b, e.bultos, "repartidor_b")
    contexto_coordinador(s)
    faltante = {"observacion": OBSERVACION_FALTANTE}
    registrar_evento(s, de_usuario(operacion, TipoEvento.FALTANTE, envio_id=e.envio_id, payload=faltante))
    ctx = contexto(hoja=None)
    lista = EntregaLista(uuid.uuid4(), e.envio_id, e.bultos, hoja_b, ctx.actor)
    assert _codigo(sesion_lucg, ctx, item_novedad(lista)[0]) == "NO_EN_TU_HOJA"


def test_bulto_de_otro_envio_no_encontrado(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1)
    otra = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    i = item_novedad(lista, bultos=[lista.bultos[0], otra.bultos[0]])[0]
    assert _codigo(sesion_lucg, ctx, i) == "BULTO_NO_ENCONTRADO"


# --- hoja cerrada (D-12) -----------------------------------------------------------------------------------


def test_cerrada_novedad_sobre_faltante_rechazada(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    hoja_cerrada: CerrarHoja,  # noqa: F811
) -> None:
    """Lo que sube después del regreso: HOJA_CERRADA, no TRANSICION_INVALIDA; y sin rastro."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    antes = item_novedad(lista, bultos=[lista.bultos[0]])[0]
    registrar_novedad(s, ctx, antes)
    hoja_cerrada(lista, list(lista.bultos))
    ctx = contexto(hoja=None)
    assert {estado_bulto(s, b)[0] for b in lista.bultos} == {"FALTANTE"}
    out = _procesar(s, ctx, item_novedad(lista, bultos=[lista.bultos[1]])[0])
    assert (out.resultado, out.motivo) == ("rechazado", "HOJA_CERRADA")
    assert len(_eventos(s, lista.envio_id)) == 1 and len(_evidencias(s, lista.envio_id)) == 1
    # El reenvío de la novedad aceptada antes del cierre sigue siendo duplicado (el previo va antes).
    assert registrar_novedad(s, ctx, antes).resultado == "duplicado"


def test_cerrada_entrega_sobre_faltante_rechazada(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    hoja_cerrada: CerrarHoja,  # noqa: F811
) -> None:
    """D-12 también en la ENTREGA: el bulto FALTANTE de la hoja cerrada → HOJA_CERRADA."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    hoja_cerrada(lista, list(lista.bultos))
    ctx = contexto(hoja=None)
    with pytest.raises(ErrorDominio) as exc:
        registrar_entrega(s, ctx, item(tipo="ENTREGA", payload=_payload_entrega(lista)))
    assert exc.value.codigo == "HOJA_CERRADA"


def _payload_entrega(lista: EntregaLista) -> dict[str, Any]:
    return {
        "envio_id": str(lista.envio_id),
        "bultos": [str(b) for b in lista.bultos],
        "receptor": {
            "tipo": "DESTINATARIO",
            "nombre": "Ana Pérez",
            "documento_tipo": "CC",
            "documento": "123456",
        },
        "evidencias": [_foto()],
        "ubicacion_falta": "SIN_PERMISO",
    }


def test_cerrada_faltante_lleva_la_observacion(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    hoja_cerrada: CerrarHoja,  # noqa: F811
) -> None:
    """El fixture deja el FALTANTE con su observación y la hoja CERRADA con el regreso."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    hoja_cerrada(lista, list(lista.bultos))
    [f] = _eventos(s, lista.envio_id, "FALTANTE")
    assert f["payload"]["observacion"] == OBSERVACION_FALTANTE
    estado = s.execute(
        text("select estado, regreso_en is not null from app.hojas_ruta where id = :h"), {"h": lista.hoja_id}
    ).one()
    assert tuple(estado) == ("CERRADA", True)


# --- subida de la foto (D-20 de 3.3) -----------------------------------------------------------------------


def test_evidencia_de_la_novedad_se_sube(
    api: TestClient,
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    telefono_registrado: Any,
    storage_falso: Any,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    hecha = novedad(s, contexto(hoja=None), lista)
    [(foto, datos)] = hecha.archivos.items()
    h = telefono_registrado("repartidor_a")
    r = api.post(
        f"/api/v1/evidencias/{foto}",
        files={"archivo": ("foto.jpg", datos, "image/jpeg")},
        headers={**h, "Idempotency-Key": str(foto)},
    )
    assert r.status_code == 200, r.text
    [ev] = _evidencias(s, lista.envio_id)
    assert ev["subida_en"] is not None and ev["entrega_id"] == hecha.novedad_id
