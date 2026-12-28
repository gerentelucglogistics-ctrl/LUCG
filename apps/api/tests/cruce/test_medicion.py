"""La medición definitiva de un día (ADR-038 §2 a §6; D-06, D-07, D-08).

Los archivos se siembran directos en las tablas `cruce_*` (leerlos es de otro módulo), salvo donde importa la
importación. La plataforma, bodega y la app registran eventos de verdad. Los días son recientes para que se
recuenten (`DIAS_RECONTEO`), y el reloj de la base se adelanta para poder medir lo registrado hoy.
"""

import json
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import date, datetime, timedelta
from itertools import permutations
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.jobs import worker
from app.modules.conectores.imile import servicio
from app.modules.cruce import archivos, medicion
from app.modules.cruce.comparacion import Cobertura, Comparacion, EstadoCobertura, Total
from app.modules.cruce.medicion import agrupar, medir_dia
from app.modules.cruce.reconteo_dia import EstadoReconteo, ReconteoDia
from app.modules.cruce.tipos import Concepto, Diferencia, SituacionCruce, TipoArchivoCruce
from app.modules.envios.cargos import registrar_reverso_cargo
from app.modules.envios.plazos import BOGOTA
from app.modules.liquidacion.cargos_servicio import generar_cargos_cuenta
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.reportes import diario
from app.modules.reportes.reconteo import Diferencia as DiferenciaReconteo
from app.modules.reportes.reconteo import Situacion as SituacionReconteo
from app.modules.reportes.reconteo import Total as TotalReconteo
from tests.cruce.conftest import Importar, archivo_vacio
from tests.cruce.test_fuentes import (
    a_las,
    entrega_imile,
    llegada,
    sembrar_archivo,
)
from tests.envios.conftest import (
    crear_actores,
    entregar_bulto,
    llevar_a_ruta,
    registrar_novedad,
)
from tests.fabricas import crear_actor, fijar_contexto
from tests.liquidacion.conftest import T1, confirmar_da, crear_repartidor, crear_tarifa

#: Un día ya pasado y todavía reciente.
D = hoy_bogota() - timedelta(days=6)
AYER_D, TRAS_D = D - timedelta(days=1), D + timedelta(days=1)


def guia_unica() -> str:
    return f"MED{uuid.uuid4().hex[:12].upper()}"


@pytest.fixture
def adelantar(monkeypatch: pytest.MonkeyPatch) -> None:
    """La base «está» 20 días adelante: hoy y lo que se registra hoy ya son días terminados."""
    real = diario.hora_de_la_base
    monkeypatch.setattr(diario, "hora_de_la_base", lambda s: real(s) + timedelta(days=20))


def cubrir(
    s: Session,
    cuenta: uuid.UUID,
    tipo: TipoArchivoCruce,
    hechos: list[tuple[str, datetime]] | None = None,
    *,
    desde: date = D,
    hasta: date = D,
    cargado: datetime | None = None,
    ilegibles: str = "[]",
) -> None:
    """Un archivo leído con esos hechos cuyo rango va por lo menos de `desde` a `hasta`, cargado después."""
    hechos = hechos or []
    dias = [h.astimezone(BOGOTA).date() for _, h in hechos]
    sembrar_archivo(
        s,
        cuenta,
        tipo,
        hechos,
        cargado=cargado or datetime.now(BOGOTA) + timedelta(days=15),
        ilegibles=ilegibles,
    )
    # La tabla no se puede actualizar: el rango sin hechos se declara en un segundo archivo vacío.
    if not dias or min(dias) > desde or max(dias) < hasta:
        archivo_vacio(s, cuenta, tipo, desde, hasta, cargado)


def cubrir_los_dos(s: Session, cuenta: uuid.UUID, desde: date = D, hasta: date = D) -> None:
    for tipo in TipoArchivoCruce:
        archivo_vacio(s, cuenta, tipo, desde, hasta)


def vigente(s: Session, cuenta: uuid.UUID, dia: date) -> tuple[int, str, str, dict[str, Any]]:
    """(número, motivo, resultado, contenido) de la última medición."""
    f = s.execute(
        text(
            "select numero, motivo, resultado, contenido from app.cruce_mediciones"
            " where cuenta_id = :c and dia = :d order by numero desc limit 1"
        ),
        {"c": cuenta, "d": dia},
    ).one()
    return f.numero, f.motivo, f.resultado, f.contenido


def resultado(s: Session, cuenta: uuid.UUID, dia: date = D) -> str:
    return vigente(s, cuenta, dia)[2]


def filas(s: Session, cuenta: uuid.UUID, dia: date = D) -> list[tuple[str, str, str]]:
    """(guía, concepto, situación) de la medición vigente."""
    sql = text(
        "select d.guia, d.concepto, d.situacion from app.cruce_diferencias d where d.medicion_id ="
        " (select id from app.cruce_mediciones where cuenta_id = :c and dia = :d"
        "  order by numero desc limit 1)"
        ' order by d.guia collate "C", d.concepto, d.situacion'
    )
    return [tuple(f) for f in s.execute(sql, {"c": cuenta, "d": dia})]


def valores(s: Session, cuenta: uuid.UUID, dia: date = D) -> list[tuple[str, Any, Any]]:
    sql = text(
        "select d.guia, d.valor_archivo, d.valor_plataforma from app.cruce_diferencias d where"
        " d.cuenta_id = :c and d.dia = :d"
    )
    return [tuple(f) for f in s.execute(sql, {"c": cuenta, "d": dia})]


def todas(s: Session, cuenta: uuid.UUID) -> list[tuple[Any, ...]]:
    sql = text(
        "select dia, numero, huella, motivo, resultado, diferencias, medido_en from app.cruce_mediciones"
        " where cuenta_id = :c order by dia, numero"
    )
    return [tuple(f) for f in s.execute(sql, {"c": cuenta})]


def medir(s: Session, cuenta: uuid.UUID, dia: date = D, motivo: str = "MANUAL") -> bool:
    """Como el worker: mide y después guarda el logro si se completó."""
    nueva = medir_dia(s, cuenta, dia, motivo=motivo)
    medicion.guardar_logro(s, cuenta)
    return nueva


def inicio_de_los_diez(s: Session, cuenta: uuid.UUID, dia: date) -> None:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    s.execute(
        text("insert into app.cruce_inicios (cuenta_id, dia, actor_id) values (:c, :d, :a)"),
        {"c": cuenta, "d": dia, "a": crear_actor(s, "coordinador")},
    )


def anotar(s: Session, cuenta: uuid.UUID, dia: date, llave: tuple[str, str, str], causa: str) -> None:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    medicion_id = s.execute(
        text("select id from app.cruce_mediciones where cuenta_id = :c and dia = :d order by numero limit 1"),
        {"c": cuenta, "d": dia},
    ).scalar_one()
    s.execute(
        text(
            "insert into app.cruce_causas (cuenta_id, dia, guia, concepto, situacion, causa, nota,"
            " medicion_id, actor_id) values (:c, :d, :g, :k, :s, :causa, 'Nota de la prueba', :m, :a)"
        ),
        {
            "c": cuenta,
            "d": dia,
            "g": llave[0],
            "k": llave[1],
            "s": llave[2],
            "causa": causa,
            "m": medicion_id,
            "a": crear_actor(s, "coordinador"),
        },
    )


# --- cobertura, repetición y archivos tardíos -----------------------------------------------------------


def test_sin_el_archivo_de_entregas_el_dia_espera_y_al_cargarlo_queda_otra_medicion(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    guia, envio = llegada(s, cuenta_imile, D)
    entrega_imile(s, envio, a_las(D, 15))
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, [(guia, a_las(D, 8))])

    assert medir(s, cuenta_imile) is True

    numero, motivo, res, contenido = vigente(s, cuenta_imile, D)
    assert (numero, motivo, res) == (1, "PRIMERA", "EN_ESPERA")
    assert filas(s, cuenta_imile) == []
    assert contenido["cobertura"] == {"estado": "EN_ESPERA", "faltan": ["ENTREGAS"]}
    assert (contenido["reconteo"], contenido["en_espera"]) == (None, True)
    primera = todas(s, cuenta_imile)

    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(guia, a_las(D, 15))])
    assert medir(s, cuenta_imile, motivo="ARCHIVO_ENTREGAS") is True

    numero, motivo, res, contenido = vigente(s, cuenta_imile, D)
    assert (numero, motivo, res) == (2, "ARCHIVO_ENTREGAS", "SIN_DIFERENCIAS")
    assert todas(s, cuenta_imile)[:1] == primera
    assert contenido["reconteo"] == "COINCIDE"
    assert contenido["totales"]["ENTREGAS"] == {
        "archivo": 1,
        "plataforma": 1,
        "propios": 0,
        "diferencias": 0,
    }
    assert [a["tipo"] for a in contenido["archivos"]] == ["LLEGADA", "ENTREGAS"]
    assert all(uuid.UUID(a["importacion_id"]) for a in contenido["archivos"])
    assert medir(s, cuenta_imile) is False


def test_un_archivo_que_no_aporta_nada_al_dia_no_crea_otra_medicion(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    guia, envio = llegada(s, cuenta_imile, D)
    entrega_imile(s, envio, a_las(D, 15))
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, [(guia, a_las(D, 8))])
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(guia, a_las(D, 15))])
    assert medir(s, cuenta_imile) is True

    # El archivo acumulado del día siguiente vuelve a abarcar D con los mismos hechos.
    cubrir_los_dos(s, cuenta_imile, D, TRAS_D)

    assert medir(s, cuenta_imile) is False


def test_una_importacion_fallida_con_filas_que_la_plataforma_no_tiene(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    importar: Importar,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    guia = guia_unica()
    monkeypatch.setattr(servicio, "_filas_del_original", lambda *_: [])
    imp = importar(cuenta_imile, [(guia, D)])
    s.execute(text("update app.importaciones set estado = 'FALLIDA' where id = :i"), {"i": imp.id})
    archivos.leer_archivo(s, imp.id)
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA)

    medir(s, cuenta_imile)

    assert filas(s, cuenta_imile) == [(guia, "ENTREGAS", "ARCHIVO_SIN_PLATAFORMA")]
    assert resultado(s, cuenta_imile) == "POR_EXPLICAR"


def test_cuando_la_diferencia_desaparece_la_causa_queda_y_no_cuenta(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    guia, _ = llegada(s, cuenta_imile, D)
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, [(guia, a_las(D, 8))])
    otra = guia_unica()
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(otra, a_las(D))])
    medir(s, cuenta_imile)
    llave = (otra, "ENTREGAS", "ARCHIVO_SIN_PLATAFORMA")
    assert filas(s, cuenta_imile) == [llave]
    anotar(s, cuenta_imile, D, llave, "ERROR_IMILE")

    # La plataforma la recibe: la diferencia cambia y la causa anotada ya no casa.
    _, envio = llegada(s, cuenta_imile, D, otra)
    entrega_imile(s, envio, a_las(D))
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, [(otra, a_las(D, 8))])
    medir(s, cuenta_imile)

    assert (filas(s, cuenta_imile), resultado(s, cuenta_imile)) == ([], "SIN_DIFERENCIAS")
    assert (
        s.execute(
            text("select count(*) from app.cruce_causas where cuenta_id = :c"), {"c": cuenta_imile}
        ).scalar_one()
        == 1
    )


def test_una_causa_sigue_vigente_en_la_medicion_siguiente(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    a, b = guia_unica(), guia_unica()
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA)
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(a, a_las(D))])
    medir(s, cuenta_imile)
    anotar(s, cuenta_imile, D, (a, "ENTREGAS", "ARCHIVO_SIN_PLATAFORMA"), "ERROR_IMILE")

    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(b, a_las(D))])
    medir(s, cuenta_imile)
    assert resultado(s, cuenta_imile) == "POR_EXPLICAR"

    anotar(s, cuenta_imile, D, (b, "ENTREGAS", "ARCHIVO_SIN_PLATAFORMA"), "ERROR_IMILE")
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(guia_unica(), a_las(TRAS_D))])
    llegada(s, cuenta_imile, D)  # cambia los totales del día: otra medición
    medir(s, cuenta_imile)

    assert vigente(s, cuenta_imile, D)[0] == 3
    assert len(filas(s, cuenta_imile)) == 3  # las dos explicadas y la llegada sin archivo


def test_hoy_y_manana_no_se_miden(sesion_lucg: Session, cuenta_imile: uuid.UUID) -> None:
    cubrir_los_dos(sesion_lucg, cuenta_imile, hoy_bogota(), hoy_bogota() + timedelta(days=1))

    assert medir(sesion_lucg, cuenta_imile, hoy_bogota()) is False
    assert medir(sesion_lucg, cuenta_imile, hoy_bogota() + timedelta(days=1)) is False
    assert todas(sesion_lucg, cuenta_imile) == []


# --- operación y resultado ------------------------------------------------------------------------------


@pytest.mark.parametrize("trabajo", ["clasificacion", "visita_fallida", "custodia"])
def test_un_dia_solo_con_trabajo_de_bodega_o_de_ruta_tuvo_operacion(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, adelantar: None, trabajo: str
) -> None:
    s = sesion_lucg
    hoy = hoy_bogota()
    antes = hoy - timedelta(days=2)
    guia, envio = llegada(s, cuenta_imile, antes)
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, [(guia, a_las(antes, 8))], desde=antes, hasta=hoy)
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, desde=antes, hasta=hoy)
    actores = crear_actores(s)
    llevar_a_ruta(s, actores, envio)
    if trabajo == "visita_fallida":
        registrar_novedad(s, actores, envio)

    medir(s, cuenta_imile, hoy)

    assert filas(s, cuenta_imile, hoy) == []
    assert resultado(s, cuenta_imile, hoy) == "SIN_DIFERENCIAS"
    assert vigente(s, cuenta_imile, hoy)[3]["hubo_operacion"] is True


def test_la_entrega_en_la_app_que_el_archivo_fecha_al_dia_siguiente(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, adelantar: None
) -> None:
    s = sesion_lucg
    hoy = hoy_bogota()
    manana = hoy + timedelta(days=1)
    antes = hoy - timedelta(days=2)
    guia, envio = llegada(s, cuenta_imile, antes)
    actores = crear_actores(s)
    llevar_a_ruta(s, actores, envio)
    entregar_bulto(s, actores, envio)
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, [(guia, a_las(antes, 8))], desde=antes, hasta=manana)
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(guia, a_las(manana))], desde=antes, hasta=manana)

    medir(s, cuenta_imile, hoy)
    medir(s, cuenta_imile, manana)

    assert (resultado(s, cuenta_imile, hoy), filas(s, cuenta_imile, hoy)) == ("SIN_DIFERENCIAS", [])
    assert filas(s, cuenta_imile, manana) == [(guia, "ENTREGAS", "FECHA_DISTINTA")]


def test_la_entrega_que_el_archivo_fecha_un_dia_antes_que_la_app(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, adelantar: None
) -> None:
    s = sesion_lucg
    hoy = hoy_bogota()
    ayer, antes = hoy - timedelta(days=1), hoy - timedelta(days=2)
    guia, envio = llegada(s, cuenta_imile, antes)
    actores = crear_actores(s)
    llevar_a_ruta(s, actores, envio)
    entregar_bulto(s, actores, envio)
    entrega_imile(s, envio, a_las(ayer, 18))
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, [(guia, a_las(antes, 8))], desde=antes, hasta=hoy)
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(guia, a_las(ayer, 18))], desde=antes, hasta=hoy)

    medir(s, cuenta_imile, ayer)
    medir(s, cuenta_imile, hoy)

    assert filas(s, cuenta_imile, ayer) == [(guia, "ENTREGAS", "FECHA_DISTINTA")]
    assert (resultado(s, cuenta_imile, hoy), filas(s, cuenta_imile, hoy)) == ("SIN_DIFERENCIAS", [])


def _solo(situacion: SituacionCruce) -> Comparacion:
    d = Diferencia("GUIA-X", Concepto.ENTREGAS, situacion, None, None, None, None)
    total = Total(0, 0, 0, 0)
    return Comparacion(
        (d,),
        {c: total for c in (Concepto.LLEGADAS, Concepto.ENTREGAS, Concepto.PENDIENTES)},
        Cobertura(EstadoCobertura.CUBIERTO, ()),
        0,
        False,
    )


@pytest.mark.parametrize(
    "situacion",
    [
        SituacionCruce.HISTORIA_ILEGIBLE,
        SituacionCruce.PLATAFORMA_SIN_ARCHIVO,
        SituacionCruce.PENDIENTE_DISTINTO,
    ],
)
def test_un_dia_quieto_con_una_diferencia_queda_por_explicar(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, monkeypatch: pytest.MonkeyPatch, situacion: SituacionCruce
) -> None:
    monkeypatch.setattr(medicion, "comparar", lambda *_: _solo(situacion))

    medir(sesion_lucg, cuenta_imile)

    assert resultado(sesion_lucg, cuenta_imile) == "POR_EXPLICAR"


def reconteo_con(monkeypatch: pytest.MonkeyPatch, envio: uuid.UUID, *totales: TotalReconteo) -> None:
    diferencias = tuple(
        DiferenciaReconteo(
            envio_id=envio, guia_lucg="LUCG-X", total=t, situacion=SituacionReconteo.SOLO_RECONTEO
        )
        for t in totales
    )
    r = ReconteoDia(EstadoReconteo.CON_DIFERENCIAS, diferencias)
    monkeypatch.setattr(medicion, "recontar_dia", lambda *_: r)


def test_un_domingo_quieto_cuyo_reconteo_no_coincide_queda_por_explicar(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sesion_lucg
    antes = D - timedelta(days=3)
    guia, envio = llegada(s, cuenta_imile, antes)
    entrega_imile(s, envio, a_las(antes, 15))
    cubrir_los_dos(s, cuenta_imile, antes, D)
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, [(guia, a_las(antes, 8))], desde=antes)
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(guia, a_las(antes, 15))], desde=antes)
    reconteo_con(monkeypatch, envio, TotalReconteo.ENTREGADOS, TotalReconteo.PENDIENTES)

    medir(s, cuenta_imile)

    assert vigente(s, cuenta_imile, D)[3]["hubo_operacion"] is False
    # Dos totales del mismo envío: una sola fila, con los dos en la lista.
    assert filas(s, cuenta_imile) == [(guia, "RECONTEO", "RECONTEO_NO_COINCIDE")]
    assert valores(s, cuenta_imile) == [
        (
            guia,
            None,
            [
                {"situacion": "SOLO_RECONTEO", "total": "ENTREGADOS"},
                {"situacion": "SOLO_RECONTEO", "total": "PENDIENTES"},
            ],
        )
    ]
    assert resultado(s, cuenta_imile) == "POR_EXPLICAR"


def test_un_domingo_sin_nada_es_sin_movimiento_y_sin_archivos_que_lleguen_espera(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    cubrir_los_dos(s, cuenta_imile, AYER_D, AYER_D)  # terminan el «sábado»

    medir(s, cuenta_imile)
    assert resultado(s, cuenta_imile) == "EN_ESPERA"

    cubrir_los_dos(s, cuenta_imile, AYER_D, TRAS_D)
    medir(s, cuenta_imile)

    assert (resultado(s, cuenta_imile), filas(s, cuenta_imile)) == ("SIN_MOVIMIENTO", [])


@pytest.mark.parametrize("desde_el_inicio", [True, False])
def test_un_reconteo_pendiente_solo_detiene_desde_el_inicio(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    desde_el_inicio: bool,
) -> None:
    s = sesion_lucg
    inicio_de_los_diez(s, cuenta_imile, D if desde_el_inicio else TRAS_D)
    cubrir_los_dos(s, cuenta_imile)
    monkeypatch.setattr(medicion, "recontar_dia", lambda *_: ReconteoDia(EstadoReconteo.PENDIENTE))

    medir(s, cuenta_imile)

    assert resultado(s, cuenta_imile) == ("EN_ESPERA" if desde_el_inicio else "SIN_MOVIMIENTO")


def test_un_dia_viejo_solo_se_recuenta_desde_el_inicio(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sesion_lucg
    viejo = hoy_bogota() - timedelta(days=medicion.DIAS_RECONTEO + 1)
    cubrir_los_dos(s, cuenta_imile, viejo, viejo)
    contadas: list[date] = []

    def contar(_s: Session, _c: uuid.UUID, dia: date) -> ReconteoDia:
        contadas.append(dia)
        return ReconteoDia(EstadoReconteo.COINCIDE)

    monkeypatch.setattr(medicion, "recontar_dia", contar)

    medir(s, cuenta_imile, viejo)
    assert (contadas, vigente(s, cuenta_imile, viejo)[3]["reconteo"]) == ([], "PENDIENTE")

    inicio_de_los_diez(s, cuenta_imile, viejo)
    medir(s, cuenta_imile, viejo)

    assert contadas == [viejo]


# --- filas ilegibles y agrupación -----------------------------------------------------------------------


def test_filas_ilegibles_repetidas_de_una_guia_y_una_sin_guia(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    guia = guia_unica()
    ilegibles = json.dumps(
        [
            {"fila": 10, "guia": guia, "motivo": "HORA_ILEGIBLE"},
            {"fila": 9, "guia": guia, "motivo": "HORA_ILEGIBLE"},
            {"fila": 11, "guia": None, "motivo": "GUIA_ILEGIBLE"},
        ]
    )
    cubrir_los_dos(s, cuenta_imile)
    # Sin ninguna hora legible y cargado el día D: sus filas caen en D.
    sembrar_archivo(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [], cargado=a_las(D, 18), ilegibles=ilegibles)

    medir(s, cuenta_imile)

    medidas = {g: a for g, a, _ in valores(s, cuenta_imile)}
    assert sorted(medidas) == sorted([guia, "archivo aaaaaaaa fila 11"])
    assert [v["fila"] for v in medidas[guia]] == [9, 10]
    assert {f[2] for f in filas(s, cuenta_imile)} == {"FILA_ILEGIBLE"}


def test_un_archivo_sin_ninguna_hora_legible_sale_el_dia_en_que_se_cargo(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    guia = guia_unica()
    cubrir_los_dos(s, cuenta_imile)
    sembrar_archivo(
        s,
        cuenta_imile,
        TipoArchivoCruce.ENTREGAS,
        [],
        cargado=a_las(D, 18),
        ilegibles=json.dumps([{"fila": 2, "guia": guia, "motivo": "HORA_ILEGIBLE"}]),
    )

    medir(s, cuenta_imile)

    assert filas(s, cuenta_imile) == [(guia, "ARCHIVO", "FILA_ILEGIBLE")]


def test_barajar_las_diferencias_no_cambia_la_agrupacion() -> None:
    envio = uuid.uuid4()
    sueltas = [
        Diferencia(
            "G1",
            Concepto.ARCHIVO,
            SituacionCruce.FILA_ILEGIBLE,
            None,
            [{"archivo": "aa", "fila": fila, "motivo": "HORA_ILEGIBLE"}],
            None,
            None,
        )
        for fila in (10, 9, 9)
    ]
    sueltas.append(
        Diferencia(
            "G0", Concepto.ENTREGAS, SituacionCruce.APP_SIN_ARCHIVO, envio, None, [{"estado": "E"}], None
        )
    )

    esperado = agrupar(sueltas)

    assert [(d.guia, len(d.valor_archivo or [])) for d in esperado] == [("G0", 0), ("G1", 3)]
    assert [v["fila"] for v in esperado[1].valor_archivo or []] == [9, 9, 10]
    assert all(agrupar(p) == esperado for p in permutations(sueltas))


# --- cargos, sin archivos y después con archivos --------------------------------------------------------


def test_importar_el_domingo_el_archivo_del_sabado_con_cargos_no_vuelve_operativo_el_domingo(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar, adelantar: None
) -> None:
    s = sesion_lucg
    domingo = hoy_bogota()  # la importación y los cargos se registran hoy
    sabado = domingo - timedelta(days=1)
    guia = guia_unica()
    importar(cuenta_imile, [(guia, sabado)])
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, desde=sabado, hasta=domingo)
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, desde=sabado, hasta=domingo)

    generar_cargos_cuenta(s, cuenta_imile)  # deja la equivalencia PENDIENTE
    da = s.execute(
        text("select nombre_externo_normalizado from app.equivalencias_repartidor where cuenta_id = :c"),
        {"c": cuenta_imile},
    ).scalar_one()
    repartidor = crear_repartidor(s, f"Repartidor {uuid.uuid4().hex[:8]}")
    crear_tarifa(s, repartidor, T1, sabado)
    confirmar_da(s, cuenta_imile, da, repartidor)
    assert generar_cargos_cuenta(s, cuenta_imile).generados == 1
    fijar_contexto(s, "lucg", None, ["coordinador"])

    medir(s, cuenta_imile, domingo)
    assert (resultado(s, cuenta_imile, domingo), filas(s, cuenta_imile, domingo)) == ("SIN_MOVIMIENTO", [])

    cargo = s.execute(
        text("select id, envio_id from app.eventos where cuenta_id = :c and tipo = 'CARGO_GENERADO'"),
        {"c": cuenta_imile},
    ).one()
    registrar_reverso_cargo(
        s,
        reverso_id=uuid.uuid4(),
        envio_id=cargo.envio_id,
        cargo_id=cargo.id,
        actor_id=crear_actor(s, "coordinador"),
        motivo="Reverso de la prueba",
        cargo={"valor": "-1"},
    )

    assert medir(s, cuenta_imile, domingo) is False


def test_lo_de_la_app_y_bodega_espera_luego_no_esta_y_luego_si(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, adelantar: None
) -> None:
    s = sesion_lucg
    hoy = hoy_bogota()
    antes = hoy - timedelta(days=2)
    guia = guia_unica()
    llegada(s, cuenta_imile, antes, guia)
    envio = s.execute(
        text("select envio_id from app.referencias_externas where cuenta_id = :c and valor = :v"),
        {"c": cuenta_imile, "v": guia},
    ).scalar_one()
    actores = crear_actores(s)
    llevar_a_ruta(s, actores, envio)
    entregar_bulto(s, actores, envio)

    medir(s, cuenta_imile, hoy)
    assert (resultado(s, cuenta_imile, hoy), filas(s, cuenta_imile, hoy)) == ("EN_ESPERA", [])
    en_espera = todas(s, cuenta_imile)

    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, desde=antes, hasta=hoy)
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, desde=antes, hasta=hoy)
    medir(s, cuenta_imile, hoy)
    assert filas(s, cuenta_imile, hoy) == [
        (guia, "ENTREGAS", "APP_SIN_ARCHIVO"),
        (guia, "LLEGADAS", "VISTO_SIN_ARCHIVO"),
    ]
    sin_traerlas = todas(s, cuenta_imile)

    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, [(guia, a_las(antes, 8))], desde=antes, hasta=hoy)
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(guia, a_las(hoy, 0))], desde=antes, hasta=hoy)
    medir(s, cuenta_imile, hoy)

    assert (resultado(s, cuenta_imile, hoy), filas(s, cuenta_imile, hoy)) == ("SIN_DIFERENCIAS", [])
    assert todas(s, cuenta_imile)[:-1] == sin_traerlas
    assert sin_traerlas[:1] == en_espera


# --- los diez días --------------------------------------------------------------------------------------


def dia_limpio(s: Session, cuenta: uuid.UUID, dia: date) -> None:
    s.execute(
        text(
            "insert into app.cruce_mediciones (cuenta_id, dia, numero, huella, motivo, resultado, contenido,"
            " diferencias) values (:c, :d, 1, repeat('0', 64), 'PRIMERA', 'SIN_DIFERENCIAS',"
            " '{\"hubo_operacion\": true}', 0)"
        ),
        {"c": cuenta, "d": dia},
    )


def logros(s: Session, cuenta: uuid.UUID) -> list[tuple[date, date]]:
    sql = text("select completado_el, inicio from app.cruce_logros where cuenta_id = :c")
    return [tuple(f) for f in s.execute(sql, {"c": cuenta})]


def nueve_dias_y_medir_el_decimo(s: Session, cuenta: uuid.UUID, con_error: bool) -> date:
    inicio = D - timedelta(days=9)
    for k in range(9):
        dia_limpio(s, cuenta, inicio + timedelta(days=k))
    inicio_de_los_diez(s, cuenta, inicio)
    if con_error:
        # Un error cuya diferencia ya no está en la medición vigente (ADR-038 §6).
        anotar(
            s,
            cuenta,
            inicio + timedelta(days=4),
            ("YA-NO", "ENTREGAS", "APP_SIN_ARCHIVO"),
            "ERROR_PLATAFORMA",
        )
    guia, envio = llegada(s, cuenta, D)
    entrega_imile(s, envio, a_las(D, 15))
    cubrir(s, cuenta, TipoArchivoCruce.LLEGADA, [(guia, a_las(D, 8))])
    cubrir(s, cuenta, TipoArchivoCruce.ENTREGAS, [(guia, a_las(D, 15))])
    medir(s, cuenta)
    assert resultado(s, cuenta) == "SIN_DIFERENCIAS"
    return inicio


def test_al_llegar_a_diez_guarda_el_logro(sesion_lucg: Session, cuenta_imile: uuid.UUID) -> None:
    inicio = nueve_dias_y_medir_el_decimo(sesion_lucg, cuenta_imile, con_error=False)

    assert logros(sesion_lucg, cuenta_imile) == [(D, inicio)]


def test_un_error_de_la_plataforma_reinicia_aunque_su_diferencia_ya_no_este(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    inicio = nueve_dias_y_medir_el_decimo(sesion_lucg, cuenta_imile, con_error=True)

    assert logros(sesion_lucg, cuenta_imile) == []
    dias = medicion.dias_para_avance(sesion_lucg, cuenta_imile, inicio, D)
    assert [d.dia for d in dias if d.error_desde is not None] == [inicio + timedelta(days=4)]


def test_medir_no_guarda_el_logro_mientras_un_dia_se_vea_comparado_sin_reconteo(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    """Un inicio antiguo: el último día ya se mide con él, pero otro aún espera su nueva medición."""
    s = sesion_lucg
    pendiente = D - timedelta(days=4)

    def medicion_guardada(numero: int, contenido: str) -> None:
        s.execute(
            text(
                "insert into app.cruce_mediciones (cuenta_id, dia, numero, huella, motivo, resultado,"
                " contenido, diferencias) values (:c, :d, :n, repeat('1', 64), 'MANUAL', 'SIN_DIFERENCIAS',"
                " cast(:k as jsonb), 0)"
            ),
            {"c": cuenta_imile, "d": pendiente, "n": numero, "k": contenido},
        )

    inicio = D - timedelta(days=9)
    for k in range(9):
        dia_limpio(s, cuenta_imile, inicio + timedelta(days=k))
    medicion_guardada(2, '{"hubo_operacion": true, "reconteo": "PENDIENTE", "en_espera": false}')
    inicio_de_los_diez(s, cuenta_imile, inicio)
    guia, envio = llegada(s, cuenta_imile, D)
    entrega_imile(s, envio, a_las(D, 15))
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, [(guia, a_las(D, 8))])
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(guia, a_las(D, 15))])

    medir(s, cuenta_imile)

    assert resultado(s, cuenta_imile) == "SIN_DIFERENCIAS"
    assert logros(s, cuenta_imile) == []

    medicion_guardada(3, '{"hubo_operacion": true, "reconteo": "COINCIDE", "en_espera": false}')
    medicion.registrar_logro(s, cuenta_imile, D)

    assert logros(s, cuenta_imile) == [(D, inicio)]


def test_un_error_anotado_mientras_se_mide_el_decimo_dia_impide_el_logro(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La foto con la que se mide es anterior a ese error; el logro no se retira: se guarda aparte."""
    s = sesion_lucg
    monkeypatch.setattr(worker, "SessionLocal", lambda: nullcontext(s))
    monkeypatch.setattr(diario, "sesion_de_foto", lambda: nullcontext(s))
    inicio = D - timedelta(days=9)
    for k in range(9):
        dia_limpio(s, cuenta_imile, inicio + timedelta(days=k))
    inicio_de_los_diez(s, cuenta_imile, inicio)
    guia, envio = llegada(s, cuenta_imile, D)
    entrega_imile(s, envio, a_las(D, 15))
    cubrir(s, cuenta_imile, TipoArchivoCruce.LLEGADA, [(guia, a_las(D, 8))])
    cubrir(s, cuenta_imile, TipoArchivoCruce.ENTREGAS, [(guia, a_las(D, 15))])

    def medir_y_que_otro_anote(s: Session, cuenta: uuid.UUID, dia: date, *, motivo: str) -> bool:
        nueva = medir_dia(s, cuenta, dia, motivo=motivo)
        llave = ("YA-NO", "ENTREGAS", "APP_SIN_ARCHIVO")
        anotar(s, cuenta, inicio + timedelta(days=4), llave, "ERROR_PLATAFORMA")
        return nueva

    monkeypatch.setattr(medicion, "medir_dia", medir_y_que_otro_anote)
    worker.medir_cruce.func(cuenta_id=str(cuenta_imile), dia=D.isoformat(), motivo="MANUAL")

    assert resultado(s, cuenta_imile) == "SIN_DIFERENCIAS"
    assert logros(s, cuenta_imile) == []


# --- dos a la vez ---------------------------------------------------------------------------------------


@pytest.fixture
def pool() -> Iterator[ThreadPoolExecutor]:
    with ThreadPoolExecutor(max_workers=1) as ejecutor:
        yield ejecutor


def test_dos_mediciones_a_la_vez_dejan_una_sola_fila(
    cuenta_confirmada: uuid.UUID, engine_admin: Engine, pool: ThreadPoolExecutor
) -> None:
    def otra() -> bool:
        with diario.sesion_de_foto() as s:
            return medir(s, cuenta_confirmada)

    with diario.sesion_de_foto() as s:
        assert medir(s, cuenta_confirmada) is True
        segunda = pool.submit(otra)  # espera el candado hasta que esta confirme
        with pytest.raises(TimeoutError):
            segunda.result(timeout=1)

    try:
        assert segunda.result(timeout=30) is False
    except OperationalError:
        pass  # la foto es anterior a la primera: fallo pasajero que el worker reintenta
    with engine_admin.connect() as con:
        numeros = con.execute(
            text("select numero from app.cruce_mediciones where cuenta_id = :c"), {"c": cuenta_confirmada}
        ).scalars()
        assert list(numeros) == [1]
