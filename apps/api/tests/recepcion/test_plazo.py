"""D-14: la primera RECEPCION_ESCANEO de un envío fija `fecha_limite`; las siguientes no la mueven.

D-06 de 2.3.1 (ME-03): el plazo se mide con la `hora_servidor` de esa primera recepción, no con el reloj del
PC de bodega; la `hora_dispositivo` de cada lectura se guarda tal cual en el evento (regla 7).

D-17 de 4.3 (ADR-037 §7): el calendario de festivos no mueve una `fecha_limite` ya guardada; solo una primera
llegada nueva la vuelve a fijar (ADR-024 punto 11).

Integración por la API de servicio de lecturas (no por la derivación pura): tres bultos del mismo envío
leídos con la hora del dispositivo en días distintos.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.modules.envios.estados import TipoEvento
from app.modules.envios.festivos import es_habil
from app.modules.envios.plazos import BOGOTA, calcular_fecha_limite
from app.modules.envios.servicio import registrar_evento
from app.modules.recepcion import lecturas
from tests.conftest import StorageFalso
from tests.envios.conftest import (
    ZONA_PURA,
    Actores,
    crear_actores,
    de_usuario,
    llevar_a_novedad,
    payload_bodega,
    retornar_bulto,
)
from tests.fabricas import crear_contrato, crear_cuenta, fijar_contexto, sesion_en, versionar_reglas
from tests.recepcion.conftest import REGLAS_RELACION, fila_csv, importar_relacion, principal

REGLAS_HABILES = {"plazo_dias": 2, "plazo_corte": "fin_de_dia", "plazo_habiles": True}
#: Lo que guardaba el calendario sin festivos para una llegada del viernes 4: el martes 8, hoy festivo.
FECHA_VIEJA = datetime(2026, 12, 8, 23, 59, tzinfo=BOGOTA)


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


# --- D-17 de 4.3: lo guardado no cambia ------------------------------------------------------------


@pytest.fixture
def sesion_admin(conexion: Connection) -> Iterator[Session]:
    """Sesión `lucg_api` sobre la transacción de la conexión de administración, que así puede sembrar una
    `fecha_limite` vieja dentro de la misma transacción de la prueba."""
    conexion.execute(text("set local role lucg_api"))
    with sesion_en(conexion) as s:
        fijar_contexto(s, "lucg", None, ["coordinador"])
        yield s


def _sembrar_fecha_vieja(s: Session, envio_id: uuid.UUID) -> None:
    s.execute(text("reset role"))
    s.execute(
        text("update app.envios set fecha_limite = :f where id = :e"), {"f": FECHA_VIEJA, "e": envio_id}
    )
    s.execute(text("set local role lucg_api"))
    assert _fecha_limite(s, envio_id) == FECHA_VIEJA


def _recibir_habiles(
    s: Session, actores: Actores, bultos: int
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, list[uuid.UUID]]:
    """(cuenta, relación, envío, bultos) de un envío recibido completo de una cuenta en días hábiles."""
    cuenta = crear_cuenta(s, tipo="DIRECTO")
    crear_contrato(s, cuenta, REGLAS_HABILES)
    rel = importar_relacion(s, actores["coordinador"], cuenta, fila_csv("PLAZO-D17", bultos))
    lecturas_hechas = [_recibir(s, actores, rel.id) for _ in range(bultos)]
    envio_id = lecturas_hechas[0][0]
    _sembrar_fecha_vieja(s, envio_id)
    # `recibir` deja el usuario de bodega en la sesión; los eventos que siguen son de otros actores.
    fijar_contexto(s, "lucg", None, ["coordinador"])
    return cuenta, rel.id, envio_id, [bulto for _, bulto in lecturas_hechas]


def _recibir(s: Session, actores: Actores, relacion_id: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    r = lecturas.recibir(
        s,
        principal=principal(actores["bodega"]),
        relacion_id=relacion_id,
        codigo="PLAZO-D17",
        danado=None,
        hora_dispositivo=datetime.now(UTC),
    )
    assert r.resultado == "RECIBIDO"
    assert r.envio_id is not None and r.bulto_id is not None
    return r.envio_id, r.bulto_id


def _deshacer(s: Session, actores: Actores, relacion_id: uuid.UUID, bulto_id: uuid.UUID) -> None:
    lecturas.anular_lectura(
        s,
        principal=principal(actores["coordinador"], "coordinador"),
        relacion_id=relacion_id,
        bulto_id=bulto_id,
        motivo="prueba",
    )


def test_fecha_guardada_no_cambia_con_la_operacion_ni_con_un_contrato_nuevo(
    sesion_admin: Session, storage_falso: StorageFalso
) -> None:
    s = sesion_admin
    actores = crear_actores(s)
    cuenta, _, envio_id, _ = _recibir_habiles(s, actores, 1)

    llevar_a_novedad(s, actores, envio_id)  # clasificado, asignado, en poder del repartidor y novedad
    retornar_bulto(s, actores, envio_id, None)
    estado = s.execute(
        text("select estado_operativo::text from app.envios where id = :e"), {"e": envio_id}
    ).scalar_one()
    assert estado == "DEVUELTO_BODEGA"
    assert _fecha_limite(s, envio_id) == FECHA_VIEJA

    versionar_reglas(s, cuenta, {"plazo_dias": 9})
    bloqueo = de_usuario(
        actores,
        TipoEvento.BLOQUEADO,
        envio_id=envio_id,
        payload=payload_bodega(TipoEvento.BLOQUEADO, ZONA_PURA),
    )
    registrar_evento(s, bloqueo)  # un evento más, ya con el contrato nuevo vigente
    assert _fecha_limite(s, envio_id) == FECHA_VIEJA


def test_deshacer_una_de_varias_lecturas_no_mueve_la_fecha(
    sesion_admin: Session, storage_falso: StorageFalso
) -> None:
    s = sesion_admin
    actores = crear_actores(s)
    _, relacion_id, envio_id, bultos = _recibir_habiles(s, actores, 2)

    _deshacer(s, actores, relacion_id, bultos[0])
    _recibir(s, actores, relacion_id)

    assert _fecha_limite(s, envio_id) == FECHA_VIEJA


def test_deshacer_todas_las_lecturas_fija_la_fecha_con_el_calendario_nuevo(
    sesion_admin: Session, storage_falso: StorageFalso
) -> None:
    s = sesion_admin
    actores = crear_actores(s)
    _, relacion_id, envio_id, bultos = _recibir_habiles(s, actores, 2)

    for bulto_id in bultos:
        _deshacer(s, actores, relacion_id, bulto_id)
    _recibir(s, actores, relacion_id)

    nueva_llegada = _horas_de_recepcion(s, envio_id)[-1][0]
    fecha = _fecha_limite(s, envio_id)
    assert fecha != FECHA_VIEJA
    assert fecha == calcular_fecha_limite(nueva_llegada, REGLAS_HABILES)
    assert es_habil(fecha.astimezone(BOGOTA).date())
