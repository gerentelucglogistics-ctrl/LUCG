"""Seguimiento de pendientes y vencimientos sobre las fixtures IMILE (R24; D-01..D-10, D-17 de 1.3).

Escenario: llegada del 2026-11-01 (219 guías), plazo de 2 días a fin de día → fecha_limite 2026-11-03 23:59
Bogotá; las 13 entregas del día son del 2026-11-04 (tarde) y las 503 del mes no tienen llegada (sin plazo).
Todo corre en `sesion_lucg` y termina en rollback.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios import seguimiento
from app.modules.envios.esquemas_seguimiento import ResumenOut
from app.modules.envios.estados import NO_TERMINALES, EstadoOperativo
from app.modules.envios.plazos import BOGOTA
from tests.conectores.imile.conftest import FIXTURES, hacer_libro, importar_bytes, importar_fixture
from tests.envios.conftest import crear_contrato, crear_cuenta, fijar_contexto

AHORA = datetime(2026, 11, 5, 12, 0, tzinfo=BOGOTA)
LIMITE = datetime(2026, 11, 3, 23, 59, tzinfo=BOGOTA)
ARCHIVOS = ("llegada.xlsx", "entregas_dia.xlsx", "entregas_mes.xlsx")
RANGOS_VACIOS = {"0": 0, "1": 0, "2": 0, "3-5": 0, "6+": 0}


def _importar_todo(s: Session, cuenta: uuid.UUID, archivos: tuple[str, ...] = ARCHIVOS) -> None:
    for nombre in archivos:
        importar_fixture(s, cuenta, nombre)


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


def test_resumen_fixtures(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    _importar_todo(sesion_lucg, cuenta_imile)
    r = seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=AHORA)
    assert r.pendientes == 206
    assert r.pendientes_por_rango == {"0": 0, "1": 0, "2": 0, "3-5": 206, "6+": 0}
    assert r.pendientes_sin_llegada == 0
    assert (r.vencidos, r.entregados_tarde, r.sin_plazo) == (206, 13, 503)
    assert r.ultima_entrega_importada == _ultima_entrega_fixtures()
    assert r.ultima_importacion_entregas is not None
    assert r.calculado_en == AHORA
    assert r.calculado_en.tzinfo == UTC


def test_resumen_fixtures_reimportar_no_cambia(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    _importar_todo(sesion_lucg, cuenta_imile)
    antes = seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=AHORA)
    _importar_todo(sesion_lucg, cuenta_imile)
    despues = seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=AHORA + timedelta(seconds=1))
    assert _sin_calculado_en(antes) == _sin_calculado_en(despues)


def test_vencido_es_estricto(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    _importar_todo(sesion_lucg, cuenta_imile)
    assert seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=LIMITE).vencidos == 0
    assert seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=LIMITE + timedelta(seconds=1)).vencidos == 206


def test_pendiente_no_terminal(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    _importar_todo(sesion_lucg, cuenta_imile, ARCHIVOS[:2])
    esperado = sesion_lucg.execute(
        text(
            "select count(*) from app.envios where cuenta_id = :c"
            " and estado_operativo = any(cast(:nt as app.estado_operativo[]))"
        ),
        {"c": cuenta_imile, "nt": sorted(e.value for e in NO_TERMINALES)},
    ).scalar_one()
    entregados = sesion_lucg.execute(
        text("select count(*) from app.envios where cuenta_id = :c and estado_operativo = :e"),
        {"c": cuenta_imile, "e": EstadoOperativo.ENTREGADO.value},
    ).scalar_one()
    r = seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=AHORA)
    assert (r.pendientes, entregados) == (esperado, 13)
    assert r.pendientes == 206


def test_tarde_no_cambia_con_entrega_en_conflicto(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    _importar_todo(sesion_lucg, cuenta_imile, ARCHIVOS[:2])
    antes = seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=AHORA)

    hoja = load_workbook(FIXTURES / "entregas_dia.xlsx").active
    assert hoja is not None
    filas = [list(f) for f in hoja.iter_rows(values_only=True)]
    cabecera, fila = [str(c) for c in filas[0]], filas[1]
    col = cabecera.index("Delivered time")
    otra = datetime.strptime(str(fila[col]), "%Y-%m-%d %H:%M:%S") - timedelta(hours=1)
    fila[col] = otra.strftime("%Y-%m-%d %H:%M:%S")
    imp = importar_bytes(sesion_lucg, cuenta_imile, hacer_libro(cabecera, [fila]))
    assert imp.conteos.conflictos == 1

    despues = seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=AHORA)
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
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
    dia: date,
    vencidos: int,
    tarde: int,
) -> None:
    _importar_todo(sesion_lucg, cuenta_imile)
    r = seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=AHORA, fecha_desde=dia, fecha_hasta=dia)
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


def test_rls_contexto_ajeno_ve_cero(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    _importar_todo(sesion_lucg, cuenta_imile)
    ajena = crear_cuenta(sesion_lucg)
    fijar_contexto(sesion_lucg, "cuenta", ajena, ["administrador_cuenta"])
    r = seguimiento.resumen(sesion_lucg, cuenta_imile, ahora=AHORA)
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
