"""Fábricas y datos compartidos de las pruebas de liquidación (fase 1.4).

Regla de aislamiento: ninguna prueba de liquidación hace commit real. `app.repartidores`,
`app.tarifas_repartidor` y `app.periodos_liquidacion` son globales y `app.cargos` es inmutable, así que nada
se podría limpiar. Todo corre en el SAVEPOINT de `sesion_compartida`; los nombres sintéticos de repartidores
llevan sufijo uuid y las aserciones se acotan por cuenta_id o por ids de repartidor.
Las tarifas son sintéticas: no son cifras reales (D-09 de 1.3).
"""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.modules.conectores.imile.normalizacion import normalizar_texto
from tests.conectores.imile.conftest import importar_todas
from tests.fabricas import crear_actor, crear_cuenta_imile, sesion_en

T1 = Decimal("1000.00")
T2 = Decimal("1200.00")
T_C = Decimal("900.00")


def sufijo() -> str:
    """Sufijo corto para nombres sintéticos únicos."""
    return uuid.uuid4().hex[:8]


def crear_repartidor(
    s: Session,
    nombre: str,
    *,
    tipo_documento: str | None = None,
    documento: str | None = None,
    activo: bool = True,
) -> uuid.UUID:
    fila = s.execute(
        text(
            "insert into app.repartidores (nombre, nombre_normalizado, tipo_documento, documento, activo)"
            " values (:n, :nn, :t, :d, :a) returning id"
        ),
        {"n": nombre, "nn": normalizar_texto(nombre), "t": tipo_documento, "d": documento, "a": activo},
    ).scalar_one()
    return uuid.UUID(str(fila))


def crear_tarifa(
    s: Session,
    repartidor_id: uuid.UUID,
    valor: Decimal,
    desde: date,
    hasta: date | None = None,
    municipio: str | None = None,
) -> uuid.UUID:
    fila = s.execute(
        text(
            "insert into app.tarifas_repartidor (repartidor_id, municipio_codigo, valor, vigente_desde,"
            " vigente_hasta) values (:r, :m, :v, :d, :h) returning id"
        ),
        {"r": repartidor_id, "m": municipio, "v": valor, "d": desde, "h": hasta},
    ).scalar_one()
    return uuid.UUID(str(fila))


def confirmar_da(
    s: Session, cuenta: uuid.UUID, da: str, repartidor_id: uuid.UUID | None, motivo: str | None = None
) -> uuid.UUID:
    """Upsert de la equivalencia confirmada (repartidor o no liquidable con motivo)."""
    fila = s.execute(
        text(
            "insert into app.equivalencias_repartidor (cuenta_id, nombre_externo_normalizado, repartidor_id,"
            " confirmado, motivo, confirmado_en) values (:c, :da, :r, true, :m, now())"
            " on conflict (cuenta_id, nombre_externo_normalizado) do update"
            " set repartidor_id = excluded.repartidor_id, confirmado = true, motivo = excluded.motivo,"
            " confirmado_en = now() returning id"
        ),
        {"c": cuenta, "da": normalizar_texto(da), "r": repartidor_id, "m": motivo},
    ).scalar_one()
    return uuid.UUID(str(fila))


def marcar_cerrado(s: Session, periodo: str) -> None:
    """Periodo CERRADO sin pasar por el servicio de cierre (solo pruebas)."""
    s.execute(
        text(
            "insert into app.periodos_liquidacion (periodo, estado, totales, huella, cerrado_en)"
            " values (:p, 'CERRADO', '{}'::jsonb, 'prueba', now())"
            " on conflict (periodo) do update set estado = 'CERRADO', totales = '{}'::jsonb,"
            " huella = 'prueba', cerrado_en = now()"
        ),
        {"p": periodo},
    )


def foto_liquidacion(s: Session, cuenta: uuid.UUID) -> tuple[Any, ...]:
    """Ids de cargos y de eventos CARGO_GENERADO/CORRECCION de la cuenta, ordenados."""
    cargos = s.execute(
        text("select id from app.cargos where cuenta_id = :c order by id"), {"c": cuenta}
    ).scalars()
    eventos = s.execute(
        text(
            "select id from app.eventos where cuenta_id = :c"
            " and tipo in ('CARGO_GENERADO', 'CORRECCION') order by id"
        ),
        {"c": cuenta},
    ).scalars()
    return (tuple(cargos), tuple(eventos))


@dataclass(frozen=True)
class DatosLiquidacion:
    """Cuenta IMILE con las entregas del mes y del día importadas (transacción del módulo)."""

    cuenta: uuid.UUID


@pytest.fixture(scope="module")
def datos_liquidacion(
    conexion_compartida: Connection, storage_compartido: dict[str, bytes]
) -> DatosLiquidacion:
    with sesion_en(conexion_compartida) as s:
        cuenta = crear_cuenta_imile(s)
        importar_todas(s, cuenta, "entregas_mes.xlsx", "entregas_dia.xlsx")
    return DatosLiquidacion(cuenta)


@pytest.fixture
def sesion_lucg(sesion_compartida: Session) -> Session:
    """Cada prueba corre en un SAVEPOINT de la transacción del módulo."""
    return sesion_compartida


@pytest.fixture
def actor(sesion_lucg: Session) -> uuid.UUID:
    """Coordinador real (usuario ACTIVO de app.usuarios): tiene `envios.corregir`, el permiso de la CORRECCION
    que registran los reversos de cargo (reasignar, no liquidable, corregir tarifa, revertir y regenerar)."""
    return crear_actor(sesion_lucg, "coordinador")
