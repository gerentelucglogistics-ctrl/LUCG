"""Fábricas de bodega e inventario (fase 2.5): zonas y envíos de varios bultos llevados a un estado.

Funciones (no fixtures) para reusarlas desde `tests/bodega/conftest.py` y `tests/inventario/conftest.py`. No
confirman: todo vive en la transacción de la prueba. Los envíos se llevan al estado con eventos reales por
`registrar_evento` (ENVIO_CREADO, RECEPCION_ESCANEO, CLASIFICADO, BLOQUEADO) o, para los demás estados, con
una CORRECCION con motivo; nunca con un INSERT de eventos. El envío IMILE legado (custodia_id nulo) lo da
`tests.envios.conftest.envio_imile_legado`, que se reexporta aquí.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo, TipoCustodia, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    UBICACION,
    Actores,
    crear_actores,
    datos_envio,
    de_usuario,
    envio_imile_legado,
    payload_bodega,
)

__all__ = [
    "APARTADO",
    "EnvioBultos",
    "crear_conteo",
    "crear_envio_bultos",
    "crear_rotulo_repetido",
    "crear_zona",
    "envio_imile_legado",
    "renglon_conteo",
    "zona_de_municipio",
]

E = EstadoOperativo
T = TipoEvento
#: Municipio de la bodega principal (Apartadó, DANE 05045), con su zona sembrada por 0005.
APARTADO = "05045"
MOTIVO = "Preparación de prueba de bodega"
#: Estados a los que se llega con eventos de bodega desde RECIBIDO_BODEGA (los demás, por CORRECCION).
_POR_EVENTO = {E.DISPONIBLE_ASIGNACION: T.CLASIFICADO, E.BLOQUEADO_BODEGA: T.BLOQUEADO}


@dataclass(frozen=True)
class EnvioBultos:
    envio_id: uuid.UUID
    bultos: list[uuid.UUID]  # en orden de código
    codigos: list[str]
    relacion_id: uuid.UUID


def zona_de_municipio(s: Session, municipio: str = APARTADO) -> uuid.UUID:
    """La zona activa del municipio (la sembrada si hay varias: la primera por código)."""
    zona: uuid.UUID = s.execute(
        text("select id from app.zonas where municipio_codigo = :m and activo order by codigo limit 1"),
        {"m": municipio},
    ).scalar_one()
    return zona


def crear_zona(s: Session, municipio: str = APARTADO, codigo: str | None = None) -> uuid.UUID:
    """Otra zona activa del mismo municipio (Pitfall 6: con dos zonas la propuesta por municipio no es
    única). Con el contexto interno de la sesión la RLS (`interno_todo`) admite el INSERT."""
    codigo = codigo or f"ZPRUEBA_{uuid.uuid4().hex[:8].upper()}"
    zona: uuid.UUID = s.execute(
        text(
            "insert into app.zonas (municipio_codigo, codigo, nombre, activo)"
            " values (:m, :c, :n, true) returning id"
        ),
        {"m": municipio, "c": codigo, "n": f"Zona de prueba {codigo}"},
    ).scalar_one()
    return zona


def _relacion(s: Session, cuenta_id: uuid.UUID, creado_por: uuid.UUID) -> uuid.UUID:
    """Relación ABIERTA mínima de la cuenta (sin archivo real) para colgar los bultos."""
    relacion: uuid.UUID = s.execute(
        text(
            "insert into app.relaciones (cuenta_id, sha256, formato, ruta_original, fecha_anunciada,"
            " estado, creado_por) values (:c, :h, 'CSV', :r, :f, 'ABIERTA', :u) returning id"
        ),
        {
            "c": cuenta_id,
            "h": hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
            "r": f"relaciones/{cuenta_id}/prueba.csv",
            "f": date(2026, 12, 11),
            "u": creado_por,
        },
    ).scalar_one()
    return relacion


def _ids_bultos(s: Session, envio_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
    filas = s.execute(
        text("select id, codigo from app.bultos where envio_id = :e order by codigo, id"), {"e": envio_id}
    ).all()
    return [(f.id, f.codigo) for f in filas]


def crear_envio_bultos(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    n: int = 3,
    codigo_propio: bool = True,
    municipio: str = APARTADO,
    estado: EstadoOperativo = E.RECIBIDO_BODEGA,
    actores: Actores | None = None,
    datos: dict[str, Any] | None = None,
) -> EnvioBultos:
    """Envío de `n` bultos del municipio, colgado de una relación (`relacion_bultos.codigo_propio`).

    `codigo_propio=True`: códigos impresos por la cuenta (`P<ref>-<i>`); `False`: sintéticos de LUCG
    (`<ref>#<i>`). Camino al estado: ENVIO_CREADO (GUIA_CREADA); RECEPCION_ESCANEO en la bodega principal
    (RECIBIDO_BODEGA); CLASIFICADO con la zona del municipio (DISPONIBLE_ASIGNACION) o BLOQUEADO con motivo
    (BLOQUEADO_BODEGA); cualquier otro, CORRECCION con motivo, custodia BODEGA principal y la zona. `datos`
    agrega campos de `DatosEnvioNuevo` (destinatario, dirección, recaudo, …)."""
    actores = actores or crear_actores(s)
    ref = f"BOD{uuid.uuid4().hex[:10].upper()}"
    codigos = [f"P{ref}-{i}" if codigo_propio else f"{ref}#{i}" for i in range(1, n + 1)]
    creado = registrar_evento(
        s,
        de_usuario(actores, T.ENVIO_CREADO),
        envio_nuevo=datos_envio(cuenta_id, ref, bultos=codigos, municipio_codigo=municipio, **(datos or {})),
    )
    envio_id = creado.envio_id
    bultos = _ids_bultos(s, envio_id)
    relacion = _relacion(s, cuenta_id, actores["coordinador"])
    for posicion, (bulto_id, _) in enumerate(bultos, start=1):
        s.execute(
            text(
                "insert into app.relacion_bultos (relacion_id, cuenta_id, envio_id, bulto_id, posicion,"
                " codigo_propio) values (:r, :c, :e, :b, :p, :cp)"
            ),
            {"r": relacion, "c": cuenta_id, "e": envio_id, "b": bulto_id, "p": posicion, "cp": codigo_propio},
        )
    if estado is not E.GUIA_CREADA:
        _llevar(s, actores, envio_id, estado, zona_de_municipio(s, municipio))
    return EnvioBultos(envio_id, [b for b, _ in bultos], [c for _, c in bultos], relacion)


def _llevar(s: Session, actores: Actores, envio_id: uuid.UUID, estado: E, zona: uuid.UUID) -> None:
    registrar_evento(s, de_usuario(actores, T.RECEPCION_ESCANEO, envio_id=envio_id, ubicacion_id=UBICACION))
    if estado is E.RECIBIDO_BODEGA:
        return
    tipo = _POR_EVENTO.get(estado)
    if tipo is not None:
        ev = de_usuario(actores, tipo, envio_id=envio_id, payload=payload_bodega(tipo, zona))
    else:
        payload = {
            "motivo": MOTIVO,
            "estado_destino": estado.value,
            "custodia": {"tipo": TipoCustodia.BODEGA.value, "id": str(UBICACION)},
            "zona_id": str(zona),
        }
        ev = de_usuario(actores, T.CORRECCION, envio_id=envio_id, payload=payload)
    registrar_evento(s, ev)


def renglon_conteo(e: EnvioBultos, i: int, grupo: str = "NO_ENCONTRADO") -> dict[str, Any]:
    """Renglón del contenido congelado de un conteo (ADR-028 §5) con el bulto `i` del envío en `grupo`."""
    return {"grupo": grupo, "bulto_id": str(e.bultos[i]), "envio_id": str(e.envio_id)}


def crear_conteo(
    s: Session, coordinador: uuid.UUID, renglones: list[dict[str, Any]], *, estado: str = "CERRADO"
) -> uuid.UUID:
    """Cabecera de un conteo de la bodega principal sembrada como `postgres`, sin lecturas: CERRADO con el
    contenido congelado `{version, totales, renglones}` y su huella, o ABIERTO sin contenido. Para probar
    NO_UBICADO (D-10) sin depender del cierre real del conteo. `cerrado_en` es `clock_timestamp()`, como en
    el cierre real: lo registrado antes en la transacción queda antes del cierre y lo de después, después
    (ME-02)."""
    contenido = {"version": 1, "totales": {}, "renglones": renglones}
    cerrado = estado == "CERRADO"
    s.execute(text("reset role"))
    try:
        conteo: uuid.UUID = s.execute(
            text(
                "insert into app.conteos_inventario (bodega_id, estado, abierto_por, contenido, huella,"
                " cerrado_por, cerrado_en) values (:b, :e, :u, cast(:c as jsonb), :h, :cp,"
                " case when :cerrado then clock_timestamp() end) returning id"
            ),
            {
                "b": UBICACION,
                "e": estado,
                "u": coordinador,
                "c": json.dumps(contenido) if cerrado else None,
                "h": hashlib.sha256(json.dumps(contenido).encode()).hexdigest() if cerrado else None,
                "cp": coordinador if cerrado else None,
                "cerrado": cerrado,
            },
        ).scalar_one()
    finally:
        s.execute(text("set local role lucg_api"))
    return conteo


def crear_rotulo_repetido(
    s: Session, cuenta_id: uuid.UUID, *, actores: Actores | None = None
) -> tuple[str, list[uuid.UUID]]:
    """Dos envíos vigentes (GUIA_CREADA) de la misma cuenta sin conector con el mismo código de bulto
    (rótulo genérico, ADR-026): la lectura de ese código es AMBIGUO. Devuelve (código, [envío 1, envío 2])."""
    actores = actores or crear_actores(s)
    codigo = f"ROT{uuid.uuid4().hex[:8].upper()}"
    envios = []
    for _ in range(2):
        ref = f"REF{uuid.uuid4().hex[:10].upper()}"
        r = registrar_evento(
            s, de_usuario(actores, T.ENVIO_CREADO), envio_nuevo=datos_envio(cuenta_id, ref, bultos=[codigo])
        )
        envios.append(r.envio_id)
    return codigo, envios
