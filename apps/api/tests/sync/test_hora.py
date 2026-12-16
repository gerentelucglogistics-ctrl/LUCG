"""Hora absurda del teléfono (fase 3.2, D-15; ADR-030 §4; T-3.2-36).

Margen de 10 min: FUTURA si pasa de la hora del servidor + 10 min; ANTERIOR_A_ASIGNACION si es anterior en más
de 10 min al último ASIGNADO del bulto. La marca va en `payload._servidor`; la columna `hora_dispositivo`
conserva la del teléfono y el reenvío del mismo ítem sigue siendo `duplicado`.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.sync.tipos import MARGEN_HORA, custodia_repartidor, hora_absurda
from tests.sync.conftest import Asignados, Contexto, eventos_del_bulto, item


def _asignado_en(s: Session, bulto_id: uuid.UUID) -> datetime:
    hora: datetime = s.execute(
        text("select max(hora_servidor) from app.eventos where bulto_id = :b and tipo = 'ASIGNADO'"),
        {"b": bulto_id},
    ).scalar_one()
    return hora


def _marca(s: Session, bulto_id: uuid.UUID) -> str | None:
    [ev] = eventos_del_bulto(s, bulto_id)
    marca: str | None = (ev["payload"].get("_servidor") or {}).get("hora_dispositivo_descartada")
    return marca


def test_margen_de_diez_minutos() -> None:
    assert timedelta(minutes=10) == MARGEN_HORA


def test_hora_futura_se_marca_y_la_columna_conserva_la_del_telefono(
    sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    s = sesion_lucg
    e = asignados(hoja_a, n=1)
    ctx = contexto()
    futura = ctx.ahora + timedelta(minutes=11)
    i = item(e.bultos[0], hora=futura)
    assert custodia_repartidor(s, ctx, i).resultado == "aceptado"
    assert _marca(s, e.bultos[0]) == "FUTURA"
    [ev] = eventos_del_bulto(s, e.bultos[0])
    assert ev["hora_dispositivo"] == futura


def test_reenvio_posterior_de_hora_futura_sigue_siendo_duplicado(
    sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    """Si la columna dependiera del reloj del servidor, el reenvío ya no sería «futuro» y fallaría."""
    s = sesion_lucg
    e = asignados(hoja_a, n=1)
    ctx = contexto()
    i = item(e.bultos[0], hora=ctx.ahora + timedelta(minutes=11))
    custodia_repartidor(s, ctx, i)
    mas_tarde = contexto(ahora=ctx.ahora + timedelta(hours=1))
    assert custodia_repartidor(s, mas_tarde, i).resultado == "duplicado"
    assert len(eventos_del_bulto(s, e.bultos[0])) == 1


def test_hora_anterior_a_la_asignacion_se_marca(
    sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    s = sesion_lucg
    e = asignados(hoja_a, n=1)
    antes = _asignado_en(s, e.bultos[0]) - timedelta(minutes=11)
    assert custodia_repartidor(s, contexto(), item(e.bultos[0], hora=antes)).resultado == "aceptado"
    assert _marca(s, e.bultos[0]) == "ANTERIOR_A_ASIGNACION"


def test_dentro_del_margen_sin_marca(
    sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    s = sesion_lucg
    e = asignados(hoja_a, n=2)
    ctx = contexto()
    antes = _asignado_en(s, e.bultos[0]) - timedelta(minutes=9)
    custodia_repartidor(s, ctx, item(e.bultos[0], hora=antes))
    custodia_repartidor(s, ctx, item(e.bultos[1], hora=ctx.ahora + timedelta(minutes=9)))
    assert _marca(s, e.bultos[0]) is None
    assert _marca(s, e.bultos[1]) is None


def test_hora_absurda_sin_asignacion_previa(sesion_lucg: Session) -> None:
    """Un bulto sin ASIGNADO (no debería llegar aquí) solo se compara con la hora del servidor."""
    ahora = datetime.now(UTC)
    assert hora_absurda(sesion_lucg, ahora - timedelta(days=30), uuid.uuid4(), ahora) == {}
    assert hora_absurda(sesion_lucg, ahora + timedelta(minutes=11), uuid.uuid4(), ahora) == {
        "hora_dispositivo_descartada": "FUTURA"
    }


def test_hora_absurda_y_revocado_se_combinan(
    sesion_lucg: Session, hoja_a: uuid.UUID, asignados: Asignados, contexto: Contexto
) -> None:
    s = sesion_lucg
    e = asignados(hoja_a, n=1)
    ctx = contexto(revocado_en=datetime.now(UTC) + timedelta(hours=1))
    custodia_repartidor(s, ctx, item(e.bultos[0], hora=ctx.ahora + timedelta(minutes=30)))
    [ev] = eventos_del_bulto(s, e.bultos[0])
    assert ev["payload"]["_servidor"] == {
        "hora_dispositivo_descartada": "FUTURA",
        "dispositivo_revocado": True,
    }
