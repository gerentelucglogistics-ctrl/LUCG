"""Lecturas tipadas de entregas IMILE para otros módulos (ADR-006; R25, D-11 de 1.3).

Las pruebas de solo lectura usan las cuentas del módulo `cuenta_todo` y `cuenta_dos` (importadas una vez);
cada prueba corre en un savepoint que se revierte.
"""

import uuid
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.consulta import (
    dias_de_entrega,
    entregas_imile_del_dia,
    entregas_imile_por_cuenta,
    entregas_por_dia,
    guias_aliado,
)
from app.modules.envios.plazos import BOGOTA
from tests.conectores.imile.conftest import importar_bytes, importar_fixture, libro_de, valores_fila
from tests.fabricas import fijar_contexto

DIA = date(2026, 11, 4)
FORMATO = "%Y-%m-%d %H:%M:%S"


@pytest.fixture
def sesion_lucg(sesion_compartida: Session) -> Session:
    """Savepoint sobre la transacción del módulo, donde viven `cuenta_todo` y `cuenta_dos`."""
    return sesion_compartida


def _contexto(s: Session) -> None:
    fijar_contexto(s, "lucg", None, ["coordinador"])


def _eventos_entrega(s: Session, cuenta: uuid.UUID) -> int:
    _contexto(s)
    sql = "select count(*) from app.eventos where cuenta_id = :c and tipo = 'IMILE_ENTREGA'"
    return int(s.execute(text(sql), {"c": cuenta}).scalar_one())


def test_entregas_del_dia_con_llegada(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    _contexto(sesion_lucg)
    entregas = entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA)
    assert len(entregas) == 13
    assert all(e.hora.utcoffset() is not None for e in entregas)
    assert all(e.hora.astimezone(BOGOTA).date() == DIA for e in entregas)
    assert all(e.municipio_llegada is not None for e in entregas)
    assert all("_servidor" not in e.payload for e in entregas)
    assert entregas == sorted(entregas, key=lambda e: (e.hora, e.evento_id))
    assert entregas_imile_del_dia(sesion_lucg, cuenta_dos, date(2026, 11, 3)) == []


def test_entregas_del_dia_usa_el_dia_de_bogota(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    fila = valores_fila("entregas_dia.xlsx")
    fila["Delivered time"] = "2026-11-04 23:30:00"  # 04:30 UTC del 5 de noviembre
    importar_bytes(sesion_lucg, cuenta_imile, libro_de("entregas_dia.xlsx", [fila]))
    _contexto(sesion_lucg)
    (entrega,) = entregas_imile_del_dia(sesion_lucg, cuenta_imile, DIA)
    assert entrega.hora.astimezone(BOGOTA) == datetime(2026, 11, 4, 23, 30, tzinfo=BOGOTA)
    assert entregas_imile_del_dia(sesion_lucg, cuenta_imile, date(2026, 11, 5)) == []
    assert entregas_por_dia(sesion_lucg, cuenta_imile) == {DIA: 1}


def test_conflicto_no_aparece_ni_se_cuenta(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    fila = valores_fila("entregas_dia.xlsx")
    hora = datetime.strptime(fila["Delivered time"], FORMATO) + timedelta(minutes=1)
    fila["Delivered time"] = hora.strftime(FORMATO)
    imp = importar_bytes(sesion_lucg, cuenta_dos, libro_de("entregas_dia.xlsx", [fila]))
    assert imp.conteos.conflictos == 1
    assert _eventos_entrega(sesion_lucg, cuenta_dos) == 14  # el conflicto sí es un evento
    assert len(entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA)) == 13
    assert entregas_por_dia(sesion_lucg, cuenta_dos) == {DIA: 13}


def test_sin_llegada_municipio_null(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    importar_fixture(sesion_lucg, cuenta_imile, "entregas_mes.xlsx")
    _contexto(sesion_lucg)
    dias = entregas_por_dia(sesion_lucg, cuenta_imile)
    entregas = [e for d in dias for e in entregas_imile_del_dia(sesion_lucg, cuenta_imile, d)]
    assert entregas
    assert all(e.municipio_llegada is None for e in entregas)


def test_dias_de_entrega(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    _contexto(sesion_lucg)
    envios = [e.envio_id for e in entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA)]
    assert dias_de_entrega(sesion_lucg, envios) == [DIA]
    assert dias_de_entrega(sesion_lucg, []) == []
    assert dias_de_entrega(sesion_lucg, [uuid.uuid4()]) == []


def test_entregas_por_dia_suma_y_rango(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    total = _eventos_entrega(sesion_lucg, cuenta_todo)
    por_dia = entregas_por_dia(sesion_lucg, cuenta_todo)
    assert sum(por_dia.values()) == total
    assert list(por_dia) == sorted(por_dia)
    dias = list(por_dia)
    desde, hasta = dias[1], dias[-2]
    acotado = entregas_por_dia(sesion_lucg, cuenta_todo, desde=desde, hasta=hasta)
    assert acotado == {d: n for d, n in por_dia.items() if desde <= d <= hasta}
    assert entregas_por_dia(sesion_lucg, cuenta_todo, desde=dias[-1]) == {dias[-1]: por_dia[dias[-1]]}
    assert entregas_por_dia(sesion_lucg, cuenta_todo, hasta=dias[0]) == {dias[0]: por_dia[dias[0]]}


def test_cuentas_y_guias(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    _contexto(sesion_lucg)
    por_cuenta = entregas_imile_por_cuenta(sesion_lucg)
    assert cuenta_dos in por_cuenta
    assert por_cuenta[cuenta_dos] == entregas_por_dia(sesion_lucg, cuenta_dos)
    entregas = entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA)
    guias = guias_aliado(sesion_lucg, [e.envio_id for e in entregas])
    assert guias == {e.envio_id: e.payload["guia"] for e in entregas}
    assert guias_aliado(sesion_lucg, []) == {}


def test_guias_aliado_varias_referencias_toma_la_menor(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    """Con varias `guia_aliado` gana la menor por valor, la misma regla de `seguimiento._HECHOS`."""
    _contexto(sesion_lucg)
    entrega = entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA)[0]
    guia = entrega.payload["guia"]
    menor, mayor = f"{guia[:-1]}0-A", f"{guia}-Z"
    for valor in (menor, mayor):  # la mayor se inserta al final: el orden físico no decide
        sesion_lucg.execute(
            text(
                "insert into app.referencias_externas (cuenta_id, envio_id, tipo, valor)"
                " values (:c, :e, 'guia_aliado', :v)"
            ),
            {"c": cuenta_dos, "e": entrega.envio_id, "v": valor},
        )
    assert guias_aliado(sesion_lucg, [entrega.envio_id]) == {entrega.envio_id: min(guia, menor)}


def test_rls_cuenta_ajena_no_ve_entregas(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    fijar_contexto(sesion_lucg, "cuenta", uuid.uuid4(), [])
    assert entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA) == []
    assert entregas_por_dia(sesion_lucg, cuenta_dos) == {}
    assert cuenta_dos not in entregas_imile_por_cuenta(sesion_lucg)
