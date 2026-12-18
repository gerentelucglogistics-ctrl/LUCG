"""CUSTODIA_REPARTIDOR desde la cola del teléfono (fase 3.2, D-12, D-13; ADR-030 §3; T-3.2-33, -34, -39).

Se llama al manejador directo con un `ContextoLote` de prueba: un rechazo es un `ErrorDominio` cuyo `codigo`
es el motivo (el servicio del lote lo convierte en `rechazado` dentro del SAVEPOINT del ítem).
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.entregas.servicio import iniciar_ruta, registrar_entrega
from app.modules.envios.errores import EventoIdReutilizado
from app.modules.hojas_ruta.comun import NAMESPACE_SYNC, hoja_sin_candado
from app.modules.novedades.servicio import registrar_novedad, reprogramar
from app.modules.sync import tipos
from app.modules.sync.tipos import MANEJADORES, ContextoLote, custodia_repartidor
from tests.fabricas_rutas import ActoresRutas
from tests.sync.conftest import DISPOSITIVO, Asignados, Contexto, estado_bulto, eventos_del_bulto, item


def _codigo(s: Session, ctx: ContextoLote, i: object) -> str:
    with pytest.raises(ErrorDominio) as exc:
        custodia_repartidor(s, ctx, i)  # type: ignore[arg-type]
    return exc.value.codigo


def test_registro_de_tipos() -> None:
    assert set(MANEJADORES) == {"CUSTODIA_REPARTIDOR", "RUTA_INICIADA", "ENTREGA", "NOVEDAD", "REPROGRAMADO"}
    assert MANEJADORES["CUSTODIA_REPARTIDOR"] is custodia_repartidor
    assert MANEJADORES["RUTA_INICIADA"] is iniciar_ruta
    assert MANEJADORES["ENTREGA"] is registrar_entrega
    assert MANEJADORES["NOVEDAD"] is registrar_novedad
    assert MANEJADORES["REPROGRAMADO"] is reprogramar


def test_aceptado_registra_custodia_del_repartidor(
    sesion_lucg: Session, actores: ActoresRutas, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    s = sesion_lucg
    e = asignados(hoja_a)
    ctx = contexto()
    i = item(e.bultos[0])
    out = custodia_repartidor(s, ctx, i)
    assert out.resultado == "aceptado" and out.motivo is None and out.hora_servidor is not None
    assert out.id == i.id
    [ev] = eventos_del_bulto(s, e.bultos[0])
    usuario = actores.repartidor_a.usuario_id
    assert ev["id"] == uuid.uuid5(NAMESPACE_SYNC, f"{usuario}:{i.id}")
    assert ev["actor_id"] == usuario
    assert ev["dispositivo_id"] == DISPOSITIVO
    assert ev["hora_dispositivo"] == i.hora_dispositivo  # la del teléfono (regla 7)
    h = hoja_sin_candado(s, hoja_a)
    assert ev["payload"]["hoja_ruta_id"] == str(h.id)
    assert ev["payload"]["vehiculo_id"] == str(h.vehiculo_id)
    assert "_servidor" not in ev["payload"]  # hora creíble y teléfono activo: sin anotaciones
    assert estado_bulto(s, e.bultos[0]) == ("EN_PODER_REPARTIDOR", usuario)


def test_reenvio_del_mismo_item_es_duplicado_aunque_el_bulto_avance(
    sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    """T-3.2-33: el mismo ítem (en otro lote) no escribe otra vez; se responde con la hora del primero."""
    s = sesion_lucg
    e = asignados(hoja_a)
    ctx = contexto()
    i = item(e.bultos[0])
    primero = custodia_repartidor(s, ctx, i)
    otra_vez = custodia_repartidor(s, ctx, i)
    assert otra_vez.resultado == "duplicado"
    assert otra_vez.hora_servidor == primero.hora_servidor
    assert len(eventos_del_bulto(s, e.bultos[0])) == 1


def test_ya_en_poder_del_mismo_repartidor_es_duplicado(
    sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    """A4: lo recibió en línea (u otra cola suya); este ítem no tiene nada que corregir."""
    s = sesion_lucg
    e = asignados(hoja_a)
    ctx = contexto()
    custodia_repartidor(s, ctx, item(e.bultos[0]))
    out = custodia_repartidor(s, ctx, item(e.bultos[0]))  # otro ítem, mismo bulto
    assert out.resultado == "duplicado" and out.hora_servidor is None
    assert len(eventos_del_bulto(s, e.bultos[0])) == 1


def test_en_poder_de_otro_repartidor_lo_tiene_otro(
    sesion_lucg: Session, hoja_b: uuid.UUID, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    s = sesion_lucg
    e = asignados(hoja_b)
    assert custodia_repartidor(s, contexto("repartidor_b"), item(e.bultos[0])).resultado == "aceptado"
    assert _codigo(s, contexto("repartidor_a"), item(e.bultos[0])) == "LO_TIENE_OTRO"
    assert len(eventos_del_bulto(s, e.bultos[0])) == 1


def test_bulto_de_otra_hoja_o_sin_asignar_no_en_tu_hoja(
    sesion_lucg: Session, hoja_a: uuid.UUID, hoja_b: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    """T-3.2-34: el servidor no confía en el `bulto_id` del teléfono."""
    s = sesion_lucg
    de_b = asignados(hoja_b, n=1)
    libre = asignados(None, n=1)
    ctx = contexto()
    assert _codigo(s, ctx, item(de_b.bultos[0])) == "NO_EN_TU_HOJA"
    assert _codigo(s, ctx, item(libre.bultos[0])) == "NO_EN_TU_HOJA"
    assert eventos_del_bulto(s, de_b.bultos[0]) == eventos_del_bulto(s, libre.bultos[0]) == []


def test_sin_hoja_hoy(
    sesion_lucg: Session, hoja_b: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    s = sesion_lucg
    e = asignados(hoja_b, n=1)
    ctx = contexto("repartidor_a")
    assert ctx.hoja is None
    assert _codigo(s, ctx, item(e.bultos[0])) == "SIN_HOJA"


def test_bulto_inexistente(sesion_lucg: Session, hoja_a: uuid.UUID, contexto: Contexto) -> None:
    assert _codigo(sesion_lucg, contexto(), item(uuid.uuid4())) == "BULTO_NO_ENCONTRADO"


def test_hoja_de_otro_dia_hoja_invalida(
    sesion_lucg: Session, hoja_ayer_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    """WR-05: escaneó a las 23:50 y sincroniza a las 00:10; no se recibe en la hoja de otro día."""
    s = sesion_lucg
    e = asignados(hoja_ayer_a, n=1)
    ctx = contexto(hoja=hoja_sin_candado(s, hoja_ayer_a))
    assert _codigo(s, ctx, item(e.bultos[0])) == "HOJA_INVALIDA"


def test_mismo_item_con_otro_contenido_item_reutilizado(
    sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    """T-3.2-39: el id del ítem ya se usó con otro bulto o con otra hora."""
    s = sesion_lucg
    e = asignados(hoja_a, n=2)
    ctx = contexto()
    i = item(e.bultos[0])
    custodia_repartidor(s, ctx, i)
    otro_bulto = item(e.bultos[1], id=i.id, hora=i.hora_dispositivo)
    otra_hora = item(e.bultos[0], id=i.id, hora=datetime(2026, 1, 1, tzinfo=UTC))
    assert _codigo(s, ctx, otro_bulto) == "ITEM_REUTILIZADO"
    assert _codigo(s, ctx, otra_hora) == "ITEM_REUTILIZADO"
    assert eventos_del_bulto(s, e.bultos[1]) == []


def test_evento_id_reutilizado_de_registrar_evento_es_item_reutilizado(
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
    contexto: Contexto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Carrera: el id apareció entre la comprobación temprana y el registro con otro contenido."""
    e = asignados(hoja_a, n=1)

    def _reutilizado(*_a: object, **_k: object) -> None:
        raise EventoIdReutilizado(uuid.uuid4())

    monkeypatch.setattr(tipos, "recibir_bulto", _reutilizado)
    assert _codigo(sesion_lucg, contexto(), item(e.bultos[0])) == "ITEM_REUTILIZADO"


@pytest.mark.parametrize(
    "payload",
    [
        {"leido_por": "camara"},  # sin bulto_id
        {"bulto_id": "no-es-uuid", "leido_por": "camara"},
        {"bulto_id": str(uuid.uuid4()), "leido_por": "nfc"},
        {"bulto_id": str(uuid.uuid4()), "leido_por": "teclado", "hoja_ruta_id": str(uuid.uuid4())},
        {"bulto_id": str(uuid.uuid4()), "leido_por": "camara", "codigo_leido": "x" * 201},
    ],
    ids=["sin-bulto", "bulto-invalido", "leido-por", "clave-extra", "codigo-largo"],
)
def test_payload_invalido(
    sesion_lucg: Session, hoja_a: uuid.UUID, contexto: Contexto, payload: dict[str, str]
) -> None:
    assert _codigo(sesion_lucg, contexto(), item(payload=payload)) == "PAYLOAD_INVALIDO"


def test_teclado_y_codigo_leido_se_aceptan(
    sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    e = asignados(hoja_a, n=1)
    payload = {"bulto_id": str(e.bultos[0]), "leido_por": "teclado", "codigo_leido": "P123-1"}
    assert custodia_repartidor(sesion_lucg, contexto(), item(payload=payload)).resultado == "aceptado"


def test_telefono_revocado_anota_dispositivo_revocado(
    sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    s = sesion_lucg
    e = asignados(hoja_a, n=1)
    # Revocado después del ASIGNADO (con holgura frente al reloj de la base).
    ctx = contexto(revocado_en=datetime.now(UTC) + timedelta(minutes=1))
    assert custodia_repartidor(s, ctx, item(e.bultos[0])).resultado == "aceptado"
    [ev] = eventos_del_bulto(s, e.bultos[0])
    assert ev["payload"]["_servidor"] == {"dispositivo_revocado": True}


def test_telefono_revocado_rechaza_bulto_asignado_despues_de_revocar(
    sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    """WR-01: el ASIGNADO (hora del servidor) es posterior a `revocado_en`; la hora del teléfono no
    importa."""
    s = sesion_lucg
    e = asignados(hoja_a, n=1)
    ctx = contexto(revocado_en=datetime.now(UTC) - timedelta(hours=1))
    hora = ctx.revocado_en - timedelta(minutes=5)  # type: ignore[operator]
    assert _codigo(s, ctx, item(e.bultos[0], hora=hora)) == "TELEFONO_DESACTIVADO"
    assert eventos_del_bulto(s, e.bultos[0]) == []
    assert estado_bulto(s, e.bultos[0])[0] == "ASIGNADO"
