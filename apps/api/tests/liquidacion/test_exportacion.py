"""Exportable de liquidación .xlsx y .csv con las 10 columnas exactas (fase 1.4; D-11, D-18, PR-02, PR-05)."""

import csv
import io
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import ExportacionDemasiadoGrande
from app.modules.liquidacion import exportacion
from app.modules.liquidacion.cargos_servicio import cargos_activos
from app.modules.liquidacion.exportacion import CABECERA_EXPORTABLE, MIME_CSV, exportable_csv, exportable_xlsx
from app.modules.liquidacion.periodos import FilaExportable, filas_exportable, resumen
from app.modules.liquidacion.reversos import revertir_y_regenerar
from tests.liquidacion.conftest import T1, DatosLiquidacion
from tests.liquidacion.test_periodos import AHORA, _generado

GENERADO = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)


def _fila(**kw: object) -> FilaExportable:
    base: dict[str, object] = {
        "tipo_documento": "CC",
        "numero_documento": "123456",
        "repartidor": "Repartidor A",
        "periodo": "2026-10",
        "fecha_entrega": date(2026, 10, 5),
        "semana_iso": "2026-W41",
        "municipio": "Apartadó",
        "cantidad": 1,
        "valor_unitario": Decimal("1000.00"),
        "valor_bruto": Decimal("1000.00"),
    }
    base.update(kw)
    return FilaExportable(**base)  # type: ignore[arg-type]


def _xlsx(filas: list[FilaExportable], estado: str = "CERRADO") -> bytes:
    return exportable_xlsx(
        filas,
        periodo="2026-10",
        estado=estado,
        huella="abc",
        generado_en=GENERADO,  # type: ignore[arg-type]
    )


def test_cabecera_exacta_y_hoja_resumen() -> None:
    assert CABECERA_EXPORTABLE == (
        "tipo_documento",
        "numero_documento",
        "repartidor",
        "periodo",
        "fecha_entrega",
        "semana_iso",
        "municipio",
        "cantidad",
        "valor_unitario",
        "valor_bruto",
    )
    libro = load_workbook(io.BytesIO(_xlsx([_fila(), _fila(repartidor="Z")], "BORRADOR")))
    assert libro.sheetnames == ["liquidacion", "resumen"]
    hoja = libro["liquidacion"]
    assert tuple(c.value for c in hoja[1]) == CABECERA_EXPORTABLE
    fila = [c.value for c in hoja[2]]
    assert fila[:4] == ["CC", "123456", "Repartidor A", "2026-10"]
    assert fila[4] == datetime(2026, 10, 5) and fila[5:7] == ["2026-W41", "Apartadó"]
    assert fila[7:] == [1, 1000, 1000] and hoja[3][2].value == "Z"
    resumen_hoja = {r[0].value: r[1].value for r in libro["resumen"].iter_rows()}
    assert resumen_hoja["periodo"] == "2026-10" and resumen_hoja["estado"] == "BORRADOR"
    assert resumen_hoja["huella"] == "abc"
    assert resumen_hoja["generado_en (hora de Bogotá)"] == datetime(2026, 12, 1, 10, 0)


def test_formula_sale_como_texto() -> None:
    libro = load_workbook(io.BytesIO(_xlsx([_fila(repartidor="=SUM(A1)"), _fila(municipio="@x")])))
    celda = libro["liquidacion"]["C2"]
    assert celda.data_type == "s" and celda.value == "=SUM(A1)"
    assert libro["liquidacion"]["G3"].data_type == "s"
    filas = list(
        csv.reader(
            io.StringIO(exportable_csv([_fila(repartidor="=SUM(A1)", municipio="+57")]).decode("utf-8-sig"))
        )
    )
    assert filas[1][2] == "'=SUM(A1)" and filas[1][6] == "'+57"


def test_formula_tras_tab_o_retorno_sale_como_texto() -> None:
    """IN-02 (revisión 3.1): OWASP también cuenta TAB y CR al inicio como prefijos de fórmula."""
    datos = exportable_csv([_fila(repartidor="\t=SUM(A1)", municipio="\r+57")])
    filas = list(csv.reader(io.StringIO(datos.decode("utf-8-sig"), newline="")))
    assert filas[1][2] == "'\t=SUM(A1)" and filas[1][6] == "'\r+57"
    hoja = load_workbook(io.BytesIO(_xlsx([_fila(repartidor="\t=SUM(A1)")])))["liquidacion"]
    assert hoja["C2"].data_type == "s"


def test_documento_vacio_no_bloquea() -> None:
    f = _fila(tipo_documento=None, numero_documento=None)
    hoja = load_workbook(io.BytesIO(_xlsx([f])))["liquidacion"]
    assert hoja["A2"].value is None and hoja["B2"].value is None
    fila = list(csv.reader(io.StringIO(exportable_csv([f]).decode("utf-8-sig"))))[1]
    assert fila[:2] == ["", ""]


def test_reverso_con_valor_negativo() -> None:
    f = _fila(cantidad=-1, valor_bruto=Decimal("-1000.00"))
    hoja = load_workbook(io.BytesIO(_xlsx([f])))["liquidacion"]
    assert hoja["H2"].value == -1 and hoja["J2"].value == -1000
    fila = list(csv.reader(io.StringIO(exportable_csv([f]).decode("utf-8-sig"))))[1]
    assert fila[7] == "-1" and fila[9] == "-1000.00"  # los números no llevan prefijo


def test_csv_bom_cabecera_y_formatos() -> None:
    datos = exportable_csv([_fila(valor_unitario=Decimal("1200.5"), valor_bruto=Decimal("1200.5"))])
    assert datos.startswith(b"\xef\xbb\xbf") and MIME_CSV == "text/csv; charset=utf-8"
    texto = datos.decode("utf-8-sig")
    assert texto.splitlines()[0] == ",".join(CABECERA_EXPORTABLE)
    fila = next(csv.reader(io.StringIO(texto.split("\r\n", 1)[1])))
    assert fila[4] == "2026-10-05" and fila[8] == "1200.50" and fila[9] == "1200.50"


def test_tope_de_filas(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exportacion, "MAX_FILAS_XLSX", 2)
    with pytest.raises(ExportacionDemasiadoGrande):
        _xlsx([_fila()] * 3)
    with pytest.raises(ExportacionDemasiadoGrande):
        exportable_csv([_fila()] * 3)
    assert load_workbook(io.BytesIO(_xlsx([_fila()] * 2)))["liquidacion"].max_row == 3


def test_filas_exportable_cuadra_con_el_resumen(
    sesion_lucg: Session, datos_liquidacion: DatosLiquidacion, actor: uuid.UUID
) -> None:
    cuenta = datos_liquidacion.cuenta
    ids = _generado(sesion_lucg, cuenta)
    nombres = {
        k: sesion_lucg.execute(
            text("select nombre from app.repartidores where id = :i"), {"i": v}
        ).scalar_one()
        for k, v in ids.items()
    }
    filas = [f for f in filas_exportable(sesion_lucg, "2026-10") if f.repartidor in nombres.values()]
    por = {k: [f for f in filas if f.repartidor == n] for k, n in nombres.items()}
    assert (len(por["a"]), len(por["b"]), len(por["c"])) == (82, 95, 0)
    assert all(
        f.periodo == "2026-10" and f.semana_iso.startswith("2026-W") and f.cantidad == 1 for f in filas
    )
    assert all(f.municipio is None or isinstance(f.municipio, str) for f in filas)
    r = resumen(sesion_lucg, "2026-10", cuenta_id=cuenta, ahora=AHORA)
    bruto = {f.repartidor_id: f.valor_bruto for f in r.por_repartidor}
    assert sum(f.valor_bruto for f in por["a"]) == bruto[ids["a"]] == 82 * T1
    assert sum(f.valor_bruto for f in por["b"]) == bruto[ids["b"]]
    assert [(f.repartidor, f.fecha_entrega) for f in por["a"]] == sorted(
        (f.repartidor, f.fecha_entrega) for f in por["a"]
    )
    # Un reverso sale como fila con cantidad -1 y valor negativo.
    uno = [c for c in cargos_activos(sesion_lucg, cuenta, repartidor_id=ids["a"]) if c.periodo == "2026-10"][
        :1
    ]
    revertir_y_regenerar(
        sesion_lucg,
        cuenta_id=cuenta,
        cargos=uno,
        repartidor_nuevo=None,
        actor_id=actor,
        motivo="Error",
    )
    negativas = [f for f in filas_exportable(sesion_lucg, "2026-10") if f.cantidad == -1]
    assert [(f.repartidor, f.valor_bruto) for f in negativas] == [(nombres["a"], -T1)]
