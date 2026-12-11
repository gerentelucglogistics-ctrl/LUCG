"""D-14: la primera RECEPCION_ESCANEO de un envío fija `fecha_limite`; las siguientes no la mueven.

D-06 de 2.3.1 (ME-03): el plazo se mide con la `hora_servidor` de esa primera recepción, no con el reloj del
PC de bodega; la `hora_dispositivo` de cada lectura se guarda tal cual en el evento (regla 7).

Integración por la API de servicio de lecturas (no por la derivación pura): tres bultos del mismo envío
leídos con la hora del dispositivo en días distintos.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.plazos import calcular_fecha_limite
from app.modules.recepcion import lecturas
from tests.conftest import StorageFalso
from tests.recepcion.conftest import REGLAS_RELACION, fila_csv, importar_relacion, principal


def _fecha_limite(s: Session, envio_id: uuid.UUID | None) -> datetime:
    fecha: datetime = s.execute(
        text("select fecha_limite from app.envios where id = :e"), {"e": envio_id}
    ).scalar_one()
    return fecha


def _horas_de_recepcion(s: Session, envio_id: uuid.UUID | None) -> list[tuple[datetime, datetime]]:
    """(hora_servidor, hora_dispositivo) de cada RECEPCION_ESCANEO del envío, en el orden de la derivación."""
    sql = (
        "select hora_servidor, hora_dispositivo from app.eventos"
        " where envio_id = :e and tipo = 'RECEPCION_ESCANEO' order by hora_servidor, id"
    )
    return [(f.hora_servidor, f.hora_dispositivo) for f in s.execute(text(sql), {"e": envio_id})]


@pytest.mark.parametrize("desfase_dias", [-5, 90], ids=["reloj_atrasado", "reloj_adelantado"])
def test_fecha_limite_de_la_primera_recepcion_con_tres_bultos_en_dias_distintos(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
    desfase_dias: int,
) -> None:
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("PLAZO-1", 3))
    hoy_15 = datetime.now(UTC).replace(hour=15, minute=0, second=0, microsecond=0)
    dia_1 = hoy_15 + timedelta(days=desfase_dias)
    enviadas = [dia_1 + timedelta(days=dias) for dias in range(3)]

    fechas = []
    envio_id = None
    for hora_dispositivo in enviadas:
        r = lecturas.recibir(
            sesion_lucg,
            principal=principal(usuario_bodega),
            relacion_id=rel.id,
            codigo="PLAZO-1",
            danado=None,
            hora_dispositivo=hora_dispositivo,
        )
        assert r.resultado == "RECIBIDO"
        envio_id = r.envio_id
        fechas.append(_fecha_limite(sesion_lucg, envio_id))

    horas = _horas_de_recepcion(sesion_lucg, envio_id)
    esperada = calcular_fecha_limite(horas[0][0], REGLAS_RELACION)
    assert esperada is not None
    assert fechas == [esperada] * 3
    # Regla 7: cada evento guarda la hora que envió el dispositivo, aunque no fije el plazo.
    assert sorted(dispositivo for _, dispositivo in horas) == enviadas
    # Con la hora del dispositivo el plazo sería otro: no se usa.
    assert calcular_fecha_limite(dia_1, REGLAS_RELACION) != esperada
