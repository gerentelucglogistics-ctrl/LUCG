"""RUTA_INICIADA desde la cola del teléfono (fase 3.3; D-01, D-02, D-19, D-22; ADR-031 §1; T-3.3-25..29).

Se llama al manejador directo con un `ContextoLote` (un rechazo es un `ErrorDominio` cuyo `codigo` es el
motivo) y una vez por `sync.servicio._procesar`, para que actúe el SAVEPOINT del ítem.
"""

import uuid
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.entregas import servicio as entregas
from app.modules.entregas.servicio import iniciar_ruta
from app.modules.envios import servicio as envios
from app.modules.envios.errores import EventoIdReutilizado
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.comun import NAMESPACE_SYNC, hoja_sin_candado
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.novedades.servicio import reprogramar
from app.modules.sync.comun import ContextoLote
from app.modules.sync.esquemas import ItemSyncIn
from app.modules.sync.servicio import _procesar
from tests.entregas.conftest import (  # noqa: F401 (fixtures de pytest)
    EnPoder,
    FabricaEntrega,
    Salida,
    asignar,
    en_poder,
    entrega_lista,
    entregar,
    registrar_salida,
)
from tests.envios.conftest import Actores
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.novedades.conftest import novedad
from tests.sync.conftest import DISPOSITIVO, Asignados, Contexto, estado_bulto, item

E = TipoEvento.RUTA_INICIADA.value
Listo = tuple[list[uuid.UUID], ContextoLote]


def _item(bulto_id: uuid.UUID | None = None, **kw: Any) -> ItemSyncIn:
    kw.setdefault("payload", {"bulto_id": str(bulto_id)})
    return item(tipo=E, **kw)


def _codigo(s: Session, ctx: ContextoLote, i: ItemSyncIn) -> str:
    with pytest.raises(ErrorDominio) as exc:
        iniciar_ruta(s, ctx, i)
    return exc.value.codigo


_ENVIO = text("select envio_id from app.bultos where id = :b")


def _rutas(s: Session, bulto_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select id, actor_id, dispositivo_id, hora_dispositivo, payload from app.eventos"
            " where bulto_id = :b and tipo = 'RUTA_INICIADA' order by hora_servidor, id"
        ),
        {"b": bulto_id},
    )
    return [dict(f) for f in filas.mappings()]


@pytest.fixture
def listo(
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
    en_poder: EnPoder,  # noqa: F811
    registrar_salida: Salida,  # noqa: F811
    contexto: Contexto,
) -> Listo:
    """Dos bultos EN_PODER_REPARTIDOR de A en su hoja de hoy ya EN_CURSO, y el contexto de A."""
    e = asignados(hoja_a, n=2)
    en_poder(hoja_a, e.bultos)
    registrar_salida(hoja_a)
    return e.bultos, contexto()


def test_aceptado_inicia_la_ruta_con_la_hoja_vigente(
    sesion_lucg: Session,
    actores: ActoresRutas,
    hoja_a: uuid.UUID,
    listo: Listo,
) -> None:
    s = sesion_lucg
    bultos, ctx = listo
    i = _item(bultos[0])
    out = iniciar_ruta(s, ctx, i)
    assert out.id == i.id and out.resultado == "aceptado" and out.motivo is None
    assert out.hora_servidor is not None
    [ev] = _rutas(s, bultos[0])
    usuario = actores.repartidor_a.usuario_id
    assert ev["id"] == uuid.uuid5(NAMESPACE_SYNC, f"{usuario}:{i.id}")
    assert ev["actor_id"] == usuario
    assert ev["dispositivo_id"] == DISPOSITIVO
    assert ev["hora_dispositivo"] == i.hora_dispositivo  # la del teléfono (regla 7)
    h = hoja_sin_candado(s, hoja_a)
    assert ev["payload"] == {"hoja_ruta_id": str(h.id), "vehiculo_id": str(h.vehiculo_id)}
    assert estado_bulto(s, bultos[0]) == ("EN_RUTA", usuario)
    assert estado_bulto(s, bultos[1])[0] == "EN_PODER_REPARTIDOR"  # un ítem por bulto


def test_reenvio_es_duplicado_aunque_el_bulto_se_haya_entregado(
    sesion_lucg: Session, hoja_a: uuid.UUID, listo: Listo
) -> None:
    """T-3.3-26: el mismo ítem en otro lote no escribe otra vez y responde con la hora del primero."""
    s = sesion_lucg
    bultos, ctx = listo
    i = _item(bultos[0])
    primero = iniciar_ruta(s, ctx, i)
    h = hoja_sin_candado(s, hoja_a)
    registrar_evento(
        s,
        EventoNuevo(
            id=uuid.uuid4(),
            envio_id=s.execute(
                text("select envio_id from app.bultos where id = :b"), {"b": bultos[0]}
            ).scalar_one(),
            bulto_id=bultos[0],
            tipo=TipoEvento.INTENTO_EXITOSO,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=ctx.actor,
            payload={"hoja_ruta_id": str(h.id), "vehiculo_id": str(h.vehiculo_id)},
        ),
    )
    assert estado_bulto(s, bultos[0])[0] == "ENTREGADO"
    otra_vez = iniciar_ruta(s, ctx, i)
    assert (otra_vez.resultado, otra_vez.hora_servidor) == ("duplicado", primero.hora_servidor)
    assert len(_rutas(s, bultos[0])) == 1


def test_mismo_id_con_otro_bulto_u_otra_hora_item_reutilizado(sesion_lucg: Session, listo: Listo) -> None:
    s = sesion_lucg
    bultos, ctx = listo
    i = _item(bultos[0])
    iniciar_ruta(s, ctx, i)
    assert _codigo(s, ctx, _item(bultos[1], id=i.id, hora=i.hora_dispositivo)) == "ITEM_REUTILIZADO"
    assert (
        _codigo(s, ctx, _item(bultos[0], id=i.id, hora=datetime(2026, 1, 1, tzinfo=UTC)))
        == "ITEM_REUTILIZADO"
    )
    assert _rutas(s, bultos[1]) == []


def test_recarga_con_otro_item_es_duplicado_sin_evento(sesion_lucg: Session, listo: Listo) -> None:
    """D-01: la recarga vuelve a tocar «Iniciar ruta»; solo los bultos nuevos se inician."""
    s = sesion_lucg
    bultos, ctx = listo
    iniciar_ruta(s, ctx, _item(bultos[0]))
    out = iniciar_ruta(s, ctx, _item(bultos[0]))
    assert out.resultado == "duplicado" and out.hora_servidor is None
    assert len(_rutas(s, bultos[0])) == 1


def test_fabrica_entrega_lista_deja_los_bultos_en_ruta(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=3)
    assert [estado_bulto(s, b) for b in lista.bultos] == [("EN_RUTA", lista.actor)] * 3
    assert iniciar_ruta(s, contexto(), _item(lista.bultos[2])).resultado == "duplicado"


def test_hoja_abierta_hoja_sin_salida(
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
    en_poder: EnPoder,  # noqa: F811
) -> None:
    """D-02: sin la salida que registra bodega no se inicia ruta."""
    s = sesion_lucg
    e = asignados(hoja_a, n=1)
    ctx = en_poder(hoja_a, e.bultos)
    assert _codigo(s, ctx, _item(e.bultos[0])) == "HOJA_SIN_SALIDA"
    assert _rutas(s, e.bultos[0]) == []
    assert estado_bulto(s, e.bultos[0])[0] == "EN_PODER_REPARTIDOR"


def test_bulto_de_otro_repartidor_lo_tiene_otro(
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
    asignados: Asignados,
    en_poder: EnPoder,  # noqa: F811
    registrar_salida: Salida,  # noqa: F811
    contexto: Contexto,
) -> None:
    """T-3.3-25: el bulto está en poder de B (en su hoja EN_CURSO); A no lo inicia."""
    s = sesion_lucg
    e = asignados(hoja_b, n=1)
    en_poder(hoja_b, e.bultos, "repartidor_b")
    registrar_salida(hoja_b)
    assert _codigo(s, contexto("repartidor_a"), _item(e.bultos[0])) == "LO_TIENE_OTRO"
    iniciar_ruta(s, contexto("repartidor_b"), _item(e.bultos[0]))
    assert _codigo(s, contexto("repartidor_a"), _item(e.bultos[0])) == "LO_TIENE_OTRO"  # también EN_RUTA
    assert len(_rutas(s, e.bultos[0])) == 1


def test_asignado_a_otra_hoja_o_sin_hoja_no_en_tu_hoja(
    sesion_lucg: Session, hoja_a: uuid.UUID, hoja_b: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    s = sesion_lucg
    de_b = asignados(hoja_b, n=1)
    libre = asignados(None, n=1)
    ctx = contexto()
    assert _codigo(s, ctx, _item(de_b.bultos[0])) == "NO_EN_TU_HOJA"
    assert _codigo(s, ctx, _item(libre.bultos[0])) == "NO_EN_TU_HOJA"
    assert _rutas(s, de_b.bultos[0]) == _rutas(s, libre.bultos[0]) == []


def test_bulto_inexistente(sesion_lucg: Session, hoja_a: uuid.UUID, contexto: Contexto) -> None:
    assert _codigo(sesion_lucg, contexto(), _item(uuid.uuid4())) == "BULTO_NO_ENCONTRADO"


@pytest.mark.parametrize(
    "payload",
    [{}, {"bulto_id": "no-es-uuid"}, {"bulto_id": str(uuid.uuid4()), "hoja_ruta_id": str(uuid.uuid4())}],
    ids=["sin-bulto", "bulto-invalido", "clave-extra"],
)
def test_payload_invalido(sesion_lucg: Session, contexto: Contexto, payload: dict[str, str]) -> None:
    assert _codigo(sesion_lucg, contexto(), _item(payload=payload)) == "PAYLOAD_INVALIDO"


class _Ayer(datetime):
    """Reloj del servicio de eventos un día atrás: la asignación y la recepción ocurrieron «ayer»."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> "_Ayer":
        hora = datetime.now(tz) - timedelta(days=1)
        return cls.fromtimestamp(hora.timestamp(), tz)


def test_hoja_en_curso_de_ayer_se_acepta(
    sesion_lucg: Session,
    actores: ActoresRutas,
    operacion: Actores,
    asignados: Asignados,
    en_poder: EnPoder,  # noqa: F811
    contexto: Contexto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-22: la ruta que salió ayer y no se ha cerrado sigue valiendo hoy (no se exige la hoja de hoy)."""
    s = sesion_lucg
    hoja = crear_hoja(
        s,
        repartidor_id=actores.repartidor_a.repartidor_id,
        vehiculo_id=actores.vehiculo_a,
        fecha=hoy_bogota() - timedelta(days=1),
        estado="EN_CURSO",
    )
    e = asignados(None, n=1)
    with monkeypatch.context() as m:
        m.setattr(envios, "datetime", _Ayer)
        asignar(s, operacion, hoja, e.envio_id, e.bultos)
        en_poder(hoja, e.bultos)
    ctx = contexto()
    assert ctx.hoja is None  # no tiene hoja de hoy
    assert iniciar_ruta(s, ctx, _item(e.bultos[0])).resultado == "aceptado"
    [ev] = _rutas(s, e.bultos[0])
    assert ev["payload"]["hoja_ruta_id"] == str(hoja)


def test_telefono_revocado_rechaza_bulto_asignado_despues(
    sesion_lucg: Session, listo: Listo, contexto: Contexto
) -> None:
    """T-3.3-27 (WR-01): el ASIGNADO (hora del servidor) es posterior a `revocado_en`."""
    s = sesion_lucg
    bultos, _ = listo
    ctx = contexto(revocado_en=datetime.now(UTC) - timedelta(hours=1))
    hora = ctx.revocado_en - timedelta(minutes=5)  # type: ignore[operator]
    assert _codigo(s, ctx, _item(bultos[0], hora=hora)) == "TELEFONO_DESACTIVADO"
    assert _rutas(s, bultos[0]) == []


def test_telefono_revocado_despues_del_asignado_anota(
    sesion_lucg: Session, listo: Listo, contexto: Contexto
) -> None:
    s = sesion_lucg
    bultos, _ = listo
    ctx = contexto(revocado_en=datetime.now(UTC) + timedelta(minutes=1))
    assert iniciar_ruta(s, ctx, _item(bultos[0])).resultado == "aceptado"
    [ev] = _rutas(s, bultos[0])
    assert ev["payload"]["_servidor"] == {"dispositivo_revocado": True}


def test_hora_futura_se_anota(sesion_lucg: Session, listo: Listo) -> None:
    """D-15: la columna guarda la hora del teléfono y la marca va en `_servidor`."""
    s = sesion_lucg
    bultos, ctx = listo
    i = _item(bultos[0], hora=ctx.ahora + timedelta(hours=1))
    assert iniciar_ruta(s, ctx, i).resultado == "aceptado"
    [ev] = _rutas(s, bultos[0])
    assert ev["payload"]["_servidor"] == {"hora_dispositivo_descartada": "FUTURA"}
    assert ev["hora_dispositivo"] == i.hora_dispositivo


def test_evento_id_reutilizado_es_item_reutilizado(
    sesion_lucg: Session, listo: Listo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Carrera: el id apareció entre la búsqueda del evento previo y el registro, con otro contenido."""
    bultos, ctx = listo

    def _reutilizado(*_a: object, **_k: object) -> None:
        raise EventoIdReutilizado(uuid.uuid4())

    monkeypatch.setattr(entregas, "registrar_evento", _reutilizado)
    assert _codigo(sesion_lucg, ctx, _item(bultos[0])) == "ITEM_REUTILIZADO"


def test_hoja_cambiada_antes_del_candado_usa_la_vigente(
    sesion_lucg: Session,
    hoja_b: uuid.UUID,
    listo: Listo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pitfall 8: la lectura sin candado vio otra hoja (asignación o transferencia en curso); con el envío ya
    bloqueado se toma la hoja vigente."""
    s = sesion_lucg
    bultos, ctx = listo
    vieja = text("select cast(:otra as uuid) from app.bultos where id = :b").bindparams(otra=hoja_b)
    monkeypatch.setattr(entregas, "_HOJA_DEL_BULTO", vieja)
    assert iniciar_ruta(s, ctx, _item(bultos[0])).resultado == "aceptado"
    [ev] = _rutas(s, bultos[0])
    assert ev["payload"]["hoja_ruta_id"] != str(hoja_b)


def test_por_procesar_rechazo_no_deja_rastro_y_aceptado_queda(
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
    listo: Listo,
    contexto: Contexto,
) -> None:
    """El SAVEPOINT del ítem: un rechazo es `rechazado` con su motivo y no deshace el aceptado."""
    s = sesion_lucg
    bultos, ctx = listo
    otro = asignados(None, n=1)
    ctx = contexto()
    ok = _procesar(s, ctx, _item(bultos[0]))
    malo = _procesar(s, ctx, _item(otro.bultos[0]))
    assert (ok.resultado, ok.motivo) == ("aceptado", None)
    assert (malo.resultado, malo.motivo) == ("rechazado", "NO_EN_TU_HOJA")
    assert len(_rutas(s, bultos[0])) == 1 and _rutas(s, otro.bultos[0]) == []


# --- reintento de un bulto REPROGRAMADO (D-03 de 3.4) ------------------------------------------------------


def test_reprogramado_vuelve_a_en_ruta_y_admite_novedad_o_entrega(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """REPROGRAMADO · RUTA_INICIADA → EN_RUTA: la app encola la RUTA_INICIADA antes de volver a intentar el
    mismo día; después se aceptan otra novedad o la entrega."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    b1, b2 = lista.bultos
    novedad(s, ctx, lista)
    rep = ItemSyncIn(
        id=uuid.uuid4(),
        tipo="REPROGRAMADO",
        hora_dispositivo=datetime.now(UTC),
        payload={"envio_id": str(lista.envio_id), "bultos": [str(b1), str(b2)]},
    )
    assert reprogramar(s, ctx, rep).resultado == "aceptado"
    for b in lista.bultos:
        assert estado_bulto(s, b)[0] == "REPROGRAMADO"
        assert iniciar_ruta(s, ctx, _item(b)).resultado == "aceptado"
        assert estado_bulto(s, b) == ("EN_RUTA", ctx.actor)
    novedad(s, ctx, lista, bultos=[b1])
    assert estado_bulto(s, b1)[0] == "CON_NOVEDAD"
    entregar(s, ctx, lista, bultos=[b2])
    assert estado_bulto(s, b2)[0] == "ENTREGADO"
