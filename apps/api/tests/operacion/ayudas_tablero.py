"""Siembra del tablero «Operación» (fase 4.3, plan 12): tres cuentas y los envíos de cada situación.

`de_24` y `de_6` tienen contrato con distinto umbral de amarillo (y `de_6`, un solo intento: su novedad
devuelta queda agotada); `sin_contrato` usa el defecto de 24 h. Los estados salen de eventos reales
(`registrar_evento`); solo la fecha límite se pone con SQL. La base local es compartida: cada prueba mira las
cuentas que crea o compara dos lecturas de la misma transacción.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import Actores, de_usuario, hoja_de, payload_bodega, payload_rutas
from tests.fabricas import crear_cuenta
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos, zona_de_municipio
from tests.fabricas_rutas import ActoresRutas
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador, operacion_de
from tests.novedades.ayudas_consola import cuenta, principal
from tests.vehiculos.conftest import actores, sesion_lucg  # noqa: F401 (fixtures de pytest)

E = EstadoOperativo


@dataclass(frozen=True)
class Tablero:
    s: Session
    actores: ActoresRutas
    operacion: Actores
    de_24: uuid.UUID
    de_6: uuid.UUID
    sin_contrato: uuid.UUID

    @property
    def coordinador(self) -> Principal:
        return principal(self.actores, "coordinador")

    @property
    def cuentas(self) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
        return self.de_24, self.de_6, self.sin_contrato


def crear_tablero(s: Session, actores_: ActoresRutas) -> Tablero:
    return Tablero(
        s=s,
        actores=actores_,
        operacion=operacion_de(actores_),
        de_24=cuenta(s, semaforo_amarillo_horas=24),
        de_6=cuenta(s, semaforo_amarillo_horas=6, intentos_max=1),
        sin_contrato=crear_cuenta(s, f"Cuenta sin contrato {uuid.uuid4().hex[:8]}", tipo="DIRECTO"),
    )


def poner_limite(s: Session, envio_id: uuid.UUID, limite: datetime | None) -> None:
    s.execute(text("update app.envios set fecha_limite = :f where id = :e"), {"f": limite, "e": envio_id})


def envio(
    t: Tablero,
    cuenta_id: uuid.UUID,
    *,
    estado: EstadoOperativo = E.RECIBIDO_BODEGA,
    n: int = 1,
    limite: datetime | None = None,
) -> EnvioBultos:
    contexto_coordinador(t.s)
    e = crear_envio_bultos(t.s, cuenta_id, n=n, estado=estado, actores=t.operacion)
    poner_limite(t.s, e.envio_id, limite)
    return e


def asignar(t: Tablero, e: EnvioBultos, bultos: Sequence[uuid.UUID] | None = None) -> None:
    """CLASIFICADO y ASIGNADO a la hoja de hoy del repartidor A, por bulto (por defecto, todos)."""
    contexto_coordinador(t.s)
    zona = zona_de_municipio(t.s)
    hoja = hoja_de(t.s, t.operacion["repartidor"])
    for bulto in e.bultos if bultos is None else bultos:
        for tipo in (TipoEvento.CLASIFICADO, TipoEvento.ASIGNADO):
            payload = payload_bodega(tipo, zona) | payload_rutas(tipo, hoja)
            registrar_evento(
                t.s,
                de_usuario(t.operacion, tipo, envio_id=e.envio_id, bulto_id=bulto, payload=payload),
            )


def vencido(ahora: datetime) -> datetime:
    return ahora - timedelta(hours=2)


def por_vencer(ahora: datetime) -> datetime:
    """Dentro del amarillo de las tres cuentas (6 h la más corta)."""
    return ahora + timedelta(hours=3)


def dentro(ahora: datetime) -> datetime:
    return ahora + timedelta(days=5)
