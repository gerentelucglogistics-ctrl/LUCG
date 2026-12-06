"""Capa pura de liquidación: periodo, semana ISO, tarifa vigente, destino, ids y huella (D-02, D-04, D-16, D-17)."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.modules.liquidacion.calculo import (
    NAMESPACE_CARGOS,
    Tarifa,
    fecha_bogota,
    huella_cargos,
    id_cargo,
    id_reverso,
    periodo_de,
    periodo_destino,
    periodo_siguiente,
    semana_iso,
    tarifa_vigente,
)

REP = uuid.UUID(int=10)
OTRO = uuid.UUID(int=11)


def _t(n: int, desde: date, hasta: date | None = None, municipio: str | None = None, rep: uuid.UUID = REP) -> Tarifa:
    return Tarifa(uuid.UUID(int=n), rep, Decimal("1000"), desde, hasta, municipio)


def test_fecha_bogota_usa_la_fecha_de_bogota() -> None:
    assert fecha_bogota(datetime(2026, 11, 1, 4, 30, tzinfo=UTC)) == date(2026, 10, 31)
    assert periodo_de(date(2026, 10, 31)) == "2026-10"


def test_fecha_bogota_rechaza_naive() -> None:
    with pytest.raises(ValueError):
        fecha_bogota(datetime(2026, 11, 1, 4, 30))


def test_periodo_y_semana_en_bordes_de_anio() -> None:
    assert semana_iso(date(2025, 12, 29)) == "2026-W01"
    assert periodo_de(date(2025, 12, 29)) == "2025-12"
    assert semana_iso(date(2026, 12, 31)) == "2026-W53"
    assert semana_iso(date(2027, 1, 1)) == "2026-W53"
    assert periodo_de(date(2027, 1, 1)) == "2027-01"


def test_tarifa_vigente_por_fecha() -> None:
    t1 = _t(1, date(2026, 10, 1), date(2026, 10, 22))
    t2 = _t(2, date(2026, 10, 23))
    assert tarifa_vigente([t1, t2], REP, date(2026, 10, 22), None) == t1
    assert tarifa_vigente([t1, t2], REP, date(2026, 10, 23), None) == t2
    assert tarifa_vigente([t1, t2], REP, date(2026, 9, 30), None) is None


def test_tarifa_vigente_prefiere_municipio() -> None:
    g = _t(1, date(2026, 1, 1))
    m = _t(2, date(2026, 1, 1), municipio="05045")
    assert tarifa_vigente([g, m], REP, date(2026, 5, 1), "05045") == m
    assert tarifa_vigente([g, m], REP, date(2026, 5, 1), "05001") == g
    assert tarifa_vigente([g, m], REP, date(2026, 5, 1), None) == g


def test_tarifa_vigente_ignora_otro_repartidor() -> None:
    assert tarifa_vigente([_t(1, date(2026, 1, 1), rep=OTRO)], REP, date(2026, 5, 1), None) is None


def test_tarifa_vigente_desempate_determinista() -> None:
    vieja = _t(5, date(2026, 1, 1))
    nueva = _t(6, date(2026, 3, 1))
    assert tarifa_vigente([vieja, nueva], REP, date(2026, 5, 1), None) == nueva
    a = _t(3, date(2026, 3, 1))
    b = _t(4, date(2026, 3, 1))
    assert tarifa_vigente([b, a], REP, date(2026, 5, 1), None) == a


def test_periodo_destino() -> None:
    assert periodo_destino("2026-10", set()) == "2026-10"
    assert periodo_destino("2026-10", {"2026-10"}) == "2026-11"
    assert periodo_destino("2026-10", {"2026-10", "2026-11"}) == "2026-12"
    assert periodo_destino("2026-12", {"2026-12"}) == "2027-01"
    assert periodo_siguiente("2026-12") == "2027-01"


def test_uuid_namespace_y_vectores_fijos() -> None:
    assert NAMESPACE_CARGOS == uuid.UUID("179ae4f2-7b08-4121-a125-e76403405e60")
    ev = uuid.UUID(int=1)
    v1 = id_cargo(ev, "PAGO_ENTREGA", 1)
    v2 = id_cargo(ev, "PAGO_ENTREGA", 2)
    assert v1 == uuid.UUID("d8bcb653-4bf4-51ac-bdb2-6947ab578243")
    assert v2 == uuid.UUID("d1f588bf-f615-5ec9-89e1-3707dda071df")
    assert v1 != v2
    assert id_reverso(v1) == uuid.UUID("58972333-db2f-58c1-a239-3fff65c09312")
    assert id_reverso(v1) != v1


def test_huella_orden_y_valor() -> None:
    f1 = (uuid.UUID(int=1), REP, 1000, Decimal("500.00"))
    f2 = (uuid.UUID(int=2), None, 1001, Decimal("0"))
    assert huella_cargos([f1, f2]) == huella_cargos([f2, f1])
    cambiada = (uuid.UUID(int=2), None, 1001, Decimal("1"))
    assert huella_cargos([f1, f2]) != huella_cargos([f1, cambiada])


fechas = st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 12, 31))


@given(fechas)
def test_semana_iso_propiedad(d: date) -> None:
    iso = d.isocalendar()
    s = semana_iso(d)
    assert s == f"{iso.year}-W{iso.week:02d}"
    anio, semana = s.split("-W")
    assert date.fromisocalendar(int(anio), int(semana), iso.weekday) == d


@given(st.permutations([0, 1, 2, 3]), fechas)
def test_tarifa_permutaciones(orden: list[int], d: date) -> None:
    base = [
        _t(1, date(2020, 1, 1), date(2030, 1, 1)),
        _t(2, date(2025, 1, 1), None, "05045"),
        _t(3, date(2025, 1, 1)),
        _t(4, date(2026, 6, 1), None, "05045"),
    ]
    esperado = tarifa_vigente(base, REP, d, "05045")
    assert tarifa_vigente([base[i] for i in orden], REP, d, "05045") == esperado


periodos = st.builds(lambda a, m: f"{a:04d}-{m:02d}", st.integers(2000, 2100), st.integers(1, 12))


@given(periodos, st.sets(periodos, max_size=20))
def test_destino_propiedad(p: str, cerrados: set[str]) -> None:
    r = periodo_destino(p, cerrados)
    assert r >= p
    assert r not in cerrados
