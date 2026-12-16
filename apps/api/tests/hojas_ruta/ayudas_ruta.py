"""Ayudas de las pruebas de la ruta descargada (fase 3.2, plan 05): envíos llevados a la hoja con eventos
reales (`registrar_evento`, nunca INSERT de eventos) y el principal del repartidor."""

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.comun import hoja_sin_candado
from tests.envios.conftest import Actores, de_usuario, payload_bodega, zona_de_catalogo
from tests.fabricas import CONTEXTO_COORDINADOR
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos, envio_imile_legado

E = EstadoOperativo
T = TipoEvento


def repartidor(usuario: uuid.UUID) -> Principal:
    return Principal(user_id=str(usuario), org_tipo="lucg", org_id=None, roles=["repartidor"])


def contexto_coordinador(s: Session) -> None:
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)


def disponible(s: Session, cuenta: uuid.UUID, operacion: Actores, *, n: int = 1, **kw: Any) -> EnvioBultos:
    """Envío de `n` bultos en DISPONIBLE_ASIGNACION (con zona del municipio)."""
    contexto_coordinador(s)
    return crear_envio_bultos(s, cuenta, n=n, estado=E.DISPONIBLE_ASIGNACION, actores=operacion, **kw)


def asignar(
    s: Session, operacion: Actores, envio_id: uuid.UUID, bultos: list[uuid.UUID], hoja: uuid.UUID
) -> None:
    """ASIGNADO a la hoja por `registrar_evento` (preparación)."""
    contexto_coordinador(s)
    h = hoja_sin_candado(s, hoja)
    payload = {
        "hoja_ruta_id": str(h.id),
        "vehiculo_id": str(h.vehiculo_id),
        "repartidor_id": str(h.repartidor_id),
    }
    for b in bultos:
        registrar_evento(s, de_usuario(operacion, T.ASIGNADO, envio_id=envio_id, bulto_id=b, payload=payload))


def desasignar(
    s: Session, operacion: Actores, envio_id: uuid.UUID, bulto: uuid.UUID, hoja: uuid.UUID
) -> None:
    contexto_coordinador(s)
    payload = {"hoja_ruta_id": str(hoja)}
    registrar_evento(
        s, de_usuario(operacion, T.DESASIGNADO, envio_id=envio_id, bulto_id=bulto, payload=payload)
    )


def imile_clasificado(
    s: Session, cuenta_imile: uuid.UUID, operacion: Actores, codigos: list[str]
) -> uuid.UUID:
    """Envío IMILE (sin destinatario, teléfono ni dirección; Pitfall 9) clasificado en una zona."""
    envio = envio_imile_legado(s, cuenta_imile, codigos)
    contexto_coordinador(s)
    payload = payload_bodega(T.CLASIFICADO, zona_de_catalogo(s))
    registrar_evento(s, de_usuario(operacion, T.CLASIFICADO, envio_id=envio, payload=payload))
    return envio


def bultos_de(s: Session, envio_id: uuid.UUID) -> list[uuid.UUID]:
    filas = s.execute(
        text("select id from app.bultos where envio_id = :e order by codigo, id"), {"e": envio_id}
    )
    return [uuid.UUID(str(f.id)) for f in filas]


def guia(s: Session, envio_id: uuid.UUID) -> str:
    valor: str = s.execute(
        text("select guia_lucg from app.envios where id = :e"), {"e": envio_id}
    ).scalar_one()
    return valor
