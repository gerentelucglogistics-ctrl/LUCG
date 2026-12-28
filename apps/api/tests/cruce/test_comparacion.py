"""Las reglas del cruce como tablas de casos (ADR-038 §2, §3 y §8): funciones puras, sin base.

Cada situación tiene un caso que la produce y uno parecido que no.
"""

import random
import uuid
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, datetime, time, timedelta

import pytest

from app.modules.cruce.comparacion import (
    ArchivoCargado,
    ArchivosDelDia,
    Comparacion,
    EnvioPlataforma,
    EstadoCobertura,
    EstadoPlataforma,
    RegistrosPropios,
    Total,
    Visto,
    cobertura,
    comparar,
)
from app.modules.cruce.tipos import Concepto, FilaIlegible, SituacionCruce, TipoArchivoCruce
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.plazos import BOGOTA

#: Un jueves; el 27 es domingo.
D = date(2026, 12, 24)
ANTES, DESPUES = D - timedelta(days=1), D + timedelta(days=1)
ENVIO = uuid.UUID(int=1)
SHA = "a1b2c3d4" + "0" * 56
G = "GUIA1"

LL, EN, PE, AR = Concepto.LLEGADAS, Concepto.ENTREGAS, Concepto.PENDIENTES, Concepto.ARCHIVO
S = SituacionCruce


def a_las(dia: date, hora: int = 12) -> datetime:
    return datetime.combine(dia, time(hora), BOGOTA)


def archivo(
    tipo: TipoArchivoCruce,
    primero: date | None = ANTES,
    ultimo: date | None = DESPUES,
    cargado: datetime | None = None,
    ilegibles: tuple[FilaIlegible, ...] = (),
) -> ArchivoCargado:
    return ArchivoCargado(
        tipo, SHA, cargado or a_las(DESPUES + timedelta(days=1)), primero, ultimo, ilegibles
    )


#: Un archivo de cada tipo que cubre de sobra el 23, el 24 y el 25.
CUBREN = (archivo(TipoArchivoCruce.LLEGADA), archivo(TipoArchivoCruce.ENTREGAS))


def archivos(
    llegadas: dict[str, date] | None = None,
    entregas: dict[str, date] | None = None,
    cargados: Iterable[ArchivoCargado] = CUBREN,
    hechos: int = 0,
) -> ArchivosDelDia:
    return ArchivosDelDia(
        {g: a_las(d) for g, d in (llegadas or {}).items()},
        {g: a_las(d) for g, d in (entregas or {}).items()},
        tuple(cargados),
        hechos,
    )


def envio(
    llegada: date | None = None,
    entrega: date | None = None,
    *,
    estado: EstadoOperativo | None = EstadoOperativo.RECIBIDO_BODEGA,
    con_hoja: bool = True,
    pendiente: bool = False,
    pendiente_anterior: bool = False,
    excluido: bool = False,
    error: str | None = None,
    propia: date | None = None,
) -> EnvioPlataforma:
    return EnvioPlataforma(
        ENVIO,
        EstadoOperativo.ENTREGADO if entrega else estado,
        None if llegada is None else a_las(llegada),
        None if entrega is None else a_las(entrega),
        con_hoja,
        pendiente,
        pendiente_anterior,
        excluido,
        error,
        None if propia is None else a_las(propia, 9),
    )


def plataforma(envios: dict[str, EnvioPlataforma] | None = None, registros: int = 0) -> EstadoPlataforma:
    return EstadoPlataforma(envios or {}, registros)


def propios(vistos: Iterable[str] = (), entregas: Iterable[str] = (), registros: int = 0) -> RegistrosPropios:
    return RegistrosPropios(
        {g: Visto(ENVIO, a_las(D, 8)) for g in vistos},
        {g: Visto(ENVIO, a_las(D, 15)) for g in entregas},
        registros,
    )


def salen(c: Comparacion) -> list[tuple[str, Concepto, SituacionCruce]]:
    return [(d.guia, d.concepto, d.situacion) for d in c.diferencias]


# --- cada situación: la produce y uno parecido que no --------------------------------------------------

Caso = tuple[ArchivosDelDia, EstadoPlataforma, RegistrosPropios, list[tuple[str, Concepto, SituacionCruce]]]

#: Pendiente en la plataforma desde antes y sin llegada en ningún archivo.
_PEND = envio(pendiente=True, pendiente_anterior=False)

CASOS: dict[str, Caso] = {
    "llegada-sin-envio": (archivos({G: D}), plataforma(), propios(), [(G, LL, S.ARCHIVO_SIN_PLATAFORMA)]),
    "llegada-envio-sin-llegada": (
        archivos({G: D}, {G: D}),
        plataforma({G: envio(entrega=D)}),
        propios(),
        [(G, LL, S.ARCHIVO_SIN_PLATAFORMA)],
    ),
    "llegada-igual": (
        archivos({G: D}),
        plataforma({G: envio(D, pendiente=True)}),
        propios(),
        [],
    ),
    "plataforma-con-llegada-sin-archivo": (
        archivos(),
        plataforma({G: envio(D, pendiente=True)}),
        propios(vistos=[G]),
        [(G, LL, S.PLATAFORMA_SIN_ARCHIVO)],
    ),
    "plataforma-con-llegada-de-otro-dia-en-el-archivo": (
        archivos({G: ANTES}),
        plataforma({G: envio(D, pendiente=True)}),
        propios(),
        [],
    ),
    "llegada-en-otro-dia": (
        archivos({G: D}),
        plataforma({G: envio(DESPUES)}),
        propios(),
        [(G, LL, S.FECHA_DISTINTA)],
    ),
    "visto-sin-archivo": (
        archivos(),
        plataforma({G: envio()}),
        propios(vistos=[G]),
        [(G, LL, S.VISTO_SIN_ARCHIVO)],
    ),
    "visto-con-llegada-otro-dia": (
        archivos({G: ANTES}),
        plataforma({G: envio(ANTES, pendiente=True, pendiente_anterior=True)}),
        propios(vistos=[G]),
        [],
    ),
    "entrega-sin-envio": (
        archivos(entregas={G: D}),
        plataforma(),
        propios(),
        [(G, EN, S.ARCHIVO_SIN_PLATAFORMA)],
    ),
    "imile-entregada-plataforma-no": (
        archivos(entregas={G: D}),
        plataforma({G: envio()}),
        propios(),
        [(G, EN, S.IMILE_ENTREGADA_PLATAFORMA_NO)],
    ),
    "entrega-igual": (archivos(entregas={G: D}), plataforma({G: envio(entrega=D)}), propios(), []),
    "entrega-propia-confirmada": (
        archivos(entregas={G: D}),
        plataforma({G: envio(entrega=D)}),
        propios(entregas=[G]),
        [],
    ),
    "app-sin-archivo": (
        archivos(),
        plataforma({G: envio(entrega=D)}),
        propios(entregas=[G]),
        [(G, EN, S.APP_SIN_ARCHIVO)],
    ),
    "app-deshecha": (archivos(), plataforma({G: envio()}), propios(entregas=[G]), []),
    "plataforma-entregada-sin-archivo": (
        archivos(),
        plataforma({G: envio(entrega=D)}),
        propios(),
        [(G, EN, S.PLATAFORMA_SIN_ARCHIVO)],
    ),
    "entrega-en-otro-dia": (
        archivos(entregas={G: D}),
        plataforma({G: envio(entrega=ANTES)}),
        propios(),
        [(G, EN, S.FECHA_DISTINTA)],
    ),
    "entrega-de-la-plataforma-que-el-archivo-fecha-otro-dia": (
        archivos(entregas={G: ANTES}),
        plataforma({G: envio(entrega=D)}),
        propios(),
        [],
    ),
    "pendiente-solo-en-la-plataforma": (
        archivos(),
        plataforma({G: _PEND}),
        propios(),
        [(G, PE, S.PENDIENTE_DISTINTO)],
    ),
    "pendiente-con-la-entrega-en-dias-distintos": (
        archivos({G: ANTES}, {G: DESPUES}),
        plataforma({G: envio(ANTES, D, pendiente_anterior=True)}),
        propios(),
        [],  # esa sale como FECHA_DISTINTA en el día del archivo
    ),
    "pendiente-que-ya-salio-ayer": (
        archivos(),
        plataforma({G: replace(_PEND, pendiente_anterior=True)}),
        propios(),
        [],
    ),
    "pendiente-de-un-devuelto": (
        archivos({G: ANTES}),
        plataforma({G: envio(ANTES, pendiente_anterior=True, excluido=True)}),
        propios(),
        [],
    ),
    "historia-ilegible-quieta": (
        archivos(),
        plataforma({G: envio(error="ValueError", estado=None)}),
        propios(),
        [(G, PE, S.HISTORIA_ILEGIBLE)],
    ),
    "historia-ilegible-con-llegada": (
        archivos({G: D}, {G: D}),
        plataforma({G: envio(error="ValueError", estado=None)}),
        propios(),
        [(G, LL, S.HISTORIA_ILEGIBLE)],
    ),
    "historia-ilegible-con-entrega": (
        archivos(entregas={G: D}),
        plataforma({G: envio(error="ValueError", estado=None)}),
        propios(vistos=[G]),
        [(G, EN, S.HISTORIA_ILEGIBLE)],
    ),
    "historia-ilegible-con-entrega-en-la-app": (
        archivos(),
        plataforma({G: envio(error="ValueError", estado=None)}),
        propios(entregas=[G]),
        [(G, EN, S.HISTORIA_ILEGIBLE)],
    ),
}


@pytest.mark.parametrize("caso", CASOS)
def test_cada_situacion(caso: str) -> None:
    los_archivos, la_plataforma, los_propios, esperado = CASOS[caso]

    c = comparar(D, los_archivos, la_plataforma, los_propios)

    assert c.cobertura.estado is EstadoCobertura.CUBIERTO
    assert salen(c) == esperado


def test_pendiente_solo_en_los_archivos_sale_cuando_ayer_coincidia() -> None:
    c = comparar(
        D,
        archivos({G: ANTES}),
        plataforma({G: envio(ANTES, pendiente=False, pendiente_anterior=True)}),
        propios(),
    )

    assert salen(c) == [(G, PE, S.PENDIENTE_DISTINTO)]


def test_un_pendiente_distinto_sale_solo_el_primer_dia() -> None:
    los_archivos = archivos()
    primero = comparar(D, los_archivos, plataforma({G: _PEND}), propios())
    segundo = comparar(
        DESPUES,
        archivos(
            cargados=(archivo(TipoArchivoCruce.LLEGADA, ultimo=DESPUES), archivo(TipoArchivoCruce.ENTREGAS))
        ),
        plataforma({G: replace(_PEND, pendiente_anterior=True)}),
        propios(),
    )

    assert salen(primero) == [(G, PE, S.PENDIENTE_DISTINTO)]
    assert salen(segundo) == []


def test_entrega_en_la_app_el_24_y_en_el_archivo_el_25_sale_una_sola_vez() -> None:
    los_archivos = archivos({G: ANTES}, {G: DESPUES})
    el_envio = envio(ANTES, D, pendiente_anterior=True)
    cargados = (
        archivo(TipoArchivoCruce.LLEGADA, cargado=a_las(DESPUES + timedelta(days=2))),
        archivo(TipoArchivoCruce.ENTREGAS, cargado=a_las(DESPUES + timedelta(days=2))),
    )
    los_archivos = replace(los_archivos, archivos=cargados)

    el_24 = comparar(D, los_archivos, plataforma({G: el_envio}), propios(entregas=[G]))
    el_25 = comparar(
        DESPUES, los_archivos, plataforma({G: replace(el_envio, pendiente_anterior=False)}), propios()
    )

    assert salen(el_24) == []
    assert salen(el_25) == [(G, EN, S.FECHA_DISTINTA)]
    assert el_25.diferencias[0].valor_archivo == [{"hora": a_las(DESPUES).isoformat()}]
    assert el_25.diferencias[0].valor_plataforma == [{"estado": "ENTREGADO", "hora": a_las(D).isoformat()}]


def test_entrega_en_el_archivo_el_24_y_en_la_app_el_25_sale_una_sola_vez() -> None:
    # La plataforma ya adelantó la entrega a la hora de IMILE (ADR-032).
    cargados = tuple(archivo(t, cargado=a_las(DESPUES + timedelta(days=2))) for t in TipoArchivoCruce)
    los_archivos = replace(archivos({G: ANTES}, {G: D}), archivos=cargados)
    el_envio = envio(ANTES, D, pendiente_anterior=True, propia=DESPUES)

    el_24 = comparar(D, los_archivos, plataforma({G: el_envio}), propios())
    el_25 = comparar(
        DESPUES,
        los_archivos,
        plataforma({G: replace(el_envio, pendiente_anterior=False)}),
        propios(entregas=[G]),
    )

    assert salen(el_24) == [(G, EN, S.FECHA_DISTINTA)]
    assert el_24.diferencias[0].valor_archivo == [{"hora": a_las(D).isoformat()}]
    assert el_24.diferencias[0].valor_propio == [{"hora": a_las(DESPUES, 9).isoformat()}]
    assert salen(el_25) == []


@pytest.mark.parametrize("propia", [D, ANTES], ids=["mismo-dia", "otro-bulto-el-dia-anterior"])
def test_la_hora_de_la_app_que_no_es_posterior_al_archivo_no_es_diferencia(propia: date) -> None:
    c = comparar(D, archivos(entregas={G: D}), plataforma({G: envio(entrega=D, propia=propia)}), propios())

    assert salen(c) == []


# --- entregas sin hoja de ruta (D-14) -------------------------------------------------------------------


@pytest.mark.parametrize(("con_hoja", "esperadas"), [(False, 1), (True, 0)])
def test_la_entrega_sin_hoja_se_cuenta_aparte_y_no_es_diferencia(con_hoja: bool, esperadas: int) -> None:
    c = comparar(
        D, archivos(entregas={G: D}), plataforma({G: envio(entrega=D, con_hoja=con_hoja)}), propios()
    )

    assert (salen(c), c.entregas_sin_hoja) == ([], esperadas)


# --- cobertura (ADR-038 §3) -----------------------------------------------------------------------------

CIERRE = datetime.combine(DESPUES, time.min, BOGOTA)
_TARDE = a_las(DESPUES, 9)


@pytest.mark.parametrize(
    ("cargados", "movido", "cubierto"),
    [
        ([archivo(TipoArchivoCruce.ENTREGAS, D, D, _TARDE)], False, True),
        ([archivo(TipoArchivoCruce.ENTREGAS, D, D, _TARDE)], True, True),
        ([archivo(TipoArchivoCruce.ENTREGAS, D, D, a_las(D, 14))], False, False),  # a mitad del día
        ([archivo(TipoArchivoCruce.ENTREGAS, ANTES, ANTES, _TARDE)], False, False),  # termina antes
        ([archivo(TipoArchivoCruce.ENTREGAS, DESPUES, DESPUES, _TARDE)], False, True),  # en cero
        ([archivo(TipoArchivoCruce.ENTREGAS, DESPUES, DESPUES, _TARDE)], True, False),
        ([archivo(TipoArchivoCruce.ENTREGAS, DESPUES, DESPUES, a_las(D, 14))], False, False),
        ([archivo(TipoArchivoCruce.ENTREGAS, None, None, _TARDE)], False, False),  # ilegible
        ([], False, False),
    ],
)
def test_cobertura_de_un_tipo(cargados: list[ArchivoCargado], movido: bool, cubierto: bool) -> None:
    llegada = archivo(TipoArchivoCruce.LLEGADA, D, D, _TARDE)
    c = cobertura(
        D, CIERRE, archivos(cargados=[llegada, *cargados]), {TipoArchivoCruce.ENTREGAS} if movido else set()
    )

    assert c.faltan == (() if cubierto else (TipoArchivoCruce.ENTREGAS,))
    assert c.estado is (EstadoCobertura.CUBIERTO if cubierto else EstadoCobertura.EN_ESPERA)


def test_sin_cobertura_no_hay_diferencias() -> None:
    c = comparar(D, archivos({G: D}, cargados=()), plataforma(), propios())

    assert (salen(c), c.cobertura.faltan) == ([], (TipoArchivoCruce.LLEGADA, TipoArchivoCruce.ENTREGAS))


DOMINGO = date(2026, 12, 27)
LUNES = DOMINGO + timedelta(days=1)


@pytest.mark.parametrize(
    ("ultimo", "cubierto"), [(DOMINGO, True), (LUNES, True), (DOMINGO - timedelta(days=1), False)]
)
def test_domingo_sin_nada(ultimo: date, cubierto: bool) -> None:
    primero = DOMINGO - timedelta(days=3)
    cargados = [archivo(t, primero, ultimo, a_las(LUNES + timedelta(days=1))) for t in TipoArchivoCruce]
    c = comparar(DOMINGO, archivos(cargados=cargados), plataforma(), propios())

    assert (c.cobertura.estado is EstadoCobertura.CUBIERTO) is cubierto
    assert (salen(c), c.hubo_operacion) == ([], False)


@pytest.mark.parametrize(("en_plataforma", "en_propios", "hechos"), [(1, 0, 0), (0, 1, 0), (0, 0, 1)])
def test_a_cualquier_registro_del_dia_es_operacion(en_plataforma: int, en_propios: int, hechos: int) -> None:
    c = comparar(
        D, archivos(hechos=hechos), plataforma(registros=en_plataforma), propios(registros=en_propios)
    )

    assert (c.cobertura.estado, salen(c), c.hubo_operacion) == (EstadoCobertura.CUBIERTO, [], True)


def test_b_entrega_en_la_app_que_el_archivo_fecha_al_dia_siguiente() -> None:
    cargados = [archivo(t, DESPUES, DESPUES, a_las(DESPUES + timedelta(days=1))) for t in TipoArchivoCruce]
    c = comparar(
        D,
        archivos(entregas={G: DESPUES}, cargados=cargados),
        plataforma({G: envio(entrega=D)}, registros=1),
        propios(entregas=[G], registros=1),
    )

    assert (c.cobertura.estado, salen(c), c.hubo_operacion) == (EstadoCobertura.CUBIERTO, [], True)


@pytest.mark.parametrize(
    ("la_plataforma", "los_archivos", "situacion"),
    [
        (plataforma({G: envio(error="ValueError", estado=None)}), archivos(), S.HISTORIA_ILEGIBLE),
        (plataforma({G: envio(entrega=DOMINGO)}), archivos(), S.PLATAFORMA_SIN_ARCHIVO),
        (plataforma({G: _PEND}), archivos(), S.PENDIENTE_DISTINTO),
        (
            plataforma(),
            archivos(
                cargados=[
                    archivo(TipoArchivoCruce.ENTREGAS, ilegibles=(FilaIlegible(3, G, "HORA_ILEGIBLE"),))
                ]
            ),
            S.FILA_ILEGIBLE,
        ),
    ],
)
def test_c_en_un_domingo_quieto_la_diferencia_sale(
    la_plataforma: EstadoPlataforma, los_archivos: ArchivosDelDia, situacion: SituacionCruce
) -> None:
    cargados = [
        replace(a, ultimo_dia=DOMINGO, cargado_en=a_las(LUNES)) for a in (*los_archivos.archivos, *CUBREN)
    ]
    c = comparar(DOMINGO, replace(los_archivos, archivos=tuple(cargados)), la_plataforma, propios())

    assert [d.situacion for d in c.diferencias] == [situacion]
    assert c.hubo_operacion is False


# --- filas ilegibles ------------------------------------------------------------------------------------


def test_un_archivo_con_todas_las_horas_ilegibles_sale_el_dia_de_la_carga() -> None:
    ilegibles = (FilaIlegible(2, G, "HORA_ILEGIBLE"), FilaIlegible(3, None, "GUIA_ILEGIBLE"))
    roto = archivo(TipoArchivoCruce.ENTREGAS, None, None, a_las(D, 9), ilegibles)
    los_archivos = archivos(cargados=[*CUBREN, roto])

    el_dia = comparar(D, los_archivos, plataforma(), propios())
    el_anterior = comparar(ANTES, los_archivos, plataforma(), propios())

    assert salen(el_dia) == [(G, AR, S.FILA_ILEGIBLE), ("archivo a1b2c3d4 fila 3", AR, S.FILA_ILEGIBLE)]
    assert el_dia.diferencias[0].valor_archivo == [
        {"archivo": "a1b2c3d4", "fila": 2, "motivo": "HORA_ILEGIBLE"}
    ]
    assert salen(el_anterior) == []


def test_dos_filas_ilegibles_de_una_guia_salen_como_dos_diferencias() -> None:
    ilegibles = (FilaIlegible(2, G, "HORA_ILEGIBLE"), FilaIlegible(5, G, "HORA_ILEGIBLE"))
    roto = archivo(TipoArchivoCruce.ENTREGAS, D, D, a_las(DESPUES), ilegibles)

    c = comparar(D, archivos(cargados=[*CUBREN, roto]), plataforma(), propios())

    assert [d.valor_archivo[0]["fila"] for d in c.diferencias if d.valor_archivo] == [2, 5]


# --- totales y determinismo -----------------------------------------------------------------------------


def _mezcla() -> tuple[ArchivosDelDia, EstadoPlataforma, RegistrosPropios]:
    ilegible = archivo(
        TipoArchivoCruce.ENTREGAS, ilegibles=(FilaIlegible(9, None, "GUIA_ILEGIBLE"),), ultimo=D
    )
    return (
        archivos({"A": D, "B": D, "C": ANTES}, {"C": D}, [*CUBREN, ilegible], hechos=3),
        plataforma(
            {
                "A": envio(D, pendiente=True),
                "C": envio(ANTES, D, con_hoja=False, pendiente_anterior=True),
                "E": envio(entrega=D),
                "F": envio(error="ValueError", estado=None),
            },
            registros=4,
        ),
        propios(vistos=["A", "Z"], entregas=["E"], registros=2),
    )


def test_totales_de_las_tres_filas() -> None:
    c = comparar(D, *_mezcla())

    assert c.totales == {
        LL: Total(archivo=2, plataforma=1, propios=2, diferencias=2),
        EN: Total(archivo=1, plataforma=2, propios=1, diferencias=1),
        PE: Total(archivo=2, plataforma=1, propios=None, diferencias=1),
    }
    assert c.entregas_sin_hoja == 1


def test_barajar_las_entradas_no_cambia_la_salida() -> None:
    los_archivos, la_plataforma, los_propios = _mezcla()
    esperado = comparar(D, los_archivos, la_plataforma, los_propios)
    azar = random.Random(7)  # noqa: S311 - solo baraja

    def barajado[K, V](m: dict[K, V] | object) -> dict[K, V]:
        pares = list(m.items())  # type: ignore[attr-defined]
        azar.shuffle(pares)
        return dict(pares)

    for _ in range(5):
        cargados = list(los_archivos.archivos)
        azar.shuffle(cargados)
        c = comparar(
            D,
            ArchivosDelDia(
                barajado(los_archivos.llegadas),
                barajado(los_archivos.entregas),
                tuple(cargados),
                los_archivos.hechos,
            ),
            EstadoPlataforma(barajado(la_plataforma.envios), la_plataforma.registros),
            RegistrosPropios(
                barajado(los_propios.vistos), barajado(los_propios.entregas), los_propios.registros
            ),
        )
        assert c == esperado
    assert salen(esperado) == sorted(salen(esperado))


def test_una_guia_con_fila_ilegible_ese_dia_no_sale_ademas_como_pendiente_distinto() -> None:
    roto = archivo(TipoArchivoCruce.ENTREGAS, D, D, a_las(DESPUES), (FilaIlegible(2, G, "HORA_ILEGIBLE"),))

    c = comparar(D, archivos(cargados=[*CUBREN, roto]), plataforma({G: _PEND}), propios())

    assert salen(c) == [(G, AR, S.FILA_ILEGIBLE)]
