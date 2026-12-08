"""Fábricas de cuentas y contratos y el contexto RLS de las pruebas (módulo normal, se importa arriba).

No importa `app`: tests/conftest.py fija el entorno antes de cargarla y puede importar este módulo primero.
"""

import json
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

#: Contexto RLS con que empieza cada prueba con `sesion_lucg`.
CONTEXTO_COORDINADOR = {"t": "lucg", "o": None, "r": ["coordinador"]}
#: Reglas del contrato de las cuentas IMILE de prueba: plazo de 2 días con corte a fin de día.
PLAZO_IMILE = {"plazo_dias": 2, "plazo_corte": "fin_de_dia"}


def fijar_contexto(
    s: Session,
    org_tipo: str,
    org_id: uuid.UUID | None,
    roles: list[str],
    usuario_id: uuid.UUID | None = None,
) -> None:
    s.execute(
        text("select app.set_contexto(:t, :o, :r, :u)"),
        {"t": org_tipo, "o": org_id, "r": roles, "u": usuario_id},
    )


def crear_usuario(
    s: Session,
    roles: list[str],
    *,
    org_tipo: str = "lucg",
    cuenta_id: uuid.UUID | None = None,
    estado: str = "ACTIVO",
) -> uuid.UUID:
    """Fila de app.usuarios (la fuente de roles y estado desde D-01). No confirma."""
    usuario = uuid.uuid4()
    s.execute(
        text(
            "insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)"
            " values (:i, :o, :c, 'Usuario de prueba', :r, :e)"
        ),
        {"i": usuario, "o": org_tipo, "c": cuenta_id, "r": roles, "e": estado},
    )
    return usuario


@contextmanager
def sesion_en(con: Connection) -> Iterator[Session]:
    """Sesión sobre una transacción compartida; al salir deja el contexto de coordinador (como `sesion_lucg`).

    Sirve para armar los datos de un módulo: lo que se escribe queda en la transacción del módulo.
    """
    s = Session(bind=con, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()
        con.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)


def crear_cuenta(s: Session, nombre: str | None = None, tipo: str = "ALIADO") -> uuid.UUID:
    nombre = nombre or f"Cuenta de prueba {uuid.uuid4().hex[:8]}"
    fila = s.execute(
        text("insert into app.cuentas (tipo, nombre) values (cast(:t as app.tipo_cuenta), :n) returning id"),
        {"t": tipo, "n": nombre},
    ).scalar_one()
    return uuid.UUID(str(fila))


def crear_contrato(
    s: Session,
    cuenta_id: uuid.UUID,
    reglas: Mapping[str, Any] | None = None,
    vigente_desde: date | None = None,
    vigente_hasta: date | None = None,
) -> uuid.UUID:
    """Contrato vigente. `vigente_desde` queda 30 días en el pasado por defecto, para que la diferencia entre
    la fecha UTC y la de Bogotá a medianoche no lo deje fuera de vigencia. Con `reglas` None usa el default
    de la columna. Con `vigente_hasta` el contrato nace cerrado (el trigger de inmutabilidad solo actúa en
    UPDATE/DELETE, así que insertar un contrato ya cerrado es válido)."""
    desde = vigente_desde or date.today() - timedelta(days=30)
    params: dict[str, Any] = {"c": cuenta_id, "d": desde, "h": vigente_hasta}
    if reglas is None:
        sql = (
            "insert into app.contratos (cuenta_id, vigente_desde, vigente_hasta) "
            "values (:c, :d, :h) returning id"
        )
    else:
        sql = (
            "insert into app.contratos (cuenta_id, vigente_desde, vigente_hasta, reglas) "
            "values (:c, :d, :h, cast(:r as jsonb)) returning id"
        )
        params["r"] = json.dumps(dict(reglas))
    return uuid.UUID(str(s.execute(text(sql), params).scalar_one()))


def _fusionar(base: Mapping[str, Any], cambios: Mapping[str, Any]) -> dict[str, Any]:
    """`base` con `cambios` encima, objeto por objeto: crea los niveles que falten y conserva los hermanos."""
    salida = dict(base)
    for clave, valor in cambios.items():
        actual = salida.get(clave)
        if isinstance(valor, Mapping) and isinstance(actual, Mapping):
            salida[clave] = _fusionar(actual, valor)
        else:
            salida[clave] = valor
    return salida


def versionar_reglas(s: Session, cuenta_id: uuid.UUID, cambios: Mapping[str, Any]) -> uuid.UUID:
    """Solo en pruebas: nueva versión del contrato de la cuenta con `cambios` fusionados (recursivo).

    D-07: las reglas de un contrato vigente no se editan (trigger `t_contratos_inmutables`); un cambio es un
    contrato nuevo. Cierra el contrato abierto en hoy Bogotá - 1 y crea otro desde hoy con las reglas
    fusionadas y los mismos `formato_reporte`, `modalidad_legal` y `operador_responsable`.
    """
    fila = (
        s.execute(
            text(
                "select id, reglas, formato_reporte, modalidad_legal, operador_responsable,"
                " (vigente_desde < (now() at time zone 'America/Bogota')::date) as ya_empezo,"
                " (now() at time zone 'America/Bogota')::date as hoy"
                " from app.contratos where cuenta_id = :c and vigente_hasta is null for update"
            ),
            {"c": cuenta_id},
        )
        .mappings()
        .one()
    )
    assert fila["ya_empezo"], "una versión por cuenta y día: crea la cuenta con sus reglas o usa otra cuenta"
    hoy = fila["hoy"]
    s.execute(
        text("update app.contratos set vigente_hasta = :h where id = :i"),
        {"h": hoy - timedelta(days=1), "i": fila["id"]},
    )
    operador = fila["operador_responsable"]
    nuevo = s.execute(
        text(
            "insert into app.contratos (cuenta_id, vigente_desde, reglas, formato_reporte, modalidad_legal,"
            " operador_responsable) values (:c, :d, cast(:r as jsonb), cast(:f as jsonb), :m,"
            " cast(:o as jsonb)) returning id"
        ),
        {
            "c": cuenta_id,
            "d": hoy,
            "r": json.dumps(_fusionar(fila["reglas"] or {}, cambios)),
            "f": json.dumps(fila["formato_reporte"]),
            "m": fila["modalidad_legal"],
            "o": json.dumps(operador) if operador is not None else None,
        },
    ).scalar_one()
    return uuid.UUID(str(nuevo))


def crear_cuenta_imile(s: Session, nombre: str = "IMILE prueba") -> uuid.UUID:
    """Cuenta ALIADO nueva con contrato vigente `PLAZO_IMILE`."""
    cuenta = crear_cuenta(s, f"{nombre} {uuid.uuid4().hex[:8]}")
    crear_contrato(s, cuenta, PLAZO_IMILE)
    return cuenta
