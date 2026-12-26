"""Excel de indicadores (fase 4.3, UI-SPEC superficie 4; D-10, D-13). Pruebas sin base."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from app.modules.operacion.esquemas import (
    FilaIndicadoresOut,
    IndicadoresOut,
    OrigenesNovedadOut,
    PorcentajeOut,
)
from app.modules.operacion.exportacion import libro_indicadores, nombre_archivo
from app.modules.operacion.indicadores import porcentaje

TABLAS = (
    ("Por repartidor", "Repartidor", "por_repartidor"),
    ("Por municipio", "Municipio", "por_municipio"),
    ("Por cuenta", "Cuenta", "por_cuenta"),
)
COLUMNAS = (
    "Recibidos",
    "Envíos recibidos",
    "Entregados de los recibidos",
    "Entrega sobre recibidos (%)",
    "Entregados a tiempo",
    "Con fecha límite en el rango",
    "Cumplimiento de plazo (%)",
    "Bultos con novedad",
    "Tasa de novedades (%)",
    "Novedades: Destinatario",
    "Novedades: Remitente",
    "Novedades: LUCG",
    "Novedades: Externo",
    "Novedades: Otro",
    "Intentos",
    "Pendientes al cierre",
    "Entregados",
    "Entregas sin hoja de ruta",
)


def _pct(numerador: int, divisor: int) -> PorcentajeOut:
    return PorcentajeOut(numerador=numerador, divisor=divisor, porcentaje=porcentaje(numerador, divisor))


def _fila(nombre: str, **cambios: Any) -> FilaIndicadoresOut:
    base: dict[str, Any] = {
        "nombre": nombre,
        "recibidos": 2000,
        "envios_recibidos": 1800,
        "entrega_sobre_recibidos": _pct(1999, 2000),
        "cumplimiento": _pct(40, 42),
        "tasa_novedades": _pct(200, 2000),
        "novedades_por_origen": OrigenesNovedadOut(
            destinatario=120, remitente=50, lucg=30, externo=0, otro=0
        ),
        "intentos": 2100,
        "pendientes_cierre": 4,
        "entregados": 2011,
        "entregas_sin_hoja": 12,
    }
    return FilaIndicadoresOut(**(base | cambios))


def _datos(**cambios: Any) -> IndicadoresOut:
    base: dict[str, Any] = {
        "desde": date(2026, 12, 1),
        "hasta": date(2026, 12, 7),
        "cuenta_id": None,
        "cuenta_nombre": None,
        "calculado_en": datetime(2026, 12, 8, 2, 30, tzinfo=UTC),
        "maximo_dias": 31,
        "no_derivables": 0,
        "por_repartidor": [
            _fila("Ana"),
            _fila(
                "Beto",
                recibidos=0,
                envios_recibidos=0,
                entrega_sobre_recibidos=_pct(0, 0),
                cumplimiento=_pct(0, 3),
                tasa_novedades=_pct(0, 0),
            ),
        ],
        "por_municipio": [_fila("Apartadó", cumplimiento=_pct(3, 3))],
        "por_cuenta": [_fila("IMILE", cumplimiento=_pct(1, 2000))],
    }
    return IndicadoresOut(**(base | cambios))


def _abrir(datos: IndicadoresOut) -> Workbook:
    return load_workbook(BytesIO(libro_indicadores(datos)))


def _esperada(f: FilaIndicadoresOut) -> list[object]:
    def fraccion(p: PorcentajeOut) -> object:
        return None if p.porcentaje is None else pytest.approx(float(p.porcentaje / 100))

    o = f.novedades_por_origen
    return [
        f.nombre,
        f.recibidos,
        f.envios_recibidos,
        f.entrega_sobre_recibidos.numerador,
        fraccion(f.entrega_sobre_recibidos),
        f.cumplimiento.numerador,
        f.cumplimiento.divisor,
        fraccion(f.cumplimiento),
        f.tasa_novedades.numerador,
        fraccion(f.tasa_novedades),
        o.destinatario,
        o.remitente,
        o.lucg,
        o.externo,
        o.otro,
        f.intentos,
        f.pendientes_cierre,
        f.entregados,
        f.entregas_sin_hoja,
    ]


def _como_se_calcula(datos: IndicadoresOut) -> dict[object, object]:
    return dict(_abrir(datos)["Cómo se calcula"].iter_rows(values_only=True))


def test_cuatro_hojas_con_las_columnas_en_orden_y_sin_total() -> None:
    datos = _datos()
    libro = _abrir(datos)

    assert libro.sheetnames == ["Por repartidor", "Por municipio", "Por cuenta", "Cómo se calcula"]
    for hoja, primera, campo in TABLAS:
        assert [c.value for c in libro[hoja][1]] == [primera, *COLUMNAS]
        assert libro[hoja].max_row == 1 + len(getattr(datos, campo))
        assert libro[hoja].freeze_panes == "A2"


def test_cada_numero_es_el_de_la_salida() -> None:
    datos = _datos()
    libro = _abrir(datos)

    for hoja, _, campo in TABLAS:
        filas = [list(f) for f in libro[hoja].iter_rows(min_row=2, values_only=True)]
        assert filas == [_esperada(f) for f in getattr(datos, campo)]


def test_porcentajes_como_fraccion_sin_cero_decimal_y_vacios_sin_divisor() -> None:
    libro = _abrir(_datos())
    repartidor = libro["Por repartidor"]

    # 1999 de 2000 no llega a 100 %; 200 de 2000 es «10 %», sin «,0».
    assert (repartidor["E2"].value, repartidor["E2"].number_format) == (pytest.approx(0.999), "0.0%")
    assert (repartidor["J2"].value, repartidor["J2"].number_format) == (pytest.approx(0.1), "0%")
    assert (libro["Por cuenta"]["H2"].value, libro["Por cuenta"]["H2"].number_format) == (
        pytest.approx(0.001),
        "0.0%",
    )
    assert [repartidor[f"{c}3"].value for c in ("E", "J")] == [None, None]
    assert repartidor["H3"].value == 0 and repartidor["H3"].number_format == "0%"


def test_un_nombre_con_formula_queda_como_texto() -> None:
    celda = _abrir(_datos(por_repartidor=[_fila("=1+1")]))["Por repartidor"]["A2"]

    assert (celda.value, celda.data_type) == ("=1+1", "s")


def test_una_tabla_vacia_lo_dice() -> None:
    hoja = _abrir(_datos(por_municipio=[]))["Por municipio"]

    assert hoja["A2"].value == "Sin datos en este rango."


def test_como_se_calcula_lleva_rango_cuenta_formulas_y_nota() -> None:
    pares = _como_se_calcula(_datos())

    assert pares["Desde"] == datetime(2026, 12, 1)
    assert pares["Hasta"] == datetime(2026, 12, 7)
    assert pares["Cuenta"] == "Todas las cuentas"
    assert pares["Generado (hora de Bogotá)"] == datetime(2026, 12, 7, 21, 30)
    for indicador in (
        "Recibidos",
        "Entrega sobre recibidos",
        "Cumplimiento de plazo",
        "Tasa de novedades",
        "Novedades por origen",
        "Intentos",
        "Pendientes al cierre",
        "Entregados",
        "Entregas sin hoja de ruta",
        "Transferencias y salidas repetidas",
    ):
        assert pares[indicador]
    assert str(pares["Cumplimiento de plazo"]).endswith(
        "Un bulto que venció en bodega no se le cuenta a ningún repartidor; "
        "sí sale por municipio y por cuenta."
    )
    assert str(pares["Intentos"]).endswith("Se cuentan por bulto, no por envío.")
    assert list(pares)[-1] == (
        "Es información de la operación. No califica al repartidor ni cambia sus rutas o sus pagos."
    )
    assert not any("no se pudieron leer" in str(clave) for clave in pares)


def test_como_se_calcula_nombra_la_cuenta_y_los_ilegibles() -> None:
    pares = _como_se_calcula(_datos(cuenta_id=uuid.UUID(int=1), cuenta_nombre="IMILE", no_derivables=3))

    assert pares["Cuenta"] == "IMILE"
    assert pares["Envíos que no se pudieron leer y no están en las cifras"] == 3


def test_el_nombre_lleva_el_rango() -> None:
    nombre = nombre_archivo(date(2026, 12, 1), date(2026, 12, 7))

    assert nombre == "indicadores-2026-12-01-a-2026-12-07.xlsx"


def test_el_porcentaje_de_la_salida_es_decimal() -> None:
    assert _pct(40, 42).porcentaje == Decimal("95.2")
