"""Fixtures de reportes (fase 4.2, ADR-036). Las usan los planes 06 a 16.

Las de `tests/devoluciones/conftest.py` (sesión que se revierte sobre `postgres` con SET ROLE `lucg_api`,
actores, cliente HTTP) más:

- `DIA` y `ahora_de(dia)`: el día cubierto de referencia y las 07:00 de Bogotá del día siguiente.
- `contratos_en_tramos(s, cuenta_id, tramos)`: la cadena de contratos con el interruptor de cada tramo.
- `registrar_en(s, ev, hecho_en=..., registrado_en=...)`: `registrar_evento` con las dos horas pedidas.
- `cuenta_con_reporte`: cuenta DIRECTO con el reporte encendido, en la transacción de `sesion_lucg`.
- `cuenta_confirmada(tramos)`: lo mismo confirmado de verdad; al terminar queda INACTIVA.
- `sesion_lucg` empieza sin tarifa general, y `tarifa_hoy` crea la de una cuenta (fase 5.1).

Los días de prueba son futuros (2040): el trigger de la proyección rechaza un evento cuya `hora_servidor` sea
anterior al inicio de la transacción. `registrar_evento` lee el contrato vigente **hoy** y el reporte, el del
día cubierto: la cadena de contratos tiene que cubrir los dos.
"""

import json
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session

from app.modules.envios import servicio
from app.modules.envios.esquemas import DatosEnvioNuevo, EventoNuevo, EventoRegistrado
from app.modules.envios.plazos import BOGOTA
from tests.devoluciones.conftest import (  # noqa: F401 (fixtures de pytest)
    actores,
    api,
    bodega,
    cabeceras,
    coordinador,
    cuenta_directo,
    error_dominio,
    sin_cola,
    zona_activa,
)
from tests.devoluciones.conftest import sesion_lucg as sesion_devoluciones  # noqa: F401 (fixture de pytest)
from tests.fabricas import _hoy_bogota, apartar_tarifa_general, crear_cuenta, crear_tarifa_cuenta
from tests.recepcion.conftest import REGLAS_RELACION

#: Día cubierto de referencia.
DIA = date(2040, 3, 12)
#: Correo de notificación sintético de las cuentas con reporte.
CORREO_REPORTE = "reporte-diario@example.com"

#: (vigente_desde, vigente_hasta o None, envio_diario)
Tramo = tuple[date, date | None, bool]
#: Un contrato encendido y abierto desde 2020: cubre hoy y marzo de 2040.
TRAMOS_ENCENDIDO: tuple[Tramo, ...] = ((date(2020, 1, 1), None, True),)


@pytest.fixture
def sesion_lucg(sesion_devoluciones: Session) -> Session:  # noqa: F811
    """La de `tests/devoluciones/conftest.py`, sin tarifa general (el e2e local deja una y no se borra)."""
    apartar_tarifa_general(sesion_devoluciones)
    sesion_devoluciones.commit()
    return sesion_devoluciones


def tarifa_hoy(s: Session, cuenta_id: uuid.UUID, **valores: Any) -> uuid.UUID:
    """Tarifa de la cuenta desde hoy, con un solo precio para todos los destinos. Montos ficticios. Los envíos
    que ya existían no toman precio."""
    return crear_tarifa_cuenta(s, cuenta_id, _hoy_bogota(s), valores)


def ahora_de(dia: date) -> datetime:
    """Las 07:00 de Bogotá del día siguiente a `dia`, en UTC: la hora del reporte de ese día."""
    return datetime.combine(dia + timedelta(days=1), time(7), BOGOTA).astimezone(UTC)


def contratos_en_tramos(
    s: Session,
    cuenta_id: uuid.UUID,
    tramos: Sequence[Tramo],
    *,
    reglas: Sequence[Mapping[str, Any]] | None = None,
) -> list[uuid.UUID]:
    """Inserta la cadena de contratos (contiguos; a lo sumo el último abierto) y devuelve sus ids.

    `reglas`, una por tramo, solo para la prueba que cambia de contrato; si falta, `REGLAS_RELACION` en todos,
    así el `evento_facturable` de hoy es el mismo que el de 2040. No confirma.
    """
    insertar = text(
        "insert into app.contratos (cuenta_id, vigente_desde, vigente_hasta, reglas, formato_reporte)"
        " values (:c, :d, :h, cast(:r as jsonb), cast(:f as jsonb)) returning id"
    )
    por_tramo = reglas if reglas is not None else [REGLAS_RELACION] * len(tramos)
    historia = text("select set_config('app.contratos_historia', :v, true)")
    s.execute(historia, {"v": "on"})
    ids = [
        uuid.UUID(
            str(
                s.execute(
                    insertar,
                    {
                        "c": cuenta_id,
                        "d": desde,
                        "h": hasta,
                        "r": json.dumps(dict(de_tramo)),
                        "f": json.dumps({"envio_diario": encendido}),
                    },
                ).scalar_one()
            )
        )
        for (desde, hasta, encendido), de_tramo in zip(tramos, por_tramo, strict=True)
    ]
    s.execute(historia, {"v": "off"})
    return ids


def _crear_cuenta_con_reporte(s: Session, tramos: Sequence[Tramo]) -> uuid.UUID:
    cuenta = crear_cuenta(s, f"Cuenta reporte {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    s.execute(
        text("update app.cuentas set correos_notificacion = array[:e] where id = :c"),
        {"e": CORREO_REPORTE, "c": cuenta},
    )
    contratos_en_tramos(s, cuenta, tramos)
    return cuenta


@pytest.fixture
def cuenta_con_reporte(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta DIRECTO ACTIVA, con correo de notificación y el reporte encendido desde 2020."""
    return _crear_cuenta_con_reporte(sesion_lucg, TRAMOS_ENCENDIDO)


# --- cuentas confirmadas de verdad ---------------------------------------------------------------------


@contextmanager
def cuentas_confirmadas(bind: Engine | Connection) -> Iterator[Callable[..., uuid.UUID]]:
    """Fábrica de cuentas con reporte confirmadas sobre `bind` (`engine_admin`).

    Al salir, también con error, cada cuenta queda INACTIVA y sus correos de reporte PENDIENTE, FALLIDA: así
    no la emite, no la cuenta ni le envía nada otra prueba. Con una `Connection` en transacción nada persiste.
    """
    cuentas: list[uuid.UUID] = []

    def _sesion() -> Session:
        return Session(bind=bind, join_transaction_mode="create_savepoint")

    def _crear(tramos: Sequence[Tramo] = TRAMOS_ENCENDIDO) -> uuid.UUID:
        with _sesion() as s:
            cuenta = _crear_cuenta_con_reporte(s, tramos)
            s.commit()
        cuentas.append(cuenta)
        return cuenta

    try:
        yield _crear
    finally:
        with _sesion() as s:
            s.execute(
                text("update app.cuentas set estado = 'INACTIVA' where id = any(:ids)"), {"ids": cuentas}
            )
            s.execute(
                text(
                    "update app.notificaciones set estado = 'FALLIDA', codigo_error = 'PRUEBA'"
                    " where cuenta_id = any(:ids) and reporte_diario_id is not null and estado = 'PENDIENTE'"
                ),
                {"ids": cuentas},
            )
            s.commit()


@pytest.fixture
def cuenta_confirmada(engine_admin: Engine) -> Iterator[Callable[..., uuid.UUID]]:
    """`cuenta_confirmada(tramos) -> id` (reemplaza aquí la fixture del conftest raíz). Ver
    `cuentas_confirmadas`; es la única fixture de cierre de reportes."""
    with cuentas_confirmadas(engine_admin) as crear:
        yield crear


# --- eventos con la hora pedida ------------------------------------------------------------------------

_HORA_PEDIDA: ContextVar[datetime | None] = ContextVar("hora_pedida", default=None)


@pytest.fixture(autouse=True)
def hora_pedida(monkeypatch: pytest.MonkeyPatch) -> None:
    """`servicio._hora_servidor` devuelve la hora de `registrar_en`; fuera de él, la de siempre."""
    real = servicio._hora_servidor

    def _hora(s: Session, envio_id: uuid.UUID) -> datetime:
        pedida = _HORA_PEDIDA.get()
        if pedida is None:
            return real(s, envio_id)
        ultima = s.execute(
            text("select max(hora_servidor) from app.eventos where envio_id = :e"), {"e": envio_id}
        ).scalar_one()
        if ultima is not None and pedida <= ultima:
            raise ValueError("registrar_en: la hora de registro no es posterior a la última del envío")
        return pedida

    monkeypatch.setattr(servicio, "_hora_servidor", _hora)


def registrar_en(
    s: Session,
    ev: EventoNuevo,
    *,
    hecho_en: datetime,
    registrado_en: datetime,
    envio_nuevo: DatosEnvioNuevo | None = None,
) -> EventoRegistrado:
    """`registrar_evento` con `hora_dispositivo = hecho_en` y `hora_servidor = registrado_en`. No confirma.

    `registrado_en` es estrictamente creciente por envío y no anterior al inicio de la transacción: si no,
    `ValueError` sin escribir nada.
    """
    if registrado_en < s.execute(text("select now()")).scalar_one():
        raise ValueError("registrar_en: la hora de registro es anterior al inicio de la transacción")
    marca = _HORA_PEDIDA.set(registrado_en)
    try:
        return servicio.registrar_evento(
            s, ev.model_copy(update={"hora_dispositivo": hecho_en}), envio_nuevo=envio_nuevo
        )
    finally:
        _HORA_PEDIDA.reset(marca)
