"""Ayudas de las pruebas de la ruta descargada (fase 3.2, plan 05): envíos llevados a la hoja con eventos
reales (`registrar_evento`, nunca INSERT de eventos) y el principal del repartidor."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.comun import hoja_sin_candado
from tests.envios.conftest import (
    Actores,
    de_usuario,
    entregar_bulto,
    hoja_de,
    llevar_a_novedad,
    llevar_a_ruta,
    payload_bodega,
    zona_de_catalogo,
)
from tests.fabricas import CONTEXTO_COORDINADOR, crear_contrato, crear_cuenta
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos, envio_imile_legado
from tests.fabricas_rutas import ActoresRutas
from tests.recepcion.conftest import REGLAS_RELACION, crear_cuenta_relacion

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


def operacion_de(actores: ActoresRutas) -> Actores:
    """Los actores de los envíos (`tests/envios`) con el repartidor A de `actores` como repartidor: así la
    hoja de hoy de `hoja_de` es la de A."""
    return {
        "bodega": actores.bodega,
        "repartidor": actores.repartidor_a.usuario_id,
        "coordinador": actores.coordinador,
        "superadministrador": actores.superadministrador,
    }


@dataclass(frozen=True)
class HojaParaCierre:
    """Hoja EN_CURSO de hoy del repartidor A con un envío de un bulto por caso (fase 3.4, plan 09):
    `entregado` (A), `novedad` (B, CON_NOVEDAD por AUSENTE), `en_ruta` (C), `danado` (D, CON_NOVEDAD por
    DANO), `agotado` (E, cuenta con `intentos_max = 1` y un INTENTO_FALLIDO hoy) y `sin_recoger` (F,
    ASIGNADO)."""

    hoja_id: uuid.UUID
    operacion: Actores
    entregado: EnvioBultos
    novedad: EnvioBultos
    en_ruta: EnvioBultos
    danado: EnvioBultos
    agotado: EnvioBultos
    sin_recoger: EnvioBultos


def hoja_para_cierre(s: Session, actores: ActoresRutas) -> HojaParaCierre:
    """Escenario del cierre con eventos reales (`registrar_evento`); la salida la registra el módulo."""
    operacion = operacion_de(actores)
    cuenta = crear_cuenta_relacion(s, "DIRECTO")
    # Un solo intento: con la novedad de hoy el envío queda agotado, sin depender de horas pasadas.
    cuenta_un_intento = crear_cuenta(s, f"Cuenta un intento {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    crear_contrato(s, cuenta_un_intento, {**REGLAS_RELACION, "intentos_max": 1})

    def uno(c: uuid.UUID) -> EnvioBultos:
        contexto_coordinador(s)
        return crear_envio_bultos(s, c, n=1, actores=operacion)

    a, b, c, d, e = uno(cuenta), uno(cuenta), uno(cuenta), uno(cuenta), uno(cuenta_un_intento)
    llevar_a_ruta(s, operacion, a.envio_id)
    entregar_bulto(s, operacion, a.envio_id)
    llevar_a_novedad(s, operacion, b.envio_id)
    llevar_a_ruta(s, operacion, c.envio_id)
    llevar_a_novedad(s, operacion, d.envio_id, causa="DANO")
    llevar_a_novedad(s, operacion, e.envio_id)
    hoja = hoja_de(s, operacion["repartidor"]).id
    f = disponible(s, cuenta, operacion)
    asignar(s, operacion, f.envio_id, f.bultos, hoja)
    contexto_coordinador(s)
    return HojaParaCierre(hoja, operacion, a, b, c, d, e, f)
