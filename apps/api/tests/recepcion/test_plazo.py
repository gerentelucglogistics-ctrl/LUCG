"""D-14: la primera RECEPCION_ESCANEO de un envío fija `fecha_limite`; las siguientes no la mueven.

Integración por la API de servicio de lecturas (no por la derivación pura): tres bultos del mismo envío
recibidos en días distintos.
"""

import uuid
from datetime import UTC, datetime, timedelta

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


def test_fecha_limite_de_la_primera_recepcion_con_tres_bultos_en_dias_distintos(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("PLAZO-1", 3))
    dia_1 = datetime.now(UTC).replace(hour=15, minute=0, second=0, microsecond=0) - timedelta(days=5)
    esperada = calcular_fecha_limite(dia_1, REGLAS_RELACION)
    assert esperada is not None

    fechas = []
    for dias in range(3):
        r = lecturas.recibir(
            sesion_lucg,
            principal=principal(usuario_bodega),
            relacion_id=rel.id,
            codigo="PLAZO-1",
            danado=None,
            hora_dispositivo=dia_1 + timedelta(days=dias),
        )
        assert r.resultado == "RECIBIDO"
        fechas.append(_fecha_limite(sesion_lucg, r.envio_id))

    assert fechas == [esperada] * 3
    # La segunda recepción, con su propio día, daría otro plazo: no se usa.
    assert calcular_fecha_limite(dia_1 + timedelta(days=1), REGLAS_RELACION) != esperada
