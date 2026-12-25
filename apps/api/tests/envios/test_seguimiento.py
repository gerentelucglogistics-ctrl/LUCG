"""Seguimiento de pendientes y vencimientos sobre las fixtures IMILE (R24; D-01..D-10, D-17 de 1.3).

Escenario: llegada del 2026-11-01 (219 guías), plazo de 2 días a fin de día → fecha_limite 2026-11-03 23:59
Bogotá; las 13 entregas del día son del 2026-11-04 (tarde) y las 503 del mes no tienen llegada (sin plazo).
Todo corre en `sesion_lucg` y termina en rollback. Las pruebas de solo lectura comparten las cuentas del
módulo `cuenta_todo` (los tres archivos) y `cuenta_dos` (llegada y entregas del día), importadas una vez:
cada prueba corre en un savepoint que se revierte (también los cambios de reglas del contrato).
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios import seguimiento
from app.modules.envios.errores import ReglasContratoInvalidas
from app.modules.envios.esquemas_seguimiento import ResumenOut
from app.modules.envios.estados import NO_TERMINALES, ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from tests.conectores.imile.conftest import (
    FIXTURES,
    hacer_libro,
    importar_bytes,
    importar_fixture,
    importar_todas,
)
from tests.envios.conftest import (
    EventoSembrado,
    bultos_detalle,
    datos_envio,
    nuevo_evento,
    sembrar_envio,
)
from tests.fabricas import (
    BODEGA_PRINCIPAL,
    crear_actor,
    crear_contrato,
    crear_cuenta,
    fijar_contexto,
    versionar_reglas,
)
from tests.fabricas_devoluciones import sembrar_lote, sembrar_por_devolver

AHORA = datetime(2026, 11, 5, 12, 0, tzinfo=BOGOTA)
LIMITE = datetime(2026, 11, 3, 23, 59, tzinfo=BOGOTA)
ARCHIVOS = ("llegada.xlsx", "entregas_dia.xlsx", "entregas_mes.xlsx")
RANGOS_VACIOS = {"0": 0, "1": 0, "2": 0, "3-5": 0, "6+": 0}
_T = TipoEvento


@pytest.fixture
def sesion_lucg(sesion_compartida: Session) -> Session:
    """Savepoint sobre la transacción del módulo, donde viven `cuenta_todo` y `cuenta_dos`."""
    return sesion_compartida


def _sin_calculado_en(r: ResumenOut) -> dict[str, object]:
    return r.model_dump(exclude={"calculado_en"})


def _ultima_entrega_fixtures() -> datetime:
    horas: list[datetime] = []
    for nombre in ("entregas_dia.xlsx", "entregas_mes.xlsx"):
        hoja = load_workbook(FIXTURES / nombre, read_only=True).active
        assert hoja is not None
        filas = hoja.iter_rows(values_only=True)
        col = next(filas).index("Delivered time")
        horas += [
            datetime.strptime(str(f[col]), "%Y-%m-%d %H:%M:%S").replace(tzinfo=BOGOTA)
            for f in filas
            if f[col]
        ]
    return max(horas)


# --- Task 1: resumen -------------------------------------------------------------------------------


def test_resumen_fixtures(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    r = seguimiento.resumen(sesion_lucg, cuenta_todo, ahora=AHORA)
    assert r.pendientes == 206
    assert r.pendientes_por_rango == {"0": 0, "1": 0, "2": 0, "3-5": 206, "6+": 0}
    assert r.pendientes_sin_llegada == 0
    assert (r.vencidos, r.entregados_tarde, r.sin_plazo) == (206, 13, 503)
    assert r.ultima_entrega_importada == _ultima_entrega_fixtures()
    assert r.ultima_importacion_entregas is not None
    assert r.calculado_en == AHORA
    assert r.calculado_en.tzinfo == UTC


def test_resumen_fixtures_reimportar_no_cambia(
    sesion_lucg: Session, cuenta_todo: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    antes = seguimiento.resumen(sesion_lucg, cuenta_todo, ahora=AHORA)
    importar_todas(sesion_lucg, cuenta_todo, *ARCHIVOS)  # los tres archivos otra vez
    despues = seguimiento.resumen(sesion_lucg, cuenta_todo, ahora=AHORA + timedelta(seconds=1))
    assert _sin_calculado_en(antes) == _sin_calculado_en(despues)


def test_vencido_es_estricto(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    assert seguimiento.resumen(sesion_lucg, cuenta_todo, ahora=LIMITE).vencidos == 0
    assert seguimiento.resumen(sesion_lucg, cuenta_todo, ahora=LIMITE + timedelta(seconds=1)).vencidos == 206


def test_pendiente_no_terminal(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    esperado = sesion_lucg.execute(
        text(
            "select count(*) from app.envios where cuenta_id = :c"
            " and estado_operativo = any(cast(:nt as app.estado_operativo[]))"
        ),
        {"c": cuenta_dos, "nt": sorted(e.value for e in NO_TERMINALES)},
    ).scalar_one()
    entregados = sesion_lucg.execute(
        text("select count(*) from app.envios where cuenta_id = :c and estado_operativo = :e"),
        {"c": cuenta_dos, "e": EstadoOperativo.ENTREGADO.value},
    ).scalar_one()
    r = seguimiento.resumen(sesion_lucg, cuenta_dos, ahora=AHORA)
    assert (r.pendientes, entregados) == (esperado, 13)
    assert r.pendientes == 206


def test_tarde_no_cambia_con_entrega_en_conflicto(
    sesion_lucg: Session, cuenta_dos: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    antes = seguimiento.resumen(sesion_lucg, cuenta_dos, ahora=AHORA)

    hoja = load_workbook(FIXTURES / "entregas_dia.xlsx").active
    assert hoja is not None
    filas = [list(f) for f in hoja.iter_rows(values_only=True)]
    cabecera, fila = [str(c) for c in filas[0]], filas[1]
    col = cabecera.index("Delivered time")
    otra = datetime.strptime(str(fila[col]), "%Y-%m-%d %H:%M:%S") - timedelta(hours=1)
    fila[col] = otra.strftime("%Y-%m-%d %H:%M:%S")
    imp = importar_bytes(sesion_lucg, cuenta_dos, hacer_libro(cabecera, [fila]))
    assert imp.conteos.conflictos == 1

    despues = seguimiento.resumen(sesion_lucg, cuenta_dos, ahora=AHORA)
    assert _sin_calculado_en(antes) == _sin_calculado_en(despues)
    assert despues.entregados_tarde == 13


def test_sin_plazo_solo_entregas_mes(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    importar_fixture(sesion_lucg, cuenta_imile, "entregas_mes.xlsx")
    r = seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=AHORA)
    assert (r.sin_plazo, r.vencidos, r.entregados_tarde, r.pendientes) == (503, 0, 0, 0)


@pytest.mark.parametrize(
    ("dia", "vencidos", "tarde"),
    [(date(2026, 11, 4), 0, 0), (date(2026, 11, 3), 206, 13)],
)
def test_resumen_filtro_fechas(
    sesion_lucg: Session,
    cuenta_todo: uuid.UUID,
    dia: date,
    vencidos: int,
    tarde: int,
) -> None:
    r = seguimiento.resumen(sesion_lucg, cuenta_todo, ahora=AHORA, fecha_desde=dia, fecha_hasta=dia)
    assert r.pendientes == 206
    assert r.pendientes_por_rango == {"0": 0, "1": 0, "2": 0, "3-5": 206, "6+": 0}
    assert r.sin_plazo == 503
    assert (r.vencidos, r.entregados_tarde) == (vencidos, tarde)


def test_aviso_cuenta_vacia(sesion_lucg: Session, cuenta_imile: uuid.UUID) -> None:
    r = seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=AHORA)
    assert r.ultima_entrega_importada is None and r.ultima_importacion_entregas is None
    assert r.pendientes_por_rango == RANGOS_VACIOS
    assert (r.pendientes, r.pendientes_sin_llegada, r.vencidos, r.entregados_tarde, r.sin_plazo) == (0,) * 5
    aviso = seguimiento.aviso_datos(sesion_lucg, cuenta_imile, ahora=AHORA)
    assert aviso.ultima_entrega_importada is None and aviso.calculado_en == AHORA


def test_rls_contexto_ajeno_ve_cero(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    ajena = crear_cuenta(sesion_lucg)
    fijar_contexto(sesion_lucg, "cuenta", ajena, ["administrador_cuenta"])
    r = seguimiento.resumen(sesion_lucg, cuenta_todo, ahora=AHORA)
    assert r.pendientes_por_rango == RANGOS_VACIOS
    assert (r.pendientes, r.vencidos, r.entregados_tarde, r.sin_plazo) == (0, 0, 0, 0)
    assert r.ultima_entrega_importada is None and r.ultima_importacion_entregas is None


def test_pendiente_sin_llegada_cuenta_aparte(sesion_lucg: Session) -> None:
    """Un pendiente sin IMILE_LLEGADA (posible desde H2) no tiene rango y cuenta en pendientes_sin_llegada."""
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(
        sesion_lucg, cuenta, {"plazo_dias": 2, "plazo_corte": "fin_de_dia", "riesgo_perdido_dias": 1}
    )
    # Envío sin eventos: GUIA_CREADA (no terminal) y sin llegada.
    sesion_lucg.execute(text("insert into app.envios (cuenta_id) values (:c)"), {"c": cuenta})
    r = seguimiento.resumen(sesion_lucg, cuenta, ahora=AHORA)
    assert (r.pendientes, r.pendientes_sin_llegada, r.riesgo_perdido) == (1, 1, 0)
    assert r.pendientes_por_rango == RANGOS_VACIOS


# --- Task 2: listas, multa, origen de novedad y riesgo de perdido ----------------------------------

PLAZO = {"plazo_dias": 2, "plazo_corte": "fin_de_dia"}


def _cuenta_con(s: Session, cuenta: uuid.UUID, **reglas: object) -> uuid.UUID:
    """`cuenta_dos` (llegada + entregas del día) con reglas sintéticas (D-09: valores de prueba).

    El contrato ya trae `PLAZO`; el cambio es una versión nueva desde hoy (D-07) y vive en el savepoint de
    la prueba. Solo sirve para lecturas de HOY (sin `en=`): una lectura en fecha pasada necesita el contrato
    desde el insert.
    """
    versionar_reglas(s, cuenta, reglas)
    return cuenta


def test_lista_pendientes(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    pagina = seguimiento.pendientes(sesion_lucg, cuenta_todo, ahora=AHORA)
    assert (pagina.total, len(pagina.items), pagina.posicion, pagina.limite) == (206, 100, 0, 100)
    primero = pagina.items[0]
    assert (primero.rango, primero.dias_antiguedad, primero.vencido) == ("3-5", 4, True)
    assert primero.llegada is not None and primero.fecha_limite == LIMITE
    assert primero.estado_operativo in {e.value for e in NO_TERMINALES}
    assert pagina.ultima_importacion_entregas is not None

    assert seguimiento.pendientes(sesion_lucg, cuenta_todo, ahora=AHORA, rango="0").total == 0
    assert seguimiento.pendientes(sesion_lucg, cuenta_todo, ahora=AHORA, vencido=False).total == 0
    assert seguimiento.pendientes(sesion_lucg, cuenta_todo, ahora=AHORA, vencido=True).total == 206
    assert len(seguimiento.pendientes(sesion_lucg, cuenta_todo, ahora=AHORA, posicion=200).items) == 6
    assert len(seguimiento.pendientes(sesion_lucg, cuenta_todo, ahora=AHORA, limite=1).items) == 1

    todos = seguimiento.pendientes(sesion_lucg, cuenta_todo, ahora=AHORA, limite=500).items
    otra_vez = seguimiento.pendientes(sesion_lucg, cuenta_todo, ahora=AHORA, limite=500).items
    assert [p.envio_id for p in todos] == [p.envio_id for p in otra_vez]
    claves = [(p.llegada or AHORA, p.envio_id) for p in todos]
    assert claves == sorted(claves)


def test_lista_pendientes_sin_llegada(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, PLAZO)
    sesion_lucg.execute(text("insert into app.envios (cuenta_id) values (:c)"), {"c": cuenta})
    (p,) = seguimiento.pendientes(sesion_lucg, cuenta, ahora=AHORA).items
    assert (p.llegada, p.dias_antiguedad, p.rango, p.vencido) == (None, None, None, False)


def test_lista_vencimientos(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    pagina = seguimiento.vencimientos(sesion_lucg, cuenta_todo, ahora=AHORA, limite=500)
    assert (pagina.total, len(pagina.items)) == (219, 219)
    claves = [(v.fecha_limite, v.envio_id) for v in pagina.items]
    assert claves == sorted(claves)

    tarde = seguimiento.vencimientos(sesion_lucg, cuenta_todo, ahora=AHORA, tipo="TARDE")
    assert tarde.total == 13
    for v in tarde.items:
        assert v.entregado_en is not None and v.entregado_en > LIMITE
        assert 12 < v.retraso_horas < 15 and v.dias_retraso == 1

    vencidos = seguimiento.vencimientos(sesion_lucg, cuenta_todo, ahora=AHORA, tipo="VENCIDO")
    assert vencidos.total == 206
    assert all(v.entregado_en is None and v.dias_retraso == 2 for v in vencidos.items)
    assert vencidos.items[0].retraso_horas == round((AHORA - LIMITE).total_seconds() / 3600, 2)

    dia, otro = date(2026, 11, 3), date(2026, 11, 4)
    assert seguimiento.vencimientos(sesion_lucg, cuenta_todo, ahora=AHORA, fecha_desde=dia).total == 219
    assert seguimiento.vencimientos(sesion_lucg, cuenta_todo, ahora=AHORA, fecha_hasta=dia).total == 219
    assert seguimiento.vencimientos(sesion_lucg, cuenta_todo, ahora=AHORA, fecha_desde=otro).total == 0
    pagina2 = seguimiento.vencimientos(sesion_lucg, cuenta_todo, ahora=AHORA, posicion=210, limite=100)
    assert (pagina2.total, len(pagina2.items)) == (219, 9)


def test_multa_por_confirmar(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    pagina = seguimiento.vencimientos(sesion_lucg, cuenta_todo, ahora=AHORA, limite=500)
    esperada = {"estado": "POR_CONFIRMAR", "tipo": None, "total": None, "leyenda": "por confirmar: gerencia"}
    assert pagina.multa.model_dump() == esperada
    assert pagina.total == 219
    assert all(v.multa_estado == "POR_CONFIRMAR" and v.multa_monto is None for v in pagina.items)
    assert seguimiento.resumen(sesion_lucg, cuenta_todo, ahora=AHORA).multa.model_dump() == esperada


def test_multa_fijo_por_envio(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    cuenta = _cuenta_con(sesion_lucg, cuenta_dos, multa={"tipo": "FIJO_POR_ENVIO", "valor": 1000})
    r = seguimiento.resumen(sesion_lucg, cuenta, ahora=AHORA)
    assert (r.multa.estado, r.multa.tipo, r.multa.total, r.multa.leyenda) == (
        "CALCULADA",
        "FIJO_POR_ENVIO",
        Decimal("219000.00"),
        None,
    )
    pagina = seguimiento.vencimientos(sesion_lucg, cuenta, ahora=AHORA, limite=1)
    assert pagina.multa.total == Decimal("219000.00")  # total del conjunto, no de la página
    assert pagina.model_dump(mode="json")["multa"]["total"] == "219000.00"


def test_multa_fijo_por_dia(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    cuenta = _cuenta_con(sesion_lucg, cuenta_dos, multa={"tipo": "FIJO_POR_DIA", "valor": 1000})
    filas, multa = seguimiento.filas_vencimientos(sesion_lucg, cuenta, ahora=AHORA)
    vencidos = [v for v in filas if v.tipo == "VENCIDO"]
    tarde = [v for v in filas if v.tipo == "TARDE"]
    assert (len(vencidos), len(tarde)) == (206, 13)
    assert {v.multa_monto for v in vencidos} == {Decimal("2000.00")}  # 36 h 1 min → 2 días iniciados
    assert {v.multa_monto for v in tarde} == {Decimal("1000.00")}  # < 24 h → 1 día
    assert multa.total == Decimal("2000.00") * 206 + Decimal("1000.00") * 13

    solo_tarde, multa_tarde = seguimiento.filas_vencimientos(sesion_lucg, cuenta, ahora=AHORA, tipo="TARDE")
    assert len(solo_tarde) == 13 and multa_tarde.total == Decimal("13000.00")


def test_multa_porcentaje_flete(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    cuenta = _cuenta_con(
        sesion_lucg, cuenta_dos, multa={"tipo": "PORCENTAJE_FLETE", "valor": 10}, flete_por_envio=5000
    )
    filas, multa = seguimiento.filas_vencimientos(sesion_lucg, cuenta, ahora=AHORA)
    assert {v.multa_monto for v in filas} == {Decimal("500.00")}
    assert multa.total == Decimal("109500.00")


def test_multa_porcentaje_sin_flete_por_confirmar(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    cuenta = _cuenta_con(
        sesion_lucg, cuenta_dos, multa={"tipo": "PORCENTAJE_FLETE", "valor": 10}, flete_por_envio=None
    )
    r = seguimiento.resumen(sesion_lucg, cuenta, ahora=AHORA)
    assert (r.multa.estado, r.multa.tipo, r.multa.total) == ("POR_CONFIRMAR", "PORCENTAJE_FLETE", None)
    assert r.vencidos == 206


@pytest.mark.parametrize(
    "reglas",
    [
        {"multa": {"tipo": "FIJO_POR_ENVIO", "valor": True}},
        {"multa": {"tipo": "OTRO", "valor": 1}},
        {"riesgo_perdido_dias": "3"},
    ],
)
def test_multa_reglas_invalidas(sesion_lucg: Session, reglas: dict[str, object]) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {**PLAZO, **reglas})
    with pytest.raises(ReglasContratoInvalidas) as e:
        seguimiento.resumen(sesion_lucg, cuenta, ahora=AHORA)
    assert e.value.status == 409
    assert "True" not in e.value.detalle and "OTRO" not in e.value.detalle  # sin valores en el mensaje
    with pytest.raises(ReglasContratoInvalidas):
        seguimiento.vencimientos(sesion_lucg, cuenta, ahora=AHORA)


def test_multa_reglas_no_objeto(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    sesion_lucg.execute(
        text(
            "insert into app.contratos (cuenta_id, vigente_desde, reglas)"
            " values (:c, current_date - 30, cast(:r as jsonb))"
        ),
        {"c": cuenta, "r": "[1]"},
    )
    with pytest.raises(ReglasContratoInvalidas):
        seguimiento.resumen(sesion_lucg, cuenta, ahora=AHORA)


def test_multa_sin_contrato_por_confirmar(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    r = seguimiento.resumen(sesion_lucg, cuenta, ahora=AHORA)
    assert (r.multa.estado, r.riesgo_perdido) == ("POR_CONFIRMAR", None)


def test_origen_novedad_null_en_h1(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    pagina = seguimiento.vencimientos(sesion_lucg, cuenta_dos, ahora=AHORA, limite=500)
    assert pagina.total == 219
    for v in pagina.items:
        assert "origen_novedad" in v.model_dump() and v.origen_novedad is None


@pytest.mark.parametrize(("dias", "esperado"), [(3, 206), (4, 206), (5, 0)])
def test_riesgo_perdido(sesion_lucg: Session, cuenta_dos: uuid.UUID, dias: int, esperado: int) -> None:
    cuenta = _cuenta_con(sesion_lucg, cuenta_dos, riesgo_perdido_dias=dias)
    assert seguimiento.resumen(sesion_lucg, cuenta, ahora=AHORA).riesgo_perdido == esperado


def test_riesgo_perdido_null(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    assert seguimiento.resumen(sesion_lucg, cuenta_dos, ahora=AHORA).riesgo_perdido is None


def test_llegada_futura_se_trata_como_sin_llegada(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    """Una llegada posterior a `ahora` (reloj del escáner adelantado) no tiene antigüedad ni rango: cuenta
    en pendientes_sin_llegada, como un pendiente sin llegada, en vez de tumbar el resumen con un 500."""
    antes_de_la_llegada = datetime(2026, 10, 31, 12, 0, tzinfo=BOGOTA)
    _cuenta_con(sesion_lucg, cuenta_dos, riesgo_perdido_dias=1)
    r = seguimiento.resumen(sesion_lucg, cuenta_dos, ahora=antes_de_la_llegada)
    assert (r.pendientes, r.pendientes_sin_llegada, r.riesgo_perdido) == (206, 206, 0)
    assert r.pendientes_por_rango == RANGOS_VACIOS

    pagina = seguimiento.pendientes(sesion_lucg, cuenta_dos, ahora=antes_de_la_llegada, limite=500)
    assert pagina.total == 206
    assert all(p.llegada is not None and (p.dias_antiguedad, p.rango) == (None, None) for p in pagina.items)


# --- fase 1.5: contrato en una fecha y reporte al corte de fin de mes (D-08, Pitfalls 1 y 2) --------------

CORTE_NOV = datetime(2026, 12, 1, 0, 0, tzinfo=BOGOTA) - timedelta(microseconds=1)
DESDE_NOV = datetime(2026, 11, 1, 0, 0, tzinfo=BOGOTA)
MULTA_DIA = {"tipo": "FIJO_POR_DIA", "valor": 1000}  # valor sintético (D-09 de 1.3)


def test_contrato_en_fecha_elige_el_vigente_ese_dia(sesion_lucg: Session) -> None:
    from app.modules.envios import servicio

    s = sesion_lucg
    cuenta = crear_cuenta(s)
    nov = crear_contrato(s, cuenta, PLAZO, vigente_desde=date(2026, 11, 1), vigente_hasta=date(2026, 11, 30))
    crear_contrato(s, cuenta, {**PLAZO, "multa": MULTA_DIA}, vigente_desde=date(2026, 12, 1))

    assert servicio.reglas_vigentes(s, cuenta, en=date(2026, 11, 30)).get("multa") is None
    assert servicio.reglas_vigentes(s, cuenta, en=date(2026, 12, 1))["multa"] == MULTA_DIA
    assert servicio.contrato_vigente(s, cuenta, en=date(2026, 10, 31)) is None
    assert servicio.contratos_vigentes(s, [cuenta], en=date(2026, 11, 15))[cuenta]["id"] == nov
    # Sin `en`, el de hoy en Bogotá (comportamiento de 1.3).
    hoy = datetime.now(BOGOTA).date()
    assert servicio.reglas_vigentes(s, cuenta) == servicio.reglas_vigentes(s, cuenta, en=hoy)


def test_al_corte_contrato_en_fecha_del_corte(
    sesion_lucg: Session, storage_compartido: dict[str, bytes]
) -> None:
    s = sesion_lucg
    # Lectura en fecha pasada: la cuenta nace con su contrato (desde 2026-11-01, con multa).
    cuenta_dos = crear_cuenta(s, f"IMILE {uuid.uuid4().hex[:8]}")
    crear_contrato(s, cuenta_dos, {**PLAZO, "multa": MULTA_DIA}, vigente_desde=date(2026, 11, 1))
    importar_todas(s, cuenta_dos, *ARCHIVOS[:2])
    nov = seguimiento.al_corte(s, cuenta_dos, corte=CORTE_NOV, periodo_desde=DESDE_NOV)
    assert not nov.config.por_confirmar  # el contrato de la cuenta está vigente el 30/11
    # El 31/10 la cuenta aún no tenía contrato: la multa queda por confirmar aunque hoy esté cargada.
    oct_ = seguimiento.al_corte(
        s,
        cuenta_dos,
        corte=DESDE_NOV - timedelta(microseconds=1),
        periodo_desde=datetime(2026, 10, 1, tzinfo=BOGOTA),
    )
    assert oct_.config.por_confirmar
    assert (oct_.pendientes, oct_.vencidos, oct_.tarde) == (0, [], [])  # nada había llegado aún


def test_al_corte_fixtures_vencidos_y_tarde_del_mes(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    c = seguimiento.al_corte(sesion_lucg, cuenta_dos, corte=CORTE_NOV, periodo_desde=DESDE_NOV)
    assert (c.pendientes, len(c.vencidos), len(c.tarde)) == (206, 206, 13)
    assert all(f.entregado_en is None and f.fecha_limite == LIMITE for f in c.vencidos)
    assert all(f.entregado_en is not None and f.retraso_dias == 1 for f in c.tarde)
    assert [f.fecha_limite for f in c.vencidos] == sorted(f.fecha_limite for f in c.vencidos)


# --- fase 3.3: hora efectiva (D-17) ------------------------------------------------------------------------

DESCARTADA = {"hora_dispositivo_descartada": "FUTURA"}
ADELANTADA = datetime(2030, 1, 1, 12, 0, tzinfo=BOGOTA)  # reloj del teléfono absurdo
LLEGO = datetime(2026, 11, 20, 9, 0, tzinfo=BOGOTA)
VENCE = datetime(2026, 11, 29, 23, 59, tzinfo=BOGOTA)


def _hecho(s: Session, cuenta: uuid.UUID, envio: uuid.UUID, **kw: datetime) -> seguimiento._Hechos | None:
    return next((h for h in seguimiento._hechos(s, cuenta, **kw) if h.envio_id == envio), None)


def test_hora_efectiva_entregado_en_y_llegada_con_marca_usan_hora_servidor(sesion_lucg: Session) -> None:
    s, servidor = sesion_lucg, datetime(2026, 11, 30, 10, 0, tzinfo=BOGOTA)
    cuenta = crear_cuenta(s)
    envio = sembrar_envio(
        s,
        cuenta,
        [
            EventoSembrado(_T.IMILE_LLEGADA, ADELANTADA, servidor=DESCARTADA, hora_servidor=LLEGO),
            EventoSembrado(_T.IMILE_ENTREGA, ADELANTADA, servidor=DESCARTADA, hora_servidor=servidor),
        ],
        estado=EstadoOperativo.ENTREGADO,
        fecha_limite=VENCE,
    )
    h = _hecho(s, cuenta, envio)
    assert h is not None and (h.llegada, h.entregado_en) == (LLEGO, servidor)
    c = seguimiento.al_corte(s, cuenta, corte=CORTE_NOV, periodo_desde=DESDE_NOV)
    assert [f.entregado_en for f in c.tarde] == [servidor]  # con la hora del teléfono saldría de noviembre


def test_hora_efectiva_sin_marca_usa_hora_dispositivo(sesion_lucg: Session) -> None:
    s, entrega = sesion_lucg, datetime(2026, 11, 30, 10, 0, tzinfo=BOGOTA)
    cuenta = crear_cuenta(s)
    envio = sembrar_envio(
        s,
        cuenta,
        [
            EventoSembrado(_T.IMILE_LLEGADA, LLEGO, hora_servidor=LLEGO + timedelta(days=1)),
            EventoSembrado(_T.IMILE_ENTREGA, entrega, hora_servidor=entrega + timedelta(days=3)),
        ],
        estado=EstadoOperativo.ENTREGADO,
        fecha_limite=VENCE,
    )
    h = _hecho(s, cuenta, envio)
    assert h is not None and (h.llegada, h.entregado_en) == (LLEGO, entrega)


def test_hora_efectiva_aviso_ultima_entrega(sesion_lucg: Session) -> None:
    s, servidor = sesion_lucg, datetime(2026, 11, 30, 10, 0, tzinfo=BOGOTA)
    cuenta = crear_cuenta(s)
    sembrar_envio(
        s,
        cuenta,
        [EventoSembrado(_T.IMILE_ENTREGA, ADELANTADA, servidor=DESCARTADA, hora_servidor=servidor)],
        estado=EstadoOperativo.ENTREGADO,
    )
    aviso = seguimiento.aviso_datos(s, cuenta, ahora=AHORA, desde=DESDE_NOV, hasta=CORTE_NOV)
    assert aviso.ultima_entrega_importada == servidor


# --- fase 3.3: entrega hecha en la app (INTENTO_EXITOSO) y confirmación de IMILE (D-17, D-21) ---------------

NOV_29 = datetime(2026, 11, 29, 16, 0, tzinfo=BOGOTA)
NOV_30 = datetime(2026, 11, 30, 10, 0, tzinfo=BOGOTA)
DIC_2 = datetime(2026, 12, 2, 11, 0, tzinfo=BOGOTA)


def _envio_app(
    s: Session,
    *eventos: EventoSembrado,
    estado: EstadoOperativo = EstadoOperativo.ENTREGADO,
    bultos: int = 1,
    tipo_cuenta: str = "ALIADO",
) -> tuple[uuid.UUID, uuid.UUID]:
    """Cuenta nueva con un envío que llegó el 20/11 (vence el 29/11) y los eventos pedidos."""
    cuenta = crear_cuenta(s, tipo=tipo_cuenta)
    llegada = EventoSembrado(_T.IMILE_LLEGADA, LLEGO)
    envio = sembrar_envio(s, cuenta, [llegada, *eventos], estado=estado, fecha_limite=VENCE, bultos=bultos)
    return cuenta, envio


def _exito(
    hora: datetime,
    bulto: int | None = 0,
    *,
    servidor: dict[str, str] | None = None,
    hora_servidor: datetime | None = None,
) -> EventoSembrado:
    """INTENTO_EXITOSO hecho en la app (`bulto` None = del envío)."""
    return EventoSembrado(_T.INTENTO_EXITOSO, hora, bulto, dict(servidor or {}) or None, hora_servidor)


def test_entrega_app_directo_no_es_pendiente_al_corte_y_sale_tarde(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, envio = _envio_app(s, _exito(NOV_30), tipo_cuenta="DIRECTO")
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en == NOV_30
    c = seguimiento.al_corte(s, cuenta, corte=CORTE_NOV, periodo_desde=DESDE_NOV)
    assert (c.pendientes, c.vencidos) == (0, [])
    assert [(f.envio_id, f.entregado_en) for f in c.tarde] == [(envio, NOV_30)]


def test_entrega_app_dos_bultos_entregado_en_es_el_ultimo_bulto(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, envio = _envio_app(s, _exito(NOV_29, 0), _exito(DIC_2, 1), bultos=2)
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en == DIC_2
    c = seguimiento.al_corte(s, cuenta, corte=CORTE_NOV, periodo_desde=DESDE_NOV)
    assert (c.pendientes, [f.envio_id for f in c.vencidos], c.tarde) == (1, [envio], [])


def test_entrega_app_parcial_no_tiene_entregado_en(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, envio = _envio_app(s, _exito(NOV_29, 0), estado=EstadoOperativo.ENTREGADO_PARCIAL, bultos=2)
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en is None and h.pendiente
    assert seguimiento.al_corte(s, cuenta, corte=CORTE_NOV, periodo_desde=DESDE_NOV).pendientes == 1


def test_entrega_app_evento_del_envio_cubre_todos_los_bultos(sesion_lucg: Session) -> None:
    """Un INTENTO_EXITOSO sin bulto_id es del envío (D-03): entrega todos sus bultos."""
    s = sesion_lucg
    cuenta, envio = _envio_app(s, _exito(NOV_30, None), bultos=2)
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en == NOV_30


def test_entrega_app_con_conflicto_no_cuenta(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, envio = _envio_app(s, _exito(NOV_30, servidor={"conflicto": "TRANSICION_INVALIDA"}))
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en is None


def test_entrega_app_con_hora_descartada_usa_hora_servidor(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, envio = _envio_app(s, _exito(ADELANTADA, servidor=DESCARTADA, hora_servidor=NOV_30))
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en == NOV_30


def test_d21_entrega_app_y_confirmacion_imile_posterior_cuentan_una_vez(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, envio = _envio_app(s, _exito(NOV_30), EventoSembrado(_T.IMILE_ENTREGA, DIC_2))
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en == NOV_30  # la más temprana de las dos fuentes
    c = seguimiento.al_corte(s, cuenta, corte=CORTE_NOV, periodo_desde=DESDE_NOV)
    assert (c.pendientes, c.vencidos) == (0, [])
    assert [(f.envio_id, f.entregado_en) for f in c.tarde] == [(envio, NOV_30)]


def test_d21_imile_antes_que_la_app_toma_la_hora_de_imile(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, envio = _envio_app(s, EventoSembrado(_T.IMILE_ENTREGA, NOV_29), _exito(NOV_30))
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en == NOV_29


def test_entrega_app_antes_del_periodo_queda_fuera_del_corte(sesion_lucg: Session) -> None:
    """EF-4: lo entregado en la app antes de `periodo_desde` no es pendiente ni tarde del mes."""
    s = sesion_lucg
    octubre = datetime(2026, 10, 30, 10, 0, tzinfo=BOGOTA)
    cuenta, envio = _envio_app(s, _exito(octubre))
    assert _hecho(s, cuenta, envio) is not None
    assert _hecho(s, cuenta, envio, entregado_desde=DESDE_NOV) is None
    cuenta_imile, envio_imile = _envio_app(s, EventoSembrado(_T.IMILE_ENTREGA, octubre))
    assert _hecho(s, cuenta_imile, envio_imile, entregado_desde=DESDE_NOV) is None


# --- fase 3.5: entrega aplicada desde la bandeja (CORRECCION de conflicto; D-06, ADR-034 §8) ---------------

APLICADA = {"estado_destino": "ENTREGADO", "motivo": "Aplicada", "conflicto_id": str(uuid.UUID(int=35))}


def _aplicada(
    hora: datetime, bulto: int | None = 0, *, hora_servidor: datetime | None = None, **payload: object
) -> EventoSembrado:
    """CORRECCION de conflicto con la hora del teléfono del ítem (`hora`) y la del servidor (al aplicar)."""
    return EventoSembrado(
        _T.CORRECCION, hora, bulto, hora_servidor=hora_servidor, payload={**APLICADA, **payload}
    )


def test_conflicto_correccion_completa_la_entrega_del_ultimo_bulto(sesion_lucg: Session) -> None:
    """Primer bulto por la app, segundo aplicado desde la bandeja días después con la hora del teléfono."""
    s = sesion_lucg
    cuenta, envio = _envio_app(s, _exito(NOV_29, 0), _aplicada(NOV_30, 1, hora_servidor=DIC_2), bultos=2)
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en == NOV_30  # la hora efectiva (teléfono), no la de aplicar


def test_conflicto_correccion_sola_entrega_el_envio(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, envio = _envio_app(s, _aplicada(NOV_30, None))
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en == NOV_30


def test_conflicto_solo_un_bulto_sin_entregado_en(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, envio = _envio_app(s, _exito(NOV_29, 0), estado=EstadoOperativo.ENTREGADO_PARCIAL, bultos=2)
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en is None


def test_conflicto_correccion_sin_conflicto_id_o_a_otro_estado_no_cuenta(sesion_lucg: Session) -> None:
    s = sesion_lucg
    sin_id = EventoSembrado(_T.CORRECCION, NOV_30, 0, payload={"estado_destino": "ENTREGADO", "motivo": "x"})
    cuenta, envio = _envio_app(s, sin_id)
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en is None
    cuenta, envio = _envio_app(s, _aplicada(NOV_30, estado_destino="DEVUELTO_BODEGA"))
    h = _hecho(s, cuenta, envio)
    assert h is not None and h.entregado_en is None


# --- fase 4.1: vencidos en devolución en vivo (D-16, ADR-035 §10) -------------------------------------------

HOY = datetime.now(UTC)
HACE_10 = HOY - timedelta(days=10)


def _llegado(s: Session, cuenta: uuid.UUID, hora: datetime = HACE_10) -> tuple[uuid.UUID, uuid.UUID]:
    """(envío, bulto) que llegó por el conector en `hora`, con la fecha límite del contrato de la cuenta."""
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    llegada = nuevo_evento(
        _T.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=BODEGA_PRINCIPAL, hora_dispositivo=hora
    )
    envio = registrar_evento(s, llegada, envio_nuevo=datos_envio(cuenta, guia)).envio_id
    (bulto,) = bultos_detalle(s, envio)
    return envio, bulto["id"]


@pytest.fixture
def cuenta_multa(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta IMILE nueva con plazo de 2 días y multa fija por envío de 1000."""
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {**PLAZO, "multa": {"tipo": "FIJO_POR_ENVIO", "valor": 1000}})
    return cuenta


def test_devolucion_tres_grupos_separados_y_la_multa_los_suma(
    sesion_lucg: Session, cuenta_multa: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_multa
    vencido, _ = _llegado(s, cuenta)
    devuelto, bulto = _llegado(s, cuenta)
    lote = sembrar_lote(s, cuenta, [bulto], "CON_SALIDA")
    tarde = sembrar_envio(
        s,
        cuenta,
        [EventoSembrado(_T.IMILE_LLEGADA, HACE_10), EventoSembrado(_T.IMILE_ENTREGA, HOY)],
        estado=EstadoOperativo.ENTREGADO,
        fecha_limite=HOY - timedelta(days=3),
    )
    r = seguimiento.resumen(s, cuenta, ahora=HOY)
    assert (r.vencidos, r.vencidos_en_devolucion, r.entregados_tarde, r.pendientes) == (1, 1, 1, 2)
    assert r.multa.total == Decimal("3000.00")

    todos = seguimiento.vencimientos(s, cuenta, ahora=HOY)
    assert todos.total == r.vencidos + r.vencidos_en_devolucion + r.entregados_tarde
    assert {v.envio_id: v.tipo for v in todos.items} == {
        vencido: "VENCIDO",
        devuelto: "VENCIDO_EN_DEVOLUCION",
        tarde: "TARDE",
    }
    (v,) = seguimiento.vencimientos(s, cuenta, ahora=HOY, tipo="VENCIDO_EN_DEVOLUCION").items
    numero = s.execute(text("select numero from app.lotes_devolucion where id = :l"), {"l": lote}).scalar()
    assert (v.envio_id, v.lote_id, v.lote_numero, v.por_devolver) == (devuelto, lote, numero, False)
    assert v.entregado_en is None and v.multa_monto == Decimal("1000.00")
    (solo,) = seguimiento.vencimientos(s, cuenta, ahora=HOY, tipo="VENCIDO").items
    assert (solo.envio_id, solo.lote_id, solo.lote_numero) == (vencido, None, None)
    filas, multa = seguimiento.filas_vencimientos(s, cuenta, ahora=HOY, tipo="VENCIDO_EN_DEVOLUCION")
    assert [f.lote_id for f in filas] == [lote] and multa.total == Decimal("1000.00")


def test_devolucion_dentro_del_plazo_sigue_solo_en_pendientes(
    sesion_lucg: Session, cuenta_multa: uuid.UUID
) -> None:
    s, cuenta = sesion_lucg, cuenta_multa
    _, bulto = _llegado(s, cuenta, HOY)
    sembrar_lote(s, cuenta, [bulto], "CERRADO")
    r = seguimiento.resumen(s, cuenta, ahora=HOY)
    assert (r.pendientes, r.vencidos, r.vencidos_en_devolucion, r.entregados_tarde) == (1, 0, 0, 0)
    assert seguimiento.vencimientos(s, cuenta, ahora=HOY).total == 0


@pytest.mark.parametrize("con_lote_abierto", [False, True])
def test_devolucion_por_devolver_sin_lote_cerrado_es_vencido_con_marca(
    sesion_lucg: Session, cuenta_multa: uuid.UUID, con_lote_abierto: bool
) -> None:
    s, cuenta = sesion_lucg, cuenta_multa
    envio, bulto = _llegado(s, cuenta)
    sembrar_por_devolver(s, envio, crear_actor(s, "coordinador"))
    if con_lote_abierto:
        sembrar_lote(s, cuenta, [bulto], "ABIERTO")
    (v,) = seguimiento.vencimientos(s, cuenta, ahora=HOY).items
    assert (v.envio_id, v.tipo, v.por_devolver, v.lote_id, v.lote_numero) == (
        envio,
        "VENCIDO",
        True,
        None,
        None,
    )


def test_devolucion_marca_y_lote_se_leen_una_vez_por_pagina(
    sesion_lucg: Session, cuenta_dos: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    pedidos: list[int] = []
    for nombre in ("por_devolver_de", "lotes_de"):
        real = getattr(seguimiento, nombre)
        monkeypatch.setattr(
            seguimiento, nombre, lambda s, ids, real=real: (pedidos.append(len(ids)), real(s, ids))[1]
        )
    assert len(seguimiento.vencimientos(sesion_lucg, cuenta_dos, ahora=AHORA, limite=10).items) == 10
    assert pedidos == [10, 10]  # la página, no las 219 filas


# --- fase 4.1: corte con entrada y salida de la devolución (D-11, D-16; ADR-035 §10) -----------------------

NOV_28 = datetime(2026, 11, 28, 9, 0, tzinfo=BOGOTA)
VENCIDA = datetime(2026, 11, 25, 23, 59, tzinfo=BOGOTA)  # 5 días y unos segundos antes del corte
CORTE_DIC = datetime(2027, 1, 1, 0, 0, tzinfo=BOGOTA) - timedelta(microseconds=1)
DESDE_DIC = datetime(2026, 12, 1, 0, 0, tzinfo=BOGOTA)
ENERO = (
    datetime(2027, 2, 1, tzinfo=BOGOTA) - timedelta(microseconds=1),
    CORTE_DIC + timedelta(microseconds=1),
)
_E = EstadoOperativo


def _dic(dia: int) -> datetime:
    return datetime(2026, 12, dia, 10, 0, tzinfo=BOGOTA)


def _consola(tipo: TipoEvento, hora: datetime, bulto: int | None = 0, **payload: str) -> EventoSembrado:
    """Evento registrado desde la consola: sin hora del dispositivo, solo la del servidor."""
    return EventoSembrado(tipo, None, bulto, hora_servidor=hora, payload=payload)  # type: ignore[arg-type]


def _recibo(fecha: date, registrado: datetime, bulto: int | None = 0) -> EventoSembrado:
    return _consola(_T.DEVUELTO, registrado, bulto, fecha_recibo=fecha.isoformat())


def _envio_corte(
    s: Session, *eventos: EventoSembrado, estado: EstadoOperativo = _E.DEVUELTO_REMITENTE, bultos: int = 1
) -> uuid.UUID:
    """Cuenta nueva con un envío vencido el 25/11 y los eventos pedidos. Devuelve la cuenta."""
    cuenta = crear_cuenta(s)
    llegada = EventoSembrado(_T.IMILE_LLEGADA, LLEGO)
    sembrar_envio(s, cuenta, [llegada, *eventos], estado=estado, fecha_limite=VENCIDA, bultos=bultos)
    return cuenta


def _corte(
    s: Session, cuenta: uuid.UUID, corte: datetime = CORTE_NOV, desde: datetime = DESDE_NOV
) -> tuple[int, int, int, int]:
    """(pendientes, vencidos, vencidos en devolución, tarde) al corte."""
    c = seguimiento.al_corte(s, cuenta, corte=corte, periodo_desde=desde)
    return c.pendientes, len(c.vencidos), len(c.en_devolucion), len(c.tarde)


def test_corte_recibido_despues_del_corte_cuenta_en_devolucion(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = _envio_corte(s, _consola(_T.LOTE_DEVOLUCION, NOV_28), _recibo(date(2026, 12, 5), _dic(5)))
    c = seguimiento.al_corte(s, cuenta, corte=CORTE_NOV, periodo_desde=DESDE_NOV)
    assert (c.pendientes, c.vencidos, c.tarde) == (1, [], [])
    (f,) = c.en_devolucion
    assert (f.retraso_dias, f.entregado_en, f.fecha_limite) == (6, None, VENCIDA)  # medido al corte
    # Recibido el 5/12: ni en diciembre ni en enero, aunque haya vencido (C5).
    assert _corte(s, cuenta, CORTE_DIC, DESDE_DIC) == (0, 0, 0, 0)
    assert _corte(s, cuenta, *ENERO) == (0, 0, 0, 0)


def test_corte_confirmar_el_recibo_no_mueve_el_mes_anterior(sesion_lucg: Session) -> None:
    """T-4.1-14: el mismo envío, antes y después del recibo, da las mismas filas al corte."""
    s, lote = sesion_lucg, _consola(_T.LOTE_DEVOLUCION, NOV_28)
    antes = _envio_corte(s, lote, estado=_E.EN_DEVOLUCION)
    despues = _envio_corte(s, lote, _recibo(date(2026, 12, 5), _dic(5)))
    assert _corte(s, antes) == _corte(s, despues) == (1, 0, 1, 0)


def test_corte_lote_cerrado_despues_del_corte_cuenta_como_vencido(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = _envio_corte(s, _consola(_T.LOTE_DEVOLUCION, _dic(3)), _recibo(date(2026, 12, 5), _dic(5)))
    assert _corte(s, cuenta) == (1, 1, 0, 0)


def test_corte_recibido_dentro_del_mes_no_cuenta(sesion_lucg: Session) -> None:
    s, dia_26 = sesion_lucg, datetime(2026, 11, 26, 9, 0, tzinfo=BOGOTA)
    cuenta = _envio_corte(s, _consola(_T.LOTE_DEVOLUCION, dia_26), _recibo(date(2026, 11, 28), NOV_28))
    assert _corte(s, cuenta) == (0, 0, 0, 0)


def test_corte_fecha_del_recibo_manda_sobre_la_del_registro(sesion_lucg: Session) -> None:
    """D-11: recibido el último día del mes y registrado el 2 cuenta al final de ese día, que es el corte."""
    s = sesion_lucg
    cuenta = _envio_corte(s, _consola(_T.LOTE_DEVOLUCION, NOV_28), _recibo(date(2026, 11, 30), _dic(2)))
    assert _corte(s, cuenta) == (0, 0, 0, 0)
    (h,) = seguimiento._hechos(s, cuenta, con_salidas=True)
    assert h.salida == CORTE_NOV


def test_corte_recibo_del_mismo_dia_tiene_tope_en_la_hora_del_servidor(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = _envio_corte(s, _consola(_T.LOTE_DEVOLUCION, NOV_28), _recibo(date(2026, 12, 5), _dic(5)))
    (h,) = seguimiento._hechos(s, cuenta, con_salidas=True)
    assert (h.salida, h.entrada_devolucion) == (_dic(5), NOV_28)


def test_corte_un_bulto_entregado_y_otro_devuelto_se_resuelve_con_el_ultimo(sesion_lucg: Session) -> None:
    s, dia_20 = sesion_lucg, _dic(20)
    cuenta = _envio_corte(
        s,
        _exito(NOV_29, 0),
        _consola(_T.LOTE_DEVOLUCION, _dic(3), 1),
        _recibo(date(2026, 12, 20), dia_20, 1),
        estado=_E.ENTREGADO,
        bultos=2,
    )
    assert _corte(s, cuenta) == (1, 1, 0, 0)  # al 30/11 faltaba un bulto; uno entregado no es devolución
    assert _corte(s, cuenta, CORTE_DIC, DESDE_DIC) == (0, 0, 0, 0)  # resuelto el 20/12, no es tarde
    assert _corte(s, cuenta, *ENERO) == (0, 0, 0, 0)


def test_corte_siniestro_posterior_cuenta_como_vencido(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = _envio_corte(s, _consola(_T.SINIESTRO, _dic(3)), estado=_E.SINIESTRADO)
    assert _corte(s, cuenta) == (1, 1, 0, 0)
    assert _corte(s, cuenta, CORTE_DIC, DESDE_DIC) == (0, 0, 0, 0)


def test_corte_siniestro_en_devolucion_cuenta_en_su_grupo(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = _envio_corte(
        s, _consola(_T.LOTE_DEVOLUCION, NOV_28), _consola(_T.SINIESTRO, _dic(3)), estado=_E.SINIESTRADO
    )
    assert _corte(s, cuenta) == (1, 0, 1, 0)


def test_corte_anulado_sigue_fuera(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = _envio_corte(s, _consola(_T.ANULADO, _dic(3), None), estado=_E.ANULADO)
    assert _corte(s, cuenta) == (0, 0, 0, 0)


def test_corte_dos_bultos_recibidos_en_meses_distintos(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = _envio_corte(
        s,
        _consola(_T.LOTE_DEVOLUCION, NOV_28, None),  # del envío: cubre los dos bultos
        _recibo(date(2026, 11, 28), NOV_29, 0),
        _recibo(date(2026, 12, 5), _dic(5), 1),
        bultos=2,
    )
    assert _corte(s, cuenta) == (1, 0, 1, 0)
    assert _corte(s, cuenta, CORTE_DIC, DESDE_DIC) == (0, 0, 0, 0)


def test_corte_imile_entrega_lo_que_estaba_en_devolucion(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = _envio_corte(
        s,
        _consola(_T.LOTE_DEVOLUCION, NOV_28),
        EventoSembrado(_T.IMILE_ENTREGA, _dic(4)),
        estado=_E.ENTREGADO,
    )
    assert _corte(s, cuenta) == (1, 0, 1, 0)
    assert _corte(s, cuenta, CORTE_DIC, DESDE_DIC) == (0, 0, 0, 1)  # en diciembre es entregado tarde


def test_corte_salida_no_cuenta_si_el_envio_volvio_a_un_estado_abierto(sesion_lucg: Session) -> None:
    s, dia_26 = sesion_lucg, datetime(2026, 11, 26, 9, 0, tzinfo=BOGOTA)
    recibo = _recibo(date(2026, 11, 28), NOV_28)
    cuenta = _envio_corte(s, _consola(_T.LOTE_DEVOLUCION, dia_26), recibo, estado=_E.EN_DEVOLUCION)
    assert _corte(s, cuenta) == (1, 0, 1, 0)


def test_corte_recibo_en_conflicto_no_cuenta(sesion_lucg: Session) -> None:
    s = sesion_lucg
    en_conflicto = EventoSembrado(
        _T.DEVUELTO, NOV_28, 0, {"conflicto": "TRANSICION_INVALIDA"}, payload={"fecha_recibo": "2026-11-28"}
    )
    lote = _consola(_T.LOTE_DEVOLUCION, NOV_28)
    cuenta = _envio_corte(s, lote, en_conflicto, _recibo(date(2026, 12, 5), _dic(5)))
    assert _corte(s, cuenta) == (1, 0, 1, 0)


def test_corte_los_terminales_nuevos_no_entran_en_las_vistas_en_vivo(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = _envio_corte(s, _consola(_T.LOTE_DEVOLUCION, NOV_28), _recibo(date(2026, 12, 5), _dic(5)))
    assert seguimiento._hechos(s, cuenta) == []
    r = seguimiento.resumen(s, cuenta, ahora=_dic(4))
    assert (r.pendientes, r.vencidos, r.vencidos_en_devolucion, r.entregados_tarde) == (0, 0, 0, 0)
