"""Capa pura de vencimientos: rangos, antigüedad, vencimiento, retraso, días iniciados y multa (R24).

Las propiedades (hypothesis, justificada en el plan 03 de 1.1) cubren lo que una tabla de ejemplos no agota:
que los rangos particionan todos los enteros >= 0 (D-05) y que los días iniciados son el techo del retraso
sobre 24 h para cualquier duración (D-07). Solo corren sobre funciones puras, sin fixtures de base
(Pitfall 9).
"""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from app.modules.envios.plazos import BOGOTA
from app.modules.envios.vencimientos import (
    LEYENDA_POR_CONFIRMAR,
    RANGOS,
    ConfigMulta,
    EstimacionMulta,
    amarillo_desde,
    dias_antiguedad,
    dias_iniciados,
    es_vencido,
    estimar_multa,
    leer_config_multa,
    nivel,
    rango_de,
    retraso,
    riesgo_perdido_dias,
    sumar_montos,
    vence_hoy,
)

LIMITE = datetime(2026, 11, 3, 23, 59, tzinfo=BOGOTA)


# --- rangos ---


@pytest.mark.parametrize(
    ("dias", "esperado"),
    [(0, "0"), (1, "1"), (2, "2"), (3, "3-5"), (4, "3-5"), (5, "3-5"), (6, "6+"), (400, "6+")],
)
def test_rango_por_dias(dias: int, esperado: str) -> None:
    assert rango_de(dias) == esperado


def test_rango_negativo_se_rechaza() -> None:
    with pytest.raises(ValueError, match="negativos"):
        rango_de(-1)


@given(st.integers(min_value=0, max_value=10_000))
@example(0)
@example(5)
@example(6)
def test_rango_particiona_y_coincide(dias: int) -> None:
    contienen = [e for e, lo, hi in RANGOS if dias >= lo and (hi is None or dias <= hi)]
    assert contienen == [rango_de(dias)]


# --- antigüedad ---


def test_antiguedad_en_dias_calendario() -> None:
    llegada = datetime(2026, 11, 1, 8, 0, tzinfo=BOGOTA)
    ahora = datetime(2026, 11, 5, 12, 0, tzinfo=BOGOTA)
    assert dias_antiguedad(llegada, ahora) == 4
    assert rango_de(dias_antiguedad(llegada, ahora)) == "3-5"


def test_antiguedad_usa_el_dia_de_bogota_no_el_utc() -> None:
    llegada = datetime(2026, 11, 2, 4, 30, tzinfo=UTC)  # 01-nov 23:30 en Bogotá
    ahora = datetime(2026, 11, 2, 0, 10, tzinfo=BOGOTA)  # 05:10 UTC del mismo día UTC
    assert dias_antiguedad(llegada, ahora) == 1


def test_antiguedad_misma_fecha_es_cero() -> None:
    llegada = datetime(2026, 11, 1, 0, 5, tzinfo=BOGOTA)
    assert dias_antiguedad(llegada, datetime(2026, 11, 1, 23, 55, tzinfo=BOGOTA)) == 0


def test_antiguedad_llegada_futura_es_negativa() -> None:
    llegada = datetime(2026, 11, 3, 8, 0, tzinfo=BOGOTA)
    assert dias_antiguedad(llegada, datetime(2026, 11, 1, 8, 0, tzinfo=BOGOTA)) == -2


@pytest.mark.parametrize("cual", ["llegada", "ahora"])
def test_antiguedad_naive_se_rechaza(cual: str) -> None:
    aware = datetime(2026, 11, 1, 8, 0, tzinfo=BOGOTA)
    naive = datetime(2026, 11, 1, 8, 0)
    args = (naive, aware) if cual == "llegada" else (aware, naive)
    with pytest.raises(ValueError, match="zona horaria"):
        dias_antiguedad(*args)


# --- vencido ---


def test_vencido_en_el_limite_exacto_no() -> None:
    assert es_vencido(LIMITE, LIMITE) is False


def test_vencido_un_segundo_despues() -> None:
    assert es_vencido(LIMITE, LIMITE + timedelta(seconds=1)) is True


def test_vencido_antes_del_limite_no() -> None:
    assert es_vencido(LIMITE, LIMITE - timedelta(hours=3)) is False


def test_vencido_sin_fecha_limite_no() -> None:
    assert es_vencido(None, datetime(2030, 1, 1, tzinfo=UTC)) is False


def test_vencido_compara_instantes_en_zonas_distintas() -> None:
    assert es_vencido(LIMITE, LIMITE.astimezone(UTC) + timedelta(seconds=1)) is True


# --- retraso ---


def test_retraso_es_referencia_menos_limite() -> None:
    assert retraso(LIMITE, LIMITE + timedelta(hours=5)) == timedelta(hours=5)


def test_retraso_no_depende_de_la_zona() -> None:
    ref = datetime(2026, 11, 4, 10, 0, tzinfo=BOGOTA)
    assert retraso(LIMITE, ref) == retraso(LIMITE.astimezone(UTC), ref.astimezone(UTC))


def test_retraso_borde_23_59_30_cuenta_un_dia() -> None:
    # Pitfall 1: el corte es 23:59:00, una entrega a las 23:59:30 llega 30 s tarde.
    r = retraso(LIMITE, LIMITE + timedelta(seconds=30))
    assert r == timedelta(seconds=30)
    assert dias_iniciados(r) == 1


# --- días iniciados ---


@pytest.mark.parametrize(
    ("r", "esperado"),
    [
        (timedelta(0), 0),
        (timedelta(seconds=-1), 0),
        (timedelta(days=-3), 0),
        (timedelta(microseconds=1), 1),
        (timedelta(minutes=1), 1),
        (timedelta(hours=24), 1),
        (timedelta(hours=24, seconds=1), 2),
        (timedelta(hours=24, microseconds=1), 2),
        (timedelta(hours=48), 2),
    ],
)
def test_dias_iniciados_bordes(r: timedelta, esperado: int) -> None:
    assert dias_iniciados(r) == esperado


@given(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=400)))
@example(timedelta(days=1))
@example(timedelta(days=1, seconds=1))
def test_dias_iniciados_es_el_techo(r: timedelta) -> None:
    d = dias_iniciados(r)
    assert d >= 1
    assert (d - 1) * 86_400 < r.total_seconds() <= d * 86_400


# --- multa (valores sintéticos, D-09: nunca montos reales sin contrato) ---

UN_MINUTO = timedelta(minutes=1)
POR_CONFIRMAR = EstimacionMulta("POR_CONFIRMAR", None)


def _cfg(tipo: str | None, valor: Any, flete: Any = None) -> ConfigMulta:
    return leer_config_multa({"multa": {"tipo": tipo, "valor": valor}, "flete_por_envio": flete})


def test_multa_leyenda_por_confirmar() -> None:
    assert LEYENDA_POR_CONFIRMAR == "por confirmar: gerencia"


@pytest.mark.parametrize(
    "reglas",
    [
        {},
        {"multa": None},
        {"multa": {"tipo": None, "valor": None}},
        {"multa": {"tipo": "FIJO_POR_ENVIO", "valor": None}},
        {"multa": {"tipo": None, "valor": 1000}},
        {"multa": {"tipo": "PORCENTAJE_FLETE", "valor": 10}, "flete_por_envio": None},
        {"multa": {"tipo": "PORCENTAJE_FLETE", "valor": 10}},
    ],
)
def test_multa_por_confirmar_sin_monto(reglas: dict[str, Any]) -> None:
    cfg = leer_config_multa(reglas)
    assert cfg.por_confirmar is True
    assert estimar_multa(cfg, UN_MINUTO) == POR_CONFIRMAR
    assert estimar_multa(cfg, timedelta(days=30)) == POR_CONFIRMAR


def test_multa_sin_reglas_lee_todo_null() -> None:
    assert leer_config_multa({}) == ConfigMulta(None, None, None)
    assert leer_config_multa({"multa": {"tipo": None, "valor": None}}) == ConfigMulta(None, None, None)


@pytest.mark.parametrize("r", [UN_MINUTO, timedelta(hours=25), timedelta(days=40)])
def test_multa_fijo_por_envio_no_depende_del_retraso(r: timedelta) -> None:
    assert estimar_multa(_cfg("FIJO_POR_ENVIO", 15000), r) == EstimacionMulta(
        "CALCULADA", Decimal("15000.00")
    )


@pytest.mark.parametrize(
    ("r", "esperado"),
    [(UN_MINUTO, "2500.50"), (timedelta(hours=24), "2500.50"), (timedelta(hours=25), "5001.00")],
)
def test_multa_fijo_por_dia_por_dia_iniciado(r: timedelta, esperado: str) -> None:
    assert estimar_multa(_cfg("FIJO_POR_DIA", 2500.5), r) == EstimacionMulta("CALCULADA", Decimal(esperado))


@pytest.mark.parametrize("r", [timedelta(hours=1), timedelta(days=10)])
def test_multa_porcentaje_flete_una_vez_por_envio(r: timedelta) -> None:
    cfg = _cfg("PORCENTAJE_FLETE", 10, 7333)
    assert estimar_multa(cfg, r) == EstimacionMulta("CALCULADA", Decimal("733.30"))


def test_multa_redondeo_half_up() -> None:
    assert estimar_multa(_cfg("PORCENTAJE_FLETE", 33.333, 100), UN_MINUTO).monto == Decimal("33.33")
    assert estimar_multa(_cfg("FIJO_POR_ENVIO", 0.005), UN_MINUTO).monto == Decimal("0.01")
    assert estimar_multa(_cfg("FIJO_POR_ENVIO", 0.004), UN_MINUTO).monto == Decimal("0.00")


def test_multa_monto_es_decimal_exacto() -> None:
    # 0.1 + 0.2 en float no es 0.3; con Decimal(str(x)) y 3 días sí da 0.30 exacto por día.
    monto = estimar_multa(_cfg("FIJO_POR_DIA", 0.1), timedelta(days=3)).monto
    assert isinstance(monto, Decimal)
    assert monto == Decimal("0.30")


def test_multa_valor_cero_es_calculada() -> None:
    assert estimar_multa(_cfg("FIJO_POR_ENVIO", 0), UN_MINUTO) == EstimacionMulta(
        "CALCULADA", Decimal("0.00")
    )


@pytest.mark.parametrize(
    "reglas",
    [
        {"multa": {"tipo": "OTRO", "valor": 1}},
        {"multa": {"tipo": 1, "valor": 1}},
        {"multa": {"tipo": "FIJO_POR_ENVIO", "valor": True}},
        {"multa": {"tipo": "FIJO_POR_ENVIO", "valor": -1}},
        {"multa": {"tipo": "FIJO_POR_ENVIO", "valor": "abc"}},
        {"multa": {"tipo": "FIJO_POR_ENVIO", "valor": "10"}},
        {"multa": {"tipo": "FIJO_POR_ENVIO", "valor": float("nan")}},
        {"multa": {"tipo": "FIJO_POR_ENVIO", "valor": float("inf")}},
        {"multa": {"tipo": "PORCENTAJE_FLETE", "valor": 10}, "flete_por_envio": False},
        {"multa": {"tipo": "PORCENTAJE_FLETE", "valor": 10}, "flete_por_envio": -5},
        {"multa": "FIJO_POR_ENVIO"},
        {"multa": [1, 2]},
    ],
)
def test_multa_invalida_se_rechaza(reglas: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        leer_config_multa(reglas)


@pytest.mark.parametrize("r", [timedelta(0), timedelta(seconds=-1)])
def test_multa_sin_retraso_se_rechaza(r: timedelta) -> None:
    with pytest.raises(ValueError, match="retraso positivo"):
        estimar_multa(_cfg("FIJO_POR_ENVIO", 1000), r)


_retrasos = st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=400))
_valores = st.decimals(min_value=0, max_value=1_000_000, places=2, allow_nan=False, allow_infinity=False)


@given(_valores, _retrasos, _retrasos)
def test_multa_fijo_por_dia_no_decrece_con_el_retraso(valor: Decimal, a: timedelta, b: timedelta) -> None:
    cfg = ConfigMulta("FIJO_POR_DIA", valor, None)
    menor, mayor = sorted((a, b))
    m1, m2 = estimar_multa(cfg, menor).monto, estimar_multa(cfg, mayor).monto
    assert m1 is not None and m2 is not None
    assert m1 <= m2


@given(_valores, _valores, _retrasos, _retrasos)
def test_multa_fija_y_porcentaje_no_dependen_del_retraso(
    valor: Decimal, flete: Decimal, a: timedelta, b: timedelta
) -> None:
    for cfg in (ConfigMulta("FIJO_POR_ENVIO", valor, None), ConfigMulta("PORCENTAJE_FLETE", valor, flete)):
        assert estimar_multa(cfg, a) == estimar_multa(cfg, b)


# --- sumar montos ---


def test_sumar_redondeados_por_envio() -> None:
    cfg = _cfg("FIJO_POR_ENVIO", 0.005)
    estimaciones = [estimar_multa(cfg, UN_MINUTO) for _ in range(3)]
    assert sumar_montos(cfg, estimaciones) == EstimacionMulta("CALCULADA", Decimal("0.03"))


def test_sumar_lista_vacia_es_cero() -> None:
    assert sumar_montos(_cfg("FIJO_POR_DIA", 100), []) == EstimacionMulta("CALCULADA", Decimal("0.00"))


def test_sumar_con_config_por_confirmar() -> None:
    assert sumar_montos(leer_config_multa({}), []) == POR_CONFIRMAR


def test_sumar_con_una_estimacion_por_confirmar() -> None:
    cfg = _cfg("FIJO_POR_ENVIO", 10)
    estimaciones = [EstimacionMulta("CALCULADA", Decimal("10.00")), POR_CONFIRMAR]
    assert sumar_montos(cfg, estimaciones) == POR_CONFIRMAR


def test_sumar_acepta_iterables() -> None:
    cfg = _cfg("FIJO_POR_DIA", 10)
    total = sumar_montos(cfg, (estimar_multa(cfg, timedelta(hours=h)) for h in (1, 25, 49)))
    assert total == EstimacionMulta("CALCULADA", Decimal("60.00"))


# --- riesgo de perdido ---


@pytest.mark.parametrize(("reglas", "esperado"), [({}, None), ({"riesgo_perdido_dias": None}, None)])
def test_riesgo_perdido_sin_valor(reglas: dict[str, Any], esperado: None) -> None:
    assert riesgo_perdido_dias(reglas) is esperado


def test_riesgo_perdido_con_valor() -> None:
    assert riesgo_perdido_dias({"riesgo_perdido_dias": 10}) == 10


@pytest.mark.parametrize("valor", [0, -1, True, "10", 10.0])
def test_riesgo_perdido_invalido(valor: Any) -> None:
    with pytest.raises(ValueError, match="riesgo_perdido_dias"):
        riesgo_perdido_dias({"riesgo_perdido_dias": valor})


# --- vence hoy (D-11 de 3.1) ---

HOY_8 = datetime(2026, 12, 11, 8, 0, tzinfo=BOGOTA)


def test_vence_hoy_limite_hoy_mas_tarde() -> None:
    assert vence_hoy(datetime(2026, 12, 11, 23, 0, tzinfo=BOGOTA), HOY_8)


def test_vence_hoy_limite_ya_pasado_es_vencido() -> None:
    assert not vence_hoy(datetime(2026, 12, 11, 7, 0, tzinfo=BOGOTA), HOY_8)


def test_vence_hoy_limite_manana() -> None:
    assert not vence_hoy(datetime(2026, 12, 12, 0, 0, tzinfo=BOGOTA), HOY_8)


def test_vence_hoy_sin_limite() -> None:
    assert not vence_hoy(None, HOY_8)


def test_vence_hoy_en_el_mismo_instante_no_esta_vencido() -> None:
    """Estricto como `es_vencido` (D-01): en la fecha límite todavía no vence."""
    assert vence_hoy(HOY_8, HOY_8)


def test_vence_hoy_usa_el_dia_de_bogota_y_no_el_de_utc() -> None:
    """Hoy 20:00 Bogotá = mañana 01:00 UTC: sigue siendo hoy en Bogotá."""
    limite = datetime(2026, 12, 12, 1, 0, tzinfo=UTC)
    assert vence_hoy(limite, HOY_8)
    assert vence_hoy(limite, HOY_8.astimezone(UTC))


@pytest.mark.parametrize(
    ("limite", "ahora"),
    [
        (datetime(2026, 12, 11, 23, 0), HOY_8),
        (datetime(2026, 12, 11, 23, 0, tzinfo=BOGOTA), datetime(2026, 12, 11, 8, 0)),
    ],
)
def test_vence_hoy_exige_zona_horaria(limite: datetime, ahora: datetime) -> None:
    with pytest.raises(ValueError, match="zona horaria"):
        vence_hoy(limite, ahora)


# --- semáforo (D-14 de 4.3) ---

#: La misma tabla que lee `packages/ui` para la comparación en TypeScript.
CASOS = json.loads(
    (Path(__file__).parents[4] / "packages/ui/src/lib/plazo.casos.json").read_text(encoding="utf-8")
)


def _instante(valor: str | None) -> datetime | None:
    return None if valor is None else datetime.fromisoformat(valor)


@pytest.mark.parametrize("caso", CASOS, ids=[c["nombre"] for c in CASOS])
def test_nivel_con_la_tabla_comun(caso: dict[str, Any]) -> None:
    ahora = _instante(caso["ahora"])
    assert ahora is not None
    limite, desde = _instante(caso["limite"]), _instante(caso["amarillo_desde"])
    assert nivel(limite, desde, ahora) == caso["nivel"]


def test_nivel_vence_con_un_microsegundo() -> None:
    # Fuera de la tabla común: `Date` de JavaScript solo llega al milisegundo.
    assert nivel(LIMITE, None, LIMITE + timedelta(microseconds=1)) == "error"


def test_amarillo_desde_es_el_limite_menos_las_horas() -> None:
    assert amarillo_desde(LIMITE, 24) == LIMITE - timedelta(hours=24)
    assert amarillo_desde(None, 24) is None


def test_amarillo_desde_naive_se_rechaza() -> None:
    with pytest.raises(ValueError, match="zona horaria"):
        amarillo_desde(datetime(2026, 12, 9, 23, 59), 24)


_NAIVE = datetime(2026, 12, 9, 8, 0)


@pytest.mark.parametrize(
    ("limite", "desde", "ahora"),
    [(_NAIVE, LIMITE, LIMITE), (LIMITE, _NAIVE, LIMITE), (LIMITE, LIMITE, _NAIVE), (None, None, _NAIVE)],
)
def test_nivel_exige_zona_horaria(limite: datetime | None, desde: datetime | None, ahora: datetime) -> None:
    with pytest.raises(ValueError, match="zona horaria"):
        nivel(limite, desde, ahora)
