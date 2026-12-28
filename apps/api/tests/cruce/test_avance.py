"""La regla de los diez días (ADR-038 §5, D-07, D-08, D-10): tabla de casos, sin base ni reloj."""

from collections.abc import Mapping
from datetime import date, datetime
from itertools import product

import pytest

from app.modules.cruce.avance import (
    META,
    Avance,
    Aviso,
    Casilla,
    DiaCruce,
    Efecto,
    Llave,
    Reinicio,
    SituacionAvance,
    avance,
    resultado_del_dia,
)
from app.modules.cruce.tipos import Concepto, Resultado, SituacionCruce
from app.modules.envios.plazos import BOGOTA

SIN = Resultado.SIN_DIFERENCIAS
EXPLICADO = Resultado.EXPLICADO
PENDIENTE = Resultado.POR_EXPLICAR
ERROR = Resultado.ERROR_PLATAFORMA
ESPERA = Resultado.EN_ESPERA
QUIETO = Resultado.SIN_MOVIMIENTO


def _d(n: int) -> date:
    """El día `n` de enero de 2027."""
    return date(2027, 1, n)


def _hora(n: int, hora: int = 10) -> datetime:
    return datetime(2027, 1, n, hora, tzinfo=BOGOTA)


def _dia(
    n: int,
    resultado: Resultado = SIN,
    *,
    operacion: bool | None = None,
    sin_causa: int | None = None,
    error_desde: datetime | None = None,
) -> DiaCruce:
    if operacion is None:
        operacion = resultado is not QUIETO
    if sin_causa is None:
        sin_causa = 1 if resultado is PENDIENTE else 0
    if error_desde is None and resultado is ERROR:
        error_desde = _hora(n + 1)
    return DiaCruce(_d(n), resultado, operacion, sin_causa, error_desde)


def _avance(
    *dias: DiaCruce,
    inicio: int | None = 1,
    corregidos: Mapping[int, datetime] | None = None,
    hasta: int | None = None,
    primero: int | None = None,
) -> Avance:
    return avance(
        dias,
        None if inicio is None else _d(inicio),
        {_d(n): h for n, h in (corregidos or {}).items()},
        hasta=max(d.dia for d in dias) if hasta is None else _d(hasta),
        primer_inicio=None if primero is None else _d(primero),
    )


def _efectos(a: Avance, *dias: int) -> list[tuple[Efecto, int | None]]:
    return [(a.efectos[_d(n)].efecto, a.efectos[_d(n)].numero) for n in dias]


# --- el resultado del día ---------------------------------------------------------------------------------

_LLAVE: Llave = ("G-1", Concepto.ENTREGAS, SituacionCruce.APP_SIN_ARCHIVO)
_OTRA: Llave = ("G-2", Concepto.LLEGADAS, SituacionCruce.VISTO_SIN_ARCHIVO)


@pytest.mark.parametrize(
    ("diferencias", "causas", "esperado"),
    [
        ([], {}, SIN),
        ([_LLAVE], {}, PENDIENTE),
        ([_LLAVE, _OTRA], {_LLAVE: "OTRA"}, PENDIENTE),
        ([_LLAVE, _OTRA], {_LLAVE: "OTRA", _OTRA: "ERROR_IMILE"}, EXPLICADO),
        ([_LLAVE, _OTRA], {_OTRA: "ERROR_PLATAFORMA"}, ERROR),
        # La causa de una diferencia que ya no está no cuenta para el resultado.
        ([], {_LLAVE: "OTRA"}, SIN),
        ([_OTRA], {_LLAVE: "ERROR_PLATAFORMA"}, PENDIENTE),
    ],
)
def test_resultado_con_operacion(
    diferencias: list[Llave], causas: dict[Llave, str], esperado: Resultado
) -> None:
    assert (
        resultado_del_dia(en_espera=False, hubo_operacion=True, diferencias=diferencias, causas=causas)
        is esperado
    )


def test_las_llaves_leidas_de_la_base_sirven_igual() -> None:
    guardada: Llave = ("G-1", "ENTREGAS", "APP_SIN_ARCHIVO")

    assert (
        resultado_del_dia(
            en_espera=False, hubo_operacion=True, diferencias=[guardada], causas={_LLAVE: "OTRA"}
        )
        is EXPLICADO
    )


def test_sin_movimiento_solo_sin_operacion_sin_diferencias_y_sin_espera() -> None:
    casos: list[tuple[list[Llave], dict[Llave, str]]] = [
        ([], {}),
        ([], {_LLAVE: "OTRA"}),
        ([_LLAVE], {}),
        ([_LLAVE], {_LLAVE: "OTRA"}),
        ([_LLAVE], {_LLAVE: "ERROR_PLATAFORMA"}),
        ([_LLAVE, _OTRA], {_LLAVE: "OTRA"}),
    ]
    vistos = set()
    for en_espera, operacion, (diferencias, causas) in product((True, False), (True, False), casos):
        resultado = resultado_del_dia(
            en_espera=en_espera, hubo_operacion=operacion, diferencias=diferencias, causas=causas
        )
        vistos.add(resultado)
        assert (resultado is QUIETO) == (not en_espera and not operacion and not diferencias)
        assert (resultado is ESPERA) == en_espera
    assert vistos == set(Resultado)


@pytest.mark.parametrize("operacion", [True, False])
def test_dia_sin_diferencias(operacion: bool) -> None:
    """(a) y (b): con operación, aunque los archivos no traigan llegadas ni entregas, suma."""
    resultado = resultado_del_dia(en_espera=False, hubo_operacion=operacion, diferencias=[], causas={})
    a = _avance(_dia(1, resultado, operacion=operacion))

    assert resultado is (SIN if operacion else QUIETO)
    assert _efectos(a, 1) == [(Efecto.SUMA, 1) if operacion else (Efecto.NO_SUMA, None)]


@pytest.mark.parametrize(
    "llave",
    [
        ("G-1", Concepto.RECONTEO, SituacionCruce.RECONTEO_NO_COINCIDE),
        ("G-1", Concepto.ENTREGAS, SituacionCruce.HISTORIA_ILEGIBLE),
        ("G-1", Concepto.LLEGADAS, SituacionCruce.PLATAFORMA_SIN_ARCHIVO),
        ("G-1", Concepto.PENDIENTES, SituacionCruce.PENDIENTE_DISTINTO),
    ],
)
@pytest.mark.parametrize(
    ("causa", "resultado", "efecto"),
    [
        (None, PENDIENTE, Efecto.DETIENE),
        ("OTRA", EXPLICADO, Efecto.NO_SUMA),
        ("ERROR_PLATAFORMA", ERROR, Efecto.REINICIA),
    ],
)
def test_una_diferencia_en_un_dia_quieto_gana_sobre_sin_movimiento(
    llave: Llave, causa: str | None, resultado: Resultado, efecto: Efecto
) -> None:
    """(c) del ADR-038 §5."""
    obtenido = resultado_del_dia(
        en_espera=False,
        hubo_operacion=False,
        diferencias=[llave],
        causas={} if causa is None else {llave: causa},
    )
    a = _avance(_dia(1), _dia(2, obtenido, operacion=False), _dia(3))

    assert obtenido is resultado
    assert a.efectos[_d(2)].efecto is efecto


# --- los días seguidos ------------------------------------------------------------------------------------


def test_diez_dias_buenos_con_dos_domingos_en_medio() -> None:
    domingos = (3, 10)
    a = _avance(*(_dia(n, QUIETO if n in domingos else SIN) for n in range(1, 13)))

    assert a.situacion is SituacionAvance.COMPLETO
    assert a.numero == META == 10
    assert a.completado_el == _d(12)
    assert _efectos(a, 3, 4, 12) == [(Efecto.NO_SUMA, None), (Efecto.SUMA, 3), (Efecto.SUMA, 10)]
    assert a.casillas == tuple(
        Casilla(numero, _d(n))
        for numero, n in enumerate((n for n in range(1, 13) if n not in domingos), start=1)
    )
    assert a.aviso is None and a.reinicio is None


def test_con_nueve_sigue_en_curso() -> None:
    a = _avance(*(_dia(n) for n in range(1, 10)))

    assert (a.situacion, a.numero, a.completado_el) == (SituacionAvance.EN_CURSO, 9, None)


def test_el_numero_sigue_despues_de_diez() -> None:
    a = _avance(*(_dia(n) for n in range(1, 12)))

    assert _efectos(a, 11) == [(Efecto.SUMA, 11)]
    assert (a.numero, a.completado_el, len(a.casillas)) == (11, _d(10), 10)


def test_el_logro_queda_aunque_despues_haya_un_error() -> None:
    a = _avance(*(_dia(n) for n in range(1, 11)), _dia(11, ERROR))

    assert (a.situacion, a.numero, a.completado_el, a.casillas) == (SituacionAvance.COMPLETO, 0, _d(10), ())
    assert a.aviso == Aviso(ERROR, _d(11), None)


def test_un_error_corregido_vuelve_a_empezar_el_dia_siguiente() -> None:
    a = _avance(_dia(12), _dia(13, ERROR), _dia(14), _dia(15), inicio=12, corregidos={13: _hora(14, 18)})

    assert _efectos(a, 12, 13, 14, 15) == [
        (Efecto.SUMA, 1),
        (Efecto.REINICIA, None),
        (Efecto.NO_SUMA, None),
        (Efecto.SUMA, 1),
    ]
    assert a.reinicio == Reinicio(error=_d(13), corregido_el=_d(14), vuelve_a_empezar=_d(15))
    assert (a.numero, a.casillas, a.aviso) == (1, (Casilla(1, _d(15)),), None)


def test_la_fecha_de_la_correccion_es_la_de_bogota() -> None:
    # 14 de enero a las 23:00 de Bogotá, escrito en UTC: ya es el 15 fuera de Colombia.
    corregido = datetime.fromisoformat("2027-01-15T04:00:00+00:00")
    a = _avance(_dia(13, ERROR), _dia(14), _dia(15), inicio=13, corregidos={13: corregido})

    assert _efectos(a, 14, 15) == [(Efecto.NO_SUMA, None), (Efecto.SUMA, 1)]


def test_un_error_sin_corregir_deja_todo_sin_sumar() -> None:
    a = _avance(_dia(13, ERROR), _dia(14), _dia(15, PENDIENTE), _dia(16, ESPERA), _dia(20), inicio=13)

    assert [e.efecto for e in a.efectos.values()] == [Efecto.REINICIA] + [Efecto.NO_SUMA] * 7
    assert (a.numero, a.reinicio) == (0, None)
    assert a.aviso == Aviso(ERROR, _d(13), None)


def test_otra_causa_de_error_despues_de_corregido_lo_deja_sin_corregir() -> None:
    error = _dia(13, ERROR, error_desde=_hora(16))
    a = _avance(error, _dia(14), _dia(15), inicio=13, corregidos={13: _hora(14)})

    assert _efectos(a, 14, 15) == [(Efecto.NO_SUMA, None)] * 2
    assert a.aviso == Aviso(ERROR, _d(13), None)
    assert a.reinicio is None


def test_una_correccion_a_la_misma_hora_de_la_causa_no_corrige() -> None:
    a = _avance(_dia(13, ERROR, error_desde=_hora(14)), _dia(15), inicio=13, corregidos={13: _hora(14)})

    assert _efectos(a, 15) == [(Efecto.NO_SUMA, None)]


def test_un_error_sin_la_hora_de_su_causa_no_se_da_por_corregido() -> None:
    error = DiaCruce(_d(13), ERROR, True, 0, None)
    a = _avance(error, _dia(15), inicio=13, corregidos={13: _hora(14)})

    assert _efectos(a, 13, 15) == [(Efecto.REINICIA, None), (Efecto.NO_SUMA, None)]


@pytest.mark.parametrize("resultado", [SIN, QUIETO, ESPERA, PENDIENTE])
def test_el_error_anotado_reinicia_aunque_la_diferencia_ya_no_este(resultado: Resultado) -> None:
    """Con `error_desde`, ninguna medición posterior del día rescata la racha."""
    a = _avance(_dia(1), _dia(2, resultado, error_desde=_hora(3)), _dia(3))

    assert _efectos(a, 2, 3) == [(Efecto.REINICIA, None), (Efecto.NO_SUMA, None)]
    assert a.numero == 0


def test_con_dos_errores_vuelve_a_empezar_tras_la_ultima_correccion() -> None:
    a = _avance(
        _dia(1, ERROR),
        _dia(2, ERROR),
        *(_dia(n) for n in range(3, 8)),
        corregidos={1: _hora(5), 2: _hora(3, 18)},
    )

    assert _efectos(a, 5, 6, 7) == [(Efecto.NO_SUMA, None), (Efecto.SUMA, 1), (Efecto.SUMA, 2)]
    assert a.reinicio == Reinicio(error=_d(1), corregido_el=_d(5), vuelve_a_empezar=_d(6))


def test_por_explicar_detiene_y_al_anotar_la_causa_suma() -> None:
    buenos = [_dia(n) for n in (1, 2, 3, 5, 6)]
    antes = _avance(*buenos, _dia(4, PENDIENTE, sin_causa=3))
    despues = _avance(*buenos, _dia(4, EXPLICADO))

    assert _efectos(antes, 4, 5, 6) == [
        (Efecto.DETIENE, None),
        (Efecto.POR_DEFINIR, None),
        (Efecto.POR_DEFINIR, None),
    ]
    assert (antes.numero, len(antes.casillas)) == (3, 3)
    assert antes.aviso == Aviso(PENDIENTE, _d(4), 3)
    assert _efectos(despues, 4, 5, 6) == [(Efecto.SUMA, 4), (Efecto.SUMA, 5), (Efecto.SUMA, 6)]
    assert despues.aviso is None


def test_cada_dia_por_explicar_detiene() -> None:
    a = _avance(_dia(1, PENDIENTE), _dia(2, PENDIENTE))

    assert _efectos(a, 1, 2) == [(Efecto.DETIENE, None)] * 2
    assert a.aviso == Aviso(PENDIENTE, _d(1), 1)


@pytest.mark.parametrize("en_medio", [[], [_dia(2, ESPERA)]], ids=["sin medición", "en espera"])
def test_un_dia_sin_medicion_se_comporta_como_en_espera(en_medio: list[DiaCruce]) -> None:
    a = _avance(_dia(1), *en_medio, _dia(3))

    assert _efectos(a, 1, 2, 3) == [(Efecto.SUMA, 1), (Efecto.POR_DEFINIR, None), (Efecto.POR_DEFINIR, None)]
    assert a.aviso == Aviso(ESPERA, _d(2), None)


def test_hasta_cuenta_los_dias_finales_sin_medicion() -> None:
    a = _avance(_dia(1), hasta=3)

    assert _efectos(a, 2, 3) == [(Efecto.POR_DEFINIR, None)] * 2


def test_un_dia_en_espera_antes_de_un_error_corregido_sigue_frenando() -> None:
    a = _avance(_dia(1, ESPERA), _dia(2, ERROR), _dia(3), _dia(4), corregidos={2: _hora(3, 18)})

    assert _efectos(a, 2, 3, 4) == [
        (Efecto.REINICIA, None),
        (Efecto.NO_SUMA, None),
        (Efecto.POR_DEFINIR, None),
    ]
    assert a.aviso == Aviso(ESPERA, _d(1), None)


def test_explicado_sin_operacion_no_suma_ni_interrumpe() -> None:
    a = _avance(_dia(1), _dia(2, EXPLICADO, operacion=False), _dia(3))

    assert _efectos(a, 2, 3) == [(Efecto.NO_SUMA, None), (Efecto.SUMA, 2)]


def test_ningun_dia_anterior_al_inicio_suma() -> None:
    piloto = [_dia(1), _dia(2, ERROR), _dia(3, PENDIENTE), _dia(4, ESPERA)]
    a = _avance(*piloto, _dia(5), inicio=5)

    assert _efectos(a, 1, 2, 3, 4) == [(Efecto.ANTES_DEL_INICIO, None)] * 4
    assert _efectos(a, 5) == [(Efecto.SUMA, 1)]
    assert a.aviso is None and a.reinicio is None


def test_sin_inicio_registrado() -> None:
    a = _avance(_dia(1), _dia(2, PENDIENTE), inicio=None)

    assert (a.situacion, a.numero, a.casillas, a.completado_el) == (SituacionAvance.SIN_INICIO, 0, (), None)
    assert a.aviso is None
    assert _efectos(a, 1, 2) == [(Efecto.ANTES_DEL_INICIO, None)] * 2


def test_los_dias_posteriores_a_hasta_no_se_cuentan() -> None:
    a = _avance(_dia(1), _dia(2), hasta=1)

    assert (a.numero, list(a.efectos)) == (1, [_d(1)])


def test_un_inicio_posterior_a_hasta_no_tiene_dias() -> None:
    a = avance([], _d(5), {}, hasta=_d(4))

    assert (a.situacion, a.numero, dict(a.efectos)) == (SituacionAvance.EN_CURSO, 0, {})


# --- el inicio se movió (ADR-038 §7) --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("corregido", "numero", "reinicia"),
    [(None, 0, False), (7, 6, True), (2, 11, False)],
    ids=["sin-corregir", "corregido-tras-el-inicio", "corregido-antes-del-inicio"],
)
def test_mover_el_inicio_no_saca_un_error_del_calculo(
    corregido: int | None, numero: int, reinicia: bool
) -> None:
    a = _avance(
        _dia(1, ERROR, error_desde=_hora(1, 12)),
        *(_dia(n) for n in range(2, 14)),
        inicio=3,
        primero=1,
        corregidos={} if corregido is None else {1: _hora(corregido)},
    )

    assert a.numero == numero
    assert (a.completado_el is not None) is (numero >= META)
    assert a.aviso == (Aviso(ERROR, _d(1), None) if corregido is None else None)
    assert (a.reinicio is not None) is reinicia
    assert _efectos(a, 1) == [(Efecto.ANTES_DEL_INICIO, None)]


def test_los_errores_del_piloto_y_lo_pendiente_de_antes_no_cuentan() -> None:
    dias = (_dia(1, ERROR), _dia(2, PENDIENTE), _dia(3, ESPERA), *(_dia(n) for n in range(4, 14)))

    assert _avance(*dias, inicio=4, primero=2).numero == META
    assert _avance(*dias, inicio=4, primero=4).numero == META
    # El primero que se registró fue posterior: se cuenta desde el vigente.
    assert _avance(*dias, inicio=4, primero=8).numero == META
