""".xlsx del reporte de cierre IMILE (fase 1.5, plan 05; D-06, D-07, T-01.5-18, T-01.5-20).

Pruebas puras sobre el modelo: el libro nunca consulta la base.
"""

import io
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from openpyxl import load_workbook

from app.modules.conectores.imile import exportacion_cierre
from app.modules.conectores.imile.cierre_mes import corte_del_periodo
from app.modules.conectores.imile.esquemas_cierre import (
    AvisoCierreImile,
    EntregasMesImile,
    EntregasMunicipioImile,
    EntregasRepartidorImile,
    FilaCorteImile,
    ReporteCierreImileOut,
    ReporteImile,
)
from app.modules.conectores.imile.exportacion_cierre import (
    CABECERA_VENCIMIENTOS,
    libro_reporte,
    nombre_archivo,
)
from app.modules.envios.errores import ExportacionDemasiadoGrande
from app.modules.envios.esquemas_seguimiento import MultaOut
from app.modules.envios.vencimientos import LEYENDA_POR_CONFIRMAR

CORTE = corte_del_periodo("2026-11")
GENERADO = datetime(2026, 12, 2, 15, 30, tzinfo=UTC)
FORMULA = '=HYPERLINK("http://x","y")'


def _fila(guia: str | None, *, estado: str = "POR_CONFIRMAR", monto: Decimal | None = None) -> FilaCorteImile:
    return FilaCorteImile(
        guia=guia,
        guia_lucg="LUCG000000001",
        municipio_codigo="05045",
        llegada=datetime(2026, 11, 26, 15, 0, tzinfo=UTC),
        fecha_limite=datetime(2026, 11, 29, 4, 59, tzinfo=UTC),
        entregado_en=None,
        retraso_dias=3,
        multa_estado=estado,  # type: ignore[arg-type]
        multa_monto=monto,
    )


def _reporte(
    *,
    estado: str = "BORRADOR",
    multa: MultaOut | None = None,
    vencidos: list[FilaCorteImile] | None = None,
    tarde: list[FilaCorteImile] | None = None,
) -> ReporteCierreImileOut:
    rep = ReporteImile(
        periodo="2026-11",
        corte=CORTE,
        entregas=EntregasMesImile(
            total=7,
            por_municipio=[
                EntregasMunicipioImile(municipio_codigo="05045", entregas=5),
                EntregasMunicipioImile(municipio_codigo=None, entregas=2),
            ],
            por_repartidor=[
                EntregasRepartidorImile(
                    repartidor_id=uuid.uuid4(),
                    nombre="Ana",
                    clase="LIQUIDABLE",
                    das=["ana r", "ana"],
                    entregas=5,
                ),
                EntregasRepartidorImile(
                    repartidor_id=None, nombre=None, clase="PENDIENTE", das=["-1+1"], entregas=2
                ),
            ],
        ),
        pendientes_al_corte=4,
        vencidos=vencidos if vencidos is not None else [_fila(FORMULA)],
        tarde=tarde if tarde is not None else [_fila("G2")],
        multa=multa or MultaOut(estado="POR_CONFIRMAR", tipo=None, total=None, leyenda=LEYENDA_POR_CONFIRMAR),
        aviso=AvisoCierreImile(
            calculado_en=CORTE,
            ultima_entrega_importada=datetime(2026, 11, 28, 15, 0, tzinfo=UTC),
            ultima_importacion_entregas=None,
        ),
    )
    cerrado = estado == "CERRADO"
    return ReporteCierreImileOut(
        periodo="2026-11",
        cuenta_id=uuid.uuid4(),
        estado=estado,  # type: ignore[arg-type]
        mes_terminado=True,
        corte=CORTE,
        huella="a" * 64 if cerrado else None,
        congelado_en=GENERADO if cerrado else None,
        cerrado_por=uuid.uuid4() if cerrado else None,
        reporte=rep,
    )


def _libro(r: ReporteCierreImileOut) -> Any:
    return load_workbook(io.BytesIO(libro_reporte(r, generado_en=GENERADO)))


def _resumen(libro: Any) -> dict[str, Any]:
    return {f[0]: f[1] for f in libro["resumen"].iter_rows(values_only=True)}


def test_hojas_y_resumen_del_borrador() -> None:
    libro = _libro(_reporte())
    assert libro.sheetnames == ["resumen", "por_repartidor", "por_municipio", "vencimientos"]
    r = _resumen(libro)
    assert (r["periodo"], r["estado"], r["huella"]) == ("2026-11", "BORRADOR", None)
    assert (
        r["entregas del mes"],
        r["pendientes al corte"],
        r["vencidos al corte"],
        r["entregados tarde"],
    ) == (
        7,
        4,
        1,
        1,
    )
    # Horas de Bogotá sin zona y al segundo: el corte es el 30/11 23:59:59, no las 00:00 del 01/12.
    assert r["corte (hora de Bogotá)"] == datetime(2026, 11, 30, 23, 59, 59)
    assert r["generado_en (hora de Bogotá)"] == datetime(2026, 12, 2, 10, 30)
    assert r["calculado al (hora de Bogotá)"].tzinfo is None


def test_resumen_cerrado_trae_la_huella() -> None:
    r = _resumen(_libro(_reporte(estado="CERRADO")))
    assert (r["estado"], r["huella"]) == ("CERRADO", "a" * 64)
    assert r["congelado_en (hora de Bogotá)"] == datetime(2026, 12, 2, 10, 30)


def test_multa_por_confirmar_dice_gerencia() -> None:
    libro = _libro(_reporte())
    assert _resumen(libro)["multa estimada"] == LEYENDA_POR_CONFIRMAR
    filas = list(libro["vencimientos"].iter_rows(values_only=True))
    assert all(f[CABECERA_VENCIMIENTOS.index("Multa")] == LEYENDA_POR_CONFIRMAR for f in filas[1:])


def test_multa_calculada_sale_como_numero() -> None:
    multa = MultaOut(estado="CALCULADA", tipo="FIJO_POR_DIA", total=Decimal("3000.00"), leyenda=None)
    libro = _libro(
        _reporte(multa=multa, vencidos=[_fila("G1", estado="CALCULADA", monto=Decimal("3000.00"))])
    )
    assert _resumen(libro)["multa estimada"] == 3000
    assert _resumen(libro)["tipo de multa"] == "FIJO_POR_DIA"
    fila = list(libro["vencimientos"].iter_rows(values_only=True))[1]
    assert fila[CABECERA_VENCIMIENTOS.index("Multa")] == 3000


def test_vencimientos_con_tipo_y_horas_sin_zona() -> None:
    filas = list(_libro(_reporte())["vencimientos"].iter_rows(values_only=True))
    assert filas[0] == CABECERA_VENCIMIENTOS
    vencido, tarde = filas[1], filas[2]
    assert (vencido[2], tarde[2]) == ("VENCIDO_AL_CORTE", "TARDE")
    assert vencido[3] == datetime(2026, 11, 26, 10, 0)  # llegada en Bogotá
    assert vencido[4] == datetime(2026, 11, 28, 23, 59)
    assert vencido[CABECERA_VENCIMIENTOS.index("Días de retraso")] == 3


def test_formula_sale_como_texto() -> None:
    datos = libro_reporte(_reporte(), generado_en=GENERADO)
    hoja = load_workbook(io.BytesIO(datos))["vencimientos"]
    celda = hoja.cell(row=2, column=1)
    assert celda.value == FORMULA and celda.data_type == "s"
    rep = load_workbook(io.BytesIO(datos))["por_repartidor"]
    assert rep.cell(row=3, column=3).value == "-1+1" and rep.cell(row=3, column=3).data_type == "s"


def test_por_repartidor_y_por_municipio() -> None:
    libro = _libro(_reporte())
    rep = list(libro["por_repartidor"].iter_rows(values_only=True))
    assert rep[0] == exportacion_cierre.CABECERA_POR_REPARTIDOR
    assert rep[1] == ("LIQUIDABLE", "Ana", "ana r, ana", 5)
    assert rep[2] == ("PENDIENTE", None, "-1+1", 2)
    mun = list(libro["por_municipio"].iter_rows(values_only=True))
    assert mun == [exportacion_cierre.CABECERA_POR_MUNICIPIO, ("05045", 5), (None, 2)]


def test_tope_de_filas(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exportacion_cierre, "MAX_FILAS_XLSX", 3)
    with pytest.raises(ExportacionDemasiadoGrande):
        libro_reporte(_reporte(vencidos=[_fila("G1")] * 2), generado_en=GENERADO)


@pytest.mark.parametrize(
    ("estado", "esperado"),
    [("BORRADOR", "cierre-imile-2026-11-borrador.xlsx"), ("CERRADO", "cierre-imile-2026-11.xlsx")],
)
def test_nombre_del_archivo(estado: str, esperado: str) -> None:
    assert nombre_archivo("2026-11", estado) == esperado
