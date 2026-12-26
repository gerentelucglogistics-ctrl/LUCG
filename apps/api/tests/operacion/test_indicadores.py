"""Fórmulas de los indicadores (R53; D-10 a D-13 de 4.3; ADR-037 §10). Pruebas puras, con cifras exactas."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import fields
from datetime import date, datetime
from decimal import Decimal

from app.modules.envios.pasos import pasos
from app.modules.operacion.indicadores import (
    ORIGENES,
    SIN_MUNICIPIO,
    SIN_REPARTIDOR,
    FilaIndicadores,
    ResultadoIndicadores,
    calcular,
    porcentaje,
)
from app.modules.operacion.lectura import EnvioIndicadores, Identidades
from tests.operacion.conftest import (
    DIA,
    MUNICIPIO,
    Ev,
    T,
    en,
    historia,
    imile_entrega,
    llegada,
    mas,
    recepcion,
    transferencia,
)

ANA, BETO, COORDINADOR = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
R_ANA, R_BETO = uuid.uuid4(), uuid.uuid4()
HOJA, HOJA_B = uuid.uuid4(), uuid.uuid4()
CUENTA = uuid.uuid4()
DA = "carlos perez"
AHORA = en(mas(30))

IDENTIDADES = Identidades(
    repartidor_de_usuario={ANA: R_ANA, BETO: R_BETO},
    repartidor_de_da={(CUENTA, DA): R_BETO},
    repartidor_de_hoja={HOJA: R_ANA, HOJA_B: R_BETO},
    repartidor_de_conflicto={},
    repartidores={R_ANA: "Ana", R_BETO: "Beto"},
    municipios={MUNICIPIO: "Apartadó"},
    cuentas={CUENTA: "IMILE"},
    origen_de_causa={"AUSENTE": "DESTINATARIO", "DANO": "LUCG", "CLIMA": "EXTERNO"},
)


def _envio(
    eventos: Sequence[Ev],
    *,
    bultos: int = 1,
    limite: datetime | None = None,
    municipio: str | None = MUNICIPIO,
    cuenta: uuid.UUID = CUENTA,
) -> EnvioIndicadores:
    h = historia(eventos, bultos=bultos, cuenta_id=cuenta)
    return EnvioIndicadores(h.envio_id, cuenta, municipio, limite, pasos(h, lambda _: "ENTREGADO"))


def _calcular(
    *envios: EnvioIndicadores,
    desde: date = DIA,
    hasta: date = DIA,
    ahora: datetime = AHORA,
    identidades: Identidades = IDENTIDADES,
) -> ResultadoIndicadores:
    return calcular(envios, identidades, desde=desde, hasta=hasta, ahora=ahora)


def _fila(filas: Sequence[FilaIndicadores], clave: object) -> FilaIndicadores:
    (fila,) = [f for f in filas if f.clave == clave]
    return fila


def _ev(tipo: T, hora: datetime, usuario: uuid.UUID = ANA, payload: Mapping[str, str] | None = None) -> Ev:
    return Ev(tipo, hora, actor_id=usuario, payload=dict(payload or {}))


def _fallido(hora: datetime, causa: str = "AUSENTE") -> Ev:
    return _ev(T.INTENTO_FALLIDO, hora, payload={"causa": causa})


def _en_ruta(dia: date = DIA, usuario: uuid.UUID = ANA) -> list[Ev]:
    return [*llegada(dia), *recepcion(dia, usuario, HOJA), _ev(T.RUTA_INICIADA, en(dia, 9), usuario)]


def _otra_salida(dia: date, usuario: uuid.UUID, hora: int = 14) -> list[Ev]:
    """Vuelve a salir un bulto ya devuelto a bodega."""
    hoja = {"hoja_ruta_id": str(HOJA)}
    return [
        _ev(T.NOVEDAD_DECISION, en(dia, hora - 1), COORDINADOR),
        _ev(T.ASIGNADO, en(dia, hora - 1, 30), COORDINADOR, hoja),
        _ev(T.CUSTODIA_REPARTIDOR, en(dia, hora), usuario, hoja),
    ]


def _retorno(dia: date, hora: int = 12) -> list[Ev]:
    return [
        _ev(T.RUTA_INICIADA, en(dia, hora - 2)),
        _fallido(en(dia, hora - 1)),
        _ev(T.RETORNO_BODEGA, en(dia, hora)),
    ]


# --- cada fórmula en su día (D-10) --------------------------------------------------------------------


def _lunes_a_miercoles() -> EnvioIndicadores:
    return _envio(
        [
            *_en_ruta(),
            _fallido(en(mas(1), 10)),
            _ev(T.INTENTO_EXITOSO, en(mas(2), 10)),
        ],
        limite=en(mas(1), 23, 59),
    )


def test_el_dia_de_la_recepcion_lleva_recepcion_novedad_y_pendiente() -> None:
    fila = _fila(_calcular(_lunes_a_miercoles()).por_repartidor, R_ANA)

    assert (fila.recibidos, fila.envios_recibidos, fila.entregados_de_recibidos) == (1, 1, 1)
    assert (fila.con_novedad, fila.intentos, fila.pendientes_cierre) == (1, 2, 1)
    assert (fila.con_limite, fila.a_tiempo, fila.entregados, fila.sin_hoja) == (0, 0, 0, 0)


def test_el_dia_del_limite_solo_lleva_el_cumplimiento() -> None:
    fila = _fila(_calcular(_lunes_a_miercoles(), desde=mas(1), hasta=mas(1)).por_repartidor, R_ANA)

    assert (fila.con_limite, fila.a_tiempo, fila.recibidos, fila.entregados) == (1, 0, 0, 0)


def test_el_dia_de_la_entrega_solo_lleva_los_entregados() -> None:
    fila = _fila(_calcular(_lunes_a_miercoles(), desde=mas(2), hasta=mas(2)).por_repartidor, R_ANA)

    assert (fila.entregados, fila.con_limite, fila.recibidos, fila.intentos) == (1, 0, 0, 0)


def test_tres_bultos_con_dos_entregados_son_dos_de_tres() -> None:
    envio = _envio(
        [
            *llegada(),
            *recepcion(DIA, ANA, HOJA),
            _ev(T.RUTA_INICIADA, en(DIA, 9)),
            Ev(T.INTENTO_EXITOSO, en(DIA, 10), actor_id=ANA, bulto=0),
            Ev(T.INTENTO_EXITOSO, en(DIA, 11), actor_id=ANA, bulto=1),
        ],
        bultos=3,
    )

    fila = _fila(_calcular(envio).por_repartidor, R_ANA)

    assert (fila.recibidos, fila.envios_recibidos, fila.entregados_de_recibidos) == (3, 1, 2)
    assert (fila.entregados, fila.intentos, fila.pendientes_cierre) == (2, 2, 1)


# --- recepciones (D-12) -------------------------------------------------------------------------------


def test_vuelve_y_sale_el_mismo_dia_es_una_recepcion() -> None:
    envio = _envio([*llegada(), *recepcion(DIA, ANA, HOJA), *_retorno(DIA), *_otra_salida(DIA, ANA)])

    fila = _fila(_calcular(envio).por_repartidor, R_ANA)

    assert (fila.recibidos, fila.con_novedad, fila.intentos, fila.pendientes_cierre) == (1, 1, 1, 1)


def test_salir_otro_dia_es_otra_recepcion() -> None:
    envio = _envio([*llegada(), *recepcion(DIA, ANA, HOJA), *_retorno(DIA), *_otra_salida(mas(1), ANA)])

    fila = _fila(_calcular(envio, hasta=mas(1)).por_repartidor, R_ANA)

    assert (fila.recibidos, fila.envios_recibidos, fila.pendientes_cierre) == (2, 1, 1)


def test_transferido_cuenta_solo_para_quien_lo_recibe() -> None:
    envio = _envio([*llegada(), *recepcion(DIA, ANA, HOJA), *transferencia(DIA, BETO, HOJA_B)])

    r = _calcular(envio)

    assert [f.clave for f in r.por_repartidor] == [R_BETO]
    assert r.por_repartidor[0].recibidos == 1


def test_municipio_y_cuenta_usan_la_recepcion_del_repartidor() -> None:
    envio = _envio([*llegada(), *recepcion(DIA, ANA, HOJA), *_retorno(DIA), *_otra_salida(DIA, BETO)])

    r = _calcular(envio)

    assert [f.recibidos for f in r.por_repartidor] == [1, 1]
    for filas, clave in ((r.por_municipio, MUNICIPIO), (r.por_cuenta, CUENTA)):
        fila = _fila(filas, clave)
        assert (fila.recibidos, fila.envios_recibidos, fila.con_novedad) == (2, 1, 1)
    assert (r.por_municipio[0].nombre, r.por_cuenta[0].nombre) == ("Apartadó", "IMILE")


# --- cumplimiento de plazo ----------------------------------------------------------------------------


def _con_limite(
    eventos: Sequence[Ev], limite: datetime | None, ahora: datetime = AHORA
) -> dict[uuid.UUID | None, tuple[int, int]]:
    r = _calcular(_envio(eventos, limite=limite), hasta=mas(5), ahora=ahora)
    return {f.clave: (f.a_tiempo, f.con_limite) for f in r.por_repartidor if f.con_limite}  # type: ignore[misc]


def test_a_tiempo_es_de_quien_entrego() -> None:
    eventos = [
        *llegada(),
        *recepcion(DIA, ANA, HOJA),
        *transferencia(DIA, BETO, HOJA_B),
        _ev(T.RUTA_INICIADA, en(DIA, 11), BETO),
        _ev(T.INTENTO_EXITOSO, en(DIA, 12), BETO),
    ]

    assert _con_limite(eventos, en(DIA, 18)) == {R_BETO: (1, 1)}


def test_entregado_a_la_hora_del_limite_es_a_tiempo() -> None:
    eventos = [*_en_ruta(), _ev(T.INTENTO_EXITOSO, en(DIA, 12))]

    assert _con_limite(eventos, en(DIA, 12)) == {R_ANA: (1, 1)}


def test_tarde_es_de_quien_lo_tenia_en_el_limite() -> None:
    eventos = [
        *llegada(),
        *recepcion(DIA, ANA, HOJA),
        *_retorno(DIA),
        *_otra_salida(mas(1), BETO),
        _ev(T.RUTA_INICIADA, en(mas(1), 15), BETO),
        _ev(T.INTENTO_EXITOSO, en(mas(1), 16), BETO),
    ]

    assert _con_limite(eventos, en(DIA, 9, 30)) == {R_ANA: (0, 1)}


def test_sin_entregar_es_de_quien_lo_tenia_en_el_limite() -> None:
    assert _con_limite(_en_ruta(), en(DIA, 18)) == {R_ANA: (0, 1)}


def test_sin_hoja_es_del_da_a_tiempo_y_tarde() -> None:
    a_tiempo = llegada() + imile_entrega(DIA, DA)
    tarde = llegada() + imile_entrega(mas(2), DA)

    assert _con_limite(a_tiempo, en(DIA, 23, 59)) == {R_BETO: (1, 1)}
    assert _con_limite(tarde, en(DIA, 23, 59)) == {R_BETO: (0, 1)}


def test_vencido_en_bodega_solo_sale_por_municipio_y_cuenta() -> None:
    r = _calcular(_envio(llegada(), limite=en(DIA, 23, 59)))

    assert r.por_repartidor == ()
    assert (r.por_municipio[0].con_limite, r.por_cuenta[0].con_limite) == (1, 1)


def test_limite_sin_cumplirse_anulado_o_sin_plazo_no_entra() -> None:
    anulado = [
        _ev(T.ENVIO_CREADO, en(DIA, 7), COORDINADOR),
        _ev(T.ANULADO, en(DIA, 8), COORDINADOR),
    ]

    assert _con_limite(_en_ruta(), en(DIA, 18), ahora=en(DIA, 18)) == {}
    assert _con_limite(_en_ruta(), None) == {}
    assert _calcular(_envio(anulado, limite=en(DIA, 23, 59))).por_cuenta == ()


def test_envio_sin_eventos_no_cuenta() -> None:
    assert _calcular(_envio((), limite=en(DIA, 23, 59))) == ResultadoIndicadores((), (), ())


# --- novedades, pendientes y entregas sin hoja --------------------------------------------------------


def test_dos_origenes_suman_en_los_dos_y_una_vez_en_la_tasa() -> None:
    envio = _envio([*_en_ruta(), _fallido(en(DIA, 10)), _fallido(en(DIA, 11), "DANO")])

    fila = _fila(_calcular(envio).por_repartidor, R_ANA)

    assert fila.con_novedad == 1
    assert dict(fila.origenes) == {"DESTINATARIO": 1, "REMITENTE": 0, "EXTERNO": 0, "LUCG": 1, "OTRO": 0}
    assert tuple(fila.origenes) == ORIGENES


def test_un_origen_fuera_del_catalogo_cuenta_como_otro() -> None:
    raras = Identidades(**{**IDENTIDADES.__dict__, "origen_de_causa": {"AUSENTE": "NUEVO_ORIGEN"}})

    r = _calcular(_envio([*_en_ruta(), _fallido(en(DIA, 10))]), identidades=raras)

    assert r.por_repartidor[0].origenes["OTRO"] == 1


def test_pendiente_al_cierre_es_al_terminar_el_dia_de_la_recepcion() -> None:
    mismo_dia = _envio([*_en_ruta(), _ev(T.INTENTO_EXITOSO, en(DIA, 23, 59))])
    al_otro = _envio([*_en_ruta(), _ev(T.INTENTO_EXITOSO, en(mas(1), 0, 0))])

    fila = _fila(_calcular(mismo_dia, al_otro).por_repartidor, R_ANA)

    assert (fila.recibidos, fila.entregados_de_recibidos, fila.pendientes_cierre) == (2, 2, 1)


def test_pendiente_al_cierre_no_cuenta_un_dia_sin_terminar() -> None:
    abierto = _envio(_en_ruta())

    def pendientes(ahora: datetime) -> int:
        return _fila(_calcular(abierto, ahora=ahora).por_repartidor, R_ANA).pendientes_cierre

    assert (pendientes(en(DIA, 10)), pendientes(en(DIA, 23, 59)), pendientes(en(mas(1), 0, 0))) == (0, 0, 1)


def test_entrega_sin_hoja_suma_en_entregados_pero_no_en_recibidos() -> None:
    fila = _fila(_calcular(_envio(llegada() + imile_entrega(DIA, DA))).por_repartidor, R_BETO)

    assert (fila.entregados, fila.sin_hoja, fila.recibidos, fila.entregados_de_recibidos) == (1, 1, 0, 0)


# --- presentación -------------------------------------------------------------------------------------


def test_orden_sin_tildes_ni_mayusculas_y_los_sin_identificar_al_final() -> None:
    nombres = {"05045": "beta", "05147": "Álamo", "05837": "Carepa"}
    identidades = Identidades(**{**IDENTIDADES.__dict__, "municipios": nombres})
    envios = [
        _envio(llegada() + imile_entrega(DIA, "nadie"), municipio=m)
        for m in (None, "05837", "05045", "05147")
    ]
    ana = _envio(llegada() + recepcion(DIA, ANA, HOJA))

    r = _calcular(*envios, ana, identidades=identidades)

    assert [f.nombre for f in r.por_municipio] == ["Álamo", "beta", "Carepa", SIN_MUNICIPIO]
    assert [f.nombre for f in r.por_repartidor] == ["Ana", SIN_REPARTIDOR]
    assert [f.clave for f in r.por_repartidor] == [R_ANA, None]


def test_quien_no_tuvo_nada_en_el_rango_no_sale() -> None:
    envio = _envio([*llegada(mas(-3)), *recepcion(mas(-3), ANA, HOJA)])

    assert _calcular(envio) == ResultadoIndicadores((), (), ())


def test_no_hay_total_promedio_ni_posicion() -> None:
    assert [f.name for f in fields(ResultadoIndicadores)] == ["por_repartidor", "por_municipio", "por_cuenta"]
    prohibidos = ("total", "promedio", "posicion", "puesto")
    assert not [f.name for f in fields(FilaIndicadores) if any(p in f.name for p in prohibidos)]


def test_porcentaje() -> None:
    casos = {
        (999, 1000): Decimal("99.9"),
        (9999, 10000): Decimal("99.9"),
        (1, 3000): Decimal("0.1"),
        (40, 42): Decimal("95.2"),
        (45, 50): Decimal("90.0"),
        (0, 5): Decimal("0"),
        (5, 5): Decimal("100"),
        (0, 0): None,
    }

    assert {caso: porcentaje(*caso) for caso in casos} == casos
