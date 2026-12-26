"""Propiedades de los indicadores: las tres tablas no se contradicen (R53; D-10 a D-13 de 4.3).

Hypothesis arma historias válidas: propone acciones y conserva solo los eventos que la derivación admite. Todo
puro, sin base. Dos cuentas, tres repartidores, envíos de 1 a 3 bultos, también con la hora del hecho
atrasada respecto a la del registro.
"""

import uuid
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.pasos import HistoriaNoDerivable, Paso, pasos
from app.modules.envios.plazos import BOGOTA
from app.modules.operacion.indicadores import FilaIndicadores, ResultadoIndicadores, calcular
from app.modules.operacion.lectura import EnvioIndicadores, Identidades
from tests.operacion.conftest import DIA, A, Ev, T, en, historia, mas

USUARIOS = tuple(uuid.uuid4() for _ in range(3))
REPARTIDORES = tuple(uuid.uuid4() for _ in range(3))
HOJAS = tuple(uuid.uuid4() for _ in range(3))
CUENTAS = (uuid.uuid4(), uuid.uuid4())
COORDINADOR = uuid.uuid4()
DAS = ("uno", "dos", "nadie")
AHORA = en(mas(60))
HASTA = mas(30)

IDENTIDADES = Identidades(
    repartidor_de_usuario=dict(zip(USUARIOS, REPARTIDORES, strict=True)),
    repartidor_de_da={(c, da): r for c in CUENTAS for da, r in zip(DAS, REPARTIDORES[:2], strict=False)},
    repartidor_de_hoja=dict(zip(HOJAS, REPARTIDORES, strict=True)),
    repartidor_de_conflicto={},
    repartidores=dict(zip(REPARTIDORES, ("Ana", "Beto", "Caro"), strict=True)),
    municipios={"05045": "Apartadó", "05837": "Turbo"},
    cuentas=dict(zip(CUENTAS, ("Una", "Otra"), strict=True)),
    origen_de_causa={"AUSENTE": "DESTINATARIO", "DANO": "LUCG", "CLIMA": "EXTERNO"},
)

# Repetidas a propósito: pesan más para que las historias lleguen a la novedad y a la entrega.
_ACCIONES = (
    *("recepcion",) * 5,
    *("novedad",) * 4,
    *("entrega", "retorno", "transferencia") * 2,
    "imile",
    "correccion",
)
_DESTINOS = (
    EstadoOperativo.ENTREGADO,
    EstadoOperativo.EN_RUTA,
    EstadoOperativo.DEVUELTO_BODEGA,
    EstadoOperativo.ANULADO,
)


def _eventos(accion: str, quien: int, bulto: int | None, hora: datetime, otro: int) -> list[Ev]:
    """Lo que intenta registrar una acción; `otro` escoge causa, DA o destino de la corrección."""
    usuario, con_hoja = USUARIOS[quien], {"hoja_ruta_id": str(HOJAS[quien])}

    def ev(tipo: T, actor: uuid.UUID = usuario, **payload: str) -> Ev:
        return Ev(tipo, hora, actor_id=actor, bulto=bulto, payload=payload)

    match accion:
        case "recepcion":
            return [
                ev(T.CLASIFICADO),
                ev(T.NOVEDAD_DECISION, COORDINADOR),
                ev(T.ASIGNADO, **con_hoja),
                ev(T.CUSTODIA_REPARTIDOR, **con_hoja),
            ]
        case "transferencia":
            return [ev(T.TRANSFERENCIA, **con_hoja)]
        case "novedad":
            causa = ("AUSENTE", "DANO", "CLIMA", "NO_EXISTE")[otro % 4]
            return [ev(T.RUTA_INICIADA), ev(T.INTENTO_FALLIDO, causa=causa)]
        case "retorno":
            return [ev(T.RETORNO_BODEGA)]
        case "entrega":
            return [ev(T.RUTA_INICIADA), ev(T.INTENTO_EXITOSO)]
        case "imile":
            return [
                Ev(T.IMILE_ENTREGA, hora, A.CONECTOR, bulto=bulto, payload={"da_normalizado": DAS[otro % 3]})
            ]
        case _:
            payload = {"estado_destino": _DESTINOS[otro % 4].value, "motivo": "prueba"}
            if otro >= 4:  # aplicada desde la bandeja de conflictos
                payload |= {"conflicto_id": str(uuid.uuid4()), **con_hoja}
            return [ev(T.CORRECCION, COORDINADOR, **payload)]


def _pasos(eventos: Sequence[Ev], bultos: int, cuenta: uuid.UUID, atraso: int) -> tuple[Paso, ...]:
    h = historia(eventos, bultos=bultos, cuenta_id=cuenta)
    if atraso:  # el hecho ocurrió antes de registrarse, o el reloj del teléfono está mal
        h = replace(
            h,
            eventos=tuple(
                replace(e, hecho_en=e.hecho_en - timedelta(hours=atraso * (i % 2)))
                for i, e in enumerate(h.eventos)
            ),
        )
    return pasos(h, lambda _: "ENTREGADO")


@st.composite
def envios(draw: st.DrawFn) -> EnvioIndicadores:
    bultos = draw(st.integers(1, 3))
    cuenta = draw(st.sampled_from(CUENTAS))
    atraso = draw(st.sampled_from((0, 0, 7, 30)))
    hora = en(DIA, 6)
    eventos = [Ev(T.IMILE_LLEGADA, hora, A.CONECTOR)] if draw(st.booleans()) else []
    acciones = st.tuples(
        st.sampled_from(_ACCIONES),
        st.integers(0, 2),
        st.one_of(st.none(), st.integers(0, bultos - 1)),
        st.integers(0, 14),
        st.integers(0, 7),
    )
    derivados: tuple[Paso, ...] = ()
    for accion, quien, bulto, horas, otro in draw(st.lists(acciones, min_size=2, max_size=10)):
        hora += timedelta(hours=horas)
        for ev in _eventos(accion, quien, bulto, hora, otro):
            try:
                derivados = _pasos([*eventos, ev], bultos, cuenta, atraso)
            except HistoriaNoDerivable:
                continue
            eventos.append(ev)
    if eventos:
        derivados = _pasos(eventos, bultos, cuenta, atraso)
    limite = draw(st.one_of(st.none(), st.integers(0, 120).map(lambda h: en(DIA, 6) + timedelta(hours=h))))
    municipio = draw(st.sampled_from(("05045", "05837", None)))
    return EnvioIndicadores(uuid.uuid4(), cuenta, municipio, limite, derivados)


HISTORIAS = st.lists(envios(), min_size=1, max_size=4)


def _calcular(lote: Sequence[EnvioIndicadores], desde: date, hasta: date) -> ResultadoIndicadores:
    return calcular(lote, IDENTIDADES, desde=desde, hasta=hasta, ahora=AHORA)


def _tablas(r: ResultadoIndicadores) -> tuple[tuple[FilaIndicadores, ...], ...]:
    return r.por_repartidor, r.por_municipio, r.por_cuenta


@settings(max_examples=200, deadline=None)
@given(HISTORIAS)
def test_recibidos_suma_igual_en_las_tres_tablas(lote: list[EnvioIndicadores]) -> None:
    r = _calcular(lote, DIA, HASTA)

    assert len({sum(f.recibidos for f in filas) for filas in _tablas(r)}) == 1


@settings(max_examples=200, deadline=None)
@given(HISTORIAS)
def test_ningun_numerador_pasa_su_divisor(lote: list[EnvioIndicadores]) -> None:
    for filas in _tablas(_calcular(lote, DIA, HASTA)):
        for f in filas:
            assert f.entregados_de_recibidos <= f.recibidos
            assert f.con_novedad <= f.recibidos
            assert f.a_tiempo <= f.con_limite
            assert f.sin_hoja <= f.entregados
            assert f.envios_recibidos <= f.recibidos
            assert f.pendientes_cierre <= f.recibidos


@settings(max_examples=200, deadline=None)
@given(HISTORIAS)
def test_entregados_suma_igual_en_las_tres_tablas(lote: list[EnvioIndicadores]) -> None:
    r = _calcular(lote, DIA, HASTA)

    assert (
        len({(sum(f.entregados for f in filas), sum(f.sin_hoja for f in filas)) for filas in _tablas(r)}) == 1
    )


@settings(max_examples=100, deadline=None)
@given(HISTORIAS)
def test_los_dias_suman_las_recepciones_del_rango(lote: list[EnvioIndicadores]) -> None:
    # El rango cubre todo lo que puede salir: 10 acciones de hasta 14 horas y el atraso del reloj.
    desde, hasta = mas(-2), mas(7)

    def recibidos(a: date, b: date) -> int:
        return sum(f.recibidos for f in _calcular(lote, a, b).por_cuenta)

    dias = [desde + timedelta(days=i) for i in range((hasta - desde).days + 1)]
    assert sum(recibidos(d, d) for d in dias) == recibidos(desde, hasta)


@settings(max_examples=200, deadline=None)
@given(HISTORIAS, st.integers(-2, 7), st.integers(0, 7), st.integers(-24, 200))
def test_ninguna_historia_valida_falla(
    lote: list[EnvioIndicadores], inicio: int, largo: int, horas: int
) -> None:
    ahora = datetime.combine(DIA, datetime.min.time(), BOGOTA) + timedelta(hours=horas)

    calcular(lote, IDENTIDADES, desde=mas(inicio), hasta=mas(inicio + largo), ahora=ahora)
