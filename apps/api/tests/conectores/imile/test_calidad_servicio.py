"""Hallazgos de calidad persistidos: recalculo, días por revisar y lista (R25; D-11..D-17 de 1.3)."""

import json
import uuid
from collections import Counter
from datetime import date
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conectores.imile import lectura
from app.modules.conectores.imile.calidad import ControlCalidad
from app.modules.conectores.imile.calidad_servicio import (
    dias_afectados,
    dias_con_entregas,
    dias_por_revisar,
    listar_hallazgos,
    recalcular_dia,
)
from app.modules.conectores.imile.errores import ImportacionNoEncontrada
from app.modules.envios.consulta import entregas_imile_del_dia
from app.modules.envios.errores import ReglasContratoInvalidas
from tests.conectores.imile import recuento_calidad
from tests.conectores.imile.conftest import (
    FIXTURES,
    fixture_bytes,
    hacer_libro,
    importar_bytes,
    importar_fixture,
)

DIA = date(2026, 11, 4)
DIA_SIN_ENTREGAS = date(2026, 11, 3)
ARCHIVOS_ENTREGAS = [FIXTURES / "entregas_dia.xlsx", FIXTURES / "entregas_mes.xlsx"]

# D-17: referencia medida en los Excel (RESEARCH, Patrón 3). Los seis controles por entrega no admiten
# desviación; RAFAGA y MISMO_PUNTO, además, los confirma el recuento independiente.
ESPERADO_MES = {
    "WEB_SIN_APP": 8,
    "SIN_COORDENADAS": 60,
    "RECEPTOR_OTROS_SIN_NOMBRE": 1,
    "FUERA_HORARIO": 2,
    "OFFLINE_TARDIO": 1,
    "RAFAGA": 56,
    "MISMO_PUNTO": 83,
}
ESPERADO_DIA = {"RAFAGA": 2, "MUNICIPIO_DISTINTO": 1}


# --- auxiliares ------------------------------------------------------------------------------------


def _coordinador(s: Session) -> None:
    s.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))


def _importar_todo(s: Session, cuenta: uuid.UUID) -> None:
    for nombre in ("llegada.xlsx", "entregas_dia.xlsx", "entregas_mes.xlsx"):
        importar_fixture(s, cuenta, nombre)


def _recalcular_todo(s: Session, cuenta: uuid.UUID) -> list[date]:
    dias = dias_con_entregas(s, cuenta)
    for dia in dias:
        recalcular_dia(s, cuenta, dia)
    return dias


def _hallazgos(s: Session, cuenta: uuid.UUID, dia: date | None = None) -> set[tuple[uuid.UUID, str, str]]:
    _coordinador(s)
    filas = s.execute(
        text(
            "select evento_id, control, detalle from app.hallazgos_calidad"
            " where cuenta_id = :c and (cast(:d as date) is null or dia = :d)"
        ),
        {"c": cuenta, "d": dia},
    )
    return {(e, c, json.dumps(d, sort_keys=True)) for e, c, d in filas}


def _conteo_por_guias(s: Session, cuenta: uuid.UUID, guias: set[str]) -> dict[str, int]:
    _coordinador(s)
    filas = s.execute(
        text(
            "select h.control, r.valor from app.hallazgos_calidad h"
            " join app.referencias_externas r on r.envio_id = h.envio_id and r.tipo = 'guia_aliado'"
            " where h.cuenta_id = :c"
        ),
        {"c": cuenta},
    )
    return dict(Counter(control for control, guia in filas if guia in guias))


def _calculo(s: Session, cuenta: uuid.UUID, dia: date) -> dict[str, Any]:
    _coordinador(s)
    sql = (
        "select huella_umbrales, entregas, hallazgos from app.calculos_calidad"
        " where cuenta_id = :c and dia = :d"
    )
    return dict(s.execute(text(sql), {"c": cuenta, "d": dia}).mappings().one())


def _cambiar_regla(s: Session, cuenta: uuid.UUID, control: str, clave: str, valor: object) -> None:
    """Solo en pruebas: edita contratos.reglas.controles_calidad.<control>.<clave> y confirma.

    El contrato de `cuenta_imile` trae reglas explícitas sin `controles_calidad`: primero se crean el objeto
    y el control (jsonb_set no crea niveles intermedios).
    """
    _coordinador(s)
    ruta = ["controles_calidad", control]
    s.execute(
        text(
            "update app.contratos set reglas = jsonb_set(jsonb_set(reglas, '{controles_calidad}',"
            " coalesce(reglas -> 'controles_calidad', '{}')), cast(:ruta as text[]),"
            " coalesce(reglas #> cast(:ruta as text[]), '{}')) where cuenta_id = :c"
        ),
        {"ruta": ruta, "c": cuenta},
    )
    s.execute(
        text(
            "update app.contratos set reglas = jsonb_set(reglas, cast(:ruta as text[]), cast(:v as jsonb))"
            " where cuenta_id = :c"
        ),
        {"ruta": [*ruta, clave], "v": json.dumps(valor), "c": cuenta},
    )
    s.commit()


def _libro(nombre: str, filas: list[dict[str, Any]]) -> bytes:
    _, originales = lectura.leer(fixture_bytes(nombre))
    cabecera = list(originales[0].valores)
    return hacer_libro(cabecera, [[f.get(c) for c in cabecera] for f in filas])


def _fila(nombre: str, i: int = 0) -> dict[str, Any]:
    return dict(lectura.leer(fixture_bytes(nombre))[1][i].valores)


# --- catálogo y referencias -------------------------------------------------------------------------


def test_paridad_control_calidad_con_el_catalogo(sesion_lucg: Session) -> None:
    codigos = set(sesion_lucg.execute(text("select codigo from app.controles_calidad")).scalars())
    assert {c.value for c in ControlCalidad} == codigos


def test_recuento_independiente_de_los_excel() -> None:
    mes = recuento_calidad.guias(FIXTURES / "entregas_mes.xlsx")
    dia = recuento_calidad.guias(FIXTURES / "entregas_dia.xlsx")
    assert recuento_calidad.contar(ARCHIVOS_ENTREGAS, mes) == {"RAFAGA": 56, "MISMO_PUNTO": 83}
    assert recuento_calidad.contar(ARCHIVOS_ENTREGAS, dia) == {"RAFAGA": 2, "MISMO_PUNTO": 0}


def test_fixtures_conteos_de_referencia(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg
    _importar_todo(s, cuenta_imile)
    _recalcular_todo(s, cuenta_imile)
    guias_mes = recuento_calidad.guias(FIXTURES / "entregas_mes.xlsx")
    guias_dia = recuento_calidad.guias(FIXTURES / "entregas_dia.xlsx")
    mes = _conteo_por_guias(s, cuenta_imile, guias_mes)
    dia = _conteo_por_guias(s, cuenta_imile, guias_dia)
    assert {k: mes.get(k, 0) for k in ESPERADO_MES} == ESPERADO_MES
    assert dia == ESPERADO_DIA
    # RAFAGA y MISMO_PUNTO: mismo número que el recuento independiente sobre los Excel.
    recuento_mes = recuento_calidad.contar(ARCHIVOS_ENTREGAS, guias_mes)
    recuento_dia = recuento_calidad.contar(ARCHIVOS_ENTREGAS, guias_dia)
    assert {k: mes.get(k, 0) for k in recuento_mes} == recuento_mes
    assert {k: dia.get(k, 0) for k in recuento_dia} == recuento_dia


# --- recalcular_dia ---------------------------------------------------------------------------------


def test_calculos_una_fila_por_dia(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg
    _importar_todo(s, cuenta_imile)
    dias = _recalcular_todo(s, cuenta_imile)
    _coordinador(s)
    filas = s.execute(
        text("select dia, entregas, hallazgos from app.calculos_calidad where cuenta_id = :c order by dia"),
        {"c": cuenta_imile},
    ).all()
    assert [f.dia for f in filas] == dias
    for f in filas:
        _coordinador(s)
        assert f.entregas == len(entregas_imile_del_dia(s, cuenta_imile, f.dia))
        assert f.hallazgos == len(_hallazgos(s, cuenta_imile, f.dia))


def test_idempotente_mismo_conjunto(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg
    importar_fixture(s, cuenta_imile, "llegada.xlsx")
    importar_fixture(s, cuenta_imile, "entregas_dia.xlsx")
    primero = recalcular_dia(s, cuenta_imile, DIA)
    antes = _hallazgos(s, cuenta_imile, DIA)
    segundo = recalcular_dia(s, cuenta_imile, DIA)
    assert primero == segundo
    assert (primero.entregas, primero.hallazgos) == (13, len(antes))
    assert _hallazgos(s, cuenta_imile, DIA) == antes
    _coordinador(s)
    n = s.execute(text("select count(*) from app.calculos_calidad where cuenta_id = :c"), {"c": cuenta_imile})
    assert n.scalar_one() == 1


def test_no_toca_eventos_ni_marcas(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg

    def foto() -> tuple[Any, ...]:
        _coordinador(s)
        eventos = s.execute(
            text(
                "select count(*), md5(string_agg(id::text || payload::text, ',' order by id))"
                " from app.eventos where cuenta_id = :c"
            ),
            {"c": cuenta_imile},
        ).one()
        marcas = s.execute(
            text("select array_agg(marcas::text order by id) from app.envios where cuenta_id = :c"),
            {"c": cuenta_imile},
        ).scalar_one()
        return (*eventos, marcas)

    _importar_todo(s, cuenta_imile)
    antes = foto()
    _recalcular_todo(s, cuenta_imile)
    assert foto() == antes


def test_umbral_cambia_los_hallazgos(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg
    importar_fixture(s, cuenta_imile, "entregas_mes.xlsx")
    _recalcular_todo(s, cuenta_imile)
    _coordinador(s)
    dia_mp = s.execute(
        text(
            "select dia from app.hallazgos_calidad where cuenta_id = :c and control = 'MISMO_PUNTO'"
            " group by dia order by count(*) desc, dia limit 1"
        ),
        {"c": cuenta_imile},
    ).scalar_one()
    dia_rafaga = s.execute(
        text(
            "select dia from app.hallazgos_calidad where cuenta_id = :c and control = 'RAFAGA'"
            " group by dia order by count(*) desc, dia limit 1"
        ),
        {"c": cuenta_imile},
    ).scalar_one()

    def rafagas() -> int:
        return sum(1 for _, c, _ in _hallazgos(s, cuenta_imile, dia_rafaga) if c == "RAFAGA")

    antes, huella = rafagas(), _calculo(s, cuenta_imile, dia_rafaga)["huella_umbrales"]
    _cambiar_regla(s, cuenta_imile, "RAFAGA", "min_segundos", 120)
    recalcular_dia(s, cuenta_imile, dia_rafaga)
    assert rafagas() >= antes > 0
    assert _calculo(s, cuenta_imile, dia_rafaga)["huella_umbrales"] != huella

    _cambiar_regla(s, cuenta_imile, "MISMO_PUNTO", "activo", False)
    recalcular_dia(s, cuenta_imile, dia_mp)
    assert not [c for _, c, _ in _hallazgos(s, cuenta_imile, dia_mp) if c == "MISMO_PUNTO"]


def test_reglas_invalidas_no_borran(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg
    importar_fixture(s, cuenta_imile, "entregas_dia.xlsx")
    recalcular_dia(s, cuenta_imile, DIA)
    antes = _hallazgos(s, cuenta_imile, DIA)
    assert antes
    _cambiar_regla(s, cuenta_imile, "MISMO_PUNTO", "radio_m", -5)
    with pytest.raises(ReglasContratoInvalidas) as e:
        recalcular_dia(s, cuenta_imile, DIA)
    assert "-5" not in str(e.value)
    assert _hallazgos(s, cuenta_imile, DIA) == antes


def test_municipio_distinto_solo_con_llegada(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg
    llegada = _fila("llegada.xlsx")
    llegada.update({"Waybill Number": "CAL-MUN-1", "Destination City": "TURBO"})
    importar_bytes(s, cuenta_imile, _libro("llegada.xlsx", [llegada]))
    con_llegada, sin_llegada = _fila("entregas_dia.xlsx", 0), _fila("entregas_dia.xlsx", 1)
    con_llegada.update({"Waybill No.": "CAL-MUN-1", "Recipient City": "APARTADO"})
    sin_llegada.update({"Waybill No.": "CAL-MUN-2", "Recipient City": "APARTADO"})
    importar_bytes(s, cuenta_imile, _libro("entregas_dia.xlsx", [con_llegada, sin_llegada]))
    recalcular_dia(s, cuenta_imile, DIA)
    _coordinador(s)
    filas = s.execute(
        text(
            "select r.valor, h.detalle from app.hallazgos_calidad h"
            " join app.referencias_externas r on r.envio_id = h.envio_id and r.tipo = 'guia_aliado'"
            " where h.cuenta_id = :c and h.control = 'MUNICIPIO_DISTINTO'"
        ),
        {"c": cuenta_imile},
    ).all()
    assert [(g, set(d)) for g, d in filas] == [("CAL-MUN-1", {"llegada", "entrega"})]
    assert filas[0][1]["llegada"] != filas[0][1]["entrega"]


def test_dia_vacio_borra_hallazgos_viejos(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg
    importar_fixture(s, cuenta_imile, "entregas_dia.xlsx")
    recalcular_dia(s, cuenta_imile, DIA)
    _coordinador(s)
    # Hallazgos «viejos» del día sin entregas: los del 4 movidos al 3 (como si la entrega hubiera cambiado).
    s.execute(
        text("update app.hallazgos_calidad set dia = :d where cuenta_id = :c"),
        {"d": DIA_SIN_ENTREGAS, "c": cuenta_imile},
    )
    assert _hallazgos(s, cuenta_imile, DIA_SIN_ENTREGAS)
    resultado = recalcular_dia(s, cuenta_imile, DIA_SIN_ENTREGAS)
    assert (resultado.entregas, resultado.hallazgos) == (0, 0)
    assert _hallazgos(s, cuenta_imile, DIA_SIN_ENTREGAS) == set()
    calculo = _calculo(s, cuenta_imile, DIA_SIN_ENTREGAS)
    assert (calculo["entregas"], calculo["hallazgos"]) == (0, 0)


# --- días afectados y por revisar ------------------------------------------------------------------


def test_dias_afectados_entregas_y_llegada_tardia(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg
    entregas = importar_fixture(s, cuenta_imile, "entregas_dia.xlsx")
    assert dias_afectados(s, entregas.id) == (cuenta_imile, [DIA])
    llegada = importar_fixture(s, cuenta_imile, "llegada.xlsx")  # llegada tardía: cambia MUNICIPIO_DISTINTO
    assert dias_afectados(s, llegada.id) == (cuenta_imile, [DIA])
    repetida = importar_fixture(s, cuenta_imile, "entregas_dia.xlsx")  # todas repetidas
    assert repetida.conteos.repetidas == 13
    assert dias_afectados(s, repetida.id) == (cuenta_imile, [])


def test_dias_afectados_importacion_inexistente(sesion_lucg: Session) -> None:
    with pytest.raises(ImportacionNoEncontrada):
        dias_afectados(sesion_lucg, uuid.uuid4())


def _de_cuenta(s: Session, cuenta: uuid.UUID) -> list[date]:
    return [d for c, d in dias_por_revisar(s) if c == cuenta]


def test_dias_por_revisar_ciclo(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg
    importar_fixture(s, cuenta_imile, "entregas_mes.xlsx")
    todos = dias_con_entregas(s, cuenta_imile)
    assert _de_cuenta(s, cuenta_imile) == todos  # sin cálculos
    _recalcular_todo(s, cuenta_imile)
    assert _de_cuenta(s, cuenta_imile) == []
    _cambiar_regla(s, cuenta_imile, "RAFAGA", "min_segundos", 90)  # huella distinta
    assert _de_cuenta(s, cuenta_imile) == todos
    _recalcular_todo(s, cuenta_imile)
    assert _de_cuenta(s, cuenta_imile) == []
    # Una entrega nueva en un día ya calculado: cambia el número de entregas de ese día.
    nueva = _fila("entregas_mes.xlsx")
    nueva["Waybill No."] = "CAL-NUEVA-1"
    importar_bytes(s, cuenta_imile, _libro("entregas_mes.xlsx", [nueva]))
    (dia_nueva,) = dias_con_entregas(s, cuenta_imile, desde=todos[0], hasta=todos[0])
    assert _de_cuenta(s, cuenta_imile) == [dia_nueva]


def test_dias_por_revisar_omite_reglas_invalidas(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    avisos: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(
        "app.modules.conectores.imile.calidad_servicio.sentry_sdk.capture_message",
        lambda mensaje, **kw: avisos.append((mensaje, kw)),
    )
    importar_fixture(s, cuenta_imile, "entregas_dia.xlsx")
    _cambiar_regla(s, cuenta_imile, "MISMO_PUNTO", "radio_m", -5)
    assert _de_cuenta(s, cuenta_imile) == []
    assert (
        "calidad: reglas inválidas en una cuenta",
        {"level": "warning", "tags": {"cuenta_id": str(cuenta_imile)}},
    ) in avisos
    # Solo el código y el id de la cuenta: ni el valor ni la clave inválida (otros UUID pueden contener «-5»).
    assert all("-5" not in m and "radio_m" not in m and set(kw["tags"]) == {"cuenta_id"} for m, kw in avisos)


# --- lista de hallazgos ----------------------------------------------------------------------------


@pytest.fixture
def con_hallazgos(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> uuid.UUID:
    _importar_todo(sesion_lucg, cuenta_imile)
    _recalcular_todo(sesion_lucg, cuenta_imile)
    _coordinador(sesion_lucg)
    return cuenta_imile


def _todos(s: Session, cuenta: uuid.UUID, **filtros: Any) -> list[Any]:
    return listar_hallazgos(s, cuenta, limite=10_000, **filtros).items


def test_listar_total_orden_y_guias(sesion_lucg: Session, con_hallazgos: uuid.UUID) -> None:
    s, c = sesion_lucg, con_hallazgos
    pagina = listar_hallazgos(s, c, limite=10_000)
    filas = s.execute(text("select count(*) from app.hallazgos_calidad where cuenta_id = :c"), {"c": c})
    assert pagina.total == len(pagina.items) == filas.scalar_one()
    assert [(h.dia, h.control, h.evento_id) for h in pagina.items] == sorted(
        (h.dia, h.control, h.evento_id) for h in pagina.items
    )
    assert set(pagina.conteos_por_control) == {x.value for x in ControlCalidad}
    por_control = Counter(h.control for h in pagina.items)
    assert pagina.conteos_por_control == {x.value: por_control[x.value] for x in ControlCalidad}
    referencias = dict(
        s.execute(
            text(
                "select envio_id, valor from app.referencias_externas"
                " where cuenta_id = :c and tipo = 'guia_aliado'"
            ),
            {"c": c},
        ).all()
    )
    assert all(h.guia == referencias[h.envio_id] for h in pagina.items)
    calculos = s.execute(text("select count(*) from app.calculos_calidad where cuenta_id = :c"), {"c": c})
    assert pagina.calculado_hasta is not None
    assert pagina.dias_calculados == calculos.scalar_one()


def test_listar_filtros(sesion_lucg: Session, con_hallazgos: uuid.UUID) -> None:
    s, c = sesion_lucg, con_hallazgos
    todos = _todos(s, c)
    rafaga = listar_hallazgos(s, c, control=ControlCalidad.RAFAGA, limite=10_000)
    assert rafaga.items == [h for h in todos if h.control == "RAFAGA"]
    assert rafaga.total == rafaga.conteos_por_control["RAFAGA"] == len(rafaga.items)
    assert _todos(s, c, dia=DIA) == [h for h in todos if h.dia == DIA]
    desde, hasta = date(2026, 10, 25), date(2026, 10, 31)
    assert _todos(s, c, fecha_desde=desde, fecha_hasta=hasta) == [h for h in todos if desde <= h.dia <= hasta]
    da = next(h.da_normalizado for h in todos if h.da_normalizado)
    por_da = _todos(s, c, da=da)
    assert por_da == [h for h in todos if h.da_normalizado == da]
    assert _todos(s, c, da=f"  {da.upper().replace(' ', '   ')} ") == por_da
    assert _todos(s, c, da="   ") == todos  # DA vacío = sin filtro
    vacio = listar_hallazgos(s, c, dia=DIA_SIN_ENTREGAS)
    assert (vacio.total, vacio.items, set(vacio.conteos_por_control.values())) == (0, [], {0})


def test_listar_pagina(sesion_lucg: Session, con_hallazgos: uuid.UUID) -> None:
    s, c = sesion_lucg, con_hallazgos
    todos = _todos(s, c)
    primera = listar_hallazgos(s, c, posicion=0, limite=5)
    segunda = listar_hallazgos(s, c, posicion=5, limite=5)
    assert (primera.posicion, primera.limite, primera.total) == (0, 5, len(todos))
    assert primera.items + segunda.items == todos[:10]
    assert listar_hallazgos(s, c, posicion=len(todos), limite=5).items == []


def test_listar_rls_cuenta_ajena(sesion_lucg: Session, con_hallazgos: uuid.UUID) -> None:
    s = sesion_lucg
    s.execute(text("select app.set_contexto('cuenta', :o, '{}')"), {"o": con_hallazgos})
    pagina = listar_hallazgos(s, con_hallazgos)
    assert (pagina.total, pagina.items, pagina.dias_calculados, pagina.calculado_hasta) == (0, [], 0, None)
