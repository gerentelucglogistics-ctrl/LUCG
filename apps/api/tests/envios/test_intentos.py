"""Política de intentos del contrato, función pura (D-05..D-07; A3, A5; ADR-033 §6).

Sin base ni reloj: `ahora` y las reglas entran como parámetros. Los días se cuentan en el calendario de
America/Bogota sobre la hora efectiva del hecho (la que el lector ya resolvió con `app.hora_efectiva`).
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from app.modules.envios.intentos import (
    HORIZONTE_FECHA_ACORDADA_DIAS,
    PoliticaIntentos,
    momento_del_dia,
    politica,
    reprogramar_hasta,
)
from app.modules.envios.plazos import BOGOTA


def _h(dia: int, hora: int = 10, minuto: int = 0) -> datetime:
    """Hora de Bogotá del día `dia` de diciembre de 2026 (los días > 31 siguen en enero)."""
    return datetime(2026, 12, 1, hora, minuto, tzinfo=BOGOTA) + timedelta(days=dia - 1)


def _d(dia: int) -> date:
    return _h(dia).date()


def _politica(fallidos: list[datetime], extras: list[datetime] | None = None, **kw: Any) -> PoliticaIntentos:
    datos: dict[str, Any] = {
        "intentos_max": 3,
        "ventana_dias": 3,
        "entregado": False,
        "ahora": _h(1, 12),
        **kw,
    }
    return politica(fallidos, extras or [], **datos)


# (caso, fallidos, extras, kw, usados, maximo, primer, vence, agotado)
CASOS: list[
    tuple[str, list[datetime], list[datetime], dict[str, Any], int, int, int | None, int | None, bool]
] = [
    ("sin fallidos", [], [], {}, 0, 3, None, None, False),
    ("dos fallidos el mismo día cuentan uno", [_h(1, 9), _h(1, 16)], [], {}, 1, 3, 1, 3, False),
    (
        "23:50 de Bogotá que sube 00:10 cuenta en su día",
        [datetime(2026, 12, 18, 4, 50, tzinfo=UTC)],
        [],
        {"ahora": datetime(2026, 12, 18, 5, 10, tzinfo=UTC)},
        1,
        3,
        17,
        19,
        False,
    ),
    ("tres fallidos en tres días agotan", [_h(1), _h(2), _h(3)], [], {"ahora": _h(3, 18)}, 3, 3, 1, 3, True),
    ("un fallido, último día de la ventana", [_h(1)], [], {"ahora": _h(3, 23, 59)}, 1, 3, 1, 3, False),
    ("un fallido, ventana vencida (inclusiva, A3)", [_h(1)], [], {"ahora": _h(4, 0, 1)}, 1, 3, 1, 3, True),
    (
        "entregado nunca está agotado",
        [_h(1), _h(2), _h(3)],
        [],
        {"entregado": True, "ahora": _h(9)},
        3,
        3,
        1,
        3,
        False,
    ),
    (
        "intento extra posterior reabre dentro de la ventana",
        [_h(1), _h(2), _h(3)],
        [_h(3, 18)],
        {"ahora": _h(3, 19)},
        3,
        4,
        1,
        3,
        False,
    ),
    (
        "intento extra posterior reabre fuera de la ventana (A5)",
        [_h(1), _h(2), _h(3)],
        [_h(8)],
        {"ahora": _h(9)},
        3,
        4,
        1,
        3,
        False,
    ),
    (
        "el fallido después del extra vuelve a agotar",
        [_h(1), _h(2), _h(3), _h(9)],
        [_h(8)],
        {"ahora": _h(9, 18)},
        4,
        4,
        1,
        3,
        True,
    ),
    (
        "extra anterior al último fallido suma al máximo pero no reabre la ventana",
        [_h(1), _h(2)],
        [_h(1, 18)],
        {"ahora": _h(4)},
        2,
        4,
        1,
        3,
        True,
    ),
    (
        "extra anterior al último fallido, dentro de la ventana y sin llegar al máximo",
        [_h(1), _h(2)],
        [_h(1, 18)],
        {"ahora": _h(3)},
        2,
        4,
        1,
        3,
        False,
    ),
    ("intentos_max = 1: el primer fallido agota", [_h(1)], [], {"intentos_max": 1}, 1, 1, 1, 3, True),
    ("ventana de un día", [_h(1)], [], {"ventana_dias": 1, "ahora": _h(1, 23)}, 1, 3, 1, 1, False),
    ("ventana de un día vencida", [_h(1)], [], {"ventana_dias": 1, "ahora": _h(2, 0, 30)}, 1, 3, 1, 1, True),
    ("fallidos desordenados", [_h(3), _h(1), _h(2, 8)], [], {"ahora": _h(3, 18)}, 3, 3, 1, 3, True),
    (
        "días de Bogotá, no de UTC: 19:30 y 20:30 del mismo día cuentan uno",
        [_h(5, 19, 30), _h(5, 20, 30)],
        [],
        {"ahora": _h(5, 21)},
        1,
        3,
        5,
        7,
        False,
    ),
]


@pytest.mark.parametrize(
    ("fallidos", "extras", "kw", "usados", "maximo", "primer", "vence", "agotado"),
    [c[1:] for c in CASOS],
    ids=[c[0] for c in CASOS],
)
def test_politica_por_tabla(
    fallidos: list[datetime],
    extras: list[datetime],
    kw: dict[str, Any],
    usados: int,
    maximo: int,
    primer: int | None,
    vence: int | None,
    agotado: bool,
) -> None:
    p = _politica(fallidos, extras, **kw)
    assert p.usados == usados
    assert p.maximo == maximo
    assert p.primer_intento == (None if primer is None else _d(primer))
    assert p.ventana_vence == (None if vence is None else _d(vence))
    assert p.agotado is agotado


def test_23_50_que_sube_00_10_cuenta_el_dia_del_hecho() -> None:
    """D-05: la hora efectiva es la del hecho (23:50 del 17 en Bogotá = 04:50Z del 18), nunca la de subida."""
    p = _politica(
        [datetime(2026, 12, 18, 4, 50, tzinfo=UTC)], ahora=datetime(2026, 12, 18, 5, 10, tzinfo=UTC)
    )
    assert p.primer_intento == date(2026, 12, 17)
    assert p.ventana_vence == date(2026, 12, 19)


# --- intentos extra por tramo (WR-02 de la revisión de 3.4) -------------------------------------------------


def test_dos_extras_antes_del_siguiente_fallido_suben_el_maximo_en_uno() -> None:
    """Doble envío de la decisión (otra clave) o un evento por bulto con horas distintas: una autorización."""
    p = _politica([_h(1), _h(2), _h(3)], [_h(3, 18), _h(3, 18, 1), _h(4, 9)], ahora=_h(4, 10))
    assert (p.maximo, p.agotado) == (4, False)


def test_extras_en_tramos_distintos_suman_cada_uno() -> None:
    p = _politica([_h(1), _h(2), _h(3), _h(4)], [_h(3, 18), _h(4, 18)], ahora=_h(4, 19))
    assert (p.usados, p.maximo, p.agotado) == (4, 5, False)


# --- día de la hoja (CR-01 de la revisión de 3.4) -------------------------------------------------------


def test_momento_del_dia_hoy_o_pasado_es_ahora() -> None:
    ahora = _h(3, 20)
    assert momento_del_dia(_d(3), ahora) == ahora
    assert momento_del_dia(_d(1), ahora) == ahora


def test_momento_del_dia_futuro_es_su_mediodia_de_bogota() -> None:
    assert momento_del_dia(_d(4), _h(3, 20)) == _h(4, 12)


def test_ventana_que_vence_hoy_esta_agotada_en_la_hoja_de_manana() -> None:
    """CR-01: con el día 3 como último de la ventana, el envío sigue asignable hoy (día 3 a las 20:00) pero
    no en la hoja del día 4."""
    fallidos = [_h(1), _h(3)]
    assert _politica(fallidos, ahora=momento_del_dia(_d(3), _h(3, 20))).agotado is False
    assert _politica(fallidos, ahora=momento_del_dia(_d(4), _h(3, 20))).agotado is True


# --- fecha acordada vigente -----------------------------------------------------------------------------


def test_fecha_acordada_de_la_ultima_reprogramacion_posterior() -> None:
    p = _politica(
        [_h(1), _h(2)],
        reprogramaciones=[(_h(2, 12), _d(4)), (_h(2, 14), _d(5)), (_h(1, 12), _d(9))],
        ahora=_h(2, 15),
    )
    assert p.fecha_acordada == _d(5)


def test_fecha_acordada_anterior_al_ultimo_fallido_no_vale() -> None:
    p = _politica([_h(1), _h(2)], reprogramaciones=[(_h(1, 12), _d(3))], ahora=_h(2, 15))
    assert p.fecha_acordada is None


def test_reprogramado_sin_fecha_deja_la_fecha_en_none() -> None:
    """La última reprogramación manda: sin fecha («Reprogramado», D-08 de 0.2) borra la anterior."""
    p = _politica([_h(1)], reprogramaciones=[(_h(1, 12), _d(3)), (_h(1, 13), None)], ahora=_h(1, 15))
    assert p.fecha_acordada is None


def test_sin_reprogramaciones_no_hay_fecha_acordada() -> None:
    assert _politica([_h(1)]).fecha_acordada is None


def test_sin_fallidos_vale_la_ultima_reprogramacion() -> None:
    p = _politica([], reprogramaciones=[(_h(1, 9), _d(2)), (_h(1, 8), _d(6))])
    assert p.fecha_acordada == _d(2)


# --- entradas -------------------------------------------------------------------------------------------


def test_hora_sin_zona_se_rechaza() -> None:
    with pytest.raises(ValueError, match="zona horaria"):
        _politica([datetime(2026, 12, 1, 10, 0)])
    with pytest.raises(ValueError, match="zona horaria"):
        _politica([_h(1)], ahora=datetime(2026, 12, 1, 10, 0))


def test_politica_es_inmutable() -> None:
    p = _politica([_h(1)])
    with pytest.raises(AttributeError):
        p.usados = 9  # type: ignore[misc]


# --- fecha máxima de reprogramación (D-15, ADR-034 §11) -------------------------------------------------


def _hasta(
    fallidos: list[datetime], extras: list[datetime] | None = None, *, simular_fallido: bool = True, **kw: Any
) -> date | None:
    datos: dict[str, Any] = {
        "intentos_max": 3,
        "ventana_dias": 3,
        "entregado": False,
        "ahora": _h(18, 15),
        **kw,
    }
    return reprogramar_hasta(fallidos, extras or [], simular_fallido=simular_fallido, **datos)


def test_reprogramar_hasta_primer_intento_es_el_ultimo_dia_de_la_ventana() -> None:
    """La novedad que se registra es el primer intento: la ventana de 3 días (inclusiva) va de hoy a
    hoy + 2."""
    assert _hasta([]) == date(2026, 12, 20)


def test_reprogramar_hasta_ultimo_intento_permitido_no_deja_fecha() -> None:
    """Dos fallidos en días distintos y el simulado de hoy (el tercero) agotan el máximo de 3."""
    assert _hasta([_h(16), _h(17)]) is None


def test_reprogramar_hasta_entregado_no_deja_fecha() -> None:
    assert _hasta([_h(17)], entregado=True) is None


def test_reprogramar_hasta_fallido_de_hoy_y_el_simulado_cuentan_un_dia() -> None:
    """D-05: un fallido ya registrado hoy y el que se registra cuentan uno; con un fallido de ayer quedan dos
    usados de tres y la ventana (desde ayer) llega a mañana."""
    assert _hasta([_h(17), _h(18, 9)]) == date(2026, 12, 19)


def test_reprogramar_hasta_sin_simular_usa_solo_lo_registrado() -> None:
    """La consola (lista «Novedades») no registra un fallido: con un intento de hace dos días y ventana de 3
    queda hoy; sin intentos no hay ventana y vale todo el horizonte."""
    assert _hasta([_h(16)], simular_fallido=False) == date(2026, 12, 18)
    assert _hasta([], simular_fallido=False) == date(2026, 12, 18) + timedelta(
        days=HORIZONTE_FECHA_ACORDADA_DIAS
    )
    assert _hasta([_h(15)], simular_fallido=False) is None


def test_reprogramar_hasta_intento_extra_sin_usar_extiende_la_ventana() -> None:
    """A5: sin simular, un extra posterior al último fallido no está agotado aunque la ventana venza: vale
    todo el horizonte, como lo admite la API. Simulando el fallido de hoy, el extra queda usado."""
    fallidos, extras = [_h(14), _h(15), _h(16)], [_h(17)]
    assert _hasta(fallidos, extras, simular_fallido=False) == date(2026, 12, 25)
    assert _hasta(fallidos, extras) is None


@pytest.mark.parametrize("simular_fallido", [True, False])
@pytest.mark.parametrize(
    ("fallidos", "extras", "kw"),
    [
        ([], [], {}),
        ([_h(17)], [], {}),
        ([_h(16), _h(17)], [], {}),
        ([_h(14), _h(15), _h(16)], [_h(17)], {}),
        ([_h(14), _h(15), _h(16)], [_h(17)], {"ventana_dias": 10}),
        ([_h(17)], [], {"intentos_max": 5, "ventana_dias": 10}),
        ([_h(10)], [_h(11)], {}),
        ([_h(17)], [], {"entregado": True}),
    ],
    ids=[
        "sin",
        "uno",
        "dos",
        "extra",
        "extra-ventana-larga",
        "contrato-largo",
        "vencido-con-extra",
        "entregado",
    ],
)
def test_reprogramar_hasta_coincide_con_la_politica(
    fallidos: list[datetime], extras: list[datetime], kw: dict[str, Any], simular_fallido: bool
) -> None:
    """Propiedad (T-3.5-11): para cada día d del horizonte, d <= reprogramar_hasta si y solo si `politica`
    evaluada en `momento_del_dia(d, ahora)` no está agotada; con None ningún día pasa."""
    ahora = _h(18, 15)
    datos: dict[str, Any] = {"intentos_max": 3, "ventana_dias": 3, "entregado": False, **kw}
    hasta = reprogramar_hasta(fallidos, extras, ahora=ahora, simular_fallido=simular_fallido, **datos)
    con_hoy = [*fallidos, ahora] if simular_fallido else fallidos
    for n in range(HORIZONTE_FECHA_ACORDADA_DIAS + 1):
        d = date(2026, 12, 18) + timedelta(days=n)
        p = politica(con_hoy, extras, ahora=momento_del_dia(d, ahora), **datos)
        if kw.get("entregado"):
            assert hasta is None
        else:
            assert (hasta is not None and d <= hasta) is (not p.agotado), d
