"""Lecturas tipadas de entregas IMILE para otros módulos (ADR-006; R25, D-11 de 1.3)."""

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conectores.imile import lectura
from app.modules.envios.consulta import (
    dias_de_entrega,
    entregas_imile_del_dia,
    entregas_imile_por_cuenta,
    entregas_por_dia,
    guias_aliado,
)
from app.modules.envios.plazos import BOGOTA
from tests.conectores.imile.conftest import fixture_bytes, hacer_libro, importar_bytes, importar_fixture

DIA = date(2026, 11, 4)
FORMATO = "%Y-%m-%d %H:%M:%S"


def _contexto(
    s: Session, tipo: str = "lucg", org: uuid.UUID | None = None, roles: list[str] | None = None
) -> None:
    s.execute(
        text("select app.set_contexto(:t, cast(:o as uuid), :r)"),
        {"t": tipo, "o": org, "r": ["coordinador"] if roles is None else roles},
    )


def _libro(nombre: str, filas: list[dict[str, Any]]) -> bytes:
    """Libro con la cabecera de la fixture `nombre` y las filas dadas (valores por nombre de columna)."""
    _, originales = lectura.leer(fixture_bytes(nombre))
    cabecera = list(originales[0].valores)
    return hacer_libro(cabecera, [[f.get(c) for c in cabecera] for f in filas])


def _fila(nombre: str, i: int = 0) -> dict[str, Any]:
    return dict(lectura.leer(fixture_bytes(nombre))[1][i].valores)


def _eventos_entrega(s: Session, cuenta: uuid.UUID) -> int:
    _contexto(s)
    sql = "select count(*) from app.eventos where cuenta_id = :c and tipo = 'IMILE_ENTREGA'"
    return int(s.execute(text(sql), {"c": cuenta}).scalar_one())


def test_entregas_del_dia_con_llegada(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    importar_fixture(sesion_lucg, cuenta_imile, "llegada.xlsx")
    importar_fixture(sesion_lucg, cuenta_imile, "entregas_dia.xlsx")
    _contexto(sesion_lucg)
    entregas = entregas_imile_del_dia(sesion_lucg, cuenta_imile, DIA)
    assert len(entregas) == 13
    assert all(e.hora.utcoffset() is not None for e in entregas)
    assert all(e.hora.astimezone(BOGOTA).date() == DIA for e in entregas)
    assert all(e.municipio_llegada is not None for e in entregas)
    assert all("_servidor" not in e.payload for e in entregas)
    assert entregas == sorted(entregas, key=lambda e: (e.hora, e.evento_id))
    assert entregas_imile_del_dia(sesion_lucg, cuenta_imile, date(2026, 11, 3)) == []


def test_entregas_del_dia_usa_el_dia_de_bogota(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    fila = _fila("entregas_dia.xlsx")
    fila["Delivered time"] = "2026-11-04 23:30:00"  # 04:30 UTC del 5 de noviembre
    importar_bytes(sesion_lucg, cuenta_imile, _libro("entregas_dia.xlsx", [fila]))
    _contexto(sesion_lucg)
    (entrega,) = entregas_imile_del_dia(sesion_lucg, cuenta_imile, DIA)
    assert entrega.hora.astimezone(BOGOTA) == datetime(2026, 11, 4, 23, 30, tzinfo=BOGOTA)
    assert entregas_imile_del_dia(sesion_lucg, cuenta_imile, date(2026, 11, 5)) == []
    assert entregas_por_dia(sesion_lucg, cuenta_imile) == {DIA: 1}


def test_conflicto_no_aparece_ni_se_cuenta(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    importar_fixture(sesion_lucg, cuenta_imile, "entregas_dia.xlsx")
    fila = _fila("entregas_dia.xlsx")
    hora = datetime.strptime(fila["Delivered time"], FORMATO) + timedelta(minutes=1)
    fila["Delivered time"] = hora.strftime(FORMATO)
    imp = importar_bytes(sesion_lucg, cuenta_imile, _libro("entregas_dia.xlsx", [fila]))
    assert imp.conteos.conflictos == 1
    assert _eventos_entrega(sesion_lucg, cuenta_imile) == 14  # el conflicto sí es un evento
    assert len(entregas_imile_del_dia(sesion_lucg, cuenta_imile, DIA)) == 13
    assert entregas_por_dia(sesion_lucg, cuenta_imile) == {DIA: 13}


def test_sin_llegada_municipio_null(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    importar_fixture(sesion_lucg, cuenta_imile, "entregas_mes.xlsx")
    _contexto(sesion_lucg)
    dias = entregas_por_dia(sesion_lucg, cuenta_imile)
    entregas = [e for d in dias for e in entregas_imile_del_dia(sesion_lucg, cuenta_imile, d)]
    assert entregas
    assert all(e.municipio_llegada is None for e in entregas)


def test_dias_de_entrega(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    importar_fixture(sesion_lucg, cuenta_imile, "entregas_dia.xlsx")
    _contexto(sesion_lucg)
    envios = [e.envio_id for e in entregas_imile_del_dia(sesion_lucg, cuenta_imile, DIA)]
    assert dias_de_entrega(sesion_lucg, envios) == [DIA]
    assert dias_de_entrega(sesion_lucg, []) == []
    assert dias_de_entrega(sesion_lucg, [uuid.uuid4()]) == []


def test_entregas_por_dia_suma_y_rango(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    importar_fixture(sesion_lucg, cuenta_imile, "entregas_mes.xlsx")
    importar_fixture(sesion_lucg, cuenta_imile, "entregas_dia.xlsx")
    total = _eventos_entrega(sesion_lucg, cuenta_imile)
    por_dia = entregas_por_dia(sesion_lucg, cuenta_imile)
    assert sum(por_dia.values()) == total
    assert list(por_dia) == sorted(por_dia)
    dias = list(por_dia)
    desde, hasta = dias[1], dias[-2]
    acotado = entregas_por_dia(sesion_lucg, cuenta_imile, desde=desde, hasta=hasta)
    assert acotado == {d: n for d, n in por_dia.items() if desde <= d <= hasta}
    assert entregas_por_dia(sesion_lucg, cuenta_imile, desde=dias[-1]) == {dias[-1]: por_dia[dias[-1]]}
    assert entregas_por_dia(sesion_lucg, cuenta_imile, hasta=dias[0]) == {dias[0]: por_dia[dias[0]]}


def test_cuentas_y_guias(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    importar_fixture(sesion_lucg, cuenta_imile, "entregas_dia.xlsx")
    _contexto(sesion_lucg)
    por_cuenta = entregas_imile_por_cuenta(sesion_lucg)
    assert cuenta_imile in por_cuenta
    assert por_cuenta[cuenta_imile] == entregas_por_dia(sesion_lucg, cuenta_imile)
    entregas = entregas_imile_del_dia(sesion_lucg, cuenta_imile, DIA)
    guias = guias_aliado(sesion_lucg, [e.envio_id for e in entregas])
    assert guias == {e.envio_id: e.payload["guia"] for e in entregas}
    assert guias_aliado(sesion_lucg, []) == {}


def test_rls_cuenta_ajena_no_ve_entregas(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    importar_fixture(sesion_lucg, cuenta_imile, "entregas_dia.xlsx")
    _contexto(sesion_lucg, "cuenta", uuid.uuid4(), [])
    assert entregas_imile_del_dia(sesion_lucg, cuenta_imile, DIA) == []
    assert entregas_por_dia(sesion_lucg, cuenta_imile) == {}
    assert cuenta_imile not in entregas_imile_por_cuenta(sesion_lucg)
